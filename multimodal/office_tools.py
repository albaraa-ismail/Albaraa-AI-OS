import gc
import json
import os
import re
import uuid
from typing import Any

import pendulum
from hijridate import Gregorian

from core.config import RENDER_URL
from core.core_ai import SESSION, ai_ask, ai_ask_json, ai_generate_image, sb, send_msg
from core.event_bus import BUS
from multimodal.pro_capabilities import send_file

MIME = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


def _ar_text(text: Any, max_len: int = 0) -> str:
    import arabic_reshaper
    from bidi.algorithm import get_display

    s = str(text or "").strip()
    if max_len > 0:
        s = s[:max_len]
    return get_display(arabic_reshaper.reshape(s))


def today_dates() -> str:
    now = pendulum.now("Asia/Riyadh")
    h = Gregorian(now.year, now.month, now.day).to_hijri()
    return f"{h.day}/{h.month}/{h.year}هـ - {now.format('YYYY/MM/DD')}م"


def _clean_title(msg: str) -> str:
    t = ai_ask(
        msg,
        "حول الطلب إلى عنوان تقرير مؤسسي فخم من 3 إلى 7 كلمات بدون أفعال أمر. العنوان فقط:",
        mode="fast",
    ).replace('"', "").strip()[:65]
    if "تعذر" in t or len(t) < 4:
        t = re.sub(
            r"\b(?:عطني|أعطني|اعطني|صمم|اكتب|سوي|اعمل|أريد|ابي|أبي|لوحة تحكم|عرض|بوربوينت|بحث|تقرير)\b",
            "",
            msg,
        ).strip()[:55]
    return t or "تقرير الأداء والتحليل الاستراتيجي"


def _detect_font(msg: str) -> str:
    low = msg.lower()
    for keys, font in [
        (("cairo", "كايرو"), "Cairo"),
        (("tajawal", "تجول"), "Tajawal"),
        (("amiri", "أميري"), "Amiri"),
        (("بحث", "علمي", "أكاديمي", "دراسة"), "Traditional Arabic"),
    ]:
        if any(k in low for k in keys):
            return font
    return "Cairo"


def _extract_and_fetch_logos(msg: str, max_logos: int = 2) -> list[str]:
    from multimodal.media_maker import fetch_dynamic_logo

    entities_data = ai_ask_json(
        f"النص: {msg}\n"
        'استخرج أسماء الجهات الرسمية أو الشركات أو الجامعات أو التقنيات الشهيرة المذكورة في النص والتي لها شعارات رسمية. أرجع JSON فقط: {"entities": ["اسم الجهة 1", "اسم الجهة 2"]}. إذا لم يوجد أرجع قائمة فارغة.',
        "محلل كيانات.",
        mode="fast",
    )
    entities = entities_data.get("entities", []) if isinstance(entities_data, dict) else []
    logos = []
    for ent in entities[:max_logos]:
        path = fetch_dynamic_logo(str(ent))
        if path and os.path.exists(path):
            logos.append(path)
    return logos
def _fetch_real_academic_refs(topic: str, limit: int = 5) -> str:
    refs = []
    en_topic = ai_ask(topic, "Translate to 3-4 English academic search keywords only:", mode="fast").strip()
    en_topic = re.sub(r"[^a-zA-Z0-9\s]", "", en_topic).strip() or "Multi-Agent Artificial Intelligence"

    try:
        import arxiv

        client = arxiv.Client()
        search = arxiv.Search(query=en_topic, max_results=3, sort_by=arxiv.SortCriterion.Relevance)
        for r in client.results(search):
            authors = ", ".join([a.name for a in r.authors[:3]])
            year = r.published.year if r.published else 2025
            refs.append(f"{authors} ({year}). {r.title}. arXiv preprint {r.get_short_id()}.")
    except Exception:
        pass

    if len(refs) < limit:
        try:
            from semanticscholar import SemanticScholar

            sch = SemanticScholar(timeout=8)
            results = sch.search_paper(en_topic, limit=limit - len(refs))
            for item in results:
                if item.title and item.year:
                    auths = ", ".join([a.name for a in (item.authors or [])[:3]]) or "Research Team"
                    venue = item.venue or "International Journal of AI"
                    refs.append(f"{auths} ({item.year}). {item.title}. {venue}.")
        except Exception:
            pass

    return "\n".join(refs)


def _fetch_visual(query: str, out_path: str) -> str:
    from multimodal.media_maker import fetch_topic_illustration

    try:
        ai_img = ai_generate_image(
            f"Professional executive corporate 3D isometric illustration, clean modern minimalist design, no text: {query}"
        )
        if ai_img and len(ai_img) > 5000:
            with open(out_path, "wb") as f:
                f.write(ai_img)
            return out_path
    except Exception:
        pass

    en_q = ai_ask(query, "2 simple English keywords for technical diagram search. Keywords only:", mode="fast").strip()
    clean_words = re.sub(r"[^a-zA-Z0-9\s]", "", en_q).strip() or "artificial intelligence architecture"
    real_pic = fetch_topic_illustration(clean_words)
    if real_pic and os.path.exists(real_pic):
        return real_pic

    return ""


def _make_word_chart(title: str, labels: list[str], values: list[float], out_path: str) -> str:
    if not labels or not values:
        return ""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial"]
        fig, ax = plt.subplots(figsize=(7.8, 3.4), dpi=150)
        colors = ["#0B192C", "#1E3E62", "#D97706", "#059669", "#2563EB", "#7C3AED"]
        clean_labels = [_ar_text(l, 20) for l in labels[:6]]
        clean_vals = [float(v) for v in values[: len(clean_labels)]]

        bars = ax.bar(clean_labels, clean_vals, color=colors[: len(clean_vals)], width=0.45)
        ax.set_title(_ar_text(title), fontsize=12, fontweight="bold", color="#0B192C", pad=14)
        ax.grid(axis="y", linestyle="--", alpha=0.35)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        max_v = max(clean_vals) if clean_vals else 100
        ax.set_ylim(0, max_v * 1.18)

        for b in bars:
            h = b.get_height()
            ax.text(
                b.get_x() + b.get_width() / 2,
                h + (max_v * 0.03),
                f"{h:g}",
                ha="center",
                va="bottom",
                fontsize=9.5,
                fontweight="bold",
                color="#0F172A",
            )
        plt.tight_layout()
        plt.savefig(out_path)
        plt.close(fig)
        plt.close("all")
        return out_path if os.path.exists(out_path) else ""
    except Exception:
        return ""


def _drop(*paths: str) -> None:
    for p in paths:
        if p and os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                pass


def make_kpi(cid: str) -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.sheet_view.rightToLeft = True
    ws.append(["المعرف", "الدور", "الوحدة", "زمن الاستجابة (ث)", "الوقت الموفر (د)", "مؤشر الجودة %", "نوع المخرج"])
    for i in sb("GET", "telemetry_kpis", q="?order=id.desc&limit=50") or []:
        if isinstance(i, dict):
            ws.append(
                [
                    i.get("id"),
                    i.get("user_role"),
                    i.get("unit_used"),
                    i.get("response_time_sec"),
                    i.get("time_saved_min"),
                    i.get("user_growth_score"),
                    i.get("deliverable_type"),
                ]
            )
    path = f"/tmp/KPI_{uuid.uuid4().hex[:6]}.xlsx"
    wb.save(path)
    send_file(cid, path, "Performance_Report.xlsx", MIME["xlsx"], f"📊 تقرير قياس الأداء والتطور ({today_dates()})")
    BUS.publish("office.kpi_exported", {"cid": cid})
    _drop(path)
    del wb
    gc.collect()
def _build_word_doc(
    cid: str,
    title: str,
    subtitle: str,
    sections: list[tuple[str, str]],
    font_name: str,
    caption: str,
    event: str,
    with_cover: bool = True,
    chart_data: dict[str, Any] | None = None,
    table_rows: list[list[str]] | None = None,
    logos: list[str] | None = None,
) -> None:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement, parse_xml
    from docx.oxml.ns import nsdecls
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    doc.styles["Normal"].font.name = font_name
    doc.styles["Normal"].font.size = Pt(12.5)

    def _add(
        target: Any,
        text: str,
        size: float,
        bold: bool,
        rgb: tuple[int, int, int],
        sb_pt: float = 4,
        sa_pt: float = 4,
        align=WD_ALIGN_PARAGRAPH.RIGHT,
    ) -> None:
        p = target.add_paragraph() if hasattr(target, "add_paragraph") else target
        p.alignment = align
        p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
        p.paragraph_format.space_before = Pt(sb_pt)
        p.paragraph_format.space_after = Pt(sa_pt)
        run = p.add_run(text)
        run.font.name = font_name
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = RGBColor(*rgb)

    if logos:
        p_logo = doc.add_paragraph()
        p_logo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for lp in logos:
            try:
                run_l = p_logo.add_run()
                run_l.add_picture(lp, height=Inches(0.85))
                p_logo.add_run("      ")
            except Exception:
                pass

    cover, mid_img, chart_img = "", "", ""
    if with_cover:
        tbl_cov = doc.add_table(rows=1, cols=1)
        tbl_cov.alignment = WD_TABLE_ALIGNMENT.CENTER
        c0 = tbl_cov.cell(0, 0)
        c0._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="0B192C"/>'))
        _add(next(iter(c0.paragraphs)), title, 22, True, (255, 209, 102), 10, 6, align=WD_ALIGN_PARAGRAPH.CENTER)
        _add(c0, f"{subtitle}  |  {today_dates()}", 12, False, (255, 255, 255), 2, 10, align=WD_ALIGN_PARAGRAPH.CENTER)

        cover = _fetch_visual(title, f"/tmp/cov_{uuid.uuid4().hex[:6]}.jpg")
        if cover:
            p_img = doc.add_paragraph()
            p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_img.add_run().add_picture(cover, width=Inches(5.6))

    if len(sections) > 1:
        doc.add_paragraph()
        tbl_idx = doc.add_table(rows=len(sections) + 1, cols=2)
        tbl_idx.style = "Table Grid"
        for ci, h in enumerate(("المحور / الفصل", "الرقم")):
            tbl_idx.cell(0, ci)._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="0B192C"/>'))
            _add(next(iter(tbl_idx.cell(0, ci).paragraphs)), h, 12, True, (255, 209, 102), 2, 2)
        for i, (st, _) in enumerate(sections, 1):
            bg = "F8FAFC" if i % 2 == 0 else "FFFFFF"
            for ci, val in enumerate((st, f"0{i}")):
                tbl_idx.cell(i, ci)._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{bg}"/>'))
                _add(
                    next(iter(tbl_idx.cell(i, ci).paragraphs)),
                    val,
                    12,
                    True,
                    (15, 23, 42) if ci == 0 else (30, 62, 98),
                    2,
                    2,
                )
        doc.add_page_break()

    for idx, (sec_title, body) in enumerate(sections, 1):
        _add(doc, f"{idx}. {sec_title}", 16, True, (11, 25, 44), 14, 6)
        for line in body.split("\n"):
            cl = line.strip().replace("**", "")
            if not cl:
                continue
            is_h = cl.startswith(("#", "أولاً", "ثانياً", "ثالثاً", "رابعاً", "خامساً", "1.", "2.", "3.", "4."))
            txt = f"▪  {re.sub(r'^[\-\*\•\▪\s]+', '', cl)}" if cl.startswith(("-", "*", "•", "▪")) else cl.lstrip("# ")
            _add(doc, txt, 14 if is_h else 12.5, is_h, (30, 62, 98) if is_h else (30, 41, 59), 6 if is_h else 2, 4)

        if idx == 2:
            mid_img = _fetch_visual(sec_title, f"/tmp/mid_{uuid.uuid4().hex[:6]}.jpg")
            if mid_img:
                pm = doc.add_paragraph()
                pm.alignment = WD_ALIGN_PARAGRAPH.CENTER
                pm.add_run().add_picture(mid_img, width=Inches(5.2))

        target_chart_idx = 4 if len(sections) >= 4 else min(3, len(sections))
        if idx == target_chart_idx:
            if chart_data:
                chart_img = _make_word_chart(
                    chart_data.get("title", title),
                    chart_data.get("labels", []),
                    chart_data.get("values", []),
                    f"/tmp/wch_{uuid.uuid4().hex[:6]}.png",
                )
                if chart_img:
                    pc = doc.add_paragraph()
                    pc.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    pc.add_run().add_picture(chart_img, width=Inches(5.8))

            if table_rows and len(table_rows) > 1 and isinstance(table_rows, list) and isinstance(table_rows, list):
                _add(doc, "📊 جدول المؤشرات والمقارنات التنفيذية", 15, True, (11, 25, 44), 12, 6)
                num_cols = max(len(table_rows), 1)
                tbl_d = doc.add_table(rows=len(table_rows), cols=num_cols)
                tbl_d.style = "Table Grid"
                for ri, row_vals in enumerate(table_rows):
                    bg = "0B192C" if ri == 0 else ("F8FAFC" if ri % 2 == 0 else "FFFFFF")
                    fg = (255, 209, 102) if ri == 0 else (15, 23, 42)
                    for ci in range(num_cols):
                        val = row_vals[ci] if ci < len(row_vals) else ""
                        cell = tbl_d.cell(ri, ci)
                        cell._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{bg}"/>'))
                        _add(next(iter(cell.paragraphs)), str(val), 11.5, ri == 0 or ci == 0, fg, 2, 2)

    fname = re.sub(r"[^\w\s-]", "", title).strip().replace(" ", "_") or "Document"
    path = f"/tmp/{fname}_{uuid.uuid4().hex[:6]}.docx"
    doc.save(path)
    send_file(cid, path, f"{fname}.docx", MIME["docx"], caption)
    BUS.publish(event, {"cid": cid, "title": title})
    _drop(path, cover, mid_img, chart_img)
    del doc
    gc.collect()


def make_word(cid: str, msg: str) -> None:
    is_ac = any(k in msg for k in ("بحث", "علمي", "أكاديمي", "اكاديمي", "دراسة", "مراجع"))
    send_msg(cid, "📄 جاري جلب الشعارات الحقيقية وإعداد الوثيقة الأكاديمية والرسوم البيانية...")
    title = _clean_title(msg)
    logos = _extract_and_fetch_logos(msg)

    if is_ac:
        heads = [
            "الملخص التنفيذي ومشكلة البحث",
            "الإطار النظري والدراسات السابقة",
            "منهجية البحث والبنية التقنية",
            "النتائج التجريبية والمناقشة",
            "الخاتمة والتوصيات والمراجع",
        ]
        real_refs = _fetch_real_academic_refs(title)
    else:
        out = ai_ask(msg, "ضع 5 محاور استراتيجية لتغطية الموضوع. كل محور في سطر بدون مقدمات:", mode="office")
        heads = [re.sub(r"^[\-\*\#\d\.\s]+", "", s).strip() for s in out.split("\n") if len(s.strip()) > 3][:5] or [
            "الإطار العام",
            "التحليل الاستراتيجي",
            "آلية التنفيذ",
            "مؤشرات القياس",
            "التوصيات",
        ]
        real_refs = ""

    sections = []
    rolling_context = ""
    for idx, h in enumerate(heads, 1):
        if is_ac:
            extra_refs = f"\nاعتمد على هذه المراجع العلمية الحقيقية في التوثيق بنظام APA:\n{real_refs}" if (idx in (2, 5) and real_refs) else ""
            sys_p = (
                f"أنت باحث أكاديمي محترف. اكتب محتوى الفصل رقم ({idx}: {h}) فقط من البحث العلمي.\n"
                "قواعد صارمة:\n"
                "1. يُمنع منعاً باتاً كتابة صفحة غلاف أو إهداء أو فهرس أو تكرار مقدمة البحث.\n"
                "2. ادخل في صلب محتوى هذا الفصل مباشرة بأسلوب علمي رصين ومفصل.\n"
                f"3. ما تم تغطيته في الفصول السابقة (لا تكرره): {rolling_context[:600]}{extra_refs}"
            )
        else:
            sys_p = (
                f"اكتب محتوى المحور رقم ({idx}: {h}) فقط بأسلوب تنفيذي احترافي في نقاط منظمة تبدأ بـ (▪).\n"
                f"لا تكرر ما ورد سابقاً: {rolling_context[:500]}"
            )

        body = ai_ask(f"عنوان البحث/التقرير: {title}\nالفصل المطلوب الآن: {h}\nتفاصيل الطلب: {msg}", sys_p, mode="office")
        sections.append((h, body))
        rolling_context += f" | {h}: {body[:150]}"

    vis_prompt = (
        f"بناءً على موضوع ({title}) وتفاصيله ({msg})، أنشئ بيانات تقييمية أو مقارنة واقعية ومنطقية خاصة بهذا الموضوع تحديداً (تجنب الكلمات العامة مثل بند 1).\n"
        'أرجع JSON فقط: {"chart_title": "عنوان الرسم البياني", "labels": ["معيار 1", "معيار 2", "معيار 3", "معيار 4"], "values":, "table": [["المعيار / المؤشر", "الوضع الحالي", "المستهدف", "نسبة التحسن"], ["...", "...", "...", "..."]]}'
    )
    vis = ai_ask_json(vis_prompt, "محلل بيانات خبير.", mode="office") or {}
    chart_d = {"title": vis.get("chart_title", title), "labels": vis.get("labels", []), "values": vis.get("values", [])}

    _build_word_doc(
        cid,
        title,
        "دراسة علمية محكمة" if is_ac else "تقرير تحليلي وتنفيذي",
        sections,
        _detect_font(msg),
        f"📄 تم إصدار الوثيقة المدعومة بالشعارات الحقيقية والرسوم البيانية: *{title}*",
        "office.word_exported",
        with_cover=True,
        chart_data=chart_d,
        table_rows=vis.get("table"),
        logos=logos,
    )
def make_excel(cid: str, msg: str) -> None:
    import matplotlib
    import openpyxl
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial"]
    _ar = lambda txt: _ar_text(txt)
    send_msg(cid, "📊 جاري إعداد ملف الإكسل ولوحة المؤشرات والرسوم البيانية...")
    logos = _extract_and_fetch_logos(msg, max_logos=1)

    prompt = (
        "أنت محلل بيانات وخبير تصميم لوحات قيادة Excel. أنشئ 3 أقسام مفصولة بسطر === فقط:\n"
        "1: عنوان رسمي للتقرير (3 إلى 6 كلمات بدون أفعال أمر).\n"
        "2: جدول بيانات من 9 صفوف (صف عناوين + 8 صفوف بيانات واقعية تخص موضوع الطلب) بـ 6 أعمدة مفصولة بـ | فقط:\n"
        "البند أو العنصر | التصنيف | القسم أو النطاق | المحقق الفعلي (رقم 75-115) | المستهدف (رقم 85-100) | الإجراء التطويري\n"
        "3: ملخص تنفيذي من 3 توصيات استراتيجية بدون رموز نجمية.\n"
        "التزم بالفصل بـ === بدون مقدمات."
    )
    res = ai_ask(msg, prompt, mode="office")
    p1, p2, p3 = ([p.strip() for p in res.split("===") if p.strip()] + ["", "", ""])[:3]
    title = p1.replace('"', "").strip()[:55] if (p1 and len(p1) < 85 and "|" not in p1) else "تقرير تقييم الأداء والكفاءة"
    summary = p3 or "1. تعزيز برامج التطوير للوحدات دون المستهدف.\n2. ربط المؤشرات الفصلية بالإنجاز الفعلي.\n3. تعميم أفضل الممارسات التشغيلية."

    wb = openpyxl.Workbook()
    ws_dash = wb.active
    ws_dash.title = "لوحة القيادة"
    ws_dash.sheet_view.rightToLeft = True
    ws_dash.sheet_view.showGridLines = False
    ws_data = wb.create_sheet("سجل البيانات والتحليل")
    ws_data.sheet_view.rightToLeft = True

    _fill = lambda hx: PatternFill(start_color=hx, end_color=hx, fill_type="solid")
    f_navy, f_slate, f_white, f_zebra = _fill("0B192C"), _fill("1E3E62"), _fill("FFFFFF"), _fill("F8FAFC")
    f_green, f_blue, f_amber = _fill("DCFCE7"), _fill("DBEAFE"), _fill("FEF3C7")
    s_thin = Side(style="thin", color="CBD5E1")
    brd = Border(left=s_thin, right=s_thin, top=s_thin, bottom=s_thin)
    aln_c = Alignment(horizontal="center", vertical="center", wrap_text=True)
    aln_r = Alignment(horizontal="right", vertical="center", wrap_text=True)

    parsed = []
    for l in (p2 if "|" in p2 else res).split("\n"):
        if "|" in l and not set(l.replace("|", "").strip()).issubset({"-", ":", " "}):
            vals = []
            for x in l.split("|"):
                v = x.strip().replace("**", "")
                if v and len(vals) < 6:
                    try:
                        v = float(v) if "." in v else int(v)
                    except ValueError:
                        pass
                    vals.append(v)
            if len(vals) >= 5:
                parsed.append(vals)

    if len(parsed) < 2:
        parsed = [
            ["البند", "التصنيف", "الإدارة", "المحقق", "المستهدف", "الإجراء"],
            ["معالجة اللغات الطبيعية", "ذكاء اصطناعي", "النواة", 96, 90, "توسيع النطاق"],
            ["أتمتة العمليات", "وكلاء", "التشغيل", 92, 95, "تحسين الاستجابة"],
            ["أمن البيانات", "حوكمة", "الحماية", 99, 95, "اعتماد المعيار"],
        ]

    headers = [
        "الرقم المرجعي",
        "الاسم / البند",
        "التصنيف / المسمى",
        "القسم / الإدارة",
        "المحقق الفعلي",
        "المستهدف",
        "الإنجاز %",
        "الفارق",
        "التقييم المعتمد",
        "خطة التطوير",
    ]
    ws_data.row_dimensions[1].height = 32
    for c_i, h in enumerate(headers, 1):
        c = ws_data.cell(1, c_i, h)
        c.fill, c.font, c.alignment, c.border = f_navy, Font(color="FFD166", size=11, bold=True), aln_c, brd

    rows = parsed[1:]
    last_r = len(rows) + 1
    chart_labels, chart_act, chart_tgt, sum_pct, pass_cnt = [], [], [], 0.0, 0

    for idx, r in enumerate(rows, 2):
        ws_data.row_dimensions[idx].height = 26
        nm, role_t, dp, raw_ac, raw_tg, act_plan = (r + ["بند", "عام", "العمليات", 88, 90, "متابعة دورية"])[:6]
        ac = raw_ac if isinstance(raw_ac, (int, float)) else 88
        tg = raw_tg if isinstance(raw_tg, (int, float)) else 90
        pct = round((ac / max(tg, 1)) * 100, 1)
        sum_pct += pct
        pass_cnt += int(pct >= 85)
        eval_txt = "متفوق 🌟" if pct >= 100 else ("جيد جداً ✅" if pct >= 85 else "يحتاج تطوير ⚠️")
        if len(chart_labels) < 7:
            chart_labels.append(_ar_text(nm, 15))
            chart_act.append(ac)
            chart_tgt.append(tg)

        entries = [
            f"REF-{100+idx}",
            nm,
            role_t,
            dp,
            ac,
            tg,
            f'=ROUND((E{idx}/MAX(F{idx},1))*100,1)&"%"',
            f"=ROUND(E{idx}-F{idx},1)",
            eval_txt,
            act_plan,
        ]
        for c_i, val in enumerate(entries, 1):
            c = ws_data.cell(idx, c_i, val)
            c.border = brd
            c.font = Font(color="0F172A", size=11, bold=(c_i in (1, 2, 7, 9)))
            c.alignment = aln_c if c_i in (1, 5, 6, 7, 8, 9) else aln_r
            if idx % 2 == 0:
                c.fill = f_zebra
            if c_i == 9:
                c.fill = f_green if pct >= 100 else (f_blue if pct >= 85 else f_amber)

    cnt = max(len(rows), 1)
    avg_pct = round(sum_pct / cnt, 1)
    tot_r = last_r + 1
    ws_data.row_dimensions[tot_r].height = 30
    tots = [
        "الإجمالي",
        f"{cnt} سجل",
        "كافة الفئات",
        "جميع الإدارات",
        f"=SUM(E2:E{last_r})",
        f"=SUM(F2:F{last_r})",
        f"{avg_pct}%",
        f"=SUM(H2:H{last_r})",
        f"{pass_cnt} محقق",
        "المؤشر العام",
    ]
    for c_i, val in enumerate(tots, 1):
        c = ws_data.cell(tot_r, c_i, val)
        c.fill, c.font, c.alignment, c.border = f_slate, Font(color="FFFFFF", size=11, bold=True), aln_c, brd

    for c_i in range(1, 11):
        ws_data.column_dimensions[get_column_letter(c_i)].width = 25 if c_i in (2, 10) else (19 if c_i in (3, 4, 9) else 15)
    for c in range(1, 14):
        ws_dash.column_dimensions[get_column_letter(c)].width = 14

    ws_dash.merge_cells("B2:M3")
    ws_dash["B2"] = f"لوحة القيادة التنفيذية: {title}"
    ws_dash["B2"].fill, ws_dash["B2"].font, ws_dash["B2"].alignment = f_navy, Font(color="FFD166", size=18, bold=True), aln_c
    ws_dash.merge_cells("B4:M4")
    ws_dash["B4"] = f"تاريخ الإصدار: {today_dates()}  |  بطاقة الأداء المتوازن والمؤشرات التشغيلية"
    ws_dash["B4"].fill, ws_dash["B4"].font, ws_dash["B4"].alignment = f_slate, Font(color="FFFFFF", size=11), aln_c

    if logos:
        try:
            xl_logo = XLImage(logos)
            xl_logo.width, xl_logo.height = 75, 55
            ws_dash.add_image(xl_logo, "B2")
        except Exception:
            pass

    cards = [
        ("B", "D", "إجمالي الأداء المحقق", f"=SUM('سجل البيانات والتحليل'!E2:E{last_r})", "1E3A8A"),
        ("E", "G", "متوسط نسبة الإنجاز", f"{avg_pct}%", "0F766E"),
        ("H", "J", "الفارق عن المستهدف", f"=SUM('سجل البيانات والتحليل'!H2:H{last_r})", "B45309"),
        ("K", "M", "نسبة المحققين للمعيار", f"{round((pass_cnt/cnt)*100)}%", "4338CA"),
    ]
    ws_dash.row_dimensions.height, ws_dash.row_dimensions.height = 26, 40
    for cs, ce, tk, fk, hx in cards:
        ws_dash.merge_cells(f"{cs}6:{ce}6")
        ws_dash.merge_cells(f"{cs}7:{ce}7")
        ws_dash[f"{cs}6"].value, ws_dash[f"{cs}6"].fill, ws_dash[f"{cs}6"].font, ws_dash[f"{cs}6"].alignment = (
            tk,
            _fill(hx),
            Font(color="FFFFFF", size=11, bold=True),
            aln_c,
        )
        ws_dash[f"{cs}7"].value, ws_dash[f"{cs}7"].fill, ws_dash[f"{cs}7"].font, ws_dash[f"{cs}7"].alignment, ws_dash[f"{cs}7"].border = (
            fk,
            f_white,
            Font(color=hx, size=18, bold=True),
            aln_c,
            brd,
        )

    for r_idx in range(9, 27):
        ws_dash.row_dimensions[r_idx].height = 20

    chart_img = f"/tmp/dash_chart_{uuid.uuid4().hex[:6]}.png"
    try:
        if chart_labels:
            fig, ax = plt.subplots(figsize=(9, 3.6), dpi=140)
            x_pos = range(len(chart_labels))
            ax.bar([i - 0.18 for i in x_pos], chart_act, width=0.35, label=_ar("المحقق الفعلي"), color="#1E3A8A")
            ax.bar([i + 0.18 for i in x_pos], chart_tgt, width=0.35, label=_ar("المستهدف"), color="#F59E0B")
            ax.set_xticks(list(x_pos))
            ax.set_xticklabels(chart_labels)
            ax.legend()
            ax.grid(axis="y", linestyle="--", alpha=0.4)
            plt.tight_layout()
            plt.savefig(chart_img)
            plt.close(fig)
            plt.close("all")
        if os.path.exists(chart_img):
            img_xl = XLImage(chart_img)
            img_xl.width, img_xl.height = 820, 330
            ws_dash.add_image(img_xl, "B9")
    except Exception as exc:
        print("Chart Img Err:", exc, flush=True)

    ws_dash.merge_cells("B27:M27")
    ws_dash["B27"] = "💡 القراءة التحليلية والتوصيات التنفيذية"
    ws_dash["B27"].fill, ws_dash["B27"].font, ws_dash["B27"].alignment = f_navy, Font(color="FFD166", size=12, bold=True), aln_r
    ws_dash.row_dimensions.height = 28
    ws_dash.merge_cells("B28:M33")
    ws_dash["B28"] = summary.replace("**", "").replace("###", "").replace("##", "").strip()
    ws_dash["B28"].fill, ws_dash["B28"].font, ws_dash["B28"].border = f_white, Font(color="1E293B", size=11), brd
    ws_dash["B28"].alignment = Alignment(horizontal="right", vertical="top", wrap_text=True)

        safe_fname = re.sub(r"[^\w\s-]", "", title).strip().replace(" ", "_") or "Dashboard"
    path = f"/tmp/{safe_fname}_{uuid.uuid4().hex[:6]}.xlsx"
    wb.save(path)
    send_file(
        cid,
        path,
        f"{safe_fname}.xlsx",
        MIME["xlsx"],
        f"📊 تم إعداد لوحة القيادة: *{title}*\n✨ تشمل: الشعارات الرسمية + بطاقات المؤشرات + سجل البيانات وخطة التطوير.",
    )
    BUS.publish("office.excel_exported", {"cid": cid, "title": title})
    if os.path.exists(chart_img):
        send_file(cid, chart_img, "Performance_Chart.png", "image/png", f"📈 الرسم البياني لمؤشرات: *{title}*")
    _drop(path, chart_img)
    del wb
    gc.collect()

def _inject_slide_animation(slide) -> None:
    from lxml import etree

    try:
        ns_p = "http://openxmlformats.org"
        trans_xml = f'<p:transition xmlns:p="{ns_p}" spd="med"><p:fade/></p:transition>'
        slide._element.append(etree.fromstring(trans_xml))
    except Exception:
        pass


def make_pptx(cid: str, msg: str) -> None:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt

    font_name = _detect_font(msg)
    send_msg(cid, "📽️ جاري جلب الشعارات الحقيقية وتصميم العرض التقديمي المتحرك بالصور والرسوم...")
    title = _clean_title(msg)
    logos = _extract_and_fetch_logos(msg)

    prompt = (
        f"أنشئ محتوى عرض تقديمي احترافي ومفصل حول: {msg}\n"
        "اجعل النقاط غنية بالمعلومات التقنية والتنفيذية الدقيقة وتجنب العبارات الإنشائية العامة.\n"
        'JSON فقط: {"subtitle": "وصف تنفيذي مختصر", "chart": {"title": "مؤشرات الأداء", "labels": ["معيار 1", "معيار 2", "معيار 3", "معيار 4"], "values": [88, 94, 82, 96]}, "slides": [{"heading": "عنوان الشريحة", "points": ["نقطة تفصيلية 1", "نقطة تفصيلية 2", "نقطة تفصيلية 3", "نقطة تفصيلية 4"]}]} (7 شرائح بالعربية الفصحى).'
    )
    data = ai_ask_json(prompt, "مصمم عروض تنفيذية وأكاديمية عالمية.", mode="office") or {
        "subtitle": "عرض تحليلي واستراتيجي شامل",
        "slides": [{"heading": "نظرة عامة", "points": ["تحديد الأهداف الاستراتيجية", "تحليل البنية المعمارية", "رفع كفاءة الأداء"]}],
    }

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]
    NAVY, SLATE, GOLD, WHITE, LIGHT, DARK = (
        RGBColor(11, 25, 44),
        RGBColor(30, 62, 98),
        RGBColor(255, 209, 102),
        RGBColor(255, 255, 255),
        RGBColor(248, 250, 252),
        RGBColor(15, 23, 42),
    )

    def _p(tf, txt, sz, clr, bold=False, align=PP_ALIGN.RIGHT, sp=0, first=False):
        p = next(iter(tf.paragraphs)) if first else tf.add_paragraph()
        p.text, p.alignment, p.font.name, p.font.size, p.font.bold, p.font.color.rgb = (
            txt,
            align,
            font_name,
            Pt(sz),
            bold,
            clr,
        )
        if sp:
            p.space_before = Pt(sp)

    s0 = prs.slides.add_slide(blank)
    _inject_slide_animation(s0)
    s0.background.fill.solid()
    s0.background.fill.fore_color.rgb = NAVY
    bar = s0.shapes.add_shape(1, 0, Inches(6.8), Inches(13.333), Inches(0.2))
    bar.fill.solid()
    bar.fill.fore_color.rgb = GOLD
    bar.line.fill.background()

    logo_x = Inches(11.2)
    for lp in logos:
        try:
            s0.shapes.add_picture(lp, logo_x, Inches(0.5), height=Inches(1.1))
            logo_x -= Inches(1.8)
        except Exception:
            pass

    tf0 = s0.shapes.add_textbox(Inches(1), Inches(2.2), Inches(11.333), Inches(2.5)).text_frame
    tf0.word_wrap = True
    _p(tf0, title, 38, GOLD, True, first=True)
    _p(tf0, data.get("subtitle", ""), 20, WHITE, sp=14)
    _p(tf0, f"تاريخ الإصدار: {today_dates()}", 14, RGBColor(148, 163, 184), sp=28)

    temp_imgs = []
    slide_img = _fetch_visual(title, f"/tmp/ppt_cover_{uuid.uuid4().hex[:6]}.jpg")
    if slide_img:
        temp_imgs.append(slide_img)
        try:
            s0.shapes.add_picture(slide_img, Inches(0.8), Inches(4.3), width=Inches(3.6))
        except Exception:
            pass

    ppt_chart_path = ""
    c_info = data.get("chart", {})
    if isinstance(c_info, dict) and c_info.get("labels") and c_info.get("values"):
        ppt_chart_path = _make_word_chart(
            c_info.get("title", title),
            c_info["labels"],
            c_info["values"],
            f"/tmp/ppt_ch_{uuid.uuid4().hex[:6]}.png",
        )
        if ppt_chart_path:
            temp_imgs.append(ppt_chart_path)

    slides_list = data.get("slides", [])[:8]
    for idx, sl in enumerate(slides_list, 1):
        s = prs.slides.add_slide(blank)
        _inject_slide_animation(s)
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = LIGHT
        for y_pos, h_sz, clr in ((0, 1.2, NAVY), (1.2, 0.08, GOLD)):
            sh = s.shapes.add_shape(1, 0, Inches(y_pos), Inches(13.333), Inches(h_sz))
            sh.fill.solid()
            sh.fill.fore_color.rgb = clr
            sh.line.fill.background()

        if logos:
            try:
                s.shapes.add_picture(logos[0], Inches(0.5), Inches(0.18), height=Inches(0.8))
            except Exception:
                pass

        htf = s.shapes.add_textbox(Inches(1.8), Inches(0.25), Inches(10.7), Inches(0.7)).text_frame
        _p(htf, f"{idx}. {sl.get('heading', '')}", 26, GOLD, True, first=True)

        has_pic = False
        if idx == max(2, len(slides_list) - 1) and ppt_chart_path:
            try:
                s.shapes.add_picture(ppt_chart_path, Inches(0.6), Inches(1.9), width=Inches(5.2))
                has_pic = True
            except Exception:
                pass
        elif idx in (1, 3, 5):
            s_pic = _fetch_visual(sl.get("heading", title), f"/tmp/ppt_s{idx}_{uuid.uuid4().hex[:6]}.jpg")
            if s_pic:
                temp_imgs.append(s_pic)
                try:
                    s.shapes.add_picture(s_pic, Inches(0.7), Inches(1.8), width=Inches(4.5))
                    has_pic = True
                except Exception:
                    pass

        box_x, box_w = (Inches(6.0), Inches(6.6)) if (has_pic and ppt_chart_path and idx == max(2, len(slides_list) - 1)) else (
            (Inches(5.4), Inches(7.1)) if has_pic else (Inches(1.0), Inches(11.3))
        )
        btf = s.shapes.add_textbox(box_x, Inches(1.8), box_w, Inches(4.8)).text_frame
        btf.word_wrap = True
        for pi, pt in enumerate(sl.get("points", [])):
            _p(btf, f"▪ {pt}", 19, DARK, first=(pi == 0))
            btf.paragraphs[pi].space_after = Pt(14)

        ftf = s.shapes.add_textbox(Inches(0.8), Inches(6.9), Inches(11.7), Inches(0.4)).text_frame
        _p(ftf, f"{title}  |  شريحة {idx}", 11, SLATE, align=PP_ALIGN.LEFT, first=True)

    fname = re.sub(r"[^\w\s-]", "", title).strip().replace(" ", "_") or "Presentation"
    path = f"/tmp/{fname}_{uuid.uuid4().hex[:6]}.pptx"
    prs.save(path)
    send_file(
        cid,
        path,
        f"{fname}.pptx",
        MIME["pptx"],
        f"📽️ تم تصميم العرض التقديمي المتحرك المدعوم بالشعارات والصور: *{title}*",
    )
    BUS.publish("office.pptx_exported", {"cid": cid, "title": title})
    _drop(path, *temp_imgs)
    del prs
    gc.collect()
def make_live_powerbi(cid: str, msg: str) -> None:
    send_msg(cid, "📊 جاري بناء لوحة القيادة التفاعلية الحية وتجهيز رابط التعديل المباشر...")
    title = _clean_title(msg)
    board = None

    if any(k in msg for k in ("إنتاجية", "انتاجية", "الأداء", "الاداء", "kpi")):
        kpis = sb("GET", "telemetry_kpis", q="?order=id.desc&limit=10") or []
        if isinstance(kpis, list) and kpis:
            board = {
                "title": "لوحة قياس الإنتاجية والأداء الحية",
                "cols": ["المستخدم", "الوحدة المنفذة", "زمن الإنجاز (ث)", "الوقت الموفر (د)", "مؤشر الجودة %"],
                "rows": [
                    [
                        str(k.get("user_role", "admin")),
                        str(k.get("unit_used", "orchestrator")),
                        str(k.get("response_time_sec", 2.1)),
                        str(k.get("time_saved_min", 25)),
                        str(k.get("user_growth_score", 96)),
                    ]
                    for k in kpis
                    if isinstance(k, dict)
                ],
            }

    if not board:
        prompt = (
            f"أنشئ بيانات لوحة قيادة احترافية حول: {msg}\n"
            'JSON فقط: {"title": "عنوان اللوحة", "cols": ["البند", "القسم", "المحقق", "المستهدف", "الحالة"], "rows": [["...", "...", "95", "100", "ممتاز"]]}'
        )
        board = ai_ask_json(prompt, "محلل بيانات محترف. أنشئ 6 صفوف بيانات واقعية.", mode="office")

    if not isinstance(board, dict) or not board.get("rows"):
        board = {
            "title": title,
            "cols": ["البند", "القسم", "المحقق", "المستهدف", "الحالة"],
            "rows": [
                ["مؤشر الإنجاز العام", "العمليات", "94", "95", "ممتاز"],
                ["جودة المخرجات", "الجودة", "98", "95", "متفوق"],
                ["سرعة الاستجابة", "التقنية", "91", "90", "ممتاز"],
            ],
        }
    saved = sb(
        "POST",
        "self_learning_logs",
        {"user_role": "live_board", "lesson_learned": json.dumps(board, ensure_ascii=False), "is_active": True},
    )
    rec = next(iter(saved), {}) if isinstance(saved, list) else (saved or {})
    bid = rec.get("id", 1) if isinstance(rec, dict) else 1
    link = f"{RENDER_URL}/board/{bid}" if RENDER_URL else f"/board/{bid}"
    send_msg(
        cid,
        f"📊 *تم إطلاق لوحة القيادة الحية بنجاح:*\n*{board.get('title', title)}*\n\n🔗 *رابط اللوحة التفاعلية للتعديل المباشر:*\n{link}",
    )
    BUS.publish("office.live_board_created", {"cid": cid, "board_id": bid})


def make_powerbi_kit(cid: str, msg: str) -> None:
    send_msg(cid, "📈 جاري إعداد نموذج البيانات ومعادلات DAX الاحترافية...")
    title = _clean_title(msg)
    logos = _extract_and_fetch_logos(msg, max_logos=1)
    content = ai_ask(
        f"الموضوع: {title}\nالتفاصيل: {msg}",
        "أنت خبير Power BI. صمم نموذج بيانات (Star Schema) واكتب أهم 5 معادلات DAX مع شرح طريقة بناء اللوحة في خطوات واضحة:",
        mode="office",
    )
    sections = [("نموذج البيانات ومعادلات DAX ودليل Power BI", content)]
    _build_word_doc(
        cid,
        f"دليل Power BI: {title}",
        "هندسة البيانات ومعادلات DAX",
        sections,
        _detect_font(msg),
        f"📈 تم إعداد دليل Power BI ومعادلات DAX لـ: *{title}*",
        "office.powerbi_kit_exported",
        with_cover=True,
        logos=logos,
    )
