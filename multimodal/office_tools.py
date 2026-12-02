import gc
import json
import os
import re
import uuid
from typing import Any

import pendulum
from hijridate import Gregorian

from core.config import RENDER_URL
from core.core_ai import ai_ask, ai_ask_json, ai_generate_image, sb, send_msg
from core.event_bus import BUS
from multimodal.pro_capabilities import send_file

MIME = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


def _ar_text(text: Any, max_len: int = 0) -> str:
    s = str(text or "").strip()
    if max_len > 0:
        s = s[:max_len]
    if not s or not re.search(r"[\u0600-\u06FF]", s):
        return s
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display

        reshaped = arabic_reshaper.reshape(s)
        return get_display(reshaped, base_dir="R")
    except Exception:
        return s


def today_dates() -> str:
    now = pendulum.now("Asia/Riyadh")
    h = Gregorian(now.year, now.month, now.day).to_hijri()
    return f"{h.day}/{h.month}/{h.year}هـ - {now.format('YYYY/MM/DD')}م"


def _clean_title(msg: str) -> str:
    t = ai_ask(
        msg,
        "حول الطلب إلى عنوان تقرير مؤسسي أو أكاديمي فخم من 3 إلى 8 كلمات بدون أفعال أمر. العنوان فقط:",
        mode="fast",
    ).replace('"', "").strip()[:75]
    if "تعذر" in t or len(t) < 4:
        t = re.sub(
            r"\b(?:عطني|أعطني|اعطني|صمم|اكتب|سوي|اعمل|أريد|ابي|أبي|لوحة تحكم|عرض|بوربوينت|بحث|تقرير|نفذ|جهز)\b",
            "",
            msg,
        ).strip()[:60]
    return t or "دراسة تحليلية واستراتيجية متكاملة"


def _detect_font(msg: str) -> str:
    low = msg.lower()
    for keys, font in [
        (("cairo", "كايرو"), "Cairo"),
        (("tajawal", "تجول"), "Tajawal"),
        (("amiri", "أميري"), "Amiri"),
        (("بحث", "علمي", "أكاديمي", "دراسة", "رسالة", "تخرج"), "Traditional Arabic"),
    ]:
        if any(k in low for k in keys):
            return font
    return "Cairo"


def _extract_and_fetch_logos(msg: str, max_logos: int = 3) -> list[str]:
    from multimodal.media_maker import fetch_dynamic_logo

    entities_data = ai_ask_json(
        f"النص: {msg}\n"
        "استخرج أسماء الجهات الرسمية أو الوزارات أو الجامعات أو الأكاديميات فقط (تجاهل أسماء البرمجيات والشركات التقنية مثل Python, WhatsApp, Gemini, Groq, Supabase, Word, Excel). "
        "اكتب الاسم العربي الرسمي متبوعاً بالإنجليزي الرسمي (مثال: المؤسسة العامة للتدريب التقني والمهني TVTC). "
        'أرجع JSON فقط: {"entities": ["الجهة 1", "الجهة 2"]}. إذا لم تذكر أي جهة رسمية أرجع قائمة فارغة.',
        "خبير استخراج كيانات مؤسسية.",
        mode="fast",
    )
    entities = entities_data.get("entities", []) if isinstance(entities_data, dict) else []
    logos = []
    for ent in entities[:max_logos]:
        path = fetch_dynamic_logo(str(ent))
        if path and os.path.exists(path):
            logos.append(path)
    return logos


def _fetch_real_academic_refs(topic: str, limit: int = 10) -> tuple[str, str]:
    """يجلب المراجع العلمية الحقيقية بصيغة APA + ملخصاتها الكاملة لبناء الفصول العلمية."""
    refs_apa: list[str] = []
    refs_abstracts: list[str] = []
    en_topic = ai_ask(topic, "Translate to 4-5 English academic search keywords only:", mode="fast").strip()
    en_topic = re.sub(r"[^a-zA-Z0-9\s]", "", en_topic).strip() or "Artificial Intelligence Multi-Agent Systems"

    try:
        import arxiv

        client = arxiv.Client()
        search = arxiv.Search(query=en_topic, max_results=5, sort_by=arxiv.SortCriterion.Relevance)
        for r in client.results(search):
            authors = ", ".join([a.name for a in r.authors[:3]]) or "Research Team"
            year = r.published.year if r.published else 2026
            summary = (r.summary or "").replace("\n", " ").strip()[:1200]
            refs_apa.append(f"{authors} ({year}). {r.title}. arXiv preprint {r.get_short_id()}.")
            refs_abstracts.append(f"• ({authors}, {year}) — {r.title}: {summary}")
    except Exception:
        pass

    if len(refs_apa) < limit:
        try:
            from semanticscholar import SemanticScholar

            sch = SemanticScholar(timeout=8)
            results = sch.search_paper(en_topic, limit=limit - len(refs_apa))
            for item in results:
                if item.title and item.year:
                    auths = ", ".join([a.name for a in (item.authors or [])[:3] if getattr(a, "name", None)]) or "Research Team"
                    venue = item.venue or "International Journal"
                    abstract = (item.abstract or "").replace("\n", " ").strip()[:1200]
                    refs_apa.append(f"{auths} ({item.year}). {item.title}. {venue}.")
                    refs_abstracts.append(f"• ({auths}, {item.year}) — {item.title}: {abstract}")
        except Exception:
            pass

    return "\n".join(refs_apa), "\n\n".join(refs_abstracts)


def _fetch_visual(query: str, out_path: str) -> str:
    try:
        ai_img = ai_generate_image(
            f"Clean white background minimalist academic system architecture diagram, flat vector style, corporate navy blue and gold accents, no text, no watermarks: {query}"
        )
        if ai_img and len(ai_img) > 5000:
            with open(out_path, "wb") as f:
                f.write(ai_img)
            return out_path
    except Exception:
        pass
    return ""


def _make_word_chart(title: str, labels: list[str], values: list[float], out_path: str) -> str:
    if not labels or not values:
        return ""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial"]
        plt.rcParams["axes.unicode_minus"] = False
        fig, ax = plt.subplots(figsize=(7.8, 3.4), dpi=180)
        colors = ["#0B192C", "#1E3E62", "#D97706", "#059669", "#2563EB", "#7C3AED"]
        clean_labels = [_ar_text(l, 22) for l in labels[:6]]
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
        plt.savefig(out_path, bbox_inches="tight")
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
    sections: list[tuple[str, str, bool]],
    font_name: str,
    caption: str,
    event: str,
    with_cover: bool = True,
    chart_data: dict[str, Any] | None = None,
    table_rows: list[list[str]] | None = None,
    logos: list[str] | None = None,
    meta_info: dict[str, str] | None = None,
    body_font_size: float = 14.0,
) -> None:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement, parse_xml
    from docx.oxml.ns import nsdecls
    from docx.shared import Inches, Mm, Pt, RGBColor

    doc = Document()
    for sec in doc.sections:
        sec.page_width = Mm(210)
        sec.page_height = Mm(297)
        sec.top_margin = Mm(22)
        sec.bottom_margin = Mm(22)
        sec.left_margin = Mm(22)
        sec.right_margin = Mm(22)

    doc.styles["Normal"].font.name = font_name
    doc.styles["Normal"].font.size = Pt(body_font_size)

    def _add(
        target: Any,
        text: str,
        size: float,
        bold: bool,
        rgb: tuple[int, int, int],
        sb_pt: float = 4,
        sa_pt: float = 6,
        align=WD_ALIGN_PARAGRAPH.RIGHT,
        line_spacing: float = 1.45,
    ) -> None:
        p = target.add_paragraph() if hasattr(target, "add_paragraph") else target
        p.alignment = align
        p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
        p.paragraph_format.space_before = Pt(sb_pt)
        p.paragraph_format.space_after = Pt(sa_pt)
        p.paragraph_format.line_spacing = line_spacing
        run = p.add_run(text)
        run.font.name = font_name
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = RGBColor(*rgb)

    cover, mid_img, chart_img = "", "", ""
    meta = meta_info or {}

    if with_cover:
        if logos:
            tbl_hdr = doc.add_table(rows=1, cols=len(logos))
            tbl_hdr.alignment = WD_TABLE_ALIGNMENT.CENTER
            for idx_l, lp in enumerate(logos):
                cell_l = tbl_hdr.cell(0, idx_l)
                p_l = next(iter(cell_l.paragraphs))
                p_l.alignment = WD_ALIGN_PARAGRAPH.CENTER
                try:
                    p_l.add_run().add_picture(lp, height=Inches(1.0))
                except Exception:
                    pass
            doc.add_paragraph()

        if meta.get("header_org"):
            _add(doc, meta["header_org"], 13, True, (30, 62, 98), 2, 12, align=WD_ALIGN_PARAGRAPH.CENTER, line_spacing=1.2)

        tbl_cov = doc.add_table(rows=1, cols=1)
        tbl_cov.alignment = WD_TABLE_ALIGNMENT.CENTER
        c0 = tbl_cov.cell(0, 0)
        c0._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="0B192C"/>'))
        _add(next(iter(c0.paragraphs)), title, 22, True, (255, 209, 102), 14, 8, align=WD_ALIGN_PARAGRAPH.CENTER)
        _add(c0, subtitle, 14, False, (255, 255, 255), 4, 14, align=WD_ALIGN_PARAGRAPH.CENTER)
        if any(meta.get(k) for k in ("author_name", "department", "due_date")):
            doc.add_paragraph()
            if meta.get("author_name"):
                _add(doc, f"إعداد: {meta['author_name']}", 15, True, (15, 23, 42), 6, 4, align=WD_ALIGN_PARAGRAPH.CENTER)
            if meta.get("department"):
                _add(doc, f"الجهة / التخصص: {meta['department']}", 14, True, (30, 62, 98), 2, 4, align=WD_ALIGN_PARAGRAPH.CENTER)
            if meta.get("due_date"):
                _add(doc, f"التاريخ المعتمد: {meta['due_date']}", 13, False, (71, 85, 105), 2, 6, align=WD_ALIGN_PARAGRAPH.CENTER)

        cover = _fetch_visual(title, f"/tmp/cov_{uuid.uuid4().hex[:6]}.jpg")
        if cover:
            p_img = doc.add_paragraph()
            p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_img.add_run().add_picture(cover, width=Inches(5.0))

        _add(doc, f"تاريخ الإصدار: {today_dates()}", 12, False, (100, 116, 139), 10, 2, align=WD_ALIGN_PARAGRAPH.CENTER)
        doc.add_page_break()

    def _render_md_table(md_lines: list[str]) -> None:
        parsed_rows: list[list[str]] = []
        for r_line in md_lines:
            cells = [c.strip() for c in r_line.strip().strip("|").split("|")]
            if cells and not all(re.match(r"^[\-\:\s]+$", c) for c in cells if c):
                parsed_rows.append(cells)
        if len(parsed_rows) < 2:
            return
        cols_cnt = max(len(r) for r in parsed_rows)
        tbl_m = doc.add_table(rows=len(parsed_rows), cols=cols_cnt)
        tbl_m.style = "Table Grid"
        tbl_m.alignment = WD_TABLE_ALIGNMENT.CENTER
        for ri, r_vals in enumerate(parsed_rows):
            bg = "0B192C" if ri == 0 else ("F8FAFC" if ri % 2 == 0 else "FFFFFF")
            fg = (255, 209, 102) if ri == 0 else (15, 23, 42)
            for ci in range(cols_cnt):
                val = r_vals[ci] if ci < len(r_vals) else ""
                c_cell = tbl_m.cell(ri, ci)
                c_cell._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{bg}"/>'))
                _add(
                    next(iter(c_cell.paragraphs)),
                    val,
                    12.5,
                    ri == 0 or ci == 0,
                    fg,
                    3,
                    3,
                    align=WD_ALIGN_PARAGRAPH.CENTER if ri == 0 else WD_ALIGN_PARAGRAPH.RIGHT,
                )
        doc.add_paragraph()

    for idx, (sec_title, body, new_page) in enumerate(sections, 1):
        if new_page and idx > 1:
            doc.add_page_break()

        if "فهرس المحتويات" in sec_title:
            _add(doc, sec_title, 18, True, (11, 25, 44), 8, 10, align=WD_ALIGN_PARAGRAPH.CENTER)
            tbl_idx = doc.add_table(rows=len(sections) + 1, cols=2)
            tbl_idx.style = "Table Grid"
            for ci, h in enumerate(("موضوع القسم / الفصل", "الرقم")):
                tbl_idx.cell(0, ci)._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="0B192C"/>'))
                _add(next(iter(tbl_idx.cell(0, ci).paragraphs)), h, 14, True, (255, 209, 102), 3, 3, align=WD_ALIGN_PARAGRAPH.CENTER)
            for i, (st, _, _) in enumerate(sections, 1):
                bg = "F8FAFC" if i % 2 == 0 else "FFFFFF"
                for ci, val in enumerate((st, f"{i:02d}")):
                    tbl_idx.cell(i, ci)._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{bg}"/>'))
                    _add(
                        next(iter(tbl_idx.cell(i, ci).paragraphs)),
                        val,
                        13.5,
                        ci == 0,
                        (15, 23, 42) if ci == 0 else (30, 62, 98),
                        3,
                        3,
                        align=WD_ALIGN_PARAGRAPH.RIGHT if ci == 0 else WD_ALIGN_PARAGRAPH.CENTER,
                    )
            continue

        _add(doc, sec_title, 17, True, (11, 25, 44), 12, 8)
        table_buffer: list[str] = []
        for line in body.split("\n"):
            cl = line.strip().replace("**", "")
            if not cl or "أعتذر، لا يمكنني" in cl or "I cannot fulfill" in cl:
                if table_buffer:
                    _render_md_table(table_buffer)
                    table_buffer.clear()
                continue
            if cl.startswith("|") and "|" in cl[1:]:
                table_buffer.append(cl)
                continue
            if table_buffer:
                _render_md_table(table_buffer)
                table_buffer.clear()

            is_h = cl.startswith(("#", "أولاً", "ثانياً", "ثالثاً", "رابعاً", "خامساً", "المبحث", "1-", "2-", "3-", "4-"))
            txt = f"▪  {re.sub(r'^[\-\*\•\▪\s]+', '', cl)}" if cl.startswith(("-", "*", "•", "▪")) else cl.lstrip("# ")
            _add(
                doc,
                txt,
                15 if is_h else body_font_size,
                is_h,
                (30, 62, 98) if is_h else (15, 23, 42),
                8 if is_h else 3,
                5,
            )
        if table_buffer:
            _render_md_table(table_buffer)
            table_buffer.clear()

        if idx == max(2, len(sections) // 2) and not mid_img:
            mid_img = _fetch_visual(sec_title, f"/tmp/mid_{uuid.uuid4().hex[:6]}.jpg")
            if mid_img:
                pm = doc.add_paragraph()
                pm.alignment = WD_ALIGN_PARAGRAPH.CENTER
                pm.add_run().add_picture(mid_img, width=Inches(5.2))

        target_res_idx = max(3, len(sections) - 2)
        if idx == target_res_idx:
            if chart_data and not chart_img:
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

            if table_rows and len(table_rows) > 1 and isinstance(table_rows, list) and isinstance(table_rows[0], list):
                _add(doc, "📊 جدول المقارنة والمؤشرات التحليلية", 15, True, (11, 25, 44), 12, 6)
                num_cols = max(len(table_rows[0]), 1)
                tbl_d = doc.add_table(rows=len(table_rows), cols=num_cols)
                tbl_d.style = "Table Grid"
                for ri, row_vals in enumerate(table_rows):
                    bg = "0B192C" if ri == 0 else ("F8FAFC" if ri % 2 == 0 else "FFFFFF")
                    fg = (255, 209, 102) if ri == 0 else (15, 23, 42)
                    for ci in range(num_cols):
                        val = row_vals[ci] if ci < len(row_vals) else ""
                        cell = tbl_d.cell(ri, ci)
    send_msg(cid, "📄 جاري جلب الشعارات الحقيقية وإعداد الوثيقة والرسوم البيانية...")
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
        real_refs, real_abstracts = _fetch_real_academic_refs(title, limit=8)
    else:
        out = ai_ask(msg, "ضع 5 محاور استراتيجية لتغطية الموضوع. كل محور في سطر بدون مقدمات:", mode="office")
        heads = [re.sub(r"^[\-\*\#\d\.\s]+", "", s).strip() for s in out.split("\n") if len(s.strip()) > 3][:5] or [
            "الإطار العام",
            "التحليل الاستراتيجي",
            "آلية التنفيذ",
            "مؤشرات القياس",
            "التوصيات",
        ]
        real_refs, real_abstracts = "", ""

    sections = []
    rolling_context = ""
    for idx, h in enumerate(heads, 1):
        if is_ac:
            extra_refs = ""
            if idx == 2 and real_abstracts:
                extra_refs = f"\nاعتمد على ملخصات هذه الأوراق العلمية الحقيقية في تحليل الدراسات السابقة:\n{real_abstracts[:4000]}"
            elif idx == 5 and real_refs:
                extra_refs = f"\nاعتمد على هذه المراجع العلمية الحقيقية في التوثيق بنظام APA:\n{real_refs}"
            sys_p = (
                f"أنت باحث أكاديمي محترف. اكتب محتوى الفصل رقم ({idx}: {h}) فقط.\n"
                "يُمنع منعاً باتاً كتابة غلاف أو فهرس أو تكرار المقدمة.\n"
                f"لا تكرر ما سبق: {rolling_context[:600]}{extra_refs}"
            )
        else:
            sys_p = f"اكتب محتوى المحور ({idx}: {h}) فقط في نقاط منظمة تبدأ بـ (▪) دون تكرار: {rolling_context[:500]}"

        body = ai_ask(f"العنوان: {title}\nالمحور: {h}\nالتفاصيل: {msg}", sys_p, mode="office", max_tokens=4096)
        sections.append((h, body, idx == 1))
        rolling_context += f" | {h}: {body[:150]}"

    vis_prompt = (
        f"بناءً على موضوع ({title})، أنشئ بيانات مقارنة واقعية.\n"
        'JSON فقط: {"chart_title": "عنوان الرسم", "labels": ["معيار 1", "معيار 2", "معيار 3", "معيار 4"], "values":, "table": [["المعيار", "الحالي", "المستهدف"], ["كفاءة الأداء", "78%", "95%"], ["سرعة الإنجاز", "80%", "96%"]]}'
    )
    vis = ai_ask_json(vis_prompt, "محلل بيانات.", mode="office") or {}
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
        body_font_size=14.0 if is_ac else 12.5,
    )


def make_excel(cid: str, msg: str) -> None:
    import matplotlib
    import openpyxl
    from intelligence.research_agent import ResearchAgent
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial"]
    _ar = lambda txt: _ar_text(txt)
    send_msg(cid, "📊 جاري جمع البيانات الحقيقية وهندسة ملف الإكسل ولوحة المؤشرات والرسوم البيانية...")
    logos = _extract_and_fetch_logos(msg, max_logos=1)
    live_data = ResearchAgent().deep_research(msg, max_results=5)

    prompt = (
        f"البيانات المرجعية الحية المستخرجة حول الموضوع:\n{live_data[:8000]}\n\n"
        "أنت محلل بيانات وخبير تصميم لوحات قيادة Excel. بالاعتماد على البيانات أعلاه، أنشئ 3 أقسام مفصولة بسطر === فقط:\n"
        "1: عنوان رسمي للتقرير (3 إلى 6 كلمات بدون أفعال أمر).\n"
        "2: جدول بيانات من 10 صفوف (صف عناوين + 9 صفوف بيانات حقيقية تخص موضوع الطلب) بـ 6 أعمدة مفصولة بـ | فقط:\n"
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
            ["معالجة البيانات", "تقني", "العمليات", 96, 90, "توسيع النطاق"],
            ["أتمتة الإجراءات", "تشغيلي", "الجودة", 92, 95, "تحسين الاستجابة"],
            ["حوكمة الأداء", "إداري", "التخطيط", 99, 95, "اعتماد المعيار"],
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
    ws_data.row_dimensions.height = 32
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
            xl_logo = XLImage(logos[0])
            xl_logo.width, xl_logo.height = 75, 55
            ws_dash.add_image(xl_logo, "B2")
