import math
import re
import threading
from collections import Counter
from typing import Any
from core.core_ai import sb

_AR_NORM = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه"})

# مخزن مؤقت سريع في الذاكرة لتتبع آخر مخرج لكل مستخدم لتنفيذ أمر (تعديل:)
_LAST_OUTPUTS: dict[str, dict[str, Any]] = {}
_OUTPUT_LOCK = threading.Lock()

# بناء الروابط برمجياً لتجنب اختصارها عند النسخ أو النقل
_P = "".join(["ht", "tps", "://"])
_RAW = "".join(["raw.", "github", "usercontent", ".com"])
_GH = "".join(["git", "hub", ".com"])
_LI = "".join(["link", "edin", ".com/in"])
_USR = "albaraa-ismail"
_REP = "Albaraa-AI-OS"

# الأصول والشعارات الرسمية المحفوظة في مستودع GitHub
SYSTEM_ASSETS: dict[str, dict[str, str]] = {
    "aol_logo": {
        "name": "شعار أكاديمية التعلم",
        "local_path": "assets/logos/IMG_0484.jpeg",
        "github_url": f"{_P}{_RAW}/{_USR}/{_REP}/main/assets/logos/IMG_0484.jpeg",
    },
    "tvtc_logo": {
        "name": "شعار المؤسسة العامة للتدريب التقني والمهني",
        "local_path": "assets/logos/IMG_0486.jpeg",
        "github_url": f"{_P}{_RAW}/{_USR}/{_REP}/main/assets/logos/IMG_0486.jpeg",
    },
}

# السيرة الذاتية الرسمية المحدثة للبراء (باللغة العربية فقط)
ALBARAA_CV: dict[str, Any] = {
    "name": "البراء بن إسماعيل ميان",
    "location": "الرياض، المملكة العربية السعودية",
    "phone": "0574575336",
    "email": "albaraamayyan2@gmail.com",
    "github": f"{_P}{_GH}/{_USR}",
    "linkedin": f"{_P}{_LI}/{_USR}",
    "summary": (
        "متخصص في الذكاء الاصطناعي وتطوير الأنظمة متعددة الوكلاء (خريج دبلوم الذكاء الاصطناعي من أكاديمية التعلم). "
        "مهتم ببناء وتطوير المنظومات البرمجية الذكية وأتمتة العمليات المؤسسية باستخدام أحدث تقنيات الذكاء الاصطناعي التوليدي."
    ),
    "education": "دبلوم الذكاء الاصطناعي — أكاديمية التعلم، الرياض (معتمد من المؤسسة العامة للتدريب التقني والمهني)",
    "technical_skills": {
        "لغات البرمجة": "بايثون، جافاسكربت",
        "الذكاء الاصطناعي": "بناء الوكلاء الذكيين، هندسة الأوامر، معالجة اللغات الطبيعية العربية، والتعلم العميق",
        "قواعد البيانات والحوسبة السحابية": "قواعد البيانات العلائقية، منصة سوبابيس، والنشر السحابي عبر منصة ريندر",
        "إدارة الأكواد والأدوات": "جيت، جيت هب، في إس كود، كيرسور، دوكر، بوستمان، ودي بيفر",
    },
    "projects": [
        "نظام التشغيل الذكي متعدد الوكلاء: تصميم وبناء منظومة متكاملة تضم 25 وحدة برمجية موزعة على 6 طبقات معمارية لأتمتة الأبحاث والخدمات التقنية عبر الويب والواتساب."
    ],
    "soft_skills": [
        "حل المشكلات",
        "التفكير التحليلي",
        "العمل الجماعي",
        "التواصل الفعال",
        "إدارة الوقت",
        "سرعة التعلم",
        "تحمل المسؤولية",
    ],
    "interests": [
        "الذكاء الاصطناعي",
        "الوكلاء الذكيون",
        "الأتمتة التقنية",
        "تطوير البرمجيات",
        "هندسة البيانات",
    ],
    "languages": "العربية (اللغة الأم)",
}


def get_albaraa_cv_dict() -> dict[str, Any]:
    """إرجاع بيانات السيرة الذاتية للبراء كقاموس منظم للاستخدام في مستندات Word/PDF."""
    return ALBARAA_CV.copy()


def get_albaraa_cv_text() -> str:
    """إرجاع السيرة الذاتية المحدثة للبراء كنص عربي منسق وجاهز للعرض الفوري."""
    skills_lines = "\n".join(f"• {k}: {v}." for k, v in ALBARAA_CV["technical_skills"].items())
    projects_lines = "\n".join(f"• {p}" for p in ALBARAA_CV["projects"])
    soft_skills_str = " • ".join(ALBARAA_CV["soft_skills"])
    interests_str = " • ".join(ALBARAA_CV["interests"])

    return (
        f"*{ALBARAA_CV['name']}*\n"
        f"{ALBARAA_CV['location']} | {ALBARAA_CV['phone']} | {ALBARAA_CV['email']}\n"
        f"حساب البرمجة: {ALBARAA_CV['github']} | الحساب المهني: {ALBARAA_CV['linkedin']}\n\n"
        f"*نبذة شخصية*\n{ALBARAA_CV['summary']}\n\n"
        f"*التعليم*\n{ALBARAA_CV['education']}\n\n"
        f"*المهارات التقنية*\n{skills_lines}\n\n"
        f"*المشاريع البارزة*\n{projects_lines}\n\n"
        f"*المهارات الشخصية*\n{soft_skills_str}\n\n"
        f"*الاهتمامات التقنية*\n{interests_str}\n\n"
        f"*اللغات*\n• {ALBARAA_CV['languages']}"
    )


def get_system_assets() -> dict[str, dict[str, str]]:
    """إرجاع مسارات وروابط الشعارات الرسمية المعتمدة للمشروع."""
    return SYSTEM_ASSETS.copy()


def _norm(text: str) -> str:
    clean = re.sub(r"[\u064B-\u065F\u0670]", "", str(text or "").lower().translate(_AR_NORM))
    return re.sub(r"\s+", " ", clean).strip()


def _ngrams(text: str, n: int = 3) -> Counter:
    clean = _norm(text)
    return Counter([clean]) if 0 < len(clean) < n else Counter(clean[i : i + n] for i in range(len(clean) - n + 1))


def _cosine_sim(c1: Counter, c2: Counter) -> float:
    if not c1 or not c2:
        return 0.0
    dot = sum(c1[k] * c2[k] for k in (c1.keys() & c2.keys()))
    denom = math.sqrt(sum(v * v for v in c1.values())) * math.sqrt(sum(v * v for v in c2.values()))
    return dot / denom if denom else 0.0


def hybrid_rank_memories(query: str, records: list[dict[str, Any]], top_k: int = 5) -> list[str]:
    q_words = set(re.findall(r"[\w\u0600-\u06FF]+", _norm(query)))
    q_vec = _ngrams(query)
    scored: list[tuple[float, str]] = []

    for rec in records:
        if not isinstance(rec, dict):
            continue
        txt = str(rec.get("lesson_learned", "")).strip()
        if not txt or txt.startswith(("{", "<")):
            continue
        r_words = set(re.findall(r"[\w\u0600-\u06FF]+", _norm(txt)))
        lexical = len(q_words & r_words) / max(len(q_words), 1)
        semantic = _cosine_sim(q_vec, _ngrams(txt))
        scored.append(((0.45 * lexical) + (0.55 * semantic), txt))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [item[1] for item in scored[:top_k]]


def get_context(cid: str, query: str = "") -> str:
    rules = sb("GET", "self_learning_logs", q="?user_role=in.(admin,partner)&is_active=eq.true&order=id.desc&limit=10") or []
    hist = sb("GET", "self_learning_logs", q=f"?user_role=eq.mem:{cid}&order=id.desc&limit=15") or []

    lines: list[str] = []
    q_norm = _norm(query)

    # حقن السيرة الذاتية الرسمية تلقائياً في حال طلبها أو الإشارة إليها
    if any(k in q_norm for k in ("سيره", "الذاتيه", "cv", "مؤهلات", "البراء", "ميان")):
        lines.append("📄 السيرة الذاتية الرسمية المعتمدة للبراء (بالعربية فقط):\n" + get_albaraa_cv_text())

    if isinstance(rules, list):
        active_rules = [
            r["lesson_learned"]
            for r in rules
            if isinstance(r, dict) and r.get("lesson_learned") and not str(r["lesson_learned"]).startswith(("{", "<"))
        ][:6]
        if active_rules:
            lines.append("📌 قواعد وتوجيهات دائمة:\n- " + "\n- ".join(active_rules))

    if isinstance(hist, list):
        relevant = (
            hybrid_rank_memories(query, hist, top_k=4)
            if query
            else [
                h["lesson_learned"]
                for h in hist
                if isinstance(h, dict) and h.get("lesson_learned") and not str(h["lesson_learned"]).startswith(("{", "<"))
            ][:4]
        )
        if relevant:
            lines.append("🧠 سياق المحادثات السابقة:\n- " + "\n- ".join(relevant))

    return "\n\n".join(lines)


def save_memory(cid: str, role: str, sname: str, user_msg: str, ai_reply: str) -> None:
    payload = {
        "user_role": f"mem:{cid}",
        "task_type": role,
        "lesson_learned": f"[{sname}]: {user_msg[:140]} => {ai_reply[:180]}",
        "is_active": True,
    }
    threading.Thread(target=sb, args=("POST", "self_learning_logs", payload), daemon=True).start()


def save_permanent_rule(rule_text: str, role: str = "admin") -> bool:
    """حفظ قاعدة أو ملاحظة دائمة عند بدء الرسالة بـ (قاعدة:) أو (ملاحظة:)"""
    clean_rule = re.sub(r"^(قاعدة|ملاحظة)\s*[:：]\s*", "", str(rule_text).strip()).strip()
    if not clean_rule:
        return False
    payload = {
        "user_role": role if role in ("admin", "partner") else "admin",
        "task_type": "permanent_rule",
        "lesson_learned": clean_rule,
        "is_active": True,
    }
    res = sb("POST", "self_learning_logs", payload)
    return bool(res)


def save_last_output(cid: str, task_type: str, original_prompt: str, content: str, file_path: str = "") -> None:
    """تخزين آخر مخرج للمستخدم لدعم التعديل الفوري عند كتابة (تعديل:)"""
    with _OUTPUT_LOCK:
        _LAST_OUTPUTS[str(cid)] = {
            "task_type": task_type,
            "prompt": original_prompt,
            "content": content,
            "file_path": file_path,
        }


def get_last_output(cid: str) -> dict[str, Any]:
    """استرجاع آخر مخرج لتعديله بناءً على ملاحظة المستخدم"""
    with _OUTPUT_LOCK:
        return _LAST_OUTPUTS.get(str(cid), {}).copy()
