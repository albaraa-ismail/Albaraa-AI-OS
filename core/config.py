import os
import random
from datetime import timedelta, timezone

RIYADH_TZ = timezone(timedelta(hours=3))
FAST_TIMEOUT = 25
DEEP_TIMEOUT = 90  # زيادة المهلة لضمان اكتمال توليد الفصول الطويلة دون بتر


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()


def digits_only(val: str) -> str:
    return "".join(filter(str.isdigit, str(val or "")))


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
            for item in raw.replace("\n", ",").split(","):
                clean_k = item.strip()
                if clean_k and clean_k not in found:
                    found.append(clean_k)
    return found


def rotated_keys(keys: list[str]) -> list[str]:
    if len(keys) <= 1:
        return list(keys)
    idx = random.randrange(len(keys))
    return keys[idx:] + keys[:idx]


def _build_url(*parts: str) -> str:
    return "https" + ":" + "//" + "".join(parts)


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

GEM_KEYS = load_api_keys("GEMINI_API_KEY")
GROQ_KEYS = load_api_keys("GROQ_API_KEY")
SAMBA_KEYS = load_api_keys("SAMBANOVA_API_KEY")
COHERE_KEYS = load_api_keys("COHERE_API_KEY")
OR_KEYS = load_api_keys("OPENROUTER_API_KEY")

CF_ACCOUNT = _env("CF_ACCOUNT_ID") or _env("CLOUDFLARE_ACCOUNT_ID")
CF_TOKEN = _env("CF_API_KEY") or _env("CLOUDFLARE_API_TOKEN")

FISH_KEY = _env("FISH_API_KEY")
MY_VOICE_ID = _env("MY_VOICE_ID")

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
# ثوابت الهوية الأكاديمية والمواصفات المعتمدة (مطابقة 100%)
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
    "modules_count": "25 وحدة برمجية و 3 ملفات جذر رئيسية (الإجمالي 28 ملفاً)",
}

DOCUMENT_SPECS: dict[str, object] = {
    "page_size": "A4",
    "font_name": "Traditional Arabic",
    "font_size": 14,
    "min_pages": 40,
    "arabic_font_path": "assets/Tajawal-Bold.ttf",
}

APPROVED_KPIS: dict[str, dict[str, str]] = {
    "task_speed": {"label": "سرعة إنجاز المهام", "before": "180 دقيقة", "after": "12 دقيقة", "improvement": "93.3%"},
    "structure_accuracy": {"label": "دقة الهيكلة والمعايير", "before": "68.0%", "after": "96.0%", "improvement": "41.2%"},
    "manual_effort": {"label": "تقليل الجهد اليدوي", "before": "100% يدوي", "after": "10.5% إشراف", "improvement": "89.5%"},
    "citation_reliability": {"label": "موثوقية التوثيق", "before": "72.0%", "after": "98.5%", "improvement": "36.8%"},
    "service_availability": {"label": "استمرارية الخدمة", "before": "85.0%", "after": "99.8%", "improvement": "17.4%"},
}

FORBIDDEN_TYPOS_AND_CLICHES: dict[str, str] = {
    # أخطاء رقمية وطباعية رُصدت سابقاً
    "100.5%": "10.5%",
    "البرלוطيني": "البروتوكولي",
    "المؤسסية": "المؤسسية",
    "اختוקات": "اختناقات",
    "المולدة": "المولدة",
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
    "بلا أدنى شك": "وفقاً لنتائج القياس",
    "على صعيد آخر": "وفي الجانب التطبيقي",
}

RESEARCH_CONSTRAINTS: str = f"""
قواعد صارمة يجب الالتزام بها في جميع الفصول والمخرجات دون أي استثناء:
1. الهوية والجهة: المتدرب/الباحث هو ({PROJECT_FACTS['researcher_name']})، التخصص ({PROJECT_FACTS['degree']})، الجهة التدريبية ({PROJECT_FACTS['institution']})، وتحت إشراف ({PROJECT_FACTS['supervising_authority']}). يُمنع ذكر أي جامعة أو جهة أخرى.
2. أسلوب الصياغة البشرية (أسلوب متدرب تقني):
   - اكتب بلغة عربية أكاديمية واضحة ومباشرة تعبّر عن تجربة المتدرب الميدانية ("نفّذتُ"، "أظهرت القياسات"، "تم بناء الوحدة").
   - يُمنع استخدام العبارات الإنشائية المكررة للذكاء الاصطناعي (مثل: "في ظل التطور المتسارع"، "حجر الزاوية"، "تتجلى الأهمية البالغة"، "قفزة نوعية غير مسبوقة").
   - يُمنع بتر أي جملة في نهاية الفقرات؛ يجب أن تكتمل كل فقرة بفكرة تامة وتنتهي بنقطة.
3. ثبات المؤشرات الخمسة المعتمدة (يُمنع تغيير أي رقم):
   - سرعة الإنجاز: من 180 دقيقة إلى 12 دقيقة (تحسن 93.3%).
   - دقة الهيكلة: من 68.0% إلى 96.0% (تحسن 41.2%).
   - تقليل الجهد اليدوي: من 100% يدوي إلى 10.5% إشراف (تحسن 89.5%).
   - موثوقية التوثيق: من 72.0% إلى 98.5% (تحسن 36.8%).
   - استمرارية الخدمة: من 85.0% إلى 99.8% (تحسن 17.4%).
4. الهيكلية والحدود: يتكون البحث من ({PROJECT_FACTS['chapters_count']}) فقط، وينتهي بتاريخ التسليم المعتمد ({PROJECT_FACTS['submission_date_hijri']}) في مدينة الرياض.
5. المصطلحات والمكونات:
   - التزم بمصطلح ({PROJECT_FACTS['key_policy']}) ومصطلح ({PROJECT_FACTS['privacy_law']}).
   - عدد ملفات المنظومة ({PROJECT_FACTS['modules_count']}) موزعة على 6 طبقات معمارية، والمقررات الدراسية 16 مقرراً فعلياً دون اختصار أو حذف.
6. المراجع العلمية (APA 7th): يُمنع توليد أرقام DOI وهمية أو ترك أي مرجع ناقصاً.
"""


def get_system_prompt_with_constraints(base_prompt: str, is_academic: bool = True) -> str:
    """دمج موجه النظام الأساسي مع القيود الأكاديمية وأسلوب المتدرب."""
    if not is_academic:
        return base_prompt.strip()
    return f"{base_prompt.strip()}\n\n{RESEARCH_CONSTRAINTS.strip()}"
