# -*- coding: utf-8 -*-
"""إعدادات النظام المشتركة والبيانات المرجعية للبحث الأكاديمي.
لا يجري هذا الملف اتصالات شبكية ولا يحفظ المفاتيح على القرص عند الاستيراد.
"""

from __future__ import annotations
import os
import random
import re
from pathlib import Path
from datetime import timedelta, timezone

# التوقيت المحلي ومسار المشروع
RIYADH_TZ = timezone(timedelta(hours=3))
PROJECT_ROOT = Path(__file__).resolve().parent.parent


# قراءة متغيرات البيئة والتحقق من القيم
def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()


def _env_int(key: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(_env(key, str(default)))
    except ValueError:
        return default
    return value if minimum <= value <= maximum else default


# مهل تنفيذ الطلبات بالثواني
FAST_TIMEOUT = _env_int("FAST_TIMEOUT", 25, 1, 600)
DEEP_TIMEOUT = _env_int("DEEP_TIMEOUT", 90, 1, 1800)


def digits_only(val: str) -> str:
    return "".join(filter(str.isdigit, str(val or "")))


# جمع مفاتيح المزودين وإزالة التكرار
def load_api_keys(prefix: str) -> list[str]:
    short = prefix.replace("_API_KEY", "_KEY")
    base_names = [prefix, f"{prefix}S", short, f"{short}S"]
    candidates = list(base_names)
    for base in base_names:
        candidates.extend([f"{base}{sep}{i}" for i in range(1, 20) for sep in ("_", "")])

    found: list[str] = []
    for c in candidates:
        raw = _env(c)
        if raw:
            for item in re.split(r"[,;\r\n]+", raw):
                clean_k = item.strip()
                if clean_k and clean_k not in found:
                    found.append(clean_k)
    return found


# تغيير نقطة بداية قائمة المفاتيح دون تعديل القائمة الأصلية
def rotated_keys(keys: list[str]) -> list[str]:
    if len(keys) <= 1:
        return list(keys)
    idx = random.randrange(len(keys))
    return list(keys[idx:]) + list(keys[:idx])


def _build_url(*parts: str) -> str:
    return "https://" + "".join(parts)


# إعدادات الإدارة والتكاملات الخارجية
ADMIN_PHONE = digits_only(_env("ADMIN_PHONE"))
PARTNER_PHONE = digits_only(_env("AHMED_PHONE"))
ALLOWED_GROUP = _env("ALLOWED_GROUP")

RENDER_URL = _env("RENDER_EXTERNAL_URL").rstrip("/")
GITHUB_TOKEN = _env("GITHUB_TOKEN")
GITHUB_REPO = _env("GITHUB_REPO", "albaraa-ismail/Albaraa-AI-OS")
GITHUB_API = _build_url("api.", "github.com")

SB_URL = _env("SUPABASE_URL").rstrip("/")
SB_KEY = _env("SUPABASE_KEY")

GREEN_ID = _env("GREEN_API_ID") or _env("GREEN_ID_INSTANCE")
GREEN_TOKEN = _env("GREEN_API_TOKEN")
_raw_green = _env("GREEN_API_URL").rstrip("/")
GREEN_BASE = _raw_green.removesuffix("/waInstance") if _raw_green else _build_url("api.", "green-api.com")

# مفاتيح مزودي الذكاء الاصطناعي
GEM_KEYS = load_api_keys("GEMINI_API_KEY")
GROQ_KEYS = load_api_keys("GROQ_API_KEY")
SAMBA_KEYS = load_api_keys("SAMBANOVA_API_KEY")
COHERE_KEYS = load_api_keys("COHERE_API_KEY")
OR_KEYS = load_api_keys("OPENROUTER_API_KEY")

CF_ACCOUNT = _env("CF_ACCOUNT_ID") or _env("CLOUDFLARE_ACCOUNT_ID")
CF_TOKEN = _env("CF_API_KEY") or _env("CLOUDFLARE_API_TOKEN")

FISH_KEY = _env("FISH_API_KEY")
MY_VOICE_ID = _env("MY_VOICE_ID")

# عناوين واجهات الخدمات
URLS: dict[str, str] = {
    "gemini": _build_url("generativelanguage.", "googleapis.com", "/v1beta/models/"),
    "groq_chat": _build_url("api.", "groq.com", "/openai/v1/chat/completions"),
    "groq_audio": _build_url("api.", "groq.com", "/openai/v1/audio/transcriptions"),
    "mistral": _build_url("api.", "mistral.ai", "/v1/chat/completions"),
    "samba": _build_url("api.", "sambanova.ai", "/v1/chat/completions"),
    "cohere": _build_url("api.", "cohere.com", "/v2/chat"),
    "openrouter": _build_url("openrouter.ai", "/api/v1/chat/completions"),
    "cloudflare": (
        _build_url("api.", "cloudflare.com", f"/client/v4/accounts/{CF_ACCOUNT}/ai/run/@cf/meta/llama-3.3-70b-instruct-fp8-fast")
        if CF_ACCOUNT else ""
    ),
    "cf_image": (
        _build_url("api.", "cloudflare.com", f"/client/v4/accounts/{CF_ACCOUNT}/ai/run/@cf/black-forest-labs/flux-1-schnell")
        if CF_ACCOUNT else ""
    ),
    "fish_tts": _build_url("api.", "fish.audio", "/v1/tts"),
}

# =====================================================================
# ثوابت مرجعية للبحث المقدم؛ لا تمثل اعتماداً أو قياساً حياً
# =====================================================================

PROJECT_FACTS: dict[str, str] = {
    "system_name": "Albaraa-AI-OS",
    "researcher_name": "البراء بن إسماعيل ميان",
    "degree": "دبلوم الذكاء الاصطناعي",
    "institution": "أكاديمية التعلّم — الرياض",
    "supervising_authority": "المؤسسة العامة للتدريب التقني والمهني — الإدارة العامة للتدريب الأهلي بالرياض",
    "submission_date_hijri": "1448/07/19هـ",
    "issue_date": "1448/07/10هـ - 2026/12/19م",
    "chapters_count": "ثلاثة فصول رئيسية",
    "privacy_law": "نظام حماية البيانات الشخصية (PDPL)",
    "key_policy": "سياسة تدوير المفاتيح (Key Rotation Policy)",
    "modules_count": "28 بنداً مرقماً في دليل الوحدات بالبحث؛ ليس جرداً حياً للملفات",
    "research_title": "تطبيق الذكاء الاصطناعي في تصميم وبناء منظومات متعددة الوكلاء: دراسة حالة نظام Albaraa-AI-OS",
    "architecture_layers": "6",
    "courses_count": "16",
}

# مواصفات إخراج المستندات
DOCUMENT_SPECS: dict[str, object] = {
    "page_size": "A4",
    "font_name": "Traditional Arabic",
    "font_size": 14,
    "min_pages": 40,
    "arabic_font_path": "assets/Tajawal-Bold.ttf",
    "language": "ar-SA",
    "page_background": "FFFFFF",
    "chapters_count": 3,
    "require_verified_toc": True,
}

# مؤشرات الأداء المنقولة من البحث وليست قياسات حية
APPROVED_KPIS: dict[str, dict[str, str]] = {
    "task_speed": {"label": "سرعة إنجاز المهام", "before": "180 دقيقة", "after": "12 دقيقة", "improvement": "93.3%"},
    "structure_accuracy": {"label": "دقة الهيكلة والمعايير", "before": "68.0%", "after": "96.0%", "improvement": "41.2%"},
    "manual_effort": {"label": "تقليل الجهد اليدوي", "before": "100% يدوي", "after": "10.5% إشراف", "improvement": "89.5%"},
    "citation_reliability": {"label": "موثوقية التوثيق", "before": "72.0%", "after": "98.5%", "improvement": "36.8%"},
    "service_availability": {"label": "استمرارية الخدمة", "before": "85.0%", "after": "99.8%", "improvement": "17.4%"},
}

# قاموس تصحيح النصوص؛ تُحفظ المفاتيح المشوهة لالتقاط الأخطاء الفعلية
FORBIDDEN_TYPOS_AND_CLICHES: dict[str, str] = {
    # تصحيحات لغوية فقط؛ لا تُبدّل نتائج القياس تلقائياً.
    "البر\u05dc\u05d5طيني": "البروتوكولي",
    "المؤس\u05e1ية": "المؤسسية",
    "اخت\u05d5\u05e7ات": "اختناقات",
    "الم\u05d5\u05dcدة": "المولدة",
    "berbasis": "القائم على",
    "الوضع السبتي": "الوضع السابق",
    "الأحتقبية": "الاحتكارية",
    "يدودياً": "يدوياً",
    "راداً": "رائداً",
    "الفلية": "الفعلية",
    "لتطميم": "للتعميم",
    "مؤمتت": "مؤتمت",
    "مكتببي": "مكتبي",
    "مروروً": "مروراً",
    "مدوى": "مدى",
    "الأحترادية": "الأحادية",
    "of a section": "",
    # عبارات الذكاء الاصطناعي المستهلكة -> بدائل صياغة متدرب أكاديمي
    "في ظل التطور المتسارع": "مع توسع الاعتماد على الأنظمة الرقمية",
    "تتجلى الأهمية البالغة": "تظهر أهمية هذه الدراسة",
    "يمثل حجر الزاوية": "يُعد عنصراً أساسياً",
    "قفزة نوعية غير مسبوقة": "تحسناً عملياً ملموساً",
    "بلا أدنى شك": "",
    "على صعيد آخر": "وفي الجانب التطبيقي",
}

# بيان مصدر المؤشرات وحدود التحقق منها
KPI_PROVENANCE = {
    "source": "البحث المقدم، جدول مؤشرات الأداء",
    "independently_verified": False,
    "measurement_type": "reported_case_study",
}

# الأقسام الإلزامية في بحث التدريب التعاوني
ACADEMY_REQUIRED_SECTIONS = (
    "الغلاف", "الإهداء", "السيرة الذاتية", "الشكر والتقدير", "فهرس المحتويات",
    "ملخص البحث", "الفصل الأول", "مقدمة البحث", "مشكلة البحث", "أهمية البحث",
    "أهداف البحث", "الفصل الثاني", "متن الموضوع", "دراسة عينة", "الفصل الثالث",
    "مقارنة الدراسة النظرية والجوانب العملية", "النتائج", "التوصيات", "الخاتمة",
    "المراجع", "الملاحق",
)

# تعليمات الأبحاث العامة دون فرض هوية المشروع
ACADEMIC_GENERAL_CONSTRAINTS = """
اكتب بلغة عربية أكاديمية واضحة وطبيعية، إلا إذا طلبت المهمة لغة أخرى أو صيغة محددة.
التزم بموضوع المستخدم ومصادره ومتطلبات الجهة الخاصة به؛ لا تنقل هوية أو نتائج دراسة أخرى.
لا تخترع مراجع أو DOI أو قياسات أو تجارب أو شهادات امتثال. ميّز بين النتائج الموثقة والمقترحات.
احفظ الأرقام الأصلية؛ أشر إلى التعارضات للمراجعة بدلاً من تعديلها بصمت.
أكمل الفقرات دون حشو، واحترم صيغة الإخراج المطلوبة (مثل JSON أو عنوان فقط أو كلمات بحث).
""".strip()

_KPI_LINES = "\n".join(
    f"- {row['label']}: {row['before']} ← {row['after']} (تحسن نسبي {row['improvement']})."
    for row in APPROVED_KPIS.values()
)

# تعليمات بحث المشروع وعرض المناقشة
RESEARCH_CONSTRAINTS = f"""
{ACADEMIC_GENERAL_CONSTRAINTS}
تطبق القواعد التالية فقط عندما يكون الطلب عن بحث التدريب التعاوني الخاص بنظام Albaraa-AI-OS
أو عرض مناقشته. لا تطبق على بحث عام أو موضوع آخر أو طلب ترجمة كلمات البحث أو عنوان فقط.
- الهوية: {PROJECT_FACTS['researcher_name']}، {PROJECT_FACTS['degree']}، {PROJECT_FACTS['institution']}،
  تحت إشراف {PROJECT_FACTS['supervising_authority']}.
- العنوان المرجعي: {PROJECT_FACTS['research_title']}.
- التسليم: {PROJECT_FACTS['submission_date_hijri']}.
- مواصفات البحث الكامل: A4، خلفية بيضاء، خط 14، 40 صفحة على الأقل بعد الإخراج الفعلي، ثلاثة فصول.
- الأقسام المطلوبة: {"، ".join(ACADEMY_REQUIRED_SECTIONS)}.
- الفهرس: لا تخمن أرقام الصفحات؛ تحقق منها بعد إخراج النسخة النهائية.
- مؤشرات الدراسة كما وردت في البحث (ليست قياسات تشغيلية مستقلة):
{_KPI_LINES}
- لا تغير القيم ولا تعممها على خدمات أو دراسات أخرى. لا تدّع تنفيذ تجربة لم تحدث.
- المعمارية: 6 طبقات؛ 16 مقرراً؛ {PROJECT_FACTS['modules_count']}.
- المصطلحات: {PROJECT_FACTS['key_policy']}، {PROJECT_FACTS['privacy_law']}.
- المراجع وفق APA 7؛ استخدم بيانات قابلة للتحقق، ولا تخترع بيانات ناقصة.
- العرض: يستمد الحقائق والأرقام من نسخة البحث النهائية، ويشرحها ببساطة، مع ملاحظات إلقاء سعودية طبيعية.
- لا تدّع المطابقة الكاملة أو الأمان أو نجاح جميع الخدمات دون أدلة اختبار.
""".strip()


# دمج التعليمات مع الحفاظ على واجهة الاستدعاء السابقة
def get_system_prompt_with_constraints(base_prompt: str, is_academic: bool = True, *,
                                       project_research: bool | None = None) -> str:
    """واجهة متوافقة؛ يمكن تحديد نطاق البحث صراحة عند تحديث الوكلاء."""
    base = str(base_prompt or "").strip()
    if not is_academic:
        return base
    rules = ACADEMIC_GENERAL_CONSTRAINTS if project_research is False else RESEARCH_CONSTRAINTS
    if project_research is True:
        rules += "\nهذه المهمة تخص بحث Albaraa-AI-OS؛ طبّق قواعده بما يلائم صيغة الإخراج."
    return f"{base}\n\n{rules}" if base else rules


# تشخيص وجود الإعدادات دون كشف قيمها السرية
def configuration_status() -> dict[str, object]:
    """تشخيص محلي للإعدادات دون إظهار مفاتيح أو أرقام أو عناوين خاصة.
    وجود إعداد لا يعني أن المزود يعمل أو أن المفتاح صالح.
    """
    return {
        "providers_configured": {
            "gemini": bool(GEM_KEYS), "groq": bool(GROQ_KEYS),
            "sambanova": bool(SAMBA_KEYS), "cohere": bool(COHERE_KEYS),
            "openrouter": bool(OR_KEYS), "cloudflare": bool(CF_ACCOUNT and CF_TOKEN),
            "fish_audio": bool(FISH_KEY),
        },
        "integrations_configured": {
            "whatsapp": bool(GREEN_ID and GREEN_TOKEN),
            "supabase": bool(SB_URL and SB_KEY), "github": bool(GITHUB_TOKEN and GITHUB_REPO),
            "render": bool(RENDER_URL), "admin": bool(ADMIN_PHONE),
        },
        "timeouts": {"fast": FAST_TIMEOUT, "deep": DEEP_TIMEOUT},
        "academic_font_exists": (PROJECT_ROOT / str(DOCUMENT_SPECS["arabic_font_path"])).is_file(),
        "scope": "configuration_presence_only",
    }
