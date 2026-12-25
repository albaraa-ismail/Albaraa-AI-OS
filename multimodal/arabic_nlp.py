import re
from core.config import FORBIDDEN_TYPOS_AND_CLICHES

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
}

_DIALECT_RE = re.compile(
    r"(?<!\w)(" + "|".join(re.escape(k) for k in sorted(DIALECT_MAP, key=len, reverse=True)) + r")(?!\w)"
)

_ROBOTIC_OPENERS_RE = re.compile(
    r"^(?:بصفتي نموذج ذكاء اصطناعي|بصفتي ذكاءً اصطناعياً|بالتأكيد[!،]?\s*إليك|بالطبع[،!]?\s*يسعدني مساعدتك في|As an AI language model)[،:!.\-\s]*",
    re.IGNORECASE,
)

# تعبير نمطي لاكتشاف وحذف أي أحرف دخيلة (مثل الأحرف العبرية أو الصينية) خارج العربية والإنجليزية والرموز القياسية
_FOREIGN_SCRIPT_RE = re.compile(
    r"[^\u0600-\u06FF\u0750-\u077F\u08A0-\u08FFa-zA-Z0-9\s\.,،؛:؟!؟\(\)\[\]\{\}\-\—\–\_/\\@#\$%\^&\*\+=\<\>\|\'\"«»•✓✗✅⚠️❌\n\r\t]"
)

# تعبير نمطي لحذف المربعات النصية المشوهة (+---+) والأسطر البرمجية المتسربة
_ASCII_BOX_RE = re.compile(r"(?m)^[ \t]*\+[-=+]{3,}\+[ \t]*\n?")
_LEAKED_PROMPT_RE = re.compile(r"(?m)^[ \t]*[•\-*]?\s*of a section.*$\n?", re.IGNORECASE)

# استبدال العبارات الإنشائية الآلية بصياغة متدرب أكاديمي رصينة وطبيعية
_AI_CLICHE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"في ظل التطور المتسارع\s*(?:الذي يشهده العالم|للتقنية)?"), "مع توسع الاعتماد على الأنظمة الرقمية"),
    (re.compile(r"تتجلى الأهمية البالغة"), "تظهر أهمية هذه الدراسة"),
    (re.compile(r"يمثل حجر الزاوية"), "يُعد عنصراً أساسياً"),
    (re.compile(r"قفزة نوعية غير مسبوقة"), "تحسناً عملياً ملموساً"),
    (re.compile(r"بلا أدنى شك"), "وفقاً لنتائج القياس"),
    (re.compile(r"تجدر الإشارة إلى أن"), "ويُلاحظ أن"),
    (re.compile(r"وفي الختام،?\s*يمكن القول بأن"), "وخلاصةً لما سبق،"),
    (re.compile(r"علاوة على ذلك،?"), "إضافةً إلى ذلك،"),
]


def normalize_arabic_dialect(text: str) -> str:
    """تطبيع اللهجة السعودية/العامية لتعزيز دقة الفهم مع الحفاظ على علامات الترقيم."""
    if not text:
        return text
    cleaned = re.sub(r"[ \t]+", " ", text).strip()
    return _DIALECT_RE.sub(lambda m: DIALECT_MAP[m.group(0)], cleaned)


def sanitize_foreign_scripts(text: str) -> str:
    """تنظيف النص من أي أحرف غير عربية أو إنجليزية أو مربعات ASCII تسللت أثناء التوليد."""
    if not text:
        return text
    out = text
    for bad_word, fixed_word in FORBIDDEN_TYPOS_AND_CLICHES.items():
        if bad_word in out:
            out = out.replace(bad_word, fixed_word)
    out = _ASCII_BOX_RE.sub("", out)
    out = _LEAKED_PROMPT_RE.sub("", out)
    out = _FOREIGN_SCRIPT_RE.sub("", out)
    return out


def polish_human_style(text: str, academic_trainee_tone: bool = True) -> str:
    """تحسين الصياغة البشرية وإزالة العبارات الآلية المكررة وتحويلها لأسلوب متدرب أكاديمي."""
    if not text:
        return text

    out = _ROBOTIC_OPENERS_RE.sub("", text.strip()).strip()
    out = sanitize_foreign_scripts(out)

    if academic_trainee_tone:
        for pattern, replacement in _AI_CLICHE_PATTERNS:
            out = pattern.sub(replacement, out)

    out = re.sub(r"[ \t]{2,}", " ", out)
    return re.sub(r"\n{3,}", "\n\n", out).strip()
