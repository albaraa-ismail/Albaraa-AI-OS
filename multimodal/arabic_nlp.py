# -*- coding: utf-8 -*-
"""محرك معالجة اللهجة السعودية وتحسين النصوص مع المحافظة على المعنى."""

import json
import re
from typing import Callable

from core.config import FORBIDDEN_TYPOS_AND_CLICHES

# ============================================================
# 1. قاموس اللهجة السعودية والعامية
# ============================================================
# المحافظة على القاموس الأصلي للتوافق مع الوحدات الأخرى.
DIALECT_MAP: dict[str, str] = {
    "ابغاء": "أريد",
    "ابغا": "أريد",
    "ابغى": "أريد",
    "ابي": "أريد",
    "أبي": "أريد",
    "وش": "ما هو",
    "ايش": "ماذا",
    "إيش": "ماذا",
    "سوي": "أنشئ",
    "سوّ": "أنشئ",
    "عطني": "أعطني",
    "اعطني": "أعطني",
    "الحين": "الآن",
    "عشان": "لكي",
    "حق": "الخاص بـ",
    "مره": "جداً",
    "مرة": "جداً",
    "كويس": "جيد",
    "تمام": "موافق",
    "أبغى": "أريد",
    "أبغا": "أريد",
    "أبغاء": "أريد",
    "شلون": "كيف",
    "ليه": "لماذا",
    "وين": "أين",
}

# الكلمات المشتركة بين الفصحى والعامية لا تستبدل دون سياق واضح.
_AMBIGUOUS_WORDS = {"ابي", "أبي", "حق", "مرة", "مره", "تمام", "وش", "سوي", "سوّ"}
_SAFE_DIALECT_MAP = {k: v for k, v in DIALECT_MAP.items() if k not in _AMBIGUOUS_WORDS}
_DIALECT_RE = re.compile(
    r"(?<![\w\u064b-\u065f])(" + "|".join(
        re.escape(k) for k in sorted(_SAFE_DIALECT_MAP, key=len, reverse=True)
    ) + r")(?![\w\u064b-\u065f])"
)

# معالجة عبارات الطلب الواضحة فقط، دون تغيير مثل «أبي يعمل» أو «مرة واحدة».
_REQUEST_RE = re.compile(
    r"(?m)^([ \t]*)(?:أبي|ابي)[ \t]+(?=(?:كود|ملف|بحث|تقرير|عرض|جدول|شرح|صورة|تصميم)(?!\w))"
)
_CREATE_RE = re.compile(
    r"(?m)^([ \t]*)(?:سوي|سوّ)[ \t]+(?=(?:لي[ \t]+)?(?:كود|ملف|بحث|تقرير|عرض|جدول|شرح|صورة|تصميم)(?!\w))"
)
_QUESTION_RE = re.compile(r"(?m)^([ \t]*)وش[ \t]+(?=(?:هو|هي|معنى|سبب|طريقة|الفرق)(?!\w))")

# ============================================================
# 2. حماية النصوص التقنية والمراجع والاقتباسات
# ============================================================
# حماية كتل الشيفرة حتى عند نسيان علامة الإغلاق، والروابط ومسارات الملفات.
# تشمل الحماية وسوم إخفاء البيانات التي تستخدمها وحدة الخصوصية.
_PROTECTED_RE = re.compile(
    r"(?P<fence>^[ \t]*(?P<marker>`{3,}|~{3,})[^\n]*(?:\n|$).*?(?:^[ \t]*(?P=marker)[`~]*[ \t]*(?=\r?$)|\Z))"
    r"|(?P<inline>`+[^\n]*?`+)"
    r"|(?P<link>!?\[[^\]\n]*\]\([^\n]*?\))"
    r"|(?P<url>(?:https?://|ftp://|www\.)[^\s<>]+)"
    r"|(?P<email>[\w.+%-]+@[\w.-]+\.[A-Za-z]{2,})"
    r"|(?P<mask>\[REDACTED_[A-Z0-9_]+\])"
    r"|(?P<quote>«[^»\n]*»|“[^”\n]*”|\"[^\"\n]*\")"
    r"|(?P<path>(?<!\w)(?:[A-Za-z]:[\\/]|\.{1,2}[\\/]|/)[^\s<>]+)"
    r"|(?P<file>\b[\w.-]+(?:[/\\][\w.-]+)*\.(?:py|json|yaml|yml|csv|xlsx|docx|pptx|pdf|txt|js|ts|sql|md)\b)"
    r"|(?P<doi>\b10\.\d{4,9}/[^\s<>]+)"
    r"|(?P<code_line>^[ \t]*(?:def\s+\w+\s*\(|class\s+\w+\s*[:(]|(?:from\s+\S+\s+import|import\s+\S+)|\w+\s*=|(?:SELECT|INSERT INTO|UPDATE|DELETE FROM)\s+)[^\n]*)",
    re.MULTILINE | re.DOTALL,
)


def _is_structured_text(text: str) -> bool:
    """ترك مستندات JSON الصحيحة كما هي حتى لا تتغير القيم أو المفاتيح."""
    stripped = text.strip()
    if not stripped.startswith(("{", "[")):
        return False
    try:
        return isinstance(json.loads(stripped), (dict, list))
    except (ValueError, RecursionError):
        return False


def _transform_prose(text: str, transform: Callable[[str], str]) -> str:
    """تطبيق التعديلات على النص العادي فقط دون إعادة بناء الأجزاء المحمية."""
    if _is_structured_text(text):
        return text
    pieces = []
    start = 0
    for match in _PROTECTED_RE.finditer(text):
        pieces.append(transform(text[start:match.start()]))
        pieces.append(match.group(0))
        start = match.end()
    pieces.append(transform(text[start:]))
    return "".join(pieces)

# ============================================================
# 3. قواعد التنظيف والصياغة البشرية
# ============================================================
_ROBOTIC_OPENERS_RE = re.compile(
    r"^(?:بصفتي نموذج ذكاء اصطناعي|بصفتي ذكاءً اصطناعياً|بالتأكيد[!،]?\s*إليك|بالطبع[،!]?\s*يسعدني مساعدتك في|As an AI language model)[،:!.\-\s]*",
    re.IGNORECASE,
)

# حذف محارف التحكم غير المرئية غير اللازمة فقط؛ لا نحذف اللغات الأجنبية أو الرموز العلمية.
_FOREIGN_SCRIPT_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# الاحتفاظ بالمربعات والرسوم النصية لأنها قد تكون جزءاً من شرح أو مخطط مطلوب.
_ASCII_BOX_RE = re.compile(r"(?m)^[ \t]*\+[-=+]{3,}\+[ \t]*\n?")
# لا نحذف جملة إنجليزية سليمة لمجرد احتوائها على كلمات شائعة.
_LEAKED_PROMPT_RE = re.compile(r"(?m)^[ \t]*[•\-*]?[ \t]*of a section[ \t]*\r?\n", re.IGNORECASE)

# بدائل أسلوبية لا تضيف نتائج قياس أو ادعاءات جديدة.
_AI_CLICHE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"تجدر الإشارة إلى أن"), "ويُلاحظ أن"),
    (re.compile(r"وفي الختام،?\s*يمكن القول بأن"), "وخلاصةً لما سبق،"),
    (re.compile(r"علاوة على ذلك،?"), "إضافةً إلى ذلك،"),
]

# تصحيحات لغوية محددة؛ لا تطبق البدائل الإنشائية العامة من الإعدادات على كل طلب.
_STYLE_KEYS = {
    "في ظل التطور المتسارع", "تتجلى الأهمية البالغة", "يمثل حجر الزاوية",
    "قفزة نوعية غير مسبوقة", "بلا أدنى شك", "على صعيد آخر", "of a section",
    "berbasis",  # قد تكون كلمة صحيحة في لغة أخرى.
}


def _repair_prose(text: str) -> str:
    """إصلاح الأخطاء المعروفة على حدود الكلمات مع إبقاء المصطلحات والأرقام."""
    out = _FOREIGN_SCRIPT_RE.sub("", text)
    for bad_word, fixed_word in FORBIDDEN_TYPOS_AND_CLICHES.items():
        if not bad_word or bad_word in _STYLE_KEYS or not fixed_word:
            continue
        # عدم السماح لجدول التصحيح بتغيير الأرقام أو مؤشرات الأداء.
        if any(ch.isdecimal() for ch in bad_word + fixed_word):
            continue
        out = re.sub(r"(?<!\w)" + re.escape(bad_word) + r"(?!\w)", lambda _: fixed_word, out)
    return out

# ============================================================
# 4. تطبيع اللهجة لتحسين فهم الطلب وتصنيف النية
# ============================================================

def normalize_arabic_dialect(text: str) -> str:
    """تطبيع الطلبات السعودية الشائعة دون المساس بالشيفرة أو البيانات."""
    if not text:
        return text

    def normalize(part: str) -> str:
        part = _REQUEST_RE.sub(r"\1أريد ", part)
        part = _CREATE_RE.sub(r"\1أنشئ ", part)
        part = _QUESTION_RE.sub(r"\1ما ", part)
        return _DIALECT_RE.sub(lambda m: _SAFE_DIALECT_MAP[m.group(0)], part)

    return _transform_prose(text, normalize)

# ============================================================
# 5. تنظيف تشوهات النص مع دعم جميع اللغات
# ============================================================

def sanitize_foreign_scripts(text: str) -> str:
    """اسم الدالة الأصلي للتوافق؛ تنظيف محافظ دون حذف اللغات الأجنبية."""
    if not text:
        return text
    return _transform_prose(text, _repair_prose)

# ============================================================
# 6. تحسين الصياغة الأكاديمية والبشرية
# ============================================================

def polish_human_style(text: str, academic_trainee_tone: bool = True) -> str:
    """تحسين محدود للأسلوب مع المحافظة على المراجع والأرقام وتنسيق النص."""
    if not text or _is_structured_text(text):
        return text

    # حذف المقدمة الآلية فقط عندما يبقى بعدها محتوى فعلي.
    candidate = _ROBOTIC_OPENERS_RE.sub("", text.lstrip(), count=1)
    if candidate.strip() and candidate != text.lstrip():
        text = candidate

    def polish(part: str) -> str:
        part = _repair_prose(part)
        if academic_trainee_tone:
            for pattern, replacement in _AI_CLICHE_PATTERNS:
                part = pattern.sub(replacement, part)
        # لا نضغط المسافات أو الأسطر حتى تبقى الجداول والقوائم سليمة.
        return part

    return _transform_prose(text, polish)
