# -*- coding: utf-8 -*-
# نواة الاتصال بالمزودين وإدارة الاستجابة والإرسال.
import base64
import hashlib
import json
import os
import re
import time
import threading
import tempfile
import logging
from contextvars import ContextVar
from email.utils import parsedate_to_datetime
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

import requests

from core.config import (
    ADMIN_PHONE,
    FAST_TIMEOUT,
    DEEP_TIMEOUT,
    CF_ACCOUNT,
    CF_TOKEN,
    COHERE_KEYS,
    GEM_KEYS,
    GREEN_BASE,
    GREEN_ID,
    GREEN_TOKEN,
    GROQ_KEYS,
    OR_KEYS,
    SAMBA_KEYS,
    SB_KEY,
    SB_URL,
    URLS,
    rotated_keys,
    load_api_keys,
)
from core.event_bus import BUS
from core.failover_cache import FAILOVER, SMART_CACHE


def _build_url(*parts: str) -> str:
    return "https" + ":" + "//" + "".join(parts)


SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "Mozilla/5.0 (compatible; AlbaraaTechCopilot/3.0)"})

_BUSY_MODELS: dict[str, float] = {}

DEEP_MODES = {"office", "reasoning", "coding", "agent_deep", "arabic"}

# --- تحميل وتحديث المفاتيح الجديدة من متغيرات البيئة مباشرة ---
MISTRAL_KEYS: list[str] = load_api_keys("MISTRAL_API_KEY")

UPDATED_OR_KEYS: list[str] = list(
    dict.fromkeys(
        list(OR_KEYS)
        + [
            k.strip()
            for k in (
                os.getenv("OPENROUTER_API_KEY", ""),
                os.getenv("OPENROUTER_API_KEY_1", ""),
                os.getenv("OPENROUTER_API_KEY_2", ""),
            )
            if k.strip()
        ]
    )
)

CF_ACCOUNTS: list[tuple[str, str]] = []
for idx in ("", "_1", "_2", "_3"):
    acc = os.getenv(f"CLOUDFLARE_ACCOUNT_ID{idx}", "").strip()
    tok = os.getenv(f"CLOUDFLARE_API_TOKEN{idx}", "").strip()
    if acc and tok:
        CF_ACCOUNTS.append((acc, tok))
if not CF_ACCOUNTS and CF_ACCOUNT and CF_TOKEN:
    CF_ACCOUNTS.append((CF_ACCOUNT, CF_TOKEN))

GEMINI_BASE_URL = URLS["gemini"]
GEM_KEY = next(iter(GEM_KEYS), "")
_rotated = rotated_keys
_ALERTED_KEYS: set[str] = set()  # توافق مع النسخة السابقة

DISK_CACHE_DIR = Path("cache")
_CACHE_LOCK = threading.RLock()
_ALERT_LOCK = threading.Lock()
DISK_CACHE_FILE = DISK_CACHE_DIR / "dev_ai_cache.json"

MODE_ROUTING: dict[str, list[str]] = {
    "agent_fast": ["groq_fast", "gemini", "mistral_fast", "openrouter", "cloudflare", "samba"],
    "fast": ["groq_fast", "gemini", "mistral_fast", "openrouter", "cloudflare", "samba"],
    "agent_deep": ["gemini_deep", "groq", "mistral", "openrouter", "cohere", "samba"],
    "arabic": ["gemini_deep", "groq", "mistral", "cohere", "openrouter", "samba"],
    "general": ["gemini", "groq", "mistral", "openrouter", "cohere", "samba"],
    "reasoning": ["gemini_deep", "groq", "mistral", "openrouter", "cohere", "samba"],
    "coding": ["gemini_deep", "mistral_code", "groq", "openrouter", "samba"],
    "office": ["gemini_deep", "groq", "mistral", "cohere", "openrouter", "samba"],
}

# ١. إعداد النماذج دون تغيير مفاتيح البيئة الحالية
# يمكن تصحيح أسماء النماذج من Render عند تغير كتالوج المزود.
def _model_list(name: str, defaults: tuple[str, ...]) -> tuple[str, ...]:
    values = tuple(dict.fromkeys(x.strip() for x in os.getenv(name, "").split(",") if x.strip()))
    return values or defaults

GEMINI_FAST_MODELS = _model_list("GEMINI_FAST_MODELS", ("gemini-3.5-flash-lite", "gemini-3.5-flash"))
GEMINI_DEEP_MODELS = _model_list("GEMINI_DEEP_MODELS", ("gemini-3.5-flash", "gemini-3.5-flash-lite"))

def _openrouter_model() -> str:
    # لا نستخدم الموجه المدفوع تلقائياً. يُسمح فقط بمعرف مجاني صريح.
    model = os.getenv("OPENROUTER_MODEL", "openrouter/free").strip()
    return model if model == "openrouter/free" or model.endswith(":free") else "openrouter/free"



MISTRAL_CHAT_URL = _build_url("api.", "mistral.ai", "/v1/chat/completions")
OPENROUTER_CHAT_URL = _build_url("openrouter.ai", "/api/v1/chat/completions")
GROQ_CHAT_URL = _build_url("api.", "groq.com", "/openai/v1/chat/completions")

OPENAI_COMPAT: dict[str, tuple[str, str]] = {
    "groq_fast": (GROQ_CHAT_URL, os.getenv("GROQ_FAST_MODEL", "openai/gpt-oss-20b").strip() or "openai/gpt-oss-20b"),
    "groq": (GROQ_CHAT_URL, os.getenv("GROQ_DEEP_MODEL", "openai/gpt-oss-120b").strip() or "openai/gpt-oss-120b"),
    "samba": (URLS["samba"], os.getenv("SAMBA_MODEL", "Meta-Llama-3.3-70B-Instruct").strip() or "Meta-Llama-3.3-70B-Instruct"),
    "openrouter": (OPENROUTER_CHAT_URL, _openrouter_model()),
    "mistral_fast": (MISTRAL_CHAT_URL, os.getenv("MISTRAL_FAST_MODEL", "mistral-small-latest").strip() or "mistral-small-latest"),
    "mistral": (MISTRAL_CHAT_URL, os.getenv("MISTRAL_DEEP_MODEL", "mistral-large-latest").strip() or "mistral-large-latest"),
    "mistral_code": (MISTRAL_CHAT_URL, os.getenv("MISTRAL_CODE_MODEL", "codestral-latest").strip() or "codestral-latest"),
}
KEY_POOLS: dict[str, list[str]] = {
    "gemini": GEM_KEYS,
    "gemini_deep": GEM_KEYS,
    "groq_fast": GROQ_KEYS,
    "groq": GROQ_KEYS,
    "samba": SAMBA_KEYS,
    "cohere": COHERE_KEYS,
    "openrouter": UPDATED_OR_KEYS,
    "mistral_fast": MISTRAL_KEYS,
    "mistral": MISTRAL_KEYS,
    "mistral_code": MISTRAL_KEYS,
}

NO_BRANDING_RULE = (
    "قواعد جودة الصياغة العامة:\n"
    "1. لا تذكر اسم المنظومة البرمجية أو المطور إلا إذا طلب المستخدم ذلك صراحةً في نص طلبه.\n"
    "2. في الأبحاث والتقارير، يُمنع تكرار اسم الباحث أو الجهة داخل الفقرات؛ يُذكر في الغلاف والمقدمة فقط، ويُستخدم أسلوب الغائب العلمي في بقية المتن.\n"
    "3. اكتب المحتوى مباشرة بأسلوب علمي رصين ومفصل دون مقدمات إنشائية أو عبارات افتراضية."
)

def _disk_cache_key(prompt: str, system: str, mode: str) -> str:
    raw = json.dumps([mode, system, prompt], ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _get_disk_cache(key: str) -> Optional[str]:
    if not DISK_CACHE_FILE.exists():
        return None
    try:
        data = json.loads(DISK_CACHE_FILE.read_text(encoding="utf-8"))
        return data.get(key)
    except Exception:
        return None


def _set_disk_cache(key: str, value: str) -> None:
    # حفظ ذري ومحدود الحجم، ولا يُنشأ الملف إلا عند تفعيل التخزين التطويري.
    with _CACHE_LOCK:
        tmp = None
        try:
            DISK_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            data = {}
            if DISK_CACHE_FILE.exists():
                try:
                    data = json.loads(DISK_CACHE_FILE.read_text(encoding="utf-8"))
                except (ValueError, OSError):
                    pass
            if not isinstance(data, dict):
                data = {}
            data.pop(key, None)
            data[key] = value
            data = dict(list(data.items())[-200:])
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=DISK_CACHE_DIR, delete=False) as f:
                tmp = f.name
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, DISK_CACHE_FILE)
        except OSError:
            pass
        finally:
            if tmp and os.path.exists(tmp):
                os.unlink(tmp)


def _sanitize_output(text: str, user_prompt: str) -> str:
    # لا نحذف وصف الدراسات الافتراضية أو وسوم الكود أو محتوى النتائج.
    return text.strip() if isinstance(text, str) else ""


def _url(*parts: str) -> str:
    return _build_url(*parts)


# ٢. تصنيف الأعطال وفترات التهدئة المشتركة بين أوضاع المزود
_LOG = logging.getLogger(__name__)
_STATE_LOCK = threading.RLock()
_COOLDOWNS: dict[str, float] = {}
_ALERT_TIMES: dict[tuple[str, int], float] = {}
_ALERT_SLOTS = threading.BoundedSemaphore(4)
_PROVIDER_STATS: dict[str, dict[str, Any]] = {}
_HTTP_META = threading.local()
_BUDGET: ContextVar[Optional[dict[str, Any]]] = ContextVar("ai_budget", default=None)
_TRUNCATED = -2
_BLOCKED = -3
_BUDGET_EXHAUSTED = -4
_SKIPPED = -5
_EMPTY_RESPONSE = -6
_STATUS_LABELS = {
    401: "تعذر المصادقة بالمفتاح", 402: "مشكلة دفع أو رصيد بحسب المزود",
    403: "رفض الوصول أو الصلاحيات؛ لا يثبت نفاد الرصيد",
    404: "المورد أو النموذج غير متاح", 429: "تجاوز حد الطلبات أو الحصة",
    400: "طلب غير صالح أو إعداد نموذج غير متوافق", 0: "تعذر الاتصال",
    _TRUNCATED: "استجابة مبتورة", _BLOCKED: "رفض أو حجب الاستجابة",
    _BUDGET_EXHAUSTED: "انتهت ميزانية المحاولة", _SKIPPED: "المزود في فترة تهدئة",
    _EMPTY_RESPONSE: "استجابة فارغة أو غير متوافقة",
}

def _family(provider: str) -> str:
    return provider.split(":", 1)[0].split("_", 1)[0]


def _credential_tag(provider: str, key: str) -> str:
    return f"{_family(provider)}:{hashlib.sha256(key.encode()).hexdigest()[:16]}"


def _route_tag(provider: str, key: str) -> str:
    return f"{_credential_tag(provider, key)}:{provider}"


def _available(tag: str) -> bool:
    with _STATE_LOCK:
        until = _COOLDOWNS.get(tag, 0.0)
        if until <= time.monotonic():
            _COOLDOWNS.pop(tag, None)
            return True
        return False


def _cooldown(tag: str, seconds: float) -> None:
    with _STATE_LOCK:
        _COOLDOWNS[tag] = max(_COOLDOWNS.get(tag, 0.0), time.monotonic() + seconds)


def _retry_after(value: Any) -> float:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        try:
            seconds = parsedate_to_datetime(str(value)).timestamp() - time.time()
        except (TypeError, ValueError, OverflowError, OSError):
            return 0.0
    return min(86400.0, max(0.0, seconds))


def _record_attempt(provider: str, status: int, elapsed_ms: float, success: bool) -> None:
    with _STATE_LOCK:
        row = _PROVIDER_STATS.setdefault(provider, {"attempts": 0, "successes": 0, "failures": 0, "last_status": None, "last_latency_ms": None})
        row["attempts"] += 1
        row["successes" if success else "failures"] += 1
        row["last_status"] = status
        row["last_latency_ms"] = round(elapsed_ms, 1)
    print(f"AI provider={provider} status={status} response_received={success} latency_ms={elapsed_ms:.1f}", flush=True)


def provider_runtime_report() -> dict[str, Any]:
    # مؤشرات محلية فعلية منذ تشغيل العملية، وليست قياساً للتوافر الكلي.
    with _STATE_LOCK:
        return {name: dict(row) for name, row in _PROVIDER_STATS.items()}


def _notify_key_depleted(tag: str, detail: str) -> None:
    # الاسم القديم محفوظ للتوافق؛ التنبيه الآن يميز الرصيد عن الصلاحيات.
    match = re.search(r"\b(401|402|403|429)\b", str(detail))
    if not match:
        return
    status = int(match.group(1))
    provider = _family(tag)
    alert_id = (provider, status)
    now = time.monotonic()
    with _ALERT_LOCK:
        if now - _ALERT_TIMES.get(alert_id, float("-inf")) < 3600:
            return
        _ALERT_TIMES[alert_id] = now
    owner = os.environ.get("ADMIN_PHONE", ADMIN_PHONE)
    if owner and _ALERT_SLOTS.acquire(blocking=False):
        def deliver() -> None:
            try:
                send_msg(owner, f"⚠️ تنبيه مزود الذكاء الاصطناعي: {provider} — HTTP {status}\n{_STATUS_LABELS[status]}. ستُجرّب البدائل المتاحة ضمن حدود المحاولة.")
            except Exception:
                _LOG.warning("تعذر إرسال تنبيه المزود")
            finally:
                _ALERT_SLOTS.release()
        try:
            threading.Thread(target=deliver, name="ai-provider-alert", daemon=True).start()
        except RuntimeError:
            _ALERT_SLOTS.release()


def _handle_provider_failure(provider: str, key: str, status: int) -> None:
    credential = _credential_tag(provider, key)
    route = _route_tag(provider, key)
    if status in (401, 402, 429):
        seconds = {401: 1800, 402: 1800, 429: 90}[status]
        _cooldown(credential, max(seconds, getattr(_HTTP_META, "retry_after", 0.0)))
    elif status in (403, 404):
        # قد يخص الرفض نموذجاً واحداً، فلا نعطل كل نماذج المفتاح.
        _cooldown(route, 900)
    elif status in (0, _EMPTY_RESPONSE) or 500 <= status <= 599:
        _cooldown(route, max(30, getattr(_HTTP_META, "retry_after", 0.0)))
    if status in (401, 402, 403, 429):
        _notify_key_depleted(provider, f"HTTP {status}")


def _env_limit(name: str, default: int, low: int, high: int) -> int:
    try:
        return min(high, max(low, int(os.getenv(name, str(default)))))
    except ValueError:
        return default


def _remaining_budget() -> float:
    budget = _BUDGET.get()
    return float("inf") if budget is None else budget["deadline"] - time.monotonic()


def _budget_available() -> bool:
    budget = _BUDGET.get()
    return budget is None or (budget["calls"] < budget["max_calls"] and _remaining_budget() > 0.5)


def get_green_instances() -> list[tuple[str, str]]:
    instances: list[tuple[str, str]] = []
    seen_ids: set[str] = set()

    raw_ids = [x.strip() for x in str(GREEN_ID or "").split(",") if x.strip()]
    raw_toks = [x.strip() for x in str(GREEN_TOKEN or "").split(",") if x.strip()]
    for gid, gtok in zip(raw_ids, raw_toks):
        if gid not in seen_ids:
            instances.append((gid, gtok))
            seen_ids.add(gid)

    for idx in range(2, 11):
        gid = (os.environ.get(f"GREEN_API_ID_{idx}") or os.environ.get(f"GREEN_ID_{idx}") or "").strip()
        gtok = (os.environ.get(f"GREEN_API_TOKEN_{idx}") or os.environ.get(f"GREEN_TOKEN_{idx}") or "").strip()
        if gid and gtok and gid not in seen_ids:
            instances.append((gid, gtok))
            seen_ids.add(gid)
    return instances


def _build_green_url(base: str, gid: str, gtok: str, endpoint: str) -> str:
    clean_base = base.rstrip("/")
    if "waInstance" in clean_base:
        root = clean_base.split("/waInstance")[0]
        return f"{root}/waInstance{gid}/{endpoint}/{gtok}"
    return f"{clean_base}/waInstance{gid}/{endpoint}/{gtok}"


def sb(method: str, table: str, data: Any = None, q: str = "") -> Any:
    method_upper = method.upper()
    fallback = [] if method_upper == "GET" else None
    if not SB_URL or not SB_KEY:
        return fallback

    headers = {
        "apikey": SB_KEY,
        "Authorization": f"Bearer {SB_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }
    try:
        res = SESSION.request(method_upper, f"{SB_URL}/rest/v1/{table}{q}", headers=headers, json=data, timeout=15)
        if res.status_code in (200, 201, 204):
            return res.json() if res.content else []
    except Exception as exc:
        print(f"تعذر الاتصال بقاعدة البيانات: {type(exc).__name__}", flush=True)
    return fallback


def send_msg(chat_id: str, text: str) -> Optional[dict[str, Any]]:
    clean_body = str(text or "").strip()
    instances = get_green_instances()
    if not instances or not chat_id or not clean_body:
        return None
    target = chat_id if "@" in chat_id else f"{chat_id}@c.us"
    base = GREEN_BASE.rstrip("/")
    chunks = [clean_body[i:i + 3500] for i in range(0, len(clean_body), 3500)]
    last_data = None
    for part in chunks:
        delivered = False
        for gid, gtok in instances:
            tag = f"GreenAPI:{gid[-4:]}"
            if hasattr(FAILOVER, "is_available") and not FAILOVER.is_available(tag):
                continue
            url = _build_green_url(base, gid, gtok, "sendMessage")
            try:
                res = SESSION.post(url, json={"chatId": target, "message": part}, timeout=20)
                if res.status_code == 200:
                    last_data = res.json()
                    if hasattr(FAILOVER, "record_success"):
                        FAILOVER.record_success(tag)
                    delivered = True
                    break
                print(f"تعذر إرسال الرسالة: {res.status_code}", flush=True)
                if res.status_code in (466, 401, 403):
                    if hasattr(FAILOVER, "record_failure"):
                        FAILOVER.record_failure(tag)
                    # لا نرسل تنبيه واتساب من داخل مسار فشل واتساب لتجنب الاستدعاء المتكرر.
                    continue
            except Exception as exc:
                print(f"تعذر اتصال واتساب: {type(exc).__name__}", flush=True)
                if hasattr(FAILOVER, "record_failure"):
                    FAILOVER.record_failure(tag)
                continue
        if not delivered:
            return None
    return last_data

def _messages(prompt: str, system: str) -> list[dict[str, str]]:
    full_sys = f"{system}\n{NO_BRANDING_RULE}".strip() if system else NO_BRANDING_RULE
    return [{"role": "system", "content": full_sys}, {"role": "user", "content": prompt}]


def _post(
    url: str,
    payload: dict[str, Any],
    headers: Optional[dict[str, str]] = None,
    tag: str = "",
    timeout: int = FAST_TIMEOUT,
) -> tuple[Optional[dict[str, Any]], int]:
    _HTTP_META.retry_after = 0.0
    if not _budget_available():
        return None, _BUDGET_EXHAUSTED
    budget = _BUDGET.get()
    if budget is not None:
        budget["calls"] += 1
        timeout = min(timeout, max(0.5, _remaining_budget()))
    try:
        res = SESSION.post(url, headers=headers or {"Content-Type": "application/json"}, json=payload,
                           timeout=(min(8, timeout), timeout))
        _HTTP_META.retry_after = _retry_after(res.headers.get("Retry-After"))
        if res.status_code == 200:
            data = res.json()
            return (data, 200) if isinstance(data, dict) else (None, 502)
        _LOG.warning("AI HTTP provider=%s status=%s", tag, res.status_code)
        return None, res.status_code
    except Exception as exc:
        _LOG.warning("AI connection provider=%s error=%s", tag, type(exc).__name__)
        return None, 0


def _finish_status(reason: Any) -> int:
    value = str(reason or "").upper()
    if value in {"LENGTH", "MAX_TOKENS", "MAX_TOKEN", "MAX_OUTPUT_TOKENS"}:
        return _TRUNCATED
    if value in {"CONTENT_FILTER", "SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "RECITATION", "REFUSAL"}:
        return _BLOCKED
    return 200


def _text_parts(parts: Any) -> str:
    if isinstance(parts, str):
        return parts.strip()
    if not isinstance(parts, list):
        return ""
    return "\n".join(p["text"] for p in parts if isinstance(p, dict) and not p.get("thought") and isinstance(p.get("text"), str)).strip()


def _ask_openai_compat(
    provider: str,
    key: str,
    prompt: str,
    system: str,
    temp: float,
    max_tokens: int,
    timeout: int = FAST_TIMEOUT,
) -> tuple[Optional[str], int]:
    url, model = OPENAI_COMPAT[provider]
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    if provider == "openrouter":
        model = _openrouter_model()
        headers["HTTP-Referer"] = _build_url("onrender.com")
        headers["X-Title"] = "ResearchEngine"
    payload = {
        "model": model,
        "messages": _messages(prompt, system),
        "temperature": temp,
        "max_tokens": min(max_tokens, 32768),
    }
    data, status = _post(url, payload, headers, provider, timeout=timeout)
    try:
        choices = (data or {}).get("choices") or []
        first_choice = next(iter(choices), {})
        message = first_choice.get("message", {})
        finish = _finish_status(first_choice.get("finish_reason"))
        content_parts = message.get("content")
        if finish == _BLOCKED or message.get("refusal") or (isinstance(content_parts, list) and any(isinstance(part, dict) and part.get("type") == "refusal" for part in content_parts)):
            return None, _BLOCKED
        if finish == _TRUNCATED:
            return None, _TRUNCATED
        content = _text_parts(message.get("content", ""))
        if content:
            return content, 200
    except (TypeError, AttributeError):
        pass
    return None, status


def _ask_gemini(
    key: str,
    prompt: str,
    system: str,
    temp: float,
    max_tokens: int,
    deep: bool = False,
    timeout: int = FAST_TIMEOUT,
) -> tuple[Optional[str], int]:
    full_sys = f"{system}\n{NO_BRANDING_RULE}".strip()
    payload: dict[str, Any] = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temp, "maxOutputTokens": max_tokens},
        "systemInstruction": {"parts": [{"text": full_sys}]},
    }
    gem_base = URLS.get("gemini") or _build_url("generativelanguage.", "googleapis.com", "/v1beta/models/")
    models = GEMINI_DEEP_MODELS if deep else GEMINI_FAST_MODELS
    last_status = _SKIPPED
    for model in models:
        model_tag = _route_tag("gemini:" + model, key)
        if not _available(model_tag):
            continue
        data, status = _post(
            f"{gem_base}{model}:generateContent", payload,
            headers={"x-goog-api-key": key, "Content-Type": "application/json"},
            tag=f"gemini:{model}", timeout=timeout,
        )
        last_status = status
        try:
            if (data or {}).get("promptFeedback", {}).get("blockReason") not in (None, "", "BLOCK_REASON_UNSPECIFIED"):
                return None, _BLOCKED
            first_cand = next(iter((data or {}).get("candidates", [])), {})
            finish = _finish_status(first_cand.get("finishReason"))
            if finish == _BLOCKED:
                return None, _BLOCKED
            if finish == _TRUNCATED:
                return None, _TRUNCATED
            text = _text_parts(first_cand.get("content", {}).get("parts", []))
            if text:
                return text, 200
        except (TypeError, AttributeError):
            pass
        if status in (401, 402, 429, _BUDGET_EXHAUSTED):
            break
        if status in (403, 404, 503):
            _cooldown(model_tag, 900 if status in (403, 404) else 90)
    return None, last_status




def _ask_cohere(
    key: str,
    prompt: str,
    system: str,
    temp: float,
    max_tokens: int,
    timeout: int = FAST_TIMEOUT,
) -> tuple[Optional[str], int]:
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    payload = {
        "model": os.getenv("COHERE_MODEL", "command-a-03-2025").strip() or "command-a-03-2025",
        "messages": _messages(prompt, system),
        "temperature": temp,
        "max_tokens": min(max_tokens, 8192),
    }
    data, status = _post(URLS["cohere"], payload, headers, "cohere", timeout=timeout)
    try:
        finish = _finish_status((data or {}).get("finish_reason"))
        if finish != 200:
            return None, finish
        content = (data or {}).get("message", {}).get("content")
        text = _text_parts([content] if isinstance(content, dict) else content)
        if text:
            return text, 200
    except (TypeError, AttributeError):
        pass
    return None, status

def _ask_cloudflare(prompt: str, system: str, temp: float, timeout: int = FAST_TIMEOUT) -> Optional[str]:
    if not CF_ACCOUNTS:
        return None
    cf_model = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
    for idx, (acc_id, token) in enumerate(CF_ACCOUNTS, 1):
        tag = _route_tag("cloudflare", token)
        if not _budget_available() or not _available(_credential_tag("cloudflare", token)) or not _available(tag):
            continue
        if hasattr(FAILOVER, "is_available") and not FAILOVER.is_available(tag):
            continue
        url = _build_url("api.", "cloudflare.com", f"/client/v4/accounts/{acc_id}/ai/run/{cf_model}")
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        started = time.monotonic()
        data, status = _post(
            url,
            {"messages": _messages(prompt, system), "temperature": temp},
            headers,
            "cloudflare",
            timeout=timeout,
        )
        elapsed = (time.monotonic() - started) * 1000
        if status == _BUDGET_EXHAUSTED:
            break
        try:
            result = (data or {}).get("result", {})
            finish = _finish_status(result.get("finish_reason"))
            if finish == _BLOCKED:
                _record_attempt("cloudflare", _BLOCKED, elapsed, False)
                return "عذراً، لا يمكنني تنفيذ هذا الطلب."
            if finish == _TRUNCATED:
                _record_attempt("cloudflare", _TRUNCATED, elapsed, False)
                return None
            resp = result.get("response")
            if isinstance(resp, str) and resp.strip():
                if hasattr(FAILOVER, "record_success"):
                    FAILOVER.record_success(tag, elapsed)
                _record_attempt("cloudflare", status, elapsed, True)
                return resp.strip()
        except AttributeError:
            pass
        if status == 200:
            status = _EMPTY_RESPONSE
        _record_attempt("cloudflare", status, elapsed, False)
        _handle_provider_failure("cloudflare", token, status)
        if (status == 0 or 500 <= status <= 599) and hasattr(FAILOVER, "record_failure"):
            FAILOVER.record_failure(tag)
    return None


def _call_provider(
    provider: str,
    prompt: str,
    system: str,
    temp: float,
    max_tokens: int,
    timeout: int = FAST_TIMEOUT,
) -> Optional[str]:
    if provider == "cloudflare":
        return _ask_cloudflare(prompt, system, temp, timeout=timeout)

    keys = _rotated(list(dict.fromkeys(KEY_POOLS.get(provider, []))))
    attempted = 0
    per_provider = _env_limit("AI_KEYS_PER_PROVIDER", 2, 1, 10)
    for key in keys:
        if attempted >= per_provider or not _budget_available():
            break
        credential = _credential_tag(provider, key)
        key_tag = _route_tag(provider, key)
        if not _available(credential) or not _available(key_tag):
            continue
        if hasattr(FAILOVER, "is_available") and not FAILOVER.is_available(key_tag):
            continue
        attempted += 1
        _HTTP_META.retry_after = 0.0
        started = time.monotonic()
        if provider in OPENAI_COMPAT:
            res, status = _ask_openai_compat(provider, key, prompt, system, temp, max_tokens, timeout=timeout)
        elif provider in ("gemini_deep", "gemini"):
            res, status = _ask_gemini(key, prompt, system, temp, max_tokens, deep=provider == "gemini_deep", timeout=timeout)
        elif provider == "cohere":
            res, status = _ask_cohere(key, prompt, system, temp, max_tokens, timeout=timeout)
        else:
            res, status = None, 0
        elapsed = (time.monotonic() - started) * 1000
        if status in (_SKIPPED, _BUDGET_EXHAUSTED):
            continue
        if status == 200 and not res:
            status = _EMPTY_RESPONSE
        _record_attempt(provider, status, elapsed, bool(res))
        if status == _BLOCKED:
            # لا ننتقل لمزود آخر لتجاوز رفض السلامة الصريح.
            return "عذراً، لا يمكنني تنفيذ هذا الطلب."
        if res:
            if hasattr(FAILOVER, "record_success"):
                FAILOVER.record_success(key_tag, elapsed)
            return res
        if status == 0 or 500 <= status <= 599:
            if hasattr(FAILOVER, "record_failure"):
                FAILOVER.record_failure(key_tag)
        _handle_provider_failure(provider, key, status)
        if status in (400, 404, _TRUNCATED):
            # تغيير المفتاح لن يصلح صيغة الطلب أو طول الاستجابة في النموذج نفسه.
            break
    return None


# ============================================================
# ١. تمييز رسائل تعذر التوليد عن المحتوى المكتبي المطلوب
# ============================================================
_ARTIFACT_FAILURE_PATTERNS = (
    r"^(?:i(?: am|'m) sorry[, ]* (?:but )?)?i (?:can(?:not|'t)|am unable to) (?:fulfill|fulfil|complete|process|comply with|assist with|help with|provide|generate)\b",
    r"^(?:sorry[, ]+(?:but )?)?i (?:can(?:not|'t)|am unable to)\b",
    r"^(?:عذرا[،, ]*|اعتذر[،, ]*|اسف[،, ]*)?(?:ولكن |لكن )?(?:لا (?:استطيع|يمكنني|يمكننا)|لن (?:استطيع|يمكنني)|تعذر (?:تنفيذ|توليد|معالجة|الاتصال)|جميع محركات الذكاء الاصطناعي مشغولة)",
    r"^(?:error\s*:|internal server error\b|service unavailable\b|rate limit exceeded\b|too many requests\b|gateway timeout\b)",
)


def artifact_failure_reason(text: Any) -> Optional[str]:
    # فحص محافظ لبداية الرد؛ لا يحكم على صحة البحث أو اكتماله العلمي.
    if not isinstance(text, str) or not text.strip():
        return "empty"
    normalized = text.strip().casefold().replace("’", "'").replace("‘", "'")
    normalized = re.sub(r"^[\s*#_>⚠️]+", "", normalized)
    normalized = re.sub(r"[\u064b-\u065f\u0670]", "", normalized)
    normalized = normalized.translate(str.maketrans("أإآ", "ااا"))
    normalized = re.sub(r"\s+", " ", normalized)
    if any(re.search(pattern, normalized) for pattern in _ARTIFACT_FAILURE_PATTERNS):
        return "failure_message"
    return None


# ٢. توجيه الطلب والتحقق من الرد قبل التخزين والإرجاع
def ai_ask(
    prompt: str,
    system: str = "",
    temperature: float = 0.4,
    mode: str = "general",
    max_tokens: int = 8192,
    use_cache: bool = True,
) -> str:
    dev_mode = os.environ.get("DEV_MODE", "false").lower() == "true"
    # المفتاح الدقيق يمنع خلط طلبات الكود أو درجات الحرارة المختلفة.
    cache_prompt = _disk_cache_key(prompt, system, f"{mode}:{temperature}:{max_tokens}:v4")
    d_key = cache_prompt
    # لا نغير ردود المحادثة العامة أو رفض الطلبات غير المكتبية.
    check_artifact = mode == "office"

    if dev_mode and use_cache:
        disk_hit = _get_disk_cache(d_key)
        if disk_hit and not artifact_failure_reason(disk_hit):
            return _sanitize_output(disk_hit, prompt)

    if use_cache:
        cached = SMART_CACHE.get(cache_prompt, "", mode)
        if cached and not artifact_failure_reason(cached):
            return _sanitize_output(cached, prompt)

    # ٣. ميزانية مستقلة لكل طلب نصي، دون حذف المزودين أو تغيير الواجهة.
    deep = mode in DEEP_MODES
    seconds = _env_limit("AI_DEEP_BUDGET_SEC", 180, 10, 900) if deep else _env_limit("AI_FAST_BUDGET_SEC", 65, 5, 300)
    max_calls = _env_limit("AI_DEEP_MAX_CALLS", 12, 1, 40) if deep else _env_limit("AI_FAST_MAX_CALLS", 8, 1, 30)
    token = _BUDGET.set({"deadline": time.monotonic() + seconds, "calls": 0, "max_calls": max_calls})
    try:
        req_timeout = DEEP_TIMEOUT if mode in DEEP_MODES else FAST_TIMEOUT
        providers = MODE_ROUTING.get(mode, MODE_ROUTING["general"])
        for provider in providers:
            if not _budget_available():
                break
            started = time.monotonic()
            reply = _call_provider(provider, prompt, system, temperature, max_tokens, timeout=req_timeout)
            if reply:
                clean_reply = _sanitize_output(reply, prompt)
                if not clean_reply:
                    continue
                if check_artifact and artifact_failure_reason(clean_reply):
                    # لا نحفظ رسالة الرفض أو الخطأ كمحتوى صالح، ولا نكرر الطلب
                    # لدى مزود آخر إذا كانت الرسالة رفضاً؛ يعالج المستدعي النقص.
                    print(f"رد مكتبي غير صالح [{provider}]", flush=True)
                    if re.search(r"(?:error|unavailable|rate limit|too many requests|timeout|تعذر|مشغولة)", clean_reply[:160], re.I) and not re.search(r"(?:sorry|cannot|can't|can’t|unable|لا أستطيع|لا يمكنني)", clean_reply[:160], re.I):
                        continue
                    return "عذراً، تعذر توليد المحتوى المكتبي المطلوب. يرجى مراجعة الطلب."
                if artifact_failure_reason(clean_reply):
                    return clean_reply
                if dev_mode and use_cache:
                    _set_disk_cache(d_key, clean_reply)
                if use_cache:
                    SMART_CACHE.set(cache_prompt, clean_reply, "", mode)
                if hasattr(BUS, "publish"):
                    try:
                        BUS.publish("ai_response", {"provider": provider, "mode": mode, "elapsed_ms": round((time.monotonic() - started) * 1000, 1)})
                    except Exception:
                        pass
                return clean_reply

        return "عذراً، جميع محركات الذكاء الاصطناعي مشغولة حالياً. يرجى المحاولة بعد قليل."

    finally:
        _BUDGET.reset(token)


# ٣. تحليل الصور
def ai_vision(image_bytes: bytes, mime_type: str, prompt: str, system: str = "") -> Optional[str]:
    b64_data = base64.b64encode(image_bytes).decode("utf-8")
    gem_base = URLS.get("gemini") or _build_url("generativelanguage.", "googleapis.com", "/v1beta/models/")

    if GEM_KEYS:
        payload: dict[str, Any] = {
            "contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": mime_type, "data": b64_data}}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 4096},
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}

        for key in _rotated(GEM_KEYS):
            if not _available(_credential_tag("gemini", key)):
                continue
            for model in GEMINI_FAST_MODELS:
                data, status = _post(
                    f"{gem_base}{model}:generateContent",
                    payload,
                    headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                    tag=f"vision:{model}",
                    timeout=DEEP_TIMEOUT,
                )
                try:
                    candidates = (data or {}).get("candidates") or []
                    first_cand = next(iter(candidates), {})
                    if (data or {}).get("promptFeedback", {}).get("blockReason") not in (None, "", "BLOCK_REASON_UNSPECIFIED") or _finish_status(first_cand.get("finishReason")) == _BLOCKED:
                        return None
                    if _finish_status(first_cand.get("finishReason")) == _TRUNCATED:
                        continue
                    parts = first_cand.get("content", {}).get("parts") or []
                    text = _text_parts(parts)
                    if isinstance(text, str) and text.strip():
                        return text.strip()
                except (TypeError, AttributeError):
                    pass
                if status in (401, 402, 429, 503):
                    _handle_provider_failure("gemini", key, status)
                    break


    # احتياطي تحليل الصور عبر Mistral Pixtral إذا انشغلت مفاتيح Gemini
    for m_key in _rotated(MISTRAL_KEYS):
        if not _available(_credential_tag("mistral", m_key)) or not _available(_route_tag("mistral_vision", m_key)):
            continue
        headers = {"Authorization": f"Bearer {m_key}", "Content-Type": "application/json"}
        msgs: list[dict[str, Any]] = []
        if system:
            msgs.append({"role": "system", "content": system})
        msgs.append({
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64_data}"}},
            ],
        })
        m_payload = {"model": "pixtral-12b-2409", "messages": msgs, "temperature": 0.2, "max_tokens": 4096}
        data, status = _post(MISTRAL_CHAT_URL, m_payload, headers, "vision:mistral", timeout=DEEP_TIMEOUT)
        if status != 200:
            _handle_provider_failure("mistral_vision", m_key, status)
        try:
            choices = (data or {}).get("choices") or []
            choice = next(iter(choices), {})
            message = choice.get("message", {})
            if _finish_status(choice.get("finish_reason")) == _BLOCKED or message.get("refusal"):
                return None
            if _finish_status(choice.get("finish_reason")) == _TRUNCATED:
                continue
            content = _text_parts(message.get("content", ""))
            if isinstance(content, str) and content.strip():
                return content.strip()
        except (TypeError, AttributeError):
            pass

    return None


# ٤. توليد الصور
def ai_generate_image(prompt: str) -> Optional[bytes]:
    # يسمح بتوليد صور الأغلفة مثل بقية الصور.
    translated = ai_ask(
        f"Convert this description into a clean, professional English image prompt (max 35 words, no extra text): {prompt}",
        mode="agent_fast",
        use_cache=True,
    )
    en_prompt = prompt if artifact_failure_reason(translated) else translated

    for acc_id, token in CF_ACCOUNTS:
        cf_img_url = _build_url("api.", "cloudflare.com", f"/client/v4/accounts/{acc_id}/ai/run/@cf/black-forest-labs/flux-1-schnell")
        try:
            res = SESSION.post(
                cf_img_url,
                headers={"Authorization": f"Bearer {token}"},
                json={"prompt": en_prompt},
                timeout=35,
            )
            if res.status_code == 200 and res.content:
                if "application/json" in res.headers.get("Content-Type", ""):
                    img_b64 = res.json().get("result", {}).get("image")
                    if img_b64:
                        return base64.b64decode(img_b64)
                else:
                    return res.content
        except Exception as exc:
            print(f"تعذر توليد الصورة: {type(exc).__name__}", flush=True)

    return None


# ٥. الاستجابات المنظمة
def ai_ask_json(prompt: str, system: str = "", mode: str = "agent_fast") -> dict[str, Any]:
    strict_system = f"{system}\nأجب بصيغة JSON صالحة فقط بدون أي نص إضافي أو علامات Markdown.".strip()
    raw = ai_ask(prompt, system=strict_system, temperature=0.1, mode=mode, use_cache=True)
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    cleaned = match.group(0) if match else raw.replace("```json", "").replace("```", "").strip()
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else {"raw_response": raw, "parse_error": True}
    except Exception:
        return {"raw_response": raw, "parse_error": True}


# ٦. مفاتيح البحث وفحص المزودين
def _get_search_keys() -> tuple[list[str], list[str]]:
    tavily = [
        k.strip()
        for k in (
            os.getenv("TAVILY_API_KEY", ""),
            os.getenv("TAVILY_API_KEY_1", ""),
            os.getenv("TAVILY_API_KEY_2", ""),
        )
        if k.strip()
    ]
    serper = [
        k.strip()
        for k in (
            os.getenv("SERPER_API_KEY", ""),
            os.getenv("SERPER_API_KEY_1", ""),
            os.getenv("SERPER_API_KEY_2", ""),
        )
        if k.strip()
    ]
    return list(dict.fromkeys(tavily)), list(dict.fromkeys(serper))


def check_providers_health() -> dict[str, bool]:
    tavily_k, serper_k = _get_search_keys()
    return {
        "gemini": bool(GEM_KEYS),
        "groq": bool(GROQ_KEYS),
        "mistral": bool(MISTRAL_KEYS),
        "samba": bool(SAMBA_KEYS),
        "cohere": bool(COHERE_KEYS),
        "openrouter": bool(UPDATED_OR_KEYS),
        "cloudflare": bool(CF_ACCOUNTS),
        "tavily": bool(tavily_k),
        "serper": bool(serper_k),
        "supabase": bool(SB_URL and SB_KEY),
        "green_api": bool(get_green_instances()),
    }

def _ping_single_key(item: tuple[str, int, str]) -> str:
    provider, idx, k = item
    masked = "***"
    gem_base = URLS.get("gemini") or _build_url("generativelanguage.", "googleapis.com", "/v1beta/models/")
    try:
        if provider == "openrouter":
            r = SESSION.get(_url("openrouter.ai", "/api/v1/auth/key"), headers={"Authorization": f"Bearer {k}"}, timeout=8)
            if r.status_code == 200:
                info = r.json().get("data", {})
                usage = round(float(info.get("usage", 0)), 4)
                limit = info.get("limit")
                bal_txt = f"المتبقي: ${round(float(limit) - usage, 4)} من ${limit}" if limit is not None else f"مستهلك: ${usage} / لم يُحدد سقف للمفتاح"
                return f"🌐 OpenRouter #{idx} (`{masked}`): ✅ نشط ({bal_txt})"
            return f"🌐 OpenRouter #{idx} (`{masked}`): ❌ خطأ ({r.status_code})"

        if provider == "gemini":
            r = SESSION.get(f"{gem_base.rstrip('/')}", headers={"x-goog-api-key": k}, timeout=8)
            return f"✨ Gemini #{idx} (`{masked}`): ✅ نشط" if r.status_code == 200 else f"✨ Gemini #{idx} (`{masked}`): ❌ ({r.status_code})"

        if provider == "groq":
            r = SESSION.get(_url("api.", "groq.com", "/openai/v1/models"), headers={"Authorization": f"Bearer {k}"}, timeout=8)
            return f"⚡ Groq #{idx} (`{masked}`): ✅ نشط" if r.status_code == 200 else f"⚡ Groq #{idx} (`{masked}`): ❌ ({r.status_code})"

        if provider == "mistral":
            r = SESSION.get(_url("api.", "mistral.ai", "/v1/models"), headers={"Authorization": f"Bearer {k}"}, timeout=8)
            return f"🌪️ Mistral #{idx} (`{masked}`): ✅ نشط" if r.status_code == 200 else f"🌪️ Mistral #{idx} (`{masked}`): ❌ ({r.status_code})"

        if provider == "samba":
            r = SESSION.get(_url("api.", "sambanova.ai", "/v1/models"), headers={"Authorization": f"Bearer {k}"}, timeout=8)
            return f"🚀 SambaNova #{idx} (`{masked}`): ✅ نشط" if r.status_code == 200 else f"🚀 SambaNova #{idx} (`{masked}`): ❌ ({r.status_code})"

        if provider == "cohere":
            r = SESSION.get(_url("api.", "cohere.com", "/v1/models"), headers={"Authorization": f"Bearer {k}"}, timeout=8)
            return f"🧠 Cohere #{idx} (`{masked}`): ✅ نشط" if r.status_code == 200 else f"🧠 Cohere #{idx} (`{masked}`): ❌ ({r.status_code})"

        if provider == "tavily":
            r = SESSION.post(
                _url("api.", "tavily.com", "/search"),
                json={"api_key": k, "query": "test", "max_results": 1},
                timeout=10,
            )
            return f"🔍 Tavily #{idx} (`{masked}`): ✅ نشط" if r.status_code == 200 else f"🔍 Tavily #{idx} (`{masked}`): ❌ ({r.status_code})"

        if provider == "serper":
            r = SESSION.post(
                _url("google.", "serper.dev", "/search"),
                headers={"X-API-KEY": k, "Content-Type": "application/json"},
                json={"q": "test", "num": 1},
                timeout=10,
            )
            return f"🌍 Serper #{idx} (`{masked}`): ✅ نشط" if r.status_code == 200 else f"🌍 Serper #{idx} (`{masked}`): ❌ ({r.status_code})"
    except Exception:
        return f"⚠️ {provider} #{idx} (`{masked}`): تعذر الاتصال"
    return ""


def inspect_api_keys_report() -> str:
    try:
        tavily_k, serper_k = _get_search_keys()
        tasks = [("openrouter", i, k) for i, k in enumerate(UPDATED_OR_KEYS, 1)]
        tasks += [("gemini", i, k) for i, k in enumerate(GEM_KEYS, 1)]
        tasks += [("groq", i, k) for i, k in enumerate(GROQ_KEYS, 1)]
        tasks += [("mistral", i, k) for i, k in enumerate(MISTRAL_KEYS, 1)]
        tasks += [("samba", i, k) for i, k in enumerate(SAMBA_KEYS, 1)]
        tasks += [("cohere", i, k) for i, k in enumerate(COHERE_KEYS, 1)]
        tasks += [("tavily", i, k) for i, k in enumerate(tavily_k, 1)]
        tasks += [("serper", i, k) for i, k in enumerate(serper_k, 1)]

        lines = [f"🔑 *تقرير فحص النظام ({len(tasks)} مفتاح + {len(CF_ACCOUNTS)} حساب Cloudflare):*\n"]
        if tasks:
            with ThreadPoolExecutor(max_workers=10) as pool:
                lines.extend([r for r in pool.map(_ping_single_key, tasks) if r])
        else:
            lines.append("⚪ لا توجد مفاتيح مسجلة.")

        lines.append("\n🛠️ *الخدمات الأساسية:*")
        if CF_ACCOUNTS:
            cf_ok = 0
            for idx, (acc_id, tok) in enumerate(CF_ACCOUNTS, 1):
                try:
                    cr = SESSION.get(
                        _build_url("api.", "cloudflare.com", f"/client/v4/accounts/{acc_id}/ai/models/search"),
                        headers={"Authorization": f"Bearer {tok}"},
                        timeout=8,
                    )
                    if cr.status_code == 200:
                        cf_ok += 1
                except Exception:
                    pass
            cf_st = f"✅ نشط ({cf_ok}/{len(CF_ACCOUNTS)} حسابات)" if cf_ok else "❌ خطأ في الاتصال"
        else:
            cf_st = "⚪ غير مفعّل"

        lines.append(f"  • *Cloudflare AI*: {cf_st}")
        lines.append(f"  • *Supabase DB*: {'✅ مفعّل' if (SB_URL and SB_KEY) else '❌ ناقص'}")

        green_list = get_green_instances()
        if green_list:
            base = GREEN_BASE.rstrip("/")
            for idx, (gid, gtok) in enumerate(green_list, 1):
                try:
                    gr = SESSION.get(_build_green_url(base, gid, gtok, "getStateInstance"), timeout=8)
                    state = gr.json().get("stateInstance", "unknown") if gr.status_code == 200 else f"Err {gr.status_code}"
                    icon = "✅" if state == "authorized" else "❌"
                    lines.append(f"  • *Green API #{idx}* (`...{gid[-4:]}`): {icon} {state}")
                except Exception:
                    lines.append(f"  • *Green API #{idx}* (`...{gid[-4:]}`): ⚠️ تعذر الفحص")
        else:
            lines.append("  • *Green API*: ❌ ناقص")

        runtime = provider_runtime_report()
        if runtime:
            lines.append("\n📊 محاولات التوليد النصي المحلية منذ تشغيل العملية:")
            for provider, row in sorted(runtime.items()):
                lines.append(f"  • {provider}: {row['successes']}/{row['attempts']} رد مسترجع؛ آخر حالة {row['last_status']}؛ {row['last_latency_ms']} ms")
        lines.append("فحص المفاتيح لا يثبت صلاحية كل نموذج أو توفر رصيد مجاني.")
        return "\n".join(lines)
    except Exception as exc:
        return f"⚠️ حدث خطأ أثناء الفحص: {type(exc).__name__}"
