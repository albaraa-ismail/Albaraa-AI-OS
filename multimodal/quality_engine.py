# -*- coding: utf-8 -*-
"""محرك جودة المخرجات والرسوم المرجعية؛ الفحص النصي لا يعادل اعتماداً علمياً."""

# ١. المكتبات والإعدادات المشتركة
import os
import re
import logging
import math
import tempfile
import unicodedata
from decimal import Decimal
from typing import Any

from core.config import APPROVED_KPIS, FORBIDDEN_TYPOS_AND_CLICHES


LOG = logging.getLogger(__name__)

# ٢. الخطوط العربية واتجاه النص في الرسوم
def get_arabic_font_prop() -> Any:
    """يحمل الخط العربي المحلي من مجلد assets لمنع تقطع الحروف أو ظهور مربعات."""
    from matplotlib import font_manager

    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    local_font = os.path.join(base_dir, "assets", "Tajawal-Bold.ttf")
    if os.path.exists(local_font) and os.path.getsize(local_font) > 10000:
        try:
            font_manager.fontManager.addfont(local_font)
            return font_manager.FontProperties(fname=local_font)
        except Exception:
            pass

    for fallback in (
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if os.path.exists(fallback):
            try:
                font_manager.fontManager.addfont(fallback)
                return font_manager.FontProperties(fname=fallback)
            except Exception:
                pass

    return font_manager.FontProperties()


def format_arabic_plot_text(text: str) -> str:
    """يربط الحروف ويطبق ترتيب العرض البصري للنص العربي في Matplotlib."""
    s = str(text or "").strip()
    if not s or not re.search(r"[\u0600-\u06FF]", s):
        return s
    try:
        import arabic_reshaper

        reshaper = arabic_reshaper.ArabicReshaper(
            configuration={
                "delete_harakat": True,
                "support_ligatures": True,
                "RIAL SIGN": True,
            }
        )
        from bidi.algorithm import get_display
        return get_display(reshaper.reshape(s))
    except Exception:
        LOG.warning("تعذر تجهيز اتجاه النص العربي في الرسم.")
        return s


# ٣. عقد المؤشرات المرجعية المشتركة
def build_unified_contract(title: str = "", msg: str = "") -> dict[str, Any]:
    """يبني عقد الأرقام والمؤشرات الموحد مباشرة من ثوابت config.py لمنع أي تضارب."""
    full_labels = {
        "task_speed": "سرعة إنجاز المهام البحثية والمكتبية",
        "structure_accuracy": "دقة الهيكلة والالتزام بالمعايير",
        "manual_effort": "تقليل الجهد اليدوي والتنسيق المتكرر",
        "citation_reliability": "موثوقية التوثيق وسلامة المراجع",
        "service_availability": "استمرارية الخدمة وتوافر النظام",
    }

    metrics = []
    for key, data in APPROVED_KPIS.items():
        pct_val = float(str(data["improvement"]).replace("%", "").strip())
        if not math.isfinite(pct_val) or pct_val < 0:
            raise ValueError(f"نسبة تحسن غير صالحة: {key}")
        metrics.append({
            "key": key,
            "label": full_labels.get(key, data["label"]),
            "short_label": data["label"],
            "before": data["before"],
            "after": data["after"],
            "improvement_pct": pct_val,
        })

    lines = [
        "عقد المؤشرات كما وردت في دراسة الحالة؛ ليست قياسات حية أو نتائج تحقق مستقل. لا تغيّرها دون دليل:",
    ]
    for m in metrics:
        lines.append(
            f"- {m['label']}: الوضع السابق ({m['before']}) -> الوضع الحالي ({m['after']}) | نسبة التحسن: {m['improvement_pct']}%"
        )

    return {
        "title": title,
        "metrics": metrics,
        "independently_verified": False,
        "prompt_block": "\n".join(lines),
    }


# ٤. حفظ الرسوم والتحقق من سلامة الملف قبل استبداله
def _save_plot(fig: Any, out_path: str, **kwargs: Any) -> str:
    directory = os.path.dirname(out_path)
    os.makedirs(directory, exist_ok=True)
    fd, temporary = tempfile.mkstemp(suffix=".png", dir=directory)
    os.close(fd)
    try:
        fig.savefig(temporary, format="png", **kwargs)
        from PIL import Image
        with Image.open(temporary) as image:
            image.verify()
        if os.path.getsize(temporary) <= 1000:
            raise ValueError("حجم الرسم غير كافٍ.")
        os.replace(temporary, out_path)
        return out_path
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


# ٥. مخطط الطبقات الست للمنظومة
def render_architecture_diagram(filename: str = "arch_diagram.png") -> str:
    """يرسم مخطط البنية المعمارية ثلاثي الأبعاد للطبقات الست لمنظومة Albaraa-AI-OS."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.patches as patches
    import matplotlib.pyplot as plt

    out_path = filename if filename.startswith("/tmp/") else f"/tmp/{os.path.basename(filename)}"
    font_prop = get_arabic_font_prop()

    fig = None
    try:
        fig, ax = plt.subplots(figsize=(10.2, 6.8), dpi=180)
        fig.patch.set_facecolor("#F8FAFC")
        ax.set_facecolor("#F8FAFC")
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 8.8)
        ax.axis("off")

        header_box = patches.FancyBboxPatch(
            (0.6, 7.85),
            8.8,
            0.72,
            boxstyle="round,pad=0.05,rounding_size=0.16",
            facecolor="#0B192C",
            edgecolor="#D97706",
            linewidth=1.8,
        )
        ax.add_patch(header_box)
        ax.text(
            5.0,
            8.21,
            format_arabic_plot_text("المعمارية السداسية ثلاثية الأبعاد لمنظومة Albaraa-AI-OS"),
            fontproperties=font_prop,
            fontsize=14,
            color="#FDE68A",
            ha="center",
            va="center",
        )
        layers = [
            (
                "01",
                "طبقة القنوات والواجهة الموحدة | Channels & Robotics",
                "whatsapp_server.py • channels/robotics_bridge.py • ربط الويب وواتساب والروبوتات",
                "#0F172A",
                "#0284C7",
                "#38BDF8",
            ),
            (
                "02",
                "طبقة الأمن السيبراني والحوكمة | Security & PDPL",
                "iam_gateway • safe_guard • vault_masking • audit_ledger • حماية البيانات",
                "#1E3A8A",
                "#1D4ED8",
                "#FBBF24",
            ),
            (
                "03",
                "طبقة النواة والتنسيق الذاتي | Core Orchestration",
                "orchestrator • event_bus • core_ai • failover_cache • تدوير المفاتيح",
                "#065F46",
                "#047857",
                "#34D399",
            ),
            (
                "04",
                "طبقة الذكاء والوكلاء المتخصصين | Multi-Agent AI",
                "rl_router • memory_engine • research • builder • learning • التعلم المعزز",
                "#1E40AF",
                "#2563EB",
                "#93C5FD",
            ),
            (
                "05",
                "طبقة المعالجة متعددة الوسائط | Multimodal & Arabic NLP",
                "arabic_nlp • media_vision • media_reader/maker • office_tools • quality_engine",
                "#9A3412",
                "#C2410C",
                "#FDBA74",
            ),
            (
                "06",
                "طبقة الرصد والتقييم المعياري | Telemetry & Benchmark",
                "realtime_monitor • evolution_engine • benchmark_lab • القياس اللحظي",
                "#3730A3",
                "#4F46E5",
                "#C7D2FE",
            ),
        ]

        y_top = 6.72
        for idx, (num, title_ar, sub_txt, bg_c, side_c, accent_c) in enumerate(layers):
            shadow = patches.FancyBboxPatch(
                (0.95, y_top - 0.09),
                8.3,
                0.86,
                boxstyle="round,pad=0.04,rounding_size=0.14",
                facecolor="#64748B",
                alpha=0.28,
                edgecolor="none",
            )
            ax.add_patch(shadow)

            depth_3d = patches.FancyBboxPatch(
                (0.86, y_top - 0.045),
                8.3,
                0.86,
                boxstyle="round,pad=0.04,rounding_size=0.14",
                facecolor=side_c,
                edgecolor="none",
            )
            ax.add_patch(depth_3d)

            card = patches.FancyBboxPatch(
                (0.8, y_top),
                8.3,
                0.86,
                boxstyle="round,pad=0.04,rounding_size=0.14",
                facecolor=bg_c,
                edgecolor=accent_c,
                linewidth=1.5,
            )
            ax.add_patch(card)

            badge = patches.FancyBboxPatch(
                (8.25, y_top + 0.14),
                0.68,
                0.58,
                boxstyle="round,pad=0.02,rounding_size=0.12",
                facecolor=accent_c,
                edgecolor="none",
            )
            ax.add_patch(badge)
            ax.text(
                8.59,
                y_top + 0.43,
                num,
                fontproperties=font_prop,
                fontsize=12,
                color="#0F172A",
                ha="center",
                va="center",
            )

            ax.text(
                4.55,
                y_top + 0.56,
                format_arabic_plot_text(title_ar),
                fontproperties=font_prop,
                fontsize=11,
                color="#FFFFFF",
                ha="center",
                va="center",
            )
            ax.text(
                4.55,
                y_top + 0.22,
                format_arabic_plot_text(sub_txt),
                fontproperties=font_prop,
                fontsize=8.5,
                color=accent_c,
                ha="center",
                va="center",
            )

            if idx < len(layers) - 1:
                ax.annotate(
                    "",
                    xy=(4.95, y_top - 0.22),
                    xytext=(4.95, y_top - 0.04),
                    arrowprops=dict(arrowstyle="<->", color="#D97706", lw=1.8),
                )

            y_top -= 1.12

        return _save_plot(fig, out_path, dpi=240, bbox_inches="tight", facecolor="#F8FAFC")
    except Exception as exc:
        LOG.warning("تعذر إنشاء الرسم: %s", type(exc).__name__)
        return ""
    finally:
        if fig is not None:
            plt.close(fig)


# ٦. مخطط مؤشرات الأداء المبلغ عنها في البحث
def render_kpi_benchmark_chart(filename: str = "kpi_benchmark.png") -> str:
    """يرسم مخطط مؤشرات الأداء ونسبة التحسن (%) مع ضبط الهوامش لمنع قصّ العناوين السفلية."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.patches as patches
    import matplotlib.pyplot as plt

    out_path = filename if filename.startswith("/tmp/") else f"/tmp/{os.path.basename(filename)}"
    font_prop = get_arabic_font_prop()
    contract = build_unified_contract()
    metrics = contract["metrics"]

    # استخدام المسميات القصيرة لمنع القصّ في المحور الأفقي
    labels = [format_arabic_plot_text(m["short_label"]) for m in metrics]
    values = [m["improvement_pct"] for m in metrics]
    colors = ["#0B192C", "#1E3A8A", "#D97706", "#0D9488", "#4F46E5"]

    fig = None
    try:
        fig, ax = plt.subplots(figsize=(10.5, 5.4), dpi=240)
        fig.patch.set_facecolor("#F8FAFC")
        ax.set_facecolor("#F8FAFC")

        x_positions = list(range(len(labels)))
        bar_width = 0.50

        for idx, (x, val, col) in enumerate(zip(x_positions, values, colors)):
            # ظل ثلاثي الأبعاد خلف العمود
            shadow = patches.FancyBboxPatch(
                (x - bar_width / 2 + 0.05, 0),
                bar_width,
                val,
                boxstyle="round,pad=0.01,rounding_size=0.06",
                facecolor="#CBD5E1",
                edgecolor="none",
                zorder=2,
            )
            ax.add_patch(shadow)

            bar = patches.FancyBboxPatch(
                (x - bar_width / 2, 0),
                bar_width,
                val,
                boxstyle="round,pad=0.01,rounding_size=0.06",
                facecolor=col,
                edgecolor="#FFFFFF",
                linewidth=1.2,
                zorder=3,
            )
            ax.add_patch(bar)

            ax.text(
                x,
                val + 3.0,
                f"{val:.1f}%",
                fontproperties=font_prop,
                fontsize=11.5,
                color="#0F172A",
                ha="center",
                va="bottom",
                zorder=4,
            )

        ax.set_xlim(-0.6, len(labels) - 0.4)
        ax.set_ylim(0, max(114, max(values, default=0) * 1.15))
        ax.set_xticks(x_positions)
        ax.set_xticklabels(labels, fontproperties=font_prop, fontsize=10.5, color="#0F172A")
        ax.tick_params(axis="x", pad=10)
        ax.set_ylabel(
            format_arabic_plot_text("نسبة التحسن (%)"),
            fontproperties=font_prop,
            fontsize=11.5,
            color="#1E293B",
        )
        ax.set_title(
            format_arabic_plot_text("مؤشرات تاريخية غير متحقق منها مستقلاً (%) — Albaraa-AI-OS"),
            fontproperties=font_prop,
            fontsize=14,
            color="#0B192C",
            pad=16,
        )

        ax.yaxis.grid(True, linestyle="--", alpha=0.45, color="#94A3B8", zorder=1)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color("#64748B")
        ax.spines["bottom"].set_color("#0F172A")
        ax.spines["bottom"].set_linewidth(1.2)

        plt.subplots_adjust(bottom=0.18, top=0.86, left=0.10, right=0.96)
        return _save_plot(fig, out_path, dpi=240, bbox_inches="tight", pad_inches=0.25, facecolor="#F8FAFC")
    except Exception as exc:
        LOG.warning("تعذر إنشاء الرسم: %s", type(exc).__name__)
        return ""
    finally:
        if fig is not None:
            plt.close(fig)



# ٧. رصد الفقرات التي تحتاج مراجعة بشرية
def detect_truncated_paragraphs(text: str) -> list[str]:
    """يكتشف أي فقرة نصية مبتورة لا تنتهي بعلامة ترقيم ختامية سليمة."""
    if not text:
        return []
    truncated: list[str] = []
    valid_endings = (".", "!", "؟", "?", "…", ":", ")", "»", '"', "'")
    for raw_line in text.splitlines():
        line = raw_line.strip()
        # تجاهل العناوين القصيرة والجداول والرموز
        if len(line) < 45 or line.startswith(("#", "|", "-", "•", "*")):
            continue
        if not line.endswith(valid_endings):
            truncated.append(line)
    return truncated


# ٨. تصحيح لغوي محافظ دون تغيير الأرقام أو الروابط أو الأكواد
_PROTECTED = re.compile(r"```[\s\S]*?(?:```|$)|`[^`\n]*`|https?://[^\s<>]+|\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")


def auto_repair_text(text: str) -> str:
    """يطبق التصحيحات المعجمية الآمنة فقط؛ لا يعيد كتابة نتائج البحث."""
    if not text:
        return text
    def repair(part: str) -> str:
        for bad, good in FORBIDDEN_TYPOS_AND_CLICHES.items():
            if not bad or not good or any(c.isdigit() for c in bad + good):
                continue
            part = re.sub(r"(?<!\w)" + re.escape(bad) + r"(?!\w)", lambda _: good, part)
        return part
    pieces = []
    cursor = 0
    for match in _PROTECTED.finditer(text):
        pieces.extend((repair(text[cursor:match.start()]), match.group()))
        cursor = match.end()
    pieces.append(repair(text[cursor:]))
    return "".join(pieces)


# ٩. توحيد النص والأرقام لأغراض المقارنة فقط
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٪", "01234567890123456789.%")
_NUMBER = re.compile(r"(?<![\w.])([+-]?\d+(?:\.\d+)?)(?:[ \t]*(%))?(?![\w.])")


def _normalized(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_DIGITS)
    text = re.sub(r"[\u064b-\u065f\u0670\u0640\u200e\u200f]", "", text)
    return re.sub(r"\s+", " ", text.translate(str.maketrans("أإآى", "اااي"))).strip()


def _numeric_tokens(text: str) -> set[tuple[Decimal, bool]]:
    return {(Decimal(m.group(1)), bool(m.group(2))) for m in _NUMBER.finditer(text.translate(_DIGITS))}


# ١٠. فحص صلاحية محتوى الأقسام قبل بناء المستند
# لا نستدعي مزوداً آخر هنا ولا نسجل النص الشخصي في السجلات.
_FAILURE_LINE = re.compile(
    r"^(?:i(?: am|'m) sorry[, ]*(?:but )?)?i (?:can(?:not|'t)|am unable to) "
    r"(?:fulfill|fulfil|complete|process|comply with|assist with|help with|provide|generate)\b"
    r"|^(?:sorry[, ]+(?:but )?)?i (?:can(?:not|'t)|am unable to)\b"
    r"|^(?:error\s*:|internal server error\b|service unavailable\b|rate limit exceeded\b|too many requests\b|gateway timeout\b)"
    r"|^(?:عذرا[،, ]*|اعتذر[،, ]*|اسف[،, ]*)?(?:ولكن |لكن )?"
    r"(?:لا (?:استطيع|يمكنني|يمكننا)|لن (?:استطيع|يمكنني)|تعذر (?:تنفيذ|توليد|معالجة|الاتصال)|جميع محركات الذكاء الاصطناعي مشغولة)",
    re.IGNORECASE,
)
_PLACEHOLDER = re.compile(r"^(?:\[?(?:tbd|todo|insert text here)\]?|\.{3}|…|\[يضاف لاحقا\]|\[ادخل النص هنا\])$", re.I)


def _failure_lines(text: str) -> list[int]:
    """يرصد رسائل الفشل المستقلة لا مجرد ذكر كلمات الرفض في فقرة علمية."""
    hits = []
    for i, raw in enumerate(text.splitlines(), 1):
        line = _normalized(raw).casefold().replace("’", "'").replace("‘", "'")
        # الاقتباس الصريح قد يكون مثالاً علمياً مشروعاً؛ لا نعده فشلاً تلقائياً.
        if line.startswith(('>', '"', '«', '“', '`')):
            continue
        line = line.lstrip(" #*_⚠️-•")
        if _FAILURE_LINE.search(line) or _PLACEHOLDER.fullmatch(line):
            hits.append(i)
    return hits


def validate_section_content(title: str, body: str, *, min_words: int = 30,
                             allow_empty: bool = False) -> dict[str, Any]:
    """فحص محافظ لقسم واحد؛ الحد الأدنى قابل للضبط حسب طبيعة القسم."""
    if not isinstance(title, str) or not isinstance(body, str):
        raise TypeError("عنوان القسم ومحتواه يجب أن يكونا نصين.")
    if type(min_words) is not int or min_words < 0:
        raise ValueError("الحد الأدنى للكلمات غير صالح.")
    lines = [line for line in body.splitlines() if _normalized(line.strip(" #*")) != _normalized(title)]
    content = "\n".join(lines).strip()
    count = len(re.findall(r"[^\W_]+", content, flags=re.UNICODE))
    failures = _failure_lines(content)
    checks = {
        "nonempty": bool(content) or allow_empty,
        "minimum_words": (allow_empty and not content) or count >= min_words,
        "no_failure_messages": not failures,
        "encoding": not bool(re.search(r"(?:[ØÙ][\u0080-\u00bf])|\ufffd", content)),
    }
    issues = [message for key, message in (
        ("nonempty", "القسم فارغ."), ("minimum_words", "القسم أقصر من الحد المحدد."),
        ("no_failure_messages", "رصد رسالة تعذر أو نصاً مؤقتاً داخل القسم."),
        ("encoding", "رصد تشوهاً محتملاً في الترميز."),
    ) if not checks[key]]
    review = audit_academic_content(content)
    # لا نرفض المستند المجمع بسبب تكرار مقصود بين الملخص والنتائج أو خلايا الجداول.
    # في القسم الواحد نمنع التكرار الحرفي الطويل فقط؛ التشابه الدلالي المحتمل للمراجعة.
    if _normalized(title) != _normalized("المستند النهائي"):
        checks["no_exact_long_repetition"] = not review["finding_counts"].get("duplicate_paragraph", 0)
        if not checks["no_exact_long_repetition"]:
            issues.append("فقرة طويلة مكررة داخل القسم؛ أعد صياغة القسم دون تكرار.")
    return {"passed": not issues, "checks": checks, "issues": issues,
            "word_count": count, "failure_line_numbers": failures, "review": review}


def validate_research_sections(sections: list[tuple[str, str, bool]], *,
                               required_titles: tuple[str, ...] = (),
                               generated_titles: tuple[str, ...] = ("فهرس المحتويات",),
                               min_words: int = 30,
                               require_cv: bool = False,
                               cv_text: str = "") -> dict[str, Any]:
    """بوابة قبل التجميع: الفهرس الآلي مستثنى من الفراغ، والسيرة تحتاج بيانات مستقلة.

    يحدد المستدعي العناوين المطلوبة من خطة البحث الفعلية، ويزود السيرة فقط بإذن صاحبها.
    لا يثبت هذا الفحص صحة البيانات أو المراجع ولا يمنح اعتماداً نهائياً.
    """
    issues = []
    reports = []
    present = set()
    generated = {_normalized(t) for t in generated_titles}
    for title, body, _ in sections:
        key = _normalized(title)
        if key in present:
            issues.append(f"عنوان قسم مكرر: {title}")
        present.add(key)
        auto = key in generated
        report = validate_section_content(title, body, min_words=0 if auto else min_words, allow_empty=auto)
        reports.append({"title": title, **report})
        issues.extend(f"{title}: {msg}" for msg in report["issues"])
    for title in required_titles:
        if _normalized(title) not in present:
            issues.append(f"قسم مطلوب غير موجود: {title}")
    if not sections:
        issues.append("لا توجد أقسام للفحص.")
    if require_cv:
        cv = validate_section_content("السيرة الذاتية", cv_text, min_words=5)
        # لا يكفي العنوان أو الإهداء؛ يتوقع نص السيرة المعتمد من المستدعي.
        fields = ("التخصص", "المؤهل", "التعليم", "المهارات", "الخبرات", "الدورات", "الجهة التدريبية")
        if not cv["passed"] or not any(_normalized(f) in _normalized(cv_text) for f in fields):
            issues.append("السيرة الذاتية المطلوبة لا تحتوي على بيانات مستقلة كافية ومعتمدة من المستدعي.")
    review = audit_academic_content("\n".join(title + "\n" + body for title, body, _ in sections))
    return {"passed": not issues, "issues": issues, "sections": reports,
            "review": review, "review_ready": not issues and review["review_ready"],
            "human_review_required": True, "references_verified": False,
            "page_count_verified": False}


# ١١. بوابة الفحص النصي؛ لا تعتمد البحث أو تعدّل مصدره تلقائياً
def validate_research_document(full_text: str, *, profile: str = "albaraa") -> dict[str, Any]:
    """يحافظ على مفاتيح النتيجة القديمة ويبين حدود الفحص بوضوح.

    ملف المشروع هو الوضع الافتراضي للتوافق؛ للأبحاث العامة استخدم profile='general'.
    وجود رقم أو عنوان لا يثبت صحة القياس أو وجود فصل كامل أو مرجع موثوق.
    """
    if profile not in ("albaraa", "general"):
        raise ValueError("نوع فحص البحث غير معروف.")
    if not isinstance(full_text, str):
        raise TypeError("محتوى البحث يجب أن يكون نصاً.")
    issues: list[str] = []
    warnings: list[str] = []
    checks: dict[str, bool] = {}
    normalized = _normalized(full_text)
    tokens = _numeric_tokens(full_text)

    def check(key: str, ok: bool, message: str) -> None:
        checks[key] = bool(ok)
        if not ok:
            issues.append(message)

    check("nonempty", bool(normalized), "محتوى البحث فارغ.")
    check("encoding", not bool(re.search(r"(?:[ØÙ][\u0080-\u00bf])|\ufffd", full_text)), "رصد علامات محتملة لتشوه ترميز النص.")
    check("no_failure_messages", not _failure_lines(full_text),
          "رصد رسالة تعذر أو نصاً مؤقتاً داخل البحث.")
    if profile == "albaraa":
        # استمد القيم من الإعدادات المشتركة بدلاً من تكرار الأرقام في الكود.
        for key, data in APPROVED_KPIS.items():
            for field in ("before", "after", "improvement"):
                expected = _numeric_tokens(str(data[field]))
                check(f"{key}.{field}", bool(expected) and expected <= tokens,
                      f"لم تظهر القيمة المرجعية للمؤشر {data['label']} ({field}): {data[field]}")
        check("unexpected_100_5", (Decimal("100.5"), True) not in tokens,
              "ظهرت نسبة 100.5%؛ راجع سياقها ولا تستبدلها آلياً.")
        sections = {
            "dedication": ("الإهداء",), "cv": ("السيرة الذاتية",),
            "thanks": ("شكر وتقدير", "الشكر والتقدير"), "toc": ("فهرس المحتويات",),
            "abstract": ("ملخص البحث",), "chapter1": ("الفصل الأول",),
            "intro": ("مقدمة البحث",), "problem": ("مشكلة البحث",),
            "importance": ("أهمية البحث",), "objectives": ("أهداف البحث",),
            "chapter2": ("الفصل الثاني",), "theory": ("متن الموضوع",),
            "sample": ("دراسة عينة",), "chapter3": ("الفصل الثالث",),
            "comparison": ("مقارنة بين الدراسة النظرية والجوانب العملية", "مقارنة الدراسة النظرية والجوانب العملية"),
            "results": ("النتائج",), "recommendations": ("التوصيات",),
            "conclusion": ("الخاتمة", "خاتمة البحث"), "references": ("المراجع",),
            "appendices": ("الملاحق",), "date": ("1448/07/19",),
        }
        for key, alternatives in sections.items():
            check(key, any(_normalized(x) in normalized for x in alternatives),
                  f"لم يظهر مؤشر القسم أو البيان: {alternatives[0]}")
    truncated = detect_truncated_paragraphs(full_text)
    if truncated:
        warnings.append(f"رصد {len(truncated)} سطراً قد يحتاج مراجعة نهايته؛ قد يكون عنواناً أو سطراً ملتفاً.")
    cleaned_text = auto_repair_text(full_text)
    if cleaned_text != full_text:
        warnings.append("توجد اقتراحات تصحيح لغوي في cleaned_text؛ النص الأصلي لم يتغير.")
    word_count = len(full_text.split())
    estimated_pages = math.ceil(word_count / 260) if word_count else 0
    score = round(100 * sum(checks.values()) / len(checks), 2)
    review = audit_academic_content(full_text, min_references=8 if profile == "albaraa" else 0,
                                    require_reference_section=profile == "albaraa")
    return {
        "passed": not issues, "quality_score": score,
        "quality_score_scope": "نسبة اجتياز الفحوص النصية القديمة فقط؛ ليست درجة علمية.",
        "review": review, "review_ready": not issues and review["review_ready"], "word_count": word_count,
        "estimated_pages": estimated_pages, "issues": issues,
        "truncated_samples": truncated[:3], "cleaned_text": cleaned_text,
        "checks": checks, "warnings": warnings, "profile": profile,
        "scope": "فحص مؤشرات نصية ورسائل الفشل؛ لا يثبت صحة المراجع أو النتائج أو اكتمال الأقسام. استخدم فحص الأقسام قبل التجميع.",
        "page_count_verified": False, "references_verified": False,
        "ready_for_presentation": False,
    }


# ١٢. تدقيق المراجع: بيانات قابلة للفحص وليست إثباتاً لصحة المرجع أو التحكيم
_REF_YEAR = re.compile(r"\b(?:1[5-9]\d{2}|20\d{2}|21\d{2})\b")
_REF_URL = re.compile(r"https?://[^\s<>\"\]]+", re.I)
_REF_DOI = re.compile(r"(?:https?://(?:dx\.)?doi\.org/|\bdoi\s*:\s*)?(10\.\d{4,9}/[^\s<>\"\]]+)", re.I)
_PREPRINT = re.compile(r"arxiv|biorxiv|medrxiv|ssrn|preprint|مسودة غير محكمة", re.I)
_REF_HEADING = re.compile(r"^(?:(?:اولا|ثانيا|ثالثا|رابعا|خامسا|سادسا|\d+[.)])\s*[:.\-]?\s*)?(?:قائمة\s+)?(?:المراجع(?:\s+والمصادر)?|المصادر والمراجع|references|bibliography)(?:\s*\([^)]*\))?\s*[:.]?$", re.I)
_APPENDIX_HEADING = re.compile(r"^(?:(?:خامسا|سادسا|سابعا|رابعا|\d+[.)])\s*[:.\-]?\s*)?(?:الملاحق|الملحق|appendix|appendices)\b", re.I)


def _review_item(code: str, message: str, *, severity: str = "review", **location: Any) -> dict[str, Any]:
    return {"code": code, "severity": severity, "message": message, **location}


def _reference_key(value: str) -> str:
    from urllib.parse import unquote, urlsplit
    value = unquote(value).strip().rstrip(".,;،؛")
    doi = _REF_DOI.search(value)
    if doi:
        value = doi.group(1).rstrip(".,;،؛").casefold()
        if value.startswith("10.48550/arxiv."):
            return "arxiv:" + re.sub(r"v\d+$", "", value[len("10.48550/arxiv."):])
        return "doi:" + value
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username or parsed.password:
            return ""
        host = parsed.hostname.casefold()
        if host in ("arxiv.org", "www.arxiv.org") and re.match(r"^/(?:abs|pdf)/", parsed.path):
            return "arxiv:" + re.sub(r"v\d+$", "", re.sub(r"\.pdf$", "", parsed.path.split("/", 2)[2]).casefold())
        return "url:" + host + parsed.path.rstrip("/") + ("?" + parsed.query if parsed.query else "")
    except ValueError:
        return ""


def audit_references(references: list, *, min_references: int = 0,
                     body_text: str = "", numbered_citations: bool = False) -> dict[str, Any]:
    """يفحص قائمة نصية أو سجلات ResearchAgent دون اتصال خارجي أو اختلاق بيانات.

    الحد الأدنى سياسة تحريرية قابلة للتعديل؛ لا يعني أن المرجع المنشور محكّم.
    لا نطابق الاستشهادات الرقمية إلا إذا حدد المستدعي أن الترقيم هو نظام الاستشهاد.
    """
    from datetime import date
    if type(min_references) is not int or min_references < 0:
        raise ValueError("الحد الأدنى للمراجع غير صالح.")
    findings = []
    seen = set()
    complete = preprints = published_metadata = bibliographic_only = 0
    duplicate = []
    for index, item in enumerate(references, 1):
        if isinstance(item, dict):
            author = str(item.get("authors") or "").strip()
            title = str(item.get("title") or "").strip()
            year = str(item.get("year") or "")
            link = str(item.get("url") or item.get("doi") or "")
            status = str(item.get("review_status") or "")
            raw = " ".join((author, title, year, link, str(item.get("venue") or "")))
        else:
            raw = str(item).strip()
            raw = re.sub(r"^\s*(?:\[\d+\]|\d+[.)]|[•\-])\s*", "", raw)
            # صيغة المؤلف (السنة). العنوان. الرابط، مع دعم بعض صيغ APA العربية.
            ym = re.search(r"\(\s*([12]\d{3})\s*\)", raw.translate(_DIGITS)) or _REF_YEAR.search(raw.translate(_DIGITS))
            year = ym.group(1) if ym and ym.lastindex else (ym.group() if ym else "")
            author = raw[:ym.start()].strip(" .,(،") if ym else ""
            title = raw[ym.end():].lstrip("). .،") if ym else ""
            title = re.split(r"https?://|\bdoi\s*:", title, maxsplit=1, flags=re.I)[0].strip(" .")
            match = _REF_URL.search(raw) or _REF_DOI.search(raw)
            link = match.group() if match else ""
            status = ""
        key = _reference_key(link)
        if key and key in seen:
            duplicate.append(index)
            findings.append(_review_item("duplicate_reference", "مرجع مكرر بحسب DOI أو الرابط الموحّد.", reference=index))
            continue
        valid_year = year.isdigit() and len(year) == 4 and 1500 <= int(year) <= date.today().year
        if not (author and title and valid_year):
            findings.append(_review_item("incomplete_reference", "لم تُرصد بيانات المؤلف والعنوان والسنة كاملةً.", reference=index))
            continue
        if not key:
            bibliographic_only += 1
            findings.append(_review_item("reference_without_locator", "لم يُرصد DOI أو رابط؛ قد يكون المرجع الورقي صحيحاً ويحتاج تحققاً يدوياً.", reference=index))
            continue
        seen.add(key)
        complete += 1
        if status == "preprint" or _PREPRINT.search(_normalized(raw)):
            preprints += 1
        elif status == "published_metadata":
            published_metadata += 1
    if complete < min_references:
        findings.append(_review_item("few_references", f"المراجع الفريدة ذات البيانات الأساسية ورابط أو DOI: {complete}؛ الحد التحريري المطلوب: {min_references}.", severity="high"))
    if complete and preprints == complete and not bibliographic_only:
        findings.append(_review_item("preprints_only", "كل المراجع ذات البيانات الأساسية مسودات؛ يلزم تنويع المصادر ومراجعة حالة النشر.", severity="high"))
    if numbered_citations:
        cited = {int(n) for n in re.findall(r"(?<!\w)\[(\d{1,4})\]", body_text.translate(_DIGITS))}
        missing = sorted(n for n in cited if n < 1 or n > len(references))
        if missing:
            findings.append(_review_item("unmatched_numeric_citation", "استشهادات رقمية لا تقابلها عناصر في القائمة.", severity="high", citation_numbers=missing))
    return {"total": len(references), "complete_unique": complete, "preprints": preprints,
            "published_metadata": published_metadata, "bibliographic_only": bibliographic_only, "duplicate_indices": duplicate,
            "findings": findings, "references_verified": False, "peer_review_verified": False,
            "apa_verified": False, "network_checked": False}


# ١٣. رصد الادعاءات التجريبية والرموز الخام والتكرار دون تعديل النص أو اختلاق دليل
_EVIDENCE_PATTERNS = {
    "experiment_claim": re.compile(r"\b(?:تم|جري|اجرينا|نفذنا|نفذت|اجريت)\s+(?:تنفيذ|اجراء|اختبار|قياس|تسجيل|جمع)\s+(?:كل |جميع |عدد |بيانات |نتائج |الوقت |\d+\s*)?(?:مهم\w*|اختبار\w*|تجرب\w*|سيناريو\w*|قياس\w*|استبيان\w*|سجل\w*|الوقت المستغرق|البيانات|بيانات)|(?:اثبتت|اظهرت)\s+(?:الاختبارات|التجارب|القياسات)\s+(?:الفعلية|الحية|الميدانية)"),
    "survey_claim": re.compile(r"\b(?:تم|جري)\s+(?:توزيع|جمع|تحليل|تطبيق)\s+(?:الاستبيانات|استبيان|استبانات|ردود المشاركين|اجابات المشاركين)|(?:شارك|استجاب)\s+\d+\s+(?:مشارك|مستجيب|متدرب)"),
    "compliance_claim": re.compile(r"\b(?:حصل|حازت|حصلت)\s+.{0,50}(?:شهادة امتثال|اعتماد امني)|(?:امتثال|متوافق)\s+(?:كامل|بالكامل|تام)\s+(?:مع|لـ|لنظام)|(?:يضمن|تضمن)\s+(?:الامتثال الكامل|امان(?:ا)? مطلقا)"),
}
_RAW_MARKUP = re.compile(r"\$\$|\\(?:frac|begin|end|times|text|mathrm)\b|&(?:amp|lt|gt|nbsp|quot);|^\s*>\s*|^\s*#{1,6}\s+|^\s*```", re.M)


def _paragraph_tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", _normalized(text).casefold())


def _duplicate_paragraphs(lines: list[str]) -> list[dict[str, Any]]:
    # مقارنة محدودة التكلفة: بصمة الكلمات ومقارنة الجوار فقط عند اشتراك مقاطع.
    from collections import defaultdict
    exact = {}
    buckets = defaultdict(list)
    previous = {}
    findings = []
    for number, line in enumerate(lines[:5000], 1):
        if line.lstrip().startswith(("|", "•", "-", "*", ">", "#", "```")) or _REF_URL.search(line):
            continue
        tokens = _paragraph_tokens(line)
        if len(tokens) < 35:
            continue
        signature = " ".join(tokens)
        if signature in exact:
            findings.append(_review_item("duplicate_paragraph", "فقرة طويلة مكررة حرفياً بعد توحيد الكتابة.", severity="high", line=number, earlier_line=exact[signature]))
            continue
        exact[signature] = number
        sample = tokens[:240]
        shingles = set(zip(sample, sample[1:], sample[2:]))
        # حد المرشحين يمنع تضخم الزمن في المستندات الكبيرة.
        candidates = set()
        keys = sorted(shingles)[::max(1, len(shingles)//12)][:16]
        for key in keys:
            candidates.update(buckets[key][-12:])
        for earlier in sorted(candidates)[-48:]:
            other = previous[earlier]
            union = len(shingles | other)
            if union and len(shingles & other) / union >= .85:
                findings.append(_review_item("near_duplicate_paragraph", "تشابه مرتفع بين فقرتين؛ راجع الحشو دون حذف آلي.", line=number, earlier_line=earlier))
                break
        previous[number] = shingles
        for key in keys:
            buckets[key].append(number)
    return findings


# ١٣-أ. مؤشرات الإطالة والتشابه اللفظي دون نموذج خارجي أو حذف تلقائي
_COMPACT_STOP = set("في من على الى عن مع ان او و ثم كما قد هذا هذه ذلك تلك التي الذي حيث خلال بين يتم تم يمكن بشكل بشكلها نحو عبر ضمن كل هو هي ما لا لما عند بعد قبل بشكلها ايضا لذلك فان فإن انها انه بها له لها فيه فيها اضافة الى جانب ومن وفي وعلى بما مما وقد وذلك والتي والذي".split())
_COMPACT_FILLER = re.compile(r"(?:ومن هذا المنطلق|وفي هذا السياق|وتجدر الاشارة الي|ومن الجدير بالذكر|وفي هذا الصدد|مما لا شك فيه|وعلي صعيد متصل|وتاسيسا علي ما سبق|وفي ضوء ما تقدم|ومن هنا ياتي)")
_EXTRA_RAW = re.compile(r"\\(?:dfrac|tfrac|left|right|sum|sqrt|cdot|alpha|beta)\b|(?<!\w)\$[^$\n]{1,300}\$|^\s*\+[-=+ ]{4,}\+?\s*$")


def _compact_terms(line: str) -> set[str]:
    # تطبيع محدود لأدوات الربط وأل التعريف؛ لا نساوي المصطلحات التقنية المختلفة.
    result = set()
    for token in _paragraph_tokens(line):
        if token in _COMPACT_STOP or len(token) < 3 or token.isdigit():
            continue
        if token.startswith(("وال", "بال", "فال", "كال")) and len(token) > 6:
            token = token[3:]
        elif token.startswith("ال") and len(token) > 5:
            token = token[2:]
        result.add(token)
    return result


def _compact_findings(lines: list[str], existing: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from collections import Counter, defaultdict
    result = []
    seen = {}
    postings = defaultdict(list)
    known = {f.get("line") for f in existing if f["code"] in ("duplicate_paragraph", "near_duplicate_paragraph")}
    filler_lines = []
    for number, line in enumerate(lines[:5000], 1):
        if line.lstrip().startswith(("|", "•", "-", "*", ">", "#", "```")) or _REF_URL.search(line):
            continue
        tokens = _paragraph_tokens(line)
        if len(tokens) >= 180:
            result.append(_review_item("long_paragraph", "فقرة طويلة؛ راجع إمكان تقسيمها أو اختصارها دون فقد المعلومات.", line=number, word_count=len(tokens)))
        if len(tokens) >= 25 and _COMPACT_FILLER.search(_normalized(line)):
            filler_lines.append(number)
        if len(tokens) < 40 or len(tokens) > 600:
            continue
        terms = _compact_terms(line)
        if len(terms) < 22:
            continue
        votes = Counter(n for term in sorted(terms) for n in postings[term][-24:])
        if number not in known:
            for earlier, common in sorted(votes.items(), key=lambda x: (-x[1], x[0]))[:24]:
                other = seen[earlier]
                overlap = common / min(len(terms), len(other))
                jaccard = common / len(terms | other)
                if overlap >= .78 and jaccard >= .64:
                    result.append(_review_item("possible_rephrased_repetition", "تشابه مفردات مرتفع بين فقرتين؛ راجع احتمال تكرار الفكرة. ليس حكماً دلالياً.", line=number, earlier_line=earlier, lexical_similarity=round(jaccard, 3)))
                    break
        seen[number] = terms
        for term in terms:
            postings[term].append(number)
    if len(filler_lines) >= 3:
        result.append(_review_item("repeated_transitional_phrases", "تكرر استعمال مقدمات إنشائية؛ راجع ضرورتها في السياق.", lines=filler_lines[:30], occurrences=len(filler_lines)))
    return result


def audit_academic_content(full_text: str, *, references: list | None = None,
                           min_references: int = 0, require_reference_section: bool = False,
                           numbered_citations: bool = False) -> dict[str, Any]:
    """تقرير مراجعة محلي: لا يثبت صحة الادعاء، ولا يعتبر غياب سجل داخل النص دليلاً على عدم حدوثه."""
    if not isinstance(full_text, str):
        raise TypeError("محتوى البحث يجب أن يكون نصاً.")
    lines = full_text.splitlines()
    findings = []
    for i, line in enumerate(lines, 1):
        if _RAW_MARKUP.search(line) or _EXTRA_RAW.search(line):
            findings.append(_review_item("raw_markup", "رمز تنسيق خام يحتاج مراجعة قبل إخراج Word.", line=i))
        normalized = _normalized(line)
        # نرصد الادعاء نفسه؛ حتى لو ذُكر أنه تاريخي، يلزم إسناده عند اعتماده.
        for code, pattern in _EVIDENCE_PATTERNS.items():
            for match in pattern.finditer(normalized):
                prefix = normalized[max(0, match.start()-30):match.start()]
                if re.search(r"(?:لم|لن|لا|يفترض ان|يقترح ان|في حال)\s*$", prefix):
                    continue
                findings.append(_review_item(code, "ادعاء يحتاج دليلاً خارجياً أو سجل اختبار أو توضيحاً لحدوده؛ لم يتم التحقق منه آلياً.", severity="high", line=i))
                break
    findings.extend(_duplicate_paragraphs(lines))
    findings.extend(_compact_findings(lines, findings))
    # التكرار المرجعي للأرقام قد يكون مقصوداً في الملخص والنتائج؛ لا نحذف أي قيمة.
    metric_terms = {"task_speed": "دقيقة", "structure_accuracy": "هيكل", "manual_effort": "يدوي",
                    "citation_reliability": "مراجع", "service_availability": "توافر"}
    for key, data in APPROVED_KPIS.items():
        term = metric_terms.get(key)
        expected = _numeric_tokens(str(data["before"])) | _numeric_tokens(str(data["after"]))
        if not term or not expected:
            continue
        occurrences = [i for i, line in enumerate(lines, 1) if term in _normalized(line)
                       and expected <= _numeric_tokens(line)]
        if len(occurrences) >= 4:
            findings.append(_review_item("repeated_historical_metric", "تكرر عرض المؤشر التاريخي في عدة مواضع؛ راجع الحاجة إلى التكرار.", metric=key, lines=occurrences[:20], occurrences=len(occurrences)))
    heading = next((i for i, line in enumerate(lines) if _REF_HEADING.fullmatch(_normalized(line).strip(" #*"))), None)
    body_text = full_text
    if references is None and heading is not None:
        end = next((i for i in range(heading+1, len(lines)) if _APPENDIX_HEADING.match(_normalized(lines[i]))), len(lines))
        references = [line.strip() for line in lines[heading+1:end] if line.strip() and (_REF_YEAR.search(line.translate(_DIGITS)) or _REF_URL.search(line) or _REF_DOI.search(line))]
        body_text = "\n".join(lines[:heading])
    if require_reference_section and heading is None and references is None:
        findings.append(_review_item("missing_reference_section", "لم يُرصد عنوان مستقل لقائمة المراجع؛ راجع بنية المستند.", severity="high"))
    ref_report = None
    if references is not None or require_reference_section or min_references:
        ref_report = audit_references(references or [], min_references=min_references,
                                      body_text=body_text, numbered_citations=numbered_citations)
        findings.extend(ref_report["findings"])
    from collections import Counter
    counts = dict(Counter(f["code"] for f in findings))
    return {"findings": findings[:200], "finding_counts": counts, "finding_total": len(findings),
            "findings_truncated": len(findings) > 200, "references": ref_report,
            "review_ready": not any(f["severity"] == "high" for f in findings),
            "human_review_required": True, "evidence_verified": False,
            "repetition_scan_limited": len(lines) > 5000,
            "semantic_repetition_verified": False,
            "compactness_scope": "تشابه لفظي ومؤشرات تحريرية فقط؛ لا حذف تلقائي ولا ضمان لخلو النص من الحشو.",
            "scope": "رصد مؤشرات نصية محلياً؛ لا تحقق خارجي من الأدلة أو المراجع أو صحة الادعاءات."}


# ١٤. تدقيق ملف Word الفعلي؛ يفصل متن المستند عن خلايا الفهرس ويحافظ على الأصل

def audit_research_docx(path: str, *, profile: str = "general", min_references: int | None = None) -> dict[str, Any]:
    """قراءة فقط، دون إرسال المحتوى أو حساب عدد صفحات غير مرئية فعلياً."""
    from docx import Document
    if profile not in ("general", "albaraa"):
        raise ValueError("نوع فحص البحث غير معروف.")
    doc = Document(path)
    paragraphs = [p.text for p in doc.paragraphs]
    text = "\n".join(paragraphs)
    minimum = (8 if profile == "albaraa" else 0) if min_references is None else min_references
    audit = audit_academic_content(text, min_references=minimum,
                                  require_reference_section=(profile == "albaraa" or minimum > 0))
    cells = [c.text for table in doc.tables for row in table.rows for c in row.cells]
    structural = validate_research_document("\n".join(paragraphs + cells), profile=profile)
    headings = [_normalized(p).strip(" :") for p in paragraphs if len(p) <= 100]
    extra = []
    if profile == "albaraa":
        combined = any(re.fullmatch(r"(?:فهرس|قائمة)\s+(?:الجداول والاشكال|الاشكال والجداول)", h) for h in headings)
        for code, alternatives in (("missing_table_index", ("فهرس الجداول", "قائمة الجداول")),
                                   ("missing_figure_index", ("فهرس الاشكال", "قائمة الاشكال"))):
            if not combined and not any(h in alternatives for h in headings):
                extra.append(_review_item(code, "لم يُرصد فهرس مستقل أو مشترك للجداول والأشكال."))
    # نعدّ الأشكال المضمنة فقط، لا نستنتج محتواها أو جودة عرضها.
    audit["findings"].extend(extra)
    audit["finding_total"] += len(extra)
    for f in extra:
        audit["finding_counts"][f["code"]] = audit["finding_counts"].get(f["code"], 0) + 1
    return {"passed": structural["passed"], "checks": structural["checks"],
            "issues": structural["issues"], "audit": audit,
            "paragraph_count": len(paragraphs), "table_count": len(doc.tables),
            "inline_shape_count": len(doc.inline_shapes), "page_count_verified": False,
            "references_verified": False, "ready_for_presentation": False}
