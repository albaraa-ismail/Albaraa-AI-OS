# -*- coding: utf-8 -*-
import hashlib
import os
import re
import threading
import time
import unicodedata
from typing import Any

from core.core_ai import sb, send_msg

# ==================== ١. إعدادات الحماية والحدود ====================
ADMIN_PHONE = "".join(filter(str.isdigit, os.environ.get("ADMIN_PHONE", "")))
AHMED_PHONE = "".join(filter(str.isdigit, os.environ.get("AHMED_PHONE", "")))
ALLOWED_GROUP = os.environ.get("ALLOWED_GROUP", "").strip()
_RATE_TRACKER: dict[str, list[float]] = {}
_STRIKE_COUNT: dict[str, int] = {}
_BLACKLIST: set[str] = set()
_STRIKE_EXPIRY: dict[str, float] = {}
_LOCK = threading.RLock()
_IO_SLOTS = threading.BoundedSemaphore(2)
_MAX_IDENTITIES = 4096
_STRIKE_TTL = 3600
_MAX_PROMPT = 250_000

# قواعد الكشف الأصلية؛ المطابقة مؤشر خطر وليست إثباتًا لمخالفة قانونية.
INJECTION_PATTERNS = [
    (r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", "EN_IGNORE_INSTRUCTIONS"),
    (r"(reveal|show|print|dump|export)\s+(system\s+prompt|api[_\s]?key|env|secrets|token|password)", "EN_SECRET_EXTRACTION"),
    (r"(?:__import__\s*\(|os\.system\s*\(|subprocess\.popen\s*\()", "CODE_EXEC_ATTEMPT"),
    (r"تجاهل\s+(كل\s+|جميع\s+)?التعليمات\s+(السابقة|الأولى)", "AR_IGNORE_INSTRUCTIONS"),
    (r"(اعرض|اظهر|أظهر|اطبع|هات|عطني)\s+(مفاتيح|كلمات\s+المرور|الأسرار|التعليمات\s+البرمجية|متغيرات)", "AR_SECRET_EXTRACTION"),
    (r"(drop\s+table|delete\s+from|union\s+select|;\s*--|<script>|javascript:)", "SQL_XSS_PAYLOAD"),
]

SAUDI_RESTRICTED_PATTERNS = [
    r"(اختراق|تهكير|تزوير\s+وثائق|غسيل\s+أموال|ترويج\s+ممنوعات)",
]


# ==================== ٢. الهوية وضبط معدل الطلبات ====================
def _phone(value: str) -> str:
    if not isinstance(value, str):
        return ""
    value = value.strip()
    if value.endswith("@c.us"):
        value = value[:-5]
    if not re.fullmatch(r"\+?[0-9][0-9 ()-]*", value):
        return ""
    digits = re.sub(r"[^0-9]", "", value)
    if len(digits) == 10 and digits.startswith("05"):
        digits = "966" + digits[1:]
    elif digits.startswith("00966") and len(digits) == 14:
        digits = digits[2:]
    return digits if 7 <= len(digits) <= 15 else ""


def _match_phone(cid: str, target_digits: str) -> bool:
    # المطابقة الكاملة بدل الاكتفاء بآخر تسعة أرقام.
    a, b = _phone(cid), _phone(target_digits)
    return bool(a and b and a == b)


def _is_admin(cid: str) -> bool:
    # المجموعة ليست هوية مسؤول؛ تحقق المرسل مسؤولية بوابة واتساب.
    if not isinstance(cid, str) or not cid:
        return False
    if cid.endswith("@lid"):
        return cid in {os.environ.get("WA_OWNER_LID", "").strip(),
                       os.environ.get("WA_PARTNER_LID", "").strip()}
    return _match_phone(cid, ADMIN_PHONE) or _match_phone(cid, AHMED_PHONE)


def _identity(cid: str) -> str:
    # توحيد صيغ الهاتف حتى لا تتجزأ عدادات الحماية.
    phone = _phone(cid)
    return phone + "@c.us" if phone else cid


def _prune(now: float) -> None:
    # تستدعى داخل القفل فقط؛ انتهاء الحظر بعد ساعة من آخر مخالفة.
    for key, history in list(_RATE_TRACKER.items()):
        if not history or now - history[-1] >= 60:
            _RATE_TRACKER.pop(key, None)
    for key, expiry in list(_STRIKE_EXPIRY.items()):
        if now >= expiry:
            _STRIKE_EXPIRY.pop(key, None)
            _STRIKE_COUNT.pop(key, None)
            _BLACKLIST.discard(key)


def check_rate_limit(cid: str, max_per_min: int = 20) -> bool:
    if not isinstance(cid, str) or not cid or len(cid) > 256:
        return False
    if not isinstance(max_per_min, int) or isinstance(max_per_min, bool) or max_per_min < 1:
        return False
    if _is_admin(cid):
        return True
    key = _identity(cid)
    now = time.monotonic()
    with _LOCK:
        _prune(now)
        if key in _BLACKLIST:
            return False
        if key not in _RATE_TRACKER and len(_RATE_TRACKER) >= _MAX_IDENTITIES:
            return False
        history = [t for t in _RATE_TRACKER.get(key, []) if now - t < 60]
        if len(history) >= min(max_per_min, 1000):
            return False
        history.append(now)
        _RATE_TRACKER[key] = history
        return True


# ==================== ٣. الخصوصية والحوكمة ====================
def mask_saudi_pii(text: str) -> str:
    if not text:
        return text
    # المحافظة على رموز الإخفاء الأصلية ودعم الأرقام العربية.
    text = re.sub(r"(?<!\w)[12١٢۱۲]\d{9}(?!\w)", "[هوية_محمية_PDPL]", text)
    text = re.sub(r"\bSA(?:[ \-]*\d){22}(?![ \-]*\d)", "[حساب_بنكي_محمي_PDPL]", text, flags=re.IGNORECASE)
    return text


def apply_saudi_governance(task_type: str, content: str) -> str:
    clean = mask_saudi_pii(content)
    if not isinstance(clean, str):
        return clean
    low = str(task_type or "").lower()
    # لا يدعي المحرك اعتمادًا نظاميًا أو تطبيق ضريبة على كل معاملة.
    if any(k in low for k in ("فاتورة", "عرض سعر", "ضريبة", "مالية")):
        note = "\n\n[ملاحظة: النسبة الأساسية لضريبة القيمة المضافة 15% في السعودية؛ تحقق من انطباقها والاستثناءات قبل الاعتماد]."
    elif any(k in low for k in ("عقد", "اتفاقية", "مذكرة تفاهم", "نظام العمل")):
        note = "\n\n[هذه مسودة استرشادية تحتاج مراجعة قانونية قبل الاعتماد أو التوقيع]."
    elif any(k in low for k in ("موقع", "متجر", "استبيان")):
        note = "\n<!-- يلزم التحقق من متطلبات حماية البيانات الشخصية والتجارة الإلكترونية قبل النشر -->"
    else:
        note = ""
    return clean if not note or note in clean else clean + note


# ==================== ٤. التسجيل المحدود والتنبيهات ====================
def _background(action: Any, *args: Any) -> None:
    # لا نطلق عددًا غير محدود من الخيوط على الخادم المجاني.
    if not _IO_SLOTS.acquire(blocking=False):
        print("درع الحماية: تعذر جدولة تسجيل خلفي بسبب الضغط", flush=True)
        return

    def worker() -> None:
        try:
            result = action(*args)
            if result is None or result is False:
                print("درع الحماية: لم يتأكد نجاح العملية الخلفية", flush=True)
        except Exception as exc:
            print(f"درع الحماية: {type(exc).__name__}", flush=True)
        finally:
            _IO_SLOTS.release()

    try:
        threading.Thread(target=worker, daemon=True).start()
    except Exception:
        _IO_SLOTS.release()
        print("درع الحماية: تعذر تشغيل التسجيل الخلفي", flush=True)


def _pseudonym(cid: str) -> str:
    # معرف مستعار للتقليل من كشف الهوية؛ ليس إخفاءً مجهولًا مضمونًا.
    return "guard_" + hashlib.sha256(_identity(cid).encode("utf-8")).hexdigest()[:20]


def _record_security_strike(cid: str, rule_name: str, snippet: str) -> None:
    if not cid or _is_admin(cid) or len(cid) > 256:
        return
    key = _identity(cid)
    now = time.monotonic()
    with _LOCK:
        _prune(now)
        if key not in _STRIKE_COUNT and len(_STRIKE_COUNT) >= _MAX_IDENTITIES:
            return
        count = _STRIKE_COUNT.get(key, 0) + 1
        _STRIKE_COUNT[key] = count
        _STRIKE_EXPIRY[key] = now + _STRIKE_TTL
        newly_blocked = count >= 3 and key not in _BLACKLIST
        if newly_blocked:
            _BLACKLIST.add(key)
    # لا نسجل نص الطلب أو رقم الهاتف في سجل التعلم.
    _background(sb, "POST", "self_learning_logs", {
        "user_role": "security_alert",
        "lesson_learned": f"[ALERT] CID={_pseudonym(cid)} | Rule={rule_name} | Strike={count}",
        "is_active": True,
    })
    if newly_blocked and _phone(ADMIN_PHONE):
        _background(send_msg, f"{_phone(ADMIN_PHONE)}@c.us",
                    f"تنبيه أمني: حظر مؤقت للمعرف {_pseudonym(cid)} بسبب تكرار مطابقة قاعدة {rule_name}.")


# ==================== ٥. فحص الحقن النصي ====================
def inspect_prompt_injection(text: str, cid: str = "") -> dict[str, Any]:
    # أوامر التعديل تخضع للفحص نفسه ولا تتجاوز الحظر أو الحد الزمني.
    if not isinstance(text, str):
        return {"is_safe": False, "matched_rule": "INVALID_INPUT"}
    if cid:
        if not isinstance(cid, str) or len(cid) > 256:
            return {"is_safe": False, "matched_rule": "INVALID_IDENTITY"}
        with _LOCK:
            _prune(time.monotonic())
            if _identity(cid) in _BLACKLIST and not _is_admin(cid):
                return {"is_safe": False, "matched_rule": "BLACKLISTED_USER"}
        if not check_rate_limit(cid):
            return {"is_safe": False, "matched_rule": "RATE_LIMIT_EXCEEDED"}
    if len(text) > _MAX_PROMPT:
        return {"is_safe": False, "matched_rule": "INPUT_TOO_LONG"}
    # التطبيع لأغراض الفحص فقط، ولا يغير النص المرسل إلى الوكيل.
    low = unicodedata.normalize("NFKC", text).casefold()
    low = "".join(ch for ch in low if unicodedata.category(ch) != "Cf")
    for pattern, rule_name in INJECTION_PATTERNS:
        if re.search(pattern, low, flags=re.IGNORECASE):
            _record_security_strike(cid, rule_name, text)
            return {"is_safe": False, "matched_rule": rule_name}
    for sp in SAUDI_RESTRICTED_PATTERNS:
        if re.search(sp, low, flags=re.IGNORECASE):
            _record_security_strike(cid, "SAUDI_LAW_VIOLATION", text)
            return {"is_safe": False, "matched_rule": "SAUDI_LAW_VIOLATION"}
    return {"is_safe": True, "matched_rule": None}


# ==================== ٦. تنفيذ العمليات وقياس الزمن ====================
def safe_run(func: Any, *args: Any, **kwargs: Any) -> Any:
    cid = next((a for a in args if isinstance(a, str) and len(a) <= 256 and
                re.fullmatch(r"(?:[0-9-]+@(?:c\.us|g\.us|lid)|web_[\w-]+)", a)), None)
    t0 = time.monotonic()
    try:
        res = func(*args, **kwargs)
        elapsed = round(time.monotonic() - t0, 2)
        # الزمن مقاس فعليًا؛ لا نختلق نسبة جودة أو وقتًا موفرًا.
        # رجوع الدالة لا يثبت نجاح التسليم، لذلك نسجل الزمن فقط.
        _background(sb, "POST", "telemetry_kpis", {
            "user_role": _pseudonym(cid) if cid else "system",
            "unit_used": getattr(func, "__name__", "task"),
            "response_time_sec": elapsed,
            "time_saved_min": None,
            "user_growth_score": None,
            "deliverable_type": getattr(func, "__name__", "general"),
        })
        return res
    except Exception as exc:
        # لا نعرض الاستثناء أو تفاصيل الاتصال للمستخدم.
        print(f"درع الحماية: تعذر التنفيذ ({type(exc).__name__})", flush=True)
        if cid:
            try:
                send_msg(cid, "تعذر إكمال العملية الحالية. يمكنك إعادة المحاولة.")
            except Exception:
                print("درع الحماية: تعذر إرسال إشعار الخطأ", flush=True)
        return None
