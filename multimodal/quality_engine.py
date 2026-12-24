import os
import re
from typing import Any

from core.config import APPROVED_KPIS, FORBIDDEN_TYPOS_AND_CLICHES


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
    """يربط الحروف العربية (Reshape) دون عكس اتجاهها لمنع الانقلاب في Matplotlib."""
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
        return reshaper.reshape(s)
    except Exception:
        return s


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
        metrics.append({
            "key": key,
            "label": full_labels.get(key, data["label"]),
            "short_label": data["label"],
            "before": data["before"],
            "after": data["after"],
            "improvement_pct": pct_val,
        })

    lines = [
        "عقد الأرقام والمؤشرات الموحد (يُمنع مخالفة هذه الأرقام أو اختراع نسب بديلة في أي فصل):",
    ]
    for m in metrics:
        lines.append(
            f"- {m['label']}: الوضع السابق ({m['before']}) -> الوضع الحالي ({m['after']}) | نسبة التحسن: {m['improvement_pct']}%"
        )

    return {
        "title": title,
        "metrics": metrics,
        "prompt_block": "\n".join(lines),
    }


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

        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        fig.savefig(out_path, dpi=240, bbox_inches="tight", facecolor="#F8FAFC")
        return out_path if os.path.exists(out_path) and os.path.getsize(out_path) > 1000 else ""
    except Exception:
        return ""
    finally:
        if fig is not None:
            plt.close(fig)
        plt.close("all")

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
        ax.set_ylim(0, 114)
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
            format_arabic_plot_text("مؤشرات الأداء ونسبة التحسن (%) — منظومة Albaraa-AI-OS"),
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
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        fig.savefig(out_path, dpi=240, bbox_inches="tight", pad_inches=0.25, facecolor="#F8FAFC")
        return out_path if os.path.exists(out_path) and os.path.getsize(out_path) > 1000 else ""
    except Exception:
        return ""
    finally:
        if fig is not None:
            plt.close(fig)
        plt.close("all")


def detect_truncated_paragraphs(text: str) -> list[str]:
    """يكتشف أي فقرة نصية مبتورة لا تنتهي بعلامة ترقيم ختامية سليمة."""
    if not text:
        return []
    truncated: list[str] = []
    valid_endings = (".", "!", "؟", ":", ")", "»", '"', "'")
    for raw_line in text.splitlines():
        line = raw_line.strip()
        # تجاهل العناوين القصيرة والجداول والرموز
        if len(line) < 45 or line.startswith(("#", "|", "-", "•", "*")):
            continue
        if not line.endswith(valid_endings):
            truncated.append(line)
    return truncated


def auto_repair_text(text: str) -> str:
    """يصحح الأرقام الخاطئة والحروف الدخيلة وعبارات الذكاء الاصطناعي تلقائياً."""
    from multimodal.arabic_nlp import polish_human_style

    repaired = polish_human_style(text, academic_trainee_tone=True)
    for bad, good in FORBIDDEN_TYPOS_AND_CLICHES.items():
        repaired = repaired.replace(bad, good)
    return repaired


def validate_research_document(full_text: str) -> dict[str, Any]:
    """بوابة الفحص النهائي لضمان مطابقة البحث بنسبة 100% قبل التصدير والعرض التقديمي."""
    cleaned_text = auto_repair_text(full_text)
    issues: list[str] = []

    # 1. التحقق من وجود النسب الخمس المعتمدة
    required_numbers = ["180", "12", "93.3%", "68.0%", "96.0%", "41.2%", "10.5%", "89.5%", "72.0%", "98.5%", "36.8%", "85.0%", "99.8%", "17.4%"]
    for num in required_numbers:
        if num not in cleaned_text:
            issues.append(f"نقص المؤشر الرقمي المعتمد: {num}")

    # 2. التحقق من خلو النص من الأرقام الخاطئة (مثل 100.5%)
    if "100.5%" in cleaned_text:
        issues.append("تم رصد الرقم الخاطئ 100.5% بدلاً من 10.5%")

    # 3. التحقق من عدم وجود فقرات مبتورة
    truncated = detect_truncated_paragraphs(cleaned_text)
    if truncated:
        issues.append(f"تم رصد {len(truncated)} فقرة مبتورة النهاية تحتاج لإكمال")

    # 4. التحقق من وجود المكونات الأساسية للبحث
    required_markers = [
        "الإهداء",
        "شكر وتقدير",
        "فهرس المحتويات",
        "ملخص البحث",
        "الفصل الأول",
        "الفصل الثاني",
        "الفصل الثالث",
        "المراجع",
        "الملاحق",
        "1448/07/19هـ",
    ]
    for marker in required_markers:
        if marker not in cleaned_text:
            issues.append(f"قسم أساسي مفقود: {marker}")

    # تقدير عدد الصفحات (بمعدل ~260 كلمة لكل صفحة A4 بخط Traditional Arabic مقاس 14)
    word_count = len(cleaned_text.split())
    estimated_pages = max(1, round(word_count / 260))

    total_checks = len(required_numbers) + len(required_markers) + 2
    passed_checks = max(0, total_checks - len(issues))
    score = round((passed_checks / total_checks) * 100.0, 2)

    return {
        "passed": len(issues) == 0,
        "quality_score": score,
        "word_count": word_count,
        "estimated_pages": estimated_pages,
        "issues": issues,
        "truncated_samples": truncated[:3],
        "cleaned_text": cleaned_text,
    }
