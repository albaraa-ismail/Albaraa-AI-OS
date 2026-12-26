# -*- coding: utf-8 -*-
# محرك الخدمات الاحترافية وتسليم الملفات والتقارير
import os
import re
import base64
import struct
import tempfile
import mimetypes
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any
import pendulum
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Mm, Pt as DocPt, RGBColor
from hijridate import Gregorian

from core.config import GREEN_BASE
from core.core_ai import SESSION, ai_ask, get_green_instances, send_msg
from core.event_bus import BUS
from core.failover_cache import FAILOVER
from security.safe_guard import apply_saudi_governance

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


# ============================================================
# ١. تسليم الملفات والتحقق من قبول طلب الإرسال
# ============================================================
def send_file(cid: str, file_path: str, filename: str, mime: str = DOCX_MIME, caption: str = "") -> bool:
    # نحافظ على واجهة الدالة المستخدمة في محركات المستندات والعروض.
    if not cid or not os.path.isfile(file_path) or os.path.getsize(file_path) == 0:
        return False
    instances = get_green_instances()
    if not instances:
        return False
    chat_id = cid if "@" in cid else f"{cid}@c.us"
    filename = os.path.basename(filename.replace("\\", "/")) or "Document"
    if mime == DOCX_MIME and not filename.lower().endswith(".docx"):
        mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    base = GREEN_BASE.rstrip("/").split("/waInstance")[0]
    for gid, gtok in instances:
        tag = f"GreenFile:{gid[-4:]}"
        if hasattr(FAILOVER, "is_available") and not FAILOVER.is_available(tag):
            continue
        url = f"{base}/waInstance{gid}/sendFileByUpload/{gtok}"
        try:
            with open(file_path, "rb") as f:
                res = SESSION.post(url, data={"chatId": chat_id, "fileName": filename, "caption": caption},
                                   files={"file": (filename, f, mime)}, timeout=(10, 90), allow_redirects=False)
            if res.status_code == 200:
                try:
                    data = res.json()
                except ValueError:
                    data = None
                if isinstance(data, dict) and data.get("idMessage") and not data.get("error"):
                    if hasattr(FAILOVER, "record_success"):
                        FAILOVER.record_success(tag)
                    return True
                # قد يكون الطلب قُبل دون معرف واضح؛ لا نعيده حتى لا يتكرر الملف.
                print("تعذر تأكيد قبول إرسال الملف", flush=True)
                return False
            print(f"تعذر إرسال الملف: {res.status_code}", flush=True)
            if res.status_code in (401, 403, 429, 466):
                if hasattr(FAILOVER, "record_failure"):
                    FAILOVER.record_failure(tag)
                continue
            # لا نكرر طلباً يحتمل أن يكون المزود نفذه بالفعل.
            return False
        except Exception as exc:
            # لا نطبع الرابط أو تفاصيل الاستثناء التي قد تحتوي على مفتاح المزود.
            print(f"تعذر اتصال إرسال الملف: {type(exc).__name__}", flush=True)
            if hasattr(FAILOVER, "record_failure"):
                FAILOVER.record_failure(tag)
            return False
    return False


# ============================================================
# ٢. تنسيق مستندات الخدمات الاحترافية باللغة العربية
# ============================================================
def _dates() -> str:
    now = pendulum.now("Asia/Riyadh")
    hijri = Gregorian(now.year, now.month, now.day).to_hijri()
    return f"{hijri.day}/{hijri.month}/{hijri.year}هـ - {now.format('YYYY/MM/DD')}م"


def _style_run(run: Any, size: float, color: RGBColor, bold: bool = False) -> None:
    # تعيين خط النص العربي المركب أيضاً داخل Word.
    run.font.name = "Arial"
    from docx.oxml.ns import qn
    fonts = run._element.get_or_add_rPr().rFonts
    fonts.set(qn("w:cs"), "Arial")
    rtl = OxmlElement("w:rtl")
    run._element.get_or_add_rPr().append(rtl)
    run.font.size = DocPt(size)
    run.font.bold = bold
    run.font.color.rgb = color


def _set_rtl(paragraph: Any) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    paragraph._p.get_or_add_pPr().append(OxmlElement("w:bidi"))


def _export_styled_doc(cid: str, title: str, body: str, domain_tag: str, file_prefix: str) -> bool:
    governed_body = apply_saudi_governance(domain_tag, body)
    # الحوكمة القديمة تضيف نسبة ثابتة؛ لا نعرضها كحكم على كل معاملة.
    if "فاتورة" in domain_tag or "ضريبة" in domain_tag:
        governed_body = governed_body.replace("[ملاحظة امتثال نظامي: تطبق ضريبة القيمة المضافة 15% وفق متطلبات هيئة الزكاة والضريبة والجمارك ZATCA].", "[تُراجع المعاملة ونسبة الضريبة المطبقة مع مختص قبل الإصدار الرسمي].")
    date_str = _dates()

    doc = Document()
    for section in doc.sections:
        section.page_width = Mm(210)
        section.page_height = Mm(297)
        section.left_margin = section.right_margin = Mm(22)
        section.top_margin = section.bottom_margin = Mm(20)
    doc.core_properties.author = ""
    doc.core_properties.last_modified_by = ""
    doc.styles["Normal"].font.name = "Arial"
    doc.styles["Normal"].font.size = DocPt(14)
    tbl = doc.add_table(rows=1, cols=1)
    cell = tbl.cell(0, 0)
    cell._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="0B192C"/>'))
    p0 = cell.paragraphs[0]
    _set_rtl(p0)
    _style_run(p0.add_run(f"{title}\n"), 18, RGBColor(255, 209, 102), bold=True)
    _style_run(p0.add_run(f"تاريخ الإصدار: {date_str}  |  {domain_tag}"), 11, RGBColor(255, 255, 255))

    heading_prefixes = ("#", "1.", "2.", "3.", "4.", "5.", "أولاً", "ثانياً", "ثالثاً")
    for line in governed_body.split("\n"):
        cl = line.strip().replace("**", "")
        if not cl or cl.startswith("<!--"):
            continue
        p = doc.add_paragraph()
        _set_rtl(p)
        is_heading = cl.startswith(heading_prefixes)
        _style_run(
            p.add_run(cl.lstrip("# ")),
            size=16 if is_heading else 14,
            color=RGBColor(11, 25, 44) if is_heading else RGBColor(30, 41, 59),
            bold=is_heading,
        )

    safe_name = re.sub(r"[^\w\s-]", "", file_prefix).strip().replace(" ", "_") or "Document"
    # مجلد مؤقت خاص بكل طلب؛ يُنظف حتى عند فشل الحفظ أو الإرسال.
    with tempfile.TemporaryDirectory(prefix="pro_doc_") as tmp:
        out_path = os.path.join(tmp, f"{safe_name}.docx")
        doc.save(out_path)
        return send_file(cid, out_path, f"{safe_name}.docx", DOCX_MIME, f"📄 *{title}* ({date_str})")


# ============================================================
# ٣. الترميز الضريبي والحسابات المبنية على مدخلات صريحة
# ============================================================

def build_zatca_qr_base64(seller: str, vat_num: str, total: float, vat_amount: float) -> str:
    # ترميز الحقول الخمسة فقط، وليس اعتماد فاتورة المرحلة الثانية.
    if not seller.strip() or not re.fullmatch(r"[0-9]{15}", vat_num):
        raise ValueError("اسم البائع والرقم الضريبي مطلوبان")
    total, vat_amount = Decimal(str(total)), Decimal(str(vat_amount))
    if not total.is_finite() or not vat_amount.is_finite() or not 0 <= vat_amount <= total:
        raise ValueError("قيم ضريبية غير صالحة")
    ts = pendulum.now("Asia/Riyadh").to_iso8601_string()
    tags = (
        (1, seller.encode("utf-8")),
        (2, vat_num.encode("utf-8")),
        (3, ts.encode("utf-8")),
        (4, f"{total:.2f}".encode("utf-8")),
        (5, f"{vat_amount:.2f}".encode("utf-8")),
    )
    if any(len(val) > 255 for _, val in tags):
        raise ValueError("تجاوز طول حقل الترميز الضريبي")
    tlv = b"".join(struct.pack("BB", tag, len(val)) + val for tag, val in tags)
    return base64.b64encode(tlv).decode("utf-8")


# لا نستنتج المبالغ من أرقام الهوية أو التواريخ أو الكميات.
def _finance_summary(task: str) -> str:
    normalized = task.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789."))
    amount = re.search(r"(?:الإجمالي قبل الضريبة|المبلغ قبل الضريبة|المجموع قبل الضريبة)\s*[:：]\s*([0-9]+(?:\.[0-9]{1,2})?)(?![0-9.,])", normalized)
    rate = re.search(r"(?:نسبة الضريبة|معدل الضريبة)\s*[:：]\s*([0-9]+(?:\.[0-9]+)?)\s*[%٪]", normalized)
    if not amount or not rate:
        return "\n\n### البيانات المالية المطلوبة\nحدد الإجمالي قبل الضريبة ونسبة الضريبة المطبقة؛ لا توجد مبالغ مفترضة."
    try:
        subtotal, percent = Decimal(amount.group(1)), Decimal(rate.group(1))
        if not 0 <= percent <= 100 or subtotal > Decimal("1000000000000"):
            raise ValueError()
        vat = (subtotal * percent / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total = subtotal + vat
    except (InvalidOperation, ValueError):
        return "\n\nتعذر حساب الضريبة؛ راجع القيم المدخلة."
    result = (f"\n\n### ملخص حسابي استرشادي\nالإجمالي قبل الضريبة: {subtotal:.2f} ريال"
              f"\nالضريبة ({percent}%): {vat:.2f} ريال\nالإجمالي شامل الضريبة: {total:.2f} ريال")
    seller = re.search(r"اسم البائع\s*[:：]\s*([^\n]+)", normalized)
    number = re.search(r"الرقم الضريبي\s*[:：]\s*([0-9]{15})(?![0-9])", normalized)
    if seller and number and "TLV" in task.upper():
        try:
            result += "\nترميز TLV تجريبي للحقول الخمسة: " + build_zatca_qr_base64(seller.group(1).strip(), number.group(1), total, vat)
        except ValueError:
            result += "\nتعذر إنشاء الترميز؛ راجع بيانات البائع."
    return result + "\nهذه مسودة حسابية وليست فاتورة إلكترونية معتمدة."


# ============================================================
# ٤. مصفوفة الخدمات السعودية والتخصصات الحالية
# ============================================================
SAUDI_REGULATORY_MATRIX: dict[str, dict[str, Any]] = {
    "ecommerce": {
        "keywords": ("سلة", "زد", "متجر", "منتج", "سلة متروكة", "تسعير"),
        "status": "🛍️ جاري إعداد ملف التجارة الإلكترونية وتحسين SEO وفق نظام التجارة الإلكترونية السعودي...",
        "title": "حزمة تطوير المتاجر والتجارة الإلكترونية",
        "domain": "التجارة الإلكترونية والامتثال",
        "prefix": "Ecommerce_Kit",
        "event": "pro.ecommerce",
        "mode": "arabic",
        "standards": "نظام التجارة الإلكترونية السعودي، لوائح حماية المستهلك، الإفصاح الضريبي 15%.",
    },
    "hr": {
        "keywords": ("سيرة ذاتية", "توظيف", "مقابلة", "وصف وظيفي", "حقيبة تدريبية", "فجوات المهارات"),
        "status": "👥 جاري إعداد ملف الموارد البشرية وفق نظام العمل السعودي ونطاقات...",
        "title": "ملف الموارد البشرية والتطوير الوظيفي",
        "domain": "الموارد البشرية ونظام العمل",
        "prefix": "HR_Package",
        "event": "pro.hr",
        "mode": "arabic",
        "standards": "نظام العمل السعودي (المواد 50-88)، لائحة تنظيم العمل، مؤشرات الأداء KPIs.",
    },
    "engineering": {
        "keywords": ("كميات", "مقاولات", "عقار", "جدوى عقارية", "مناقصة", "ترسية", "مخطط زمني"),
        "status": "🏗️ جاري إعداد الدراسة الهندسية وحساب الكميات والجدوى الاستثمارية...",
        "title": "الدراسة الهندسية والجدوى الاستثمارية",
        "domain": "الهندسة والعقارات والمناقصات",
        "prefix": "Engineering_Study",
        "event": "pro.engineering",
        "mode": "arabic",
        "standards": "كود البناء السعودي (SBC)، نظام المنافسات والمشتريات الحكومية، تحليل ROI وNPV.",
    },
    "legal": {
        "keywords": ("عقد", "اتفاقية", "لائحة", "نظام", "محضر اجتماع", "خطاب رسمي", "معروض", "حوكمة"),
        "status": "⚖️ جاري صياغة الوثيقة القانونية للمراجعة وفق الأنظمة السعودية...",
        "title": "الوثيقة القانونية والحوكمة النظامية",
        "domain": "عقد واتفاقية نظامية",
        "prefix": "Legal_Governance_Doc",
        "event": "pro.legal",
        "mode": "arabic",
        "standards": "نظام المعاملات المدنية، نظام العمل، نظام حماية البيانات الشخصية (PDPL).",
    },
    "finance": {
        "keywords": ("فاتورة", "عرض سعر", "ضريبة", "زكاة", "قائمة مالية"),
        "status": "🧾 جاري إصدار العرض المالي / مسودة الفاتورة الضريبية...",
        "title": "مسودة بيان مالي وضريبي (ZATCA)",
        "domain": "فاتورة وضريبة ZATCA",
        "prefix": "Financial_Statement",
        "event": "pro.finance",
        "mode": "fast",
        "standards": "لائحة الفوترة الإلكترونية (ZATCA المرحلة الثانية)، ضريبة القيمة المضافة 15%.",
    },
}

DEFAULT_SPEC: dict[str, Any] = {
    "status": "🚀 جاري إعداد الخطة التسويقية وصناعة المحتوى الاحترافي...",
    "title": "الخطة التسويقية وصناعة المحتوى",
    "domain": "التسويق الرقمي والإعلام",
    "prefix": "Marketing_Campaign",
    "event": "pro.marketing",
    "mode": "arabic",
    "standards": "ضوابط الهيئة العامة لتنظيم الإعلام، استراتيجيات التحويل الرقمي في السوق السعودي.",
}


# ============================================================
# ٥. تنفيذ الخدمات وتسجيل نتيجة الإرسال
# ============================================================
def _usable_content(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and not value.strip().startswith(("عذراً، جميع محركات", "عذرا، جميع محركات", "تعذر الاتصال"))


def run_pro_capability(cid: str, task: str, category: str = "general") -> None:
    low = task.lower()
    spec = SAUDI_REGULATORY_MATRIX.get(category) or next(
        (s for s in SAUDI_REGULATORY_MATRIX.values() if any(k in low for k in s["keywords"])), DEFAULT_SPEC)
    send_msg(cid, spec["status"])
    sys_prompt = (
        f"أنت مساعد استشاري في {spec['domain']}. أطر مرجعية للمراجعة: {spec['standards']}\n"
        "أعد مسودة مهنية واضحة. لا تختلق بيانات أو مراجع أو مواد نظامية أو أرقاماً. "
        "ميّز الافتراضات والبيانات الناقصة ولا تدّع اعتماداً رسمياً أو تحققاً لم يتم. "
        "في الطلبات المالية لا تحسب مبالغ أو تنشئ رموزاً ضريبية؛ المحرك يحسب المدخلات الصريحة."
    )
    try:
        # لا نخزن طلبات الخدمات الاحترافية في ذاكرة استجابات الذكاء الاصطناعي.
        res = ai_ask(task, sys_prompt, mode=spec["mode"], use_cache=False)
        if not _usable_content(res):
            send_msg(cid, "تعذر إعداد المحتوى الآن، حاول مرة أخرى.")
            return
        if spec["event"] == "pro.finance":
            res += _finance_summary(task)
        if not _export_styled_doc(cid, spec["title"], res, spec["domain"], spec["prefix"]):
            send_msg(cid, "تم إعداد المستند، لكن تعذر تأكيد إرساله. يرجى إعادة الطلب عند الحاجة.")
            return
        # الحدث يدل على قبول طلب الإرسال من المزود وليس قراءة المستلم للملف.
        BUS.publish(spec["event"], {"cid": cid})
    except Exception as exc:
        print(f"تعذر تنفيذ الخدمة: {type(exc).__name__}", flush=True)
        send_msg(cid, "تعذر إكمال الخدمة الآن.")


# ============================================================
# ٦. التقارير العربية بصيغة PDF والخطوط
# ============================================================
def _ar_pdf_text(text: str) -> str:
    import arabic_reshaper
    from bidi.algorithm import get_display
    return get_display(arabic_reshaper.reshape(text), base_dir="R")


def _register_arabic_font() -> str:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from multimodal.quality_engine import get_arabic_font_prop

    prop = get_arabic_font_prop()
    for fp in (
        prop.get_file() or "",
        "/tmp/NotoSansArabic-Bold.ttf",
        "/tmp/Amiri-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if os.path.exists(fp):
            try:
                pdfmetrics.registerFont(TTFont("ArabicFont", fp))
                return "ArabicFont"
            except Exception:
                continue
    raise RuntimeError("لم يتوفر خط عربي صالح للتقرير")


def _wrap_pdf_line(text: str, font: str, size: int, width: float) -> list[str]:
    # القياس بعرض الخط الحقيقي بدلاً من عدد الحروف الثابت.
    from reportlab.pdfbase.pdfmetrics import stringWidth
    lines, current = [], ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if stringWidth(_ar_pdf_text(candidate), font, size) <= width:
            current = candidate
            continue
        if current:
            lines.append(current)
        current = ""
        for char in word:
            if current and stringWidth(_ar_pdf_text(current + char), font, size) > width:
                lines.append(current)
                current = ""
            current += char
    if current:
        lines.append(current)
    return lines


def make_pdf_report(cid: str, task: str) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    send_msg(cid, "📑 جاري إعداد وتصدير تقرير PDF منسّق...")
    try:
        content = ai_ask(task, "اكتب تقريراً عربياً منظماً دون اختلاق بيانات أو مراجع أو اعتماد رسمي.", mode="arabic", use_cache=False)
        if not _usable_content(content):
            send_msg(cid, "تعذر إعداد محتوى التقرير الآن.")
            return
        governed = apply_saudi_governance(task, content)
        font_name = _register_arabic_font()
        with tempfile.TemporaryDirectory(prefix="pro_pdf_") as tmp:
            path = os.path.join(tmp, "Official_Report.pdf")
            pdf = canvas.Canvas(path, pagesize=A4)
            width, height = A4
            date_str = _dates()
            def page_header():
                pdf.setFont(font_name, 14)
                pdf.drawRightString(width - 40, height - 42, _ar_pdf_text(f"تقرير - {date_str}"))
                pdf.line(40, height - 52, width - 40, height - 52)
                pdf.setFont(font_name, 10)
                pdf.drawCentredString(width / 2, 30, str(pdf.getPageNumber()))
                pdf.setFont(font_name, 11)
                return height - 75
            y = page_header()
            for raw_line in governed.splitlines():
                clean = raw_line.strip().replace("**", "").lstrip("# ")
                if not clean or clean.startswith("<!--"):
                    continue
                for line in _wrap_pdf_line(clean, font_name, 11, width - 80):
                    if y < 60:
                        pdf.showPage()
                        y = page_header()
                    pdf.drawRightString(width - 40, y, _ar_pdf_text(line))
                    y -= 18
            pdf.save()
            if not send_file(cid, path, "Official_Report.pdf", "application/pdf", f"📑 التقرير بصيغة PDF ({date_str})"):
                send_msg(cid, "تم إعداد التقرير، لكن تعذر تأكيد إرساله.")
    except Exception as exc:
        print(f"تعذر إعداد تقرير PDF: {type(exc).__name__}", flush=True)
        send_msg(cid, "تعذر إكمال تقرير PDF الآن.")
