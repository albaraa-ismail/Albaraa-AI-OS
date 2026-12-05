import base64
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Optional

import requests

from core.config import (
    ADMIN_PHONE,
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
)
from core.event_bus import BUS
from core.failover_cache import FAILOVER, SMART_CACHE

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "Mozilla/5.0 (compatible; AlbaraaTechCopilot/3.0)"})
DEFAULT_TIMEOUT = 110

GEMINI_BASE_URL = URLS["gemini"]
GEM_KEY = next(iter(GEM_KEYS), "")
_rotated = rotated_keys
_ALERTED_KEYS: set[str] = set()

MODE_ROUTING: dict[str, list[str]] = {
    "agent_fast": ["groq_fast", "gemini", "cohere", "openrouter"],
    "agent_deep": ["gemini", "groq", "cohere", "samba", "openrouter"],
    "arabic": ["gemini", "cohere", "groq", "samba", "openrouter"],
    "fast": ["groq_fast", "gemini", "cohere", "openrouter"],
    "general": ["gemini", "groq", "cohere", "samba", "openrouter"],
    "reasoning": ["gemini", "groq", "samba", "cohere", "openrouter"],
    "coding": ["gemini", "groq", "samba", "openrouter"],
    "office": ["gemini", "groq", "cohere", "samba", "openrouter"],
}

GEMINI_MODELS = ("gemini-3-flash-preview", "gemini-3.1-flash-lite-preview")

OPENAI_COMPAT: dict[str, tuple[str, str]] = {
    "groq_fast": (URLS["groq_chat"], "openai/gpt-oss-20b"),
    "groq": (URLS["groq_chat"], "openai/gpt-oss-120b"),
    "samba": (URLS["samba"], "Meta-Llama-3.3-70B-Instruct"),
    "openrouter": (URLS["openrouter"], "openrouter/free"),
}

KEY_POOLS: dict[str, list[str]] = {
    "gemini": GEM_KEYS,
    "groq_fast": GROQ_KEYS,
    "groq": GROQ_KEYS,
    "samba": SAMBA_KEYS,
    "cohere": COHERE_KEYS,
    "openrouter": OR_KEYS,
}

NO_BRANDING_RULE = (
    "قاعدة صارمة: لا تذكر اسم المنظومة (Albaraa-AI-OS أو البراء) أو اسم البوت أو المطور في المخرجات أو التذييلات، "
    "ولا تكتب عبارات مثل 'تم الإعداد بواسطة...' إلا إذا طلب المستخدم ذلك صراحةً في سؤاله. اكتب المحتوى مباشرة."
)


def _sanitize_output(text: str, user_prompt: str) -> str:
    if not text:
        return text
    if any(k in user_prompt.lower() for k in ("albaraa", "البراء", "منظومة")):
        return text
    cleaned = re.sub(r"(?i)\bAlbaraa[\-\s]?AI[\-\s]?OS\b", "النظام", text)
    cleaned = re.sub(r"(?:تم الإعداد بواسطة|بواسطة منظومة|منظومة البراء)[^\n\.]*", "", cleaned)
    return cleaned.strip()


def _url(*parts: str) -> str:
    return "https" + ":" + "//" + "".join(parts)


def _notify_key_depleted(tag: str, detail: str) -> None:
    if tag in _ALERTED_KEYS:
        return
    _ALERTED_KEYS.add(tag)
    owner = os.environ.get("ADMIN_PHONE", ADMIN_PHONE or "966575475336")
    if owner:
        msg = f"⚠️ *تنبيه نفاذ الرصيد:*\nالمفتاح `{tag}` انتهى رصيده أو توقف ({detail})، وتم التحويل للمفتاح الاحتياطي تلقائياً."
        send_msg(owner, msg)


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
        if res.status_code in (200, 201):
            return res.json()
    except Exception as exc:
        print(f"SB Err [{table}]: {exc}", flush=True)
    return fallback


def send_msg(chat_id: str, text: str) -> Optional[dict[str, Any]]:
    instances = get_green_instances()
    if not instances or not chat_id:
        return None
    target = chat_id if "@" in chat_id else f"{chat_id}@c.us"
    base = GREEN_BASE.rstrip("/")

    for gid, gtok in instances:
        tag = f"GreenAPI:{gid[-4:]}"
        if hasattr(FAILOVER, "is_available") and not FAILOVER.is_available(tag):
            continue

        url = _build_green_url(base, gid, gtok, "sendMessage")
        try:
            res = SESSION.post(url, json={"chatId": target, "message": text}, timeout=15)
            if res.status_code == 200:
                data = res.json()
                if hasattr(FAILOVER, "record_success"):
                    FAILOVER.record_success(tag)
                print(f"OUT [{gid[-4:]}] -> {target}: {json.dumps(data)}", flush=True)
                return data

            err_txt = res.text[:140]
            print(f"WA Err [{gid[-4:]}] [{res.status_code}]: {err_txt}", flush=True)
            if res.status_code in (466, 401, 403, 429) or "QUOTE_ALLOWED" in err_txt:
                if hasattr(FAILOVER, "record_failure"):
                    FAILOVER.record_failure(tag)
                _notify_key_depleted(tag, f"كود {res.status_code}")
                continue
        except Exception as exc:
            print(f"WA Conn Err [{gid[-4:]}]: {exc}", flush=True)
            if hasattr(FAILOVER, "record_failure"):
                FAILOVER.record_failure(tag)
            continue

    return None
def _messages(prompt: str, system: str) -> list[dict[str, str]]:
    full_sys = f"{system}\n{NO_BRANDING_RULE}".strip() if system else NO_BRANDING_RULE
    return [{"role": "system", "content": full_sys}, {"role": "user", "content": prompt}]


def _post(
    url: str, payload: dict[str, Any], headers: Optional[dict[str, str]] = None, tag: str = ""
) -> tuple[Optional[dict[str, Any]], int]:
    try:
        res = SESSION.post(url, headers=headers or {"Content-Type": "application/json"}, json=payload, timeout=DEFAULT_TIMEOUT)
        if res.status_code == 200:
            return res.json(), 200
        print(f"API Err [{tag}]: {res.status_code} - {res.text[:120]}", flush=True)
        return None, res.status_code
    except Exception as exc:
        print(f"Conn Err [{tag}]: {exc}", flush=True)
        return None, 0


def _ask_openai_compat(
    provider: str, key: str, prompt: str, system: str, temp: float, max_tokens: int
) -> tuple[Optional[str], int]:
    url, model = OPENAI_COMPAT[provider]
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    if provider == "openrouter":
        headers["HTTP-Referer"] = "https://onrender.com"
        headers["X-Title"] = "ResearchEngine"
    payload = {"model": model, "messages": _messages(prompt, system), "temperature": temp, "max_tokens": min(max_tokens, 8192)}
    data, status = _post(url, payload, headers, provider)
    try:
        choices = (data or {}).get("choices") or []
        first_choice = next(iter(choices), {})
        content = first_choice.get("message", {}).get("content", "")
        if isinstance(content, str) and content.strip():
            return content.strip(), 200
    except (TypeError, AttributeError):
        pass
    return None, status


def _ask_gemini(key: str, prompt: str, system: str, temp: float, max_tokens: int) -> tuple[Optional[str], int]:
    full_sys = f"{system}\n{NO_BRANDING_RULE}".strip() if system else NO_BRANDING_RULE
    payload: dict[str, Any] = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temp, "maxOutputTokens": max(max_tokens, 8192)},
        "systemInstruction": {"parts": [{"text": full_sys}]},
    }
    last_status = 0
    for model in GEMINI_MODELS:
        data, status = _post(f"{URLS['gemini']}{model}:generateContent?key={key}", payload, tag=f"gemini:{model}")
        last_status = status
        try:
            candidates = (data or {}).get("candidates") or []
            first_cand = next(iter(candidates), {})
            parts = first_cand.get("content", {}).get("parts") or []
            first_part = next(iter(parts), {})
            text = first_part.get("text", "")
            if isinstance(text, str) and text.strip():
                return text.strip(), 200
        except (TypeError, AttributeError):
            pass
        if status in (429, 503):
            time.sleep(1.0)
    return None, last_status


def _ask_cohere(key: str, prompt: str, system: str, temp: float, max_tokens: int) -> tuple[Optional[str], int]:
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    payload = {
        "model": "command-a-03-2025",
        "messages": _messages(prompt, system),
        "temperature": temp,
        "max_tokens": min(max_tokens, 4096),
    }
    data, status = _post(URLS["cohere"], payload, headers, "cohere")
    try:
        content = (data or {}).get("message", {}).get("content")
        if isinstance(content, list):
            first_item = next(iter(content), {})
            text = first_item.get("text", "") if isinstance(first_item, dict) else ""
        elif isinstance(content, dict):
            text = content.get("text", "")
        else:
            text = ""
        if isinstance(text, str) and text.strip():
            return text.strip(), 200
    except (TypeError, AttributeError):
        pass
    return None, status


def _ask_cloudflare(prompt: str, system: str, temp: float) -> Optional[str]:
    if not CF_ACCOUNT or not CF_TOKEN or not URLS.get("cloudflare"):
        return None
    headers = {"Authorization": f"Bearer {CF_TOKEN}", "Content-Type": "application/json"}
    data, _ = _post(URLS["cloudflare"], {"messages": _messages(prompt, system), "temperature": temp}, headers, "cloudflare")
    try:
        resp = (data or {}).get("result", {}).get("response")
        return resp.strip() if isinstance(resp, str) and resp.strip() else None
    except AttributeError:
        return None


def _call_provider(provider: str, prompt: str, system: str, temp: float, max_tokens: int) -> Optional[str]:
    if provider == "cloudflare":
        return _ask_cloudflare(prompt, system, temp)

    keys = _rotated(KEY_POOLS.get(provider, []))
    for idx, key in enumerate(keys):
        key_tag = f"{provider}:{key[-6:]}"
        if hasattr(FAILOVER, "is_available") and not FAILOVER.is_available(key_tag):
            continue

        if provider in OPENAI_COMPAT:
            res, status = _ask_openai_compat(provider, key, prompt, system, temp, max_tokens)
        elif provider == "gemini":
            res, status = _ask_gemini(key, prompt, system, temp, max_tokens)
        elif provider == "cohere":
            res, status = _ask_cohere(key, prompt, system, temp, max_tokens)
        else:
            res, status = None, 0

        if res:
            if hasattr(FAILOVER, "record_success"):
                FAILOVER.record_success(key_tag)
            return res

        if hasattr(FAILOVER, "record_failure"):
            FAILOVER.record_failure(key_tag)
        if status in (401, 402, 403, 429):
            _notify_key_depleted(key_tag, f"كود {status}")
        if idx < len(keys) - 1:
            time.sleep(0.5)
    return None


def ai_ask(
    prompt: str,
    system: str = "",
    temperature: float = 0.4,
    mode: str = "general",
    max_tokens: int = 8192,
    use_cache: bool = True,
) -> str:
    if use_cache:
        cached = SMART_CACHE.get(prompt, system, mode)
        if cached:
            return _sanitize_output(cached, prompt)

    providers = MODE_ROUTING.get(mode, MODE_ROUTING["general"])
    for provider in providers:
        reply = _call_provider(provider, prompt, system, temperature, max_tokens)
        if reply:
            clean_reply = _sanitize_output(reply, prompt)
            if use_cache:
                SMART_CACHE.set(prompt, system, mode, clean_reply)
            if hasattr(BUS, "publish"):
                BUS.publish("ai_response", {"provider": provider, "mode": mode})
            return clean_reply

    return "عذراً، جميع محركات الذكاء الاصطناعي مشغولة حالياً. يرجى المحاولة بعد قليل."


def ai_vision(image_bytes: bytes, mime_type: str, prompt: str, system: str = "") -> Optional[str]:
    if not GEM_KEYS:
        return None
    b64_data = base64.b64encode(image_bytes).decode("utf-8")
    payload: dict[str, Any] = {
        "contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": mime_type, "data": b64_data}}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 4096},
    }
    if system:
        payload["systemInstruction"] = {"parts": [{"text": system}]}

    for key in _rotated(GEM_KEYS):
        for model in GEMINI_MODELS:
            data, status = _post(f"{URLS['gemini']}{model}:generateContent?key={key}", payload, tag=f"vision:{model}")
            try:
                candidates = (data or {}).get("candidates") or []
                first_cand = next(iter(candidates), {})
                parts = first_cand.get("content", {}).get("parts") or []
                first_part = next(iter(parts), {})
                text = first_part.get("text", "")
                if isinstance(text, str) and text.strip():
                    return text.strip()
            except (TypeError, AttributeError):
                pass
            if status in (429, 503):
                time.sleep(1.5)
    return None


def ai_generate_image(prompt: str) -> Optional[bytes]:
    translated = ai_ask(
        f"Convert this description into a clean, professional English image prompt (max 35 words, no extra text): {prompt}",
        mode="agent_fast",
        use_cache=False,
    )
    en_prompt = prompt if "عذراً، جميع محركات" in translated else translated

    if CF_ACCOUNT and CF_TOKEN:
        url = _url("api.", "cloudflare.com", f"/client/v4/accounts/{CF_ACCOUNT}/ai/run/@cf/black-forest-labs/flux-1-schnell")
        try:
            res = SESSION.post(url, headers={"Authorization": f"Bearer {CF_TOKEN}"}, json={"prompt": en_prompt}, timeout=35)
            if res.status_code == 200 and res.content:
                if "application/json" in res.headers.get("Content-Type", ""):
                    img_b64 = res.json().get("result", {}).get("image")
                    if img_b64:
                        return base64.b64decode(img_b64)
                else:
                    return res.content
        except Exception as exc:
            print(f"CF Image Err: {exc}", flush=True)

    try:
        encoded = requests.utils.quote(en_prompt)
        url = _url("image.", "pollinations.ai", f"/prompt/{encoded}?width=1024&height=1024&nologo=true")
        res = SESSION.get(url, timeout=35)
        if res.status_code == 200 and res.content:
            return res.content
    except Exception as exc:
        print(f"Fallback Image Err: {exc}", flush=True)
    return None


def ai_ask_json(prompt: str, system: str = "", mode: str = "agent_fast") -> dict[str, Any]:
    strict_system = f"{system}\nأجب بصيغة JSON صالحة فقط بدون أي نص إضافي أو علامات Markdown.".strip()
    raw = ai_ask(prompt, system=strict_system, temperature=0.1, mode=mode, use_cache=False)
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    cleaned = match.group(0) if match else raw.replace("```json", "").replace("```", "").strip()
    try:
        return json.loads(cleaned)
    except Exception:
        return {"raw_response": raw, "parse_error": True}
def check_providers_health() -> dict[str, bool]:
    return {
        "gemini": bool(GEM_KEYS),
        "groq": bool(GROQ_KEYS),
        "samba": bool(SAMBA_KEYS),
        "cohere": bool(COHERE_KEYS),
        "openrouter": bool(OR_KEYS),
        "cloudflare": bool(CF_ACCOUNT and CF_TOKEN),
        "supabase": bool(SB_URL and SB_KEY),
        "green_api": bool(get_green_instances()),
    }


def _ping_single_key(item: tuple[str, int, str]) -> str:
    provider, idx, k = item
    masked = f"{k[:6]}...{k[-4:]}" if len(k) > 10 else "***"
    try:
        if provider == "openrouter":
            r = SESSION.get(_url("openrouter.ai", "/api/v1/auth/key"), headers={"Authorization": f"Bearer {k}"}, timeout=8)
            if r.status_code == 200:
                info = r.json().get("data", {})
                usage = round(float(info.get("usage", 0)), 4)
                limit = info.get("limit")
                if limit is not None:
                    rem = round(float(limit) - usage, 4)
                    bal_txt = f"المتبقي: ${rem} من ${limit}"
                else:
                    bal_txt = f"مستهلك: ${usage} / باقة مجانية"
                return f"🌐 OpenRouter #{idx} (`{masked}`): ✅ نشط ({bal_txt})"
            if r.status_code in (401, 402, 429):
                return f"🌐 OpenRouter #{idx} (`{masked}`): ❌ انتهى الرصيد ({r.status_code})"
            return f"🌐 OpenRouter #{idx} (`{masked}`): ❌ خطأ ({r.status_code})"

        if provider == "gemini":
            r = SESSION.get(f"{URLS['gemini']}gemini-2.5-flash?key={k}", timeout=8)
            if r.status_code == 200:
                return f"✨ Gemini #{idx} (`{masked}`): ✅ نشط (حصة متاحة)"
            if r.status_code == 429:
                return f"✨ Gemini #{idx} (`{masked}`): ❌ انتهت الحصة (429)"
            return f"✨ Gemini #{idx} (`{masked}`): ❌ خطأ ({r.status_code})"

        if provider == "groq":
            r = SESSION.get(_url("api.", "groq.com", "/openai/v1/models"), headers={"Authorization": f"Bearer {k}"}, timeout=8)
            if r.status_code == 200:
                rem_tok = r.headers.get("x-ratelimit-remaining-tokens")
                extra = f" | المتبقي: {rem_tok} توكن" if rem_tok else ""
                return f"⚡ Groq #{idx} (`{masked}`): ✅ نشط{extra}"
            if r.status_code in (402, 429):
                return f"⚡ Groq #{idx} (`{masked}`): ❌ انتهى الرصيد/الحد ({r.status_code})"
            return f"⚡ Groq #{idx} (`{masked}`): ❌ خطأ ({r.status_code})"

        if provider == "samba":
            r = SESSION.get(_url("api.", "sambanova.ai", "/v1/models"), headers={"Authorization": f"Bearer {k}"}, timeout=8)
            if r.status_code == 200:
                return f"🚀 SambaNova #{idx} (`{masked}`): ✅ نشط (رصيد متاح)"
            if r.status_code in (402, 429):
                return f"🚀 SambaNova #{idx} (`{masked}`): ❌ انتهى الرصيد ({r.status_code})"
            return f"🚀 SambaNova #{idx} (`{masked}`): ❌ خطأ ({r.status_code})"

        if provider == "cohere":
            r = SESSION.get(_url("api.", "cohere.com", "/v1/models"), headers={"Authorization": f"Bearer {k}"}, timeout=8)
            if r.status_code == 200:
                return f"🧠 Cohere #{idx} (`{masked}`): ✅ نشط (رصيد متاح)"
            if r.status_code in (402, 429):
                return f"🧠 Cohere #{idx} (`{masked}`): ❌ انتهى الرصيد ({r.status_code})"
            return f"🧠 Cohere #{idx} (`{masked}`): ❌ خطأ ({r.status_code})"
    except Exception:
        return f"⚠️ {provider} #{idx} (`{masked}`): تعذر الاتصال"
    return ""


def inspect_api_keys_report() -> str:
    try:
        tasks = []
        for idx, k in enumerate(OR_KEYS, 1):
            tasks.append(("openrouter", idx, k))
        for idx, k in enumerate(GEM_KEYS, 1):
            tasks.append(("gemini", idx, k))
        for idx, k in enumerate(GROQ_KEYS, 1):
            tasks.append(("groq", idx, k))
        for idx, k in enumerate(SAMBA_KEYS, 1):
            tasks.append(("samba", idx, k))
        for idx, k in enumerate(COHERE_KEYS, 1):
            tasks.append(("cohere", idx, k))

        lines = [f"🔑 *تقرير فحص النظام ({len(tasks)} مفتاح AI + الخدمات):*\n"]

        if tasks:
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(_ping_single_key, tasks))
            lines.extend([r for r in results if r])
        else:
            lines.append("⚪ لا توجد مفاتيح ذكاء اصطناعي مسجلة.")

        lines.append("\n🛠️ *الخدمات الأساسية:*")
        if CF_ACCOUNT and CF_TOKEN:
            try:
                cf_r = SESSION.get(
                    _url("api.", "cloudflare.com", f"/client/v4/accounts/{CF_ACCOUNT}/tokens/verify"),
                    headers={"Authorization": f"Bearer {CF_TOKEN}"},
                    timeout=8,
                )
                cf_st = "✅ نشط" if cf_r.status_code == 200 else f"❌ خطأ ({cf_r.status_code})"
            except Exception:
                cf_st = "⚠️ تعذر الاتصال"
        else:
            cf_st = "⚪ غير مفعّل"
        lines.append(f"  • *Cloudflare AI*: {cf_st}")

        sb_st = "✅ مفعّل" if (SB_URL and SB_KEY) else "❌ ناقص"
        lines.append(f"  • *Supabase DB*: {sb_st}")

        green_list = get_green_instances()
        if green_list:
            base = GREEN_BASE.rstrip("/")
            for idx, (gid, gtok) in enumerate(green_list, 1):
                try:
                    st_url = _build_green_url(base, gid, gtok, "getStateInstance")
                    gr = SESSION.get(st_url, timeout=8)
                    state = gr.json().get("stateInstance", "unknown") if gr.status_code == 200 else f"Err {gr.status_code}"
                    tag = f"GreenAPI:{gid[-4:]}"
                    depleted = " (انتهت الباقة الشهرية)" if tag in _ALERTED_KEYS else ""
                    icon = "✅" if (state == "authorized" and not depleted) else "❌"
                    lines.append(f"  • *Green API #{idx}* (`...{gid[-4:]}`): {icon} {state}{depleted}")
                except Exception:
                    lines.append(f"  • *Green API #{idx}* (`...{gid[-4:]}`): ⚠️ تعذر الفحص")
        else:
            lines.append("  • *Green API*: ❌ ناقص")

        return "\n".join(lines)
    except Exception as exc:
        return f"⚠️ حدث خطأ أثناء الفحص: {exc}"

