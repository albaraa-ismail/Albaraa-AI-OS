import os
import re
from typing import Any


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
    """يعالج النص العربي للرسوم البيانية بدقة عالية دون مربعات أو تقطع."""
    s = str(text or "").strip()
    if not s or not re.search(r"[\u0600-\u06FF]", s):
        return s
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display

        reshaper = arabic_reshaper.ArabicReshaper(
            configuration={
                "delete_harakat": True,
                "support_ligatures": False,
                "RIAL SIGN": True,
            }
        )
        reshaped = reshaper.reshape(s)
        lig_map = {
            "\uFEF5": "\uFEDF\uFE81", "\uFEF6": "\uFEE0\uFE82",
            "\uFEF7": "\uFEDF\uFE83", "\uFEF8": "\uFEE0\uFE84",
            "\uFEF9": "\uFEDF\uFE87", "\uFEFA": "\uFEE0\uFE88",
            "\uFEFB": "\uFEDF\uFE8D", "\uFEFC": "\uFEE0\uFE8E",
        }
        for k, v in lig_map.items():
            reshaped = reshaped.replace(k, v)
        return get_display(reshaped)
    except Exception:
        return s


def build_unified_contract(title: str = "", msg: str = "") -> dict[str, Any]:
    """يبني عقد الأرقام والمؤشرات الموحد لمنع أي تضارب بين الفصول والجداول والرسوم البيانية."""
    metrics = [
        {
            "label": "سرعة إنجاز المهام البحثية والمكتبية",
            "before": "180 دقيقة",
            "after": "12 دقيقة",
            "improvement_pct": 93.3,
        },
        {
            "label": "دقة الهيكلة والالتزام بالمعايير",
            "before": "68.0%",
            "after": "96.0%",
            "improvement_pct": 41.2,
        },
        {
            "label": "تقليل الجهد اليدوي والتنسيق المتكرر",
            "before": "100% يدوي",
            "after": "10.5% إشراف",
            "improvement_pct": 89.5,
        },
        {
            "label": "موثوقية التوثيق وسلامة المراجع",
            "before": "72.0%",
            "after": "98.5%",
            "improvement_pct": 36.8,
        },
        {
            "label": "استمرارية الخدمة وتوافر النظام",
            "before": "85.0%",
            "after": "99.8%",
            "improvement_pct": 17.4,
        },
    ]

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

        plt.tight_layout()
        plt.savefig(out_path, dpi=180, bbox_inches="tight", facecolor="#F8FAFC")
        return out_path if os.path.exists(out_path) else ""
    except Exception:
        return ""
    finally:
        if fig is not None:
            plt.close(fig)
        plt.close("all")
