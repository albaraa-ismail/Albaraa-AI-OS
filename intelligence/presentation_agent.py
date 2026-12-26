# -*- coding: utf-8 -*-
"""Albaraa-AI-OS | مولّد عرض مناقشة التدريب التعاوني.

بديل مستقل للملف intelligence/presentation_agent.py.
واجهتا الملف السابق محفوظتان:
    build_cinematic_3d_defense_deck(out_path="") -> str
    certify_and_patch_docx(full_text, docx_path="", title=...) -> dict

المتطلبات الأساسية: python-pptx, python-docx, Pillow, lxml.
يمكن استدعاء المولّد من المشروع أو تشغيل الملف مباشرة.
لا يعتمد توليد العرض الأساسي على الإنترنت؛ يحتاج أصول الغلاف المحلية المرفقة.
الأرقام ثابتة وفق نسخة البحث المقدمة، لا تُقرأ كقياس لحظي ولا كشهادة اعتماد.
"""
from __future__ import annotations

import argparse
import hashlib
from collections import Counter
from io import BytesIO
import json
import logging
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Mapping
import uuid
from zipfile import ZipFile

LOG = logging.getLogger(__name__)
RESEARCH_TITLE = "تطبيق الذكاء الاصطناعي في تصميم وبناء منظومات متعددة الوكلاء"
PROJECT_NAME = "Albaraa-AI-OS"
# المرجع: ملف Word المقدم، الفصل الثاني: جدول قياس الأداء، والملخص.
# delta هو التحسن النسبي (خفض للمؤشرين الأول والثالث)، لا فرق النقاط المئوية.
KPI_SNAPSHOT = (
    {"key": "time", "label": "زمن الإنجاز", "before": 180, "after": 12, "unit": "دقيقة", "delta": 93.3},
    {"key": "structure", "label": "دقة الهيكلة", "before": 68.0, "after": 96.0, "unit": "%", "delta": 41.2},
    {"key": "effort", "label": "الجهد اليدوي / الإشراف", "before": 100, "after": 10.5, "unit": "%", "delta": 89.5},
    {"key": "references", "label": "موثوقية التوثيق", "before": 72.0, "after": 98.5, "unit": "%", "delta": 36.8},
    {"key": "availability", "label": "استمرارية الخدمة", "before": 85.0, "after": 99.8, "unit": "%", "delta": 17.4},
)
# نسخة العرض الأكاديمي لا تضيف خدمات/قياسات إلى جدول نتائج البحث.
FACT_DEFAULTS = {
    "researcher_name": "البراء بن إسماعيل ميان",
    "degree": "دبلوم الذكاء الاصطناعي",
    "institution": "أكاديمية التعلّم بالرياض",
    "supervising_authority": "المؤسسة العامة للتدريب التقني والمهني",
    "submission_date_hijri": "1448/07/19هـ",
}

LAYERS = (
    ("القنوات والربط", "whatsapp_server.py / robotics_bridge.py", "استقبال الطلب والتواصل مع الأجهزة"),
    ("الأمن والحوكمة", "iam_gateway / safe_guard / vault_masking", "الصلاحيات وفحص المدخلات وإخفاء البيانات"),
    ("النواة والتنسيق", "orchestrator / event_bus / core_ai", "إدارة المهام والتنسيق بين الوحدات"),
    ("الذكاء والذاكرة", "rl_router / memory_engine / research_agent", "التوجيه والاسترجاع والوكلاء المتخصصون"),
    ("الوسائط والمخرجات", "arabic_nlp / office_tools / quality_engine", "فهم العربية وصناعة الملفات ومراجعتها"),
    ("الرصد والتقييم", "realtime_monitor / benchmark_lab / evolution_engine", "متابعة الأداء والاختبارات"),
)

# الربط مطابق لجدول المقررات في الفصل الثاني من البحث، وليس تخميناً من أسماء الملفات.
COURSES = (
    ("مقدمة في تطبيقات الحاسب", "core/config.py"),
    ("الخوارزميات والمنطق", "core/event_bus.py"),
    ("مقدمة في الذكاء الاصطناعي", "core/core_ai.py"),
    ("أساسيات البرمجة بالبايثون", "core/failover_cache.py"),
    ("تطبيقات الحاسب المتقدمة", "core/auto_scheduler.py"),
    ("علم البيانات وتحليلها", "security/audit_ledger.py"),
    ("خوارزميات البحث", "security/iam_gateway.py"),
    ("خوارزميات الذكاء الاصطناعي", "security/safe_guard.py"),
    ("تعلّم الآلة", "security/vault_masking.py"),
    ("أساسيات قواعد البيانات", "multimodal/arabic_nlp.py"),
    ("النظم الخبيرة", "multimodal/media_reader.py"),
    ("معالجة اللغات الطبيعية والصورة الرقمية", "multimodal/media_vision.py"),
    ("موضوعات مختارة في الذكاء الاصطناعي", "multimodal/office_tools.py"),
    ("التعلم العميق", "intelligence/ml_intent_anomaly.py"),
    ("التعلم المعزّز", "intelligence/rl_router.py"),
    ("الروبوتية", "channels/robotics_bridge.py"),
)

# 14 شريحة في 12 دقيقة، ثم تجربة 3 دقائق ونقاش 15 دقيقة على الشريحة الأخيرة.
PRESENTATION_SECONDS = (35, 45, 60, 60, 45, 45, 60, 60, 45, 55, 45, 60, 45, 60)
assert sum(PRESENTATION_SECONDS) == 720
for _kpi in KPI_SNAPSHOT:
    _relative = abs(_kpi["after"]-_kpi["before"])/_kpi["before"]*100
    assert round(_relative, 1) == _kpi["delta"], _kpi["key"]

P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

# -------------------- مطابقة البحث مع متطلبات الأكاديمية --------------------

def _normalized(value: str) -> str:
    value = re.sub(r"[\u064b-\u065f\u0670\u0640\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", str(value))
    value = value.translate(str.maketrans("أإآى", "اااي"))
    return re.sub(r"\s+", " ", value).strip()


def _all_docx_text(doc: Any) -> str:
    from docx.oxml.ns import qn
    # يشمل الجداول والغلاف النصي، لا الفهرس وحده.
    return "\n".join(n.text or "" for n in doc.element.body.iter(qn("w:t")))


def _toc_tables(doc: Any) -> list[Any]:
    result = []
    for table in doc.tables:
        if len(table.rows) < 2 or len(table.columns) != 3:
            continue
        header = _normalized(" ".join(c.text for c in table.rows[0].cells))
        if "رقم الصفحة" in header and ("موضوع" in header or "القسم" in header):
            result.append(table)
    return result


def _toc_rows(doc: Any):
    for table in _toc_tables(doc):
        for row in table.rows[1:]:
            label = row.cells[1].text.strip()
            if label:
                yield label, row.cells[2]


def _to_int_page(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        s = str(value).strip()
        return int(s) if re.fullmatch(r"\d+", s) else None
    except (TypeError, ValueError):
        return None


def inspect_research_docx(
    docx_path: str,
    *,
    rendered_pages: int | None = None,
    page_map: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """فحص بنيوي محلي وفق الصورة المرفقة لمتطلبات البحث.

    rendered_pages و page_map يجب أخذهما من النسخة النهائية بعد تحديث الحقول
    في Word أو من PDF المطبوع منها. العدّ التخزيني في DOCX ليس عدد صفحات موثوقاً.
    لا يختبر هذا الفحص صحة المراجع علمياً أو الأمان أو الامتثال القانوني.
    """
    from docx import Document
    if rendered_pages is not None and (type(rendered_pages) is not int or rendered_pages < 1):
        raise ValueError("عدد صفحات الطباعة يجب أن يكون عددًا صحيحًا موجبًا.")
    doc = Document(docx_path)
    # لا نعتمد عناوين الفهرس لإثبات وجود فصل: الفحص على فقرات المتن وحدها.
    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    heading_text = _normalized("\n".join(p for p in paragraphs if len(p) <= 220))
    all_text = _normalized(_all_docx_text(doc))
    headings = {
        "dedication": ("الاهداء",),
        "cv": ("السيرة الذاتية",),
        "acknowledgement": ("شكر وتقدير", "الشكر والتقدير"),
        "toc_heading": ("فهرس المحتويات",),
        "abstract": ("ملخص البحث",),
        "chapter_1": ("الفصل الاول", "الاطار العام للبحث"),
        "introduction": ("مقدمة البحث",),
        "problem": ("مشكلة البحث",),
        "importance": ("اهمية البحث",),
        "objectives": ("اهداف البحث",),
        "chapter_2": ("الفصل الثاني", "الاطار النظري والدراسة العملية"),
        "theory": ("متن الموضوع",),
        "sample": ("دراسة عينة",),
        "chapter_3": ("الفصل الثالث", "النتائج والتوصيات"),
        "comparison": ("مقارنة بين الدراسة النظرية والجوانب العملية",),
        "recommendations": ("التوصيات",),
        "conclusion": ("الخاتمة", "خاتمة البحث"),
        "references": ("قائمة المراجع", "المراجع والمصادر"),
        "appendices": ("الملاحق", "الملحق"),
    }
    both_required = {"chapter_1", "chapter_2", "chapter_3"}
    checks = {
        key: (all(_normalized(s) in heading_text for s in needles)
              if key in both_required else any(_normalized(s) in heading_text for s in needles))
        for key, needles in headings.items()
    }
    a4 = bool(doc.sections) and all(
        abs(s.page_width.mm - 210) <= 1 and abs(s.page_height.mm - 297) <= 1
        for s in doc.sections
    )
    # افحص حجم متن الفقرات الطويلة، مع استثناء العناوين والجداول ومتغيراتها.
    sizes: Counter[float | None] = Counter()
    for paragraph in doc.paragraphs:
        if len(paragraph.text.strip()) < 180:
            continue
        for run in paragraph.runs:
            if not run.text.strip():
                continue
            size = run.font.size or paragraph.style.font.size
            sizes[round(size.pt, 2) if size else None] += len(run.text.strip())
    known = sum(v for k, v in sizes.items() if k is not None)
    total = sum(sizes.values())
    # فحص مبدئي فقط: لا يدّعي التحقق من كل مكونات التنسيق أو حجم التشكيل المركب.
    font_14 = bool(total and known == total and sizes.get(14.0, 0) == total)
    cover_text = _normalized("\n".join(paragraphs[:5]) + " " + " ".join(
        cell.text for table in doc.tables[:2] for row in table.rows for cell in row.cells
    ))
    cover_drawings = sum(len(t._tbl.xpath(".//w:drawing")) for t in doc.tables[:2])
    checks.update({
        "arabic_content": bool(re.search(r"[\u0600-\u06ff]", all_text)),
        "a4": a4,
        "body_font_14": font_14,
        "cover_title": _normalized(RESEARCH_TITLE) in cover_text,
        "cover_researcher": "اعداد المتدرب" in cover_text,
        "cover_specialization": "دبلوم الذكاء الاصطناعي" in cover_text,
        "cover_logo_present": cover_drawings > 0,
        "minimum_40_pages": (rendered_pages >= 40 if type(rendered_pages) is int else None),
    })
    toc = list(_toc_rows(doc))
    normalized_map = {_normalized(k): _to_int_page(v) for k, v in (page_map or {}).items()}
    blanks, invalid, mismatched = [], [], []
    for label, cell in toc:
        page = _to_int_page(cell.text)
        if not cell.text.strip():
            blanks.append(label)
        elif page is None or page < 1 or (rendered_pages is not None and page > rendered_pages):
            invalid.append(label)
        if normalized_map and (page is None or normalized_map.get(_normalized(label)) != page):
            mismatched.append(label)
    checks["toc_numbers_present"] = bool(toc) and not blanks and not invalid
    checks["toc_pages_verified"] = (
        bool(toc) and not mismatched and not invalid and not blanks
        if normalized_map else None
    )
    return {
        "checks": checks,
        "rendered_pages": rendered_pages,
        "body_font_character_counts": {str(k): v for k, v in sizes.items()},
        "toc_entries": len(toc),
        "toc_missing": blanks,
        "toc_invalid": invalid,
        "toc_mismatch": mismatched,
        "missing_or_unverified": [k for k, v in checks.items() if v is not True],
        "structural_checks_passed": all(v is True for v in checks.values()),
        "scope": "فحص بنيوي؛ يلزم تحقق بشري من المراجع والنتائج والخصوصية وأرقام الصفحات.",
    }


def _patch_docx_toc_and_typos(
    docx_path: str,
    total_pages: int,
    *,
    page_map: Mapping[str, int] | None = None,
) -> None:
    """يحافظ على واجهة الدالة السابقة؛ لا يختلق صفحات أو يغيّر نسب البحث.

    يحدّث عمود الفهرس فقط إذا تسلّم خريطة فعلية مكتملة من النسخة النهائية.
    تنبيه: لا تستخدم عدد صفحات تقديرياً. أعد فحص ترقيم Word بعد التعديل.
    """
    if not page_map:
        LOG.info("لم يُعدّل Word: لا توجد خريطة صفحات متحققة.")
        return
    from docx import Document
    from docx.shared import Pt
    doc = Document(docx_path)
    page_lookup = {_normalized(k): _to_int_page(v) for k, v in page_map.items()}
    rows = list(_toc_rows(doc))
    if not rows:
        raise ValueError("لم يُعثر على جدول فهرس مطابق.")
    updates = []
    for label, cell in rows:
        page = page_lookup.get(_normalized(label))
        if page is None or type(total_pages) is not int or not 1 <= page <= total_pages:
            raise ValueError(f"رقم صفحة غير موثق للقسم: {label}")
        updates.append((cell, page))
    # لا نسوّي 100.5% إلى 10.5% تلقائياً؛ تُراجع أي مخالفة مع أدلة القياس.
    for cell, page in updates:
        paragraph = cell.paragraphs[0]
        if paragraph.runs:
            paragraph.runs[0].text = str(page)
            for run in paragraph.runs[1:]:
                run.text = ""
        else:
            run = paragraph.add_run(str(page))
            run.font.name = "Traditional Arabic"
            run.font.size = Pt(14)
    target = Path(docx_path)
    tmp = target.with_name(f".{target.stem}.{uuid.uuid4().hex}.docx")
    try:
        doc.save(str(tmp))
        # قراءة الملف قبل الاستبدال ثم حفظ ذري؛ لا يترك مستنداً ناقصاً.
        Document(str(tmp))
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def certify_and_patch_docx(
    full_text: str,
    docx_path: str = "",
    title: str = RESEARCH_TITLE,
    *,
    rendered_pages: int | None = None,
    page_map: Mapping[str, int] | None = None,
    pdpl_compliant: bool = False,
    key_rotation_active: bool = False,
    human_reviewed: bool = False,
) -> dict[str, Any]:
    """يحافظ على بنية النتيجة القديمة؛ لا يصدر شهادة 100% تلقائياً.

    لا يلمس الملف دون خريطة صفحات فعلية؛ ولا يرسل سجل اعتماد إيجابي
    إلا بعد الفحص البنيوي وتأكيد المراجع والنتائج والأمن من المسؤول.
    """
    if docx_path and not Path(docx_path).is_file():
        raise FileNotFoundError(docx_path)
    if page_map and not docx_path:
        raise ValueError("أرسل مسار Word لتطبيق خريطة الصفحات.")
    if page_map:
        if type(rendered_pages) is not int or rendered_pages < 1:
            raise ValueError("يلزم عدد صفحات النسخة المطبوعة فعلياً.")
        _patch_docx_toc_and_typos(docx_path, rendered_pages, page_map=page_map)
    structural = inspect_research_docx(docx_path, rendered_pages=rendered_pages,
                                      page_map=page_map) if docx_path else None
    source_text = full_text
    if docx_path:
        from docx import Document
        source_text = _all_docx_text(Document(docx_path))
    validation: dict[str, Any] = {"quality_score": None, "estimated_pages": None}
    try:
        from multimodal.quality_engine import validate_research_document
    except ImportError:
        validation["quality_engine_warning"] = "محرك الجودة غير متاح خارج المشروع."
    else:
        try:
            report = validate_research_document(source_text)
            if isinstance(report, Mapping):
                validation.update(report)
            else:
                validation["quality_engine_warning"] = "محرك الجودة أعاد نتيجة غير متوقعة."
        except Exception as exc:
            LOG.warning("تعذّر التحقق عبر محرك الجودة: %s", type(exc).__name__)
            validation["quality_engine_warning"] = "تعذّر تشغيل محرك الجودة."
    validation["structural_review"] = structural
    cert: dict[str, Any] = {"approved": False, "status": "needs_review",
                           "reason": "يلزم فحص الملف النهائي والأدلة البشرية والأمنية؛ لا توجد شهادة تلقائية."}
    if (structural and structural["structural_checks_passed"] and human_reviewed is True
            and pdpl_compliant is True and key_rotation_active is True
            and isinstance(validation.get("quality_score"), (int, float))
            and validation.get("passed") is True
            and not validation.get("quality_engine_warning")):
        try:
            from security.audit_ledger import AUDIT_LEDGER
            result = AUDIT_LEDGER.certify_research_compliance(
                document_title=title,
                quality_score=validation["quality_score"],
                page_count_estimate=rendered_pages,
                pdpl_compliant=pdpl_compliant,
                key_rotation_active=key_rotation_active,
            )
            if isinstance(result, Mapping):
                cert = dict(result)
        except Exception as exc:
            LOG.warning("تعذّر تسجيل اعتماد البحث: %s", type(exc).__name__)
            cert["reason"] = "تعذّر التحقق من سجل التدقيق."
    return {"validation": validation, "certification": cert,
            "ready_for_presentation": cert.get("approved") is True}


# -------------------- الصور والحركات --------------------

def _generate_ai_3d_illustration(prompt_en: str, tag: str) -> str:
    """اختياري: يستخدم مزوّد الصور الموجود في المشروع دون إرسال بيانات شخصية."""
    try:
        from core.core_ai import ai_generate_image
        from PIL import Image
        data = ai_generate_image(
            "Editorial 3D illustration, matte navy, subtle warm gold and muted turquoise, "
            "one clear subject, no text, no logo, no watermark. " + prompt_en
        )
        if not isinstance(data, (bytes, bytearray)) or not 1024 < len(data) <= 20_000_000:
            return ""
        with Image.open(BytesIO(data)) as img:
            img.verify()
        with Image.open(BytesIO(data)) as img:
            buf = BytesIO()
            img.convert("RGB").save(buf, format="PNG")
            data = buf.getvalue()
        # اسم وامتداد صالحان لمختلف مدخلات PIL. يحذف المولّد الملف في finally.
        with tempfile.NamedTemporaryFile(prefix="albaraa_" + re.sub(r"[^a-zA-Z0-9_-]", "", tag)[:30] + "_",
                                        suffix=".png", delete=False) as fh:
            fh.write(data)
            return fh.name
    except Exception as exc:
        LOG.warning("الصورة الاختيارية غير متاحة: %s", type(exc).__name__)
        return ""


def _p(parent: Any, tag: str, **attrs: Any) -> Any:
    from lxml import etree
    el = etree.Element(f"{{{P_NS}}}{tag}", {k: str(v) for k, v in attrs.items()})
    if parent is not None:
        parent.append(el)
    return el


def _apply_cinematic_morph_v2(
    slide: Any,
    duration_ms: int = 850,
    shape_ids: list[int] | None = None,
) -> None:
    """اسم متوافق مع القديم؛ Fade قياسي آمن بدلاً من Morph XML التجريبي.

    يعرض مجموعات محددة بتتابع خفيف تلقائي (لا يحرك الخلفية والعناوين).
    لا يضبط تقدماً آلياً للشرائح. التوقيت الفعلي بيد المقدم.
    """
    from lxml import etree
    root = slide._element
    # ترتيب OOXML: cSld, clrMapOvr, transition, timing, extLst.
    for old in list(root):
        local = etree.QName(old).localname
        if local in ("transition", "timing"):
            root.remove(old)
        elif local == "AlternateContent" and old.xpath(".//*[local-name()='transition']"):
            root.remove(old)
    transition = _p(None, "transition", spd="med" if duration_ms >= 550 else "fast", advClick="1")
    _p(transition, "fade")
    ext = root.find(f"{{{P_NS}}}extLst")
    index = list(root).index(ext) if ext is not None else len(root)
    root.insert(index, transition)
    ids = list(dict.fromkeys(int(i) for i in (shape_ids or [])))
    available = {shape.shape_id for shape in slide.shapes}
    ids = [i for i in ids if i in available][:6]
    if not ids:
        return
    timing = _p(None, "timing")
    root.insert(index + 1, timing)
    tn = _p(timing, "tnLst")
    par = _p(tn, "par")
    r = _p(par, "cTn", id=1, dur="indefinite", restart="never", nodeType="tmRoot")
    root_children = _p(r, "childTnLst")
    seq = _p(root_children, "seq", concurrent="1", nextAc="seek")
    main = _p(seq, "cTn", id=2, dur="indefinite", nodeType="mainSeq")
    children = _p(main, "childTnLst")
    nid = 3
    # كل مجموعة داخل حاوية بداية واحدة؛ مدتها قصيرة ولا تحجب العنوان.
    step = _p(children, "par")
    st = _p(step, "cTn", id=nid, fill="hold")
    nid += 1
    _p(_p(st, "stCondLst"), "cond", delay="0")
    st_children = _p(st, "childTnLst")
    for i, sid in enumerate(ids):
        parallel = _p(st_children, "par")
        ct = _p(parallel, "cTn", id=nid, fill="hold")
        nid += 1
        _p(_p(ct, "stCondLst"), "cond", delay=str(i * 230))
        ct_children = _p(ct, "childTnLst")
        effect_par = _p(ct_children, "par")
        effect = _p(effect_par, "cTn", id=nid, presetID="10", presetClass="entr",
                    presetSubtype="0", fill="hold", nodeType="withEffect")
        nid += 1
        _p(_p(effect, "stCondLst"), "cond", delay="0")
        eff_children = _p(effect, "childTnLst")
        setting = _p(eff_children, "set")
        beh = _p(setting, "cBhvr")
        bt = _p(beh, "cTn", id=nid, dur="1", fill="hold")
        nid += 1
        _p(_p(bt, "stCondLst"), "cond", delay="0")
        _p(_p(beh, "tgtEl"), "spTgt", spid=sid)
        _p(_p(beh, "attrNameLst"), "attrName").text = "style.visibility"
        _p(_p(setting, "to"), "strVal", val="visible")
        anim = _p(eff_children, "animEffect", transition="in", filter="fade")
        beh = _p(anim, "cBhvr")
        _p(beh, "cTn", id=nid, dur="380", fill="hold")
        nid += 1
        _p(_p(beh, "tgtEl"), "spTgt", spid=sid)
    for tag, event in (("prevCondLst", "onPrev"), ("nextCondLst", "onNext")):
        cond = _p(_p(seq, tag), "cond", evt=event, delay="0")
        _p(_p(cond, "tgtEl"), "sldTgt")


def _set_speaker_notes(slide: Any, timing_badge: str, script: str) -> None:
    tf = slide.notes_slide.notes_text_frame
    if tf is None:
        raise RuntimeError("القالب لا يحتوي على موضع ملاحظات المتحدث.")
    tf.clear()
    entries = [timing_badge, *script.strip().splitlines()]
    for idx, text in enumerate(entries):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.text = text
        p._p.get_or_add_pPr().set("rtl", "1")


# -------------------- مولّد العرض --------------------

# الألوان والخط ثابتة لتفادي تشتيت العرض. جميع المخططات الأساسية قابلة للتعديل.
FONT = "Arial"
W, H = 13.333333, 7.5
NAVY = "10253E"
DEEP = "0B1B2E"
PANEL = "19354E"
GOLD = "EBC271"
TEAL = "137F81"
MINT = "9CD8C7"
IVORY = "F8F7F2"
WHITE = "FFFFFF"
INK = "13293B"
MUTED = "536779"
LIGHT = "CBD8E4"
LINE = "D9E2E7"
GRAYBAR = "ACBBC5"
AMBER = "9F6817"


def _rgb(value: str):
    from pptx.dml.color import RGBColor
    return RGBColor.from_string(value)


def _facts() -> dict[str, str]:
    # الثوابت الأكاديمية من مستند البحث؛ تسمح إعدادات المشروع بالقيم المعتمدة لديه.
    facts = dict(FACT_DEFAULTS)
    try:
        from core.config import PROJECT_FACTS
        if isinstance(PROJECT_FACTS, Mapping):
            for key in facts:
                if PROJECT_FACTS.get(key):
                    facts[key] = str(PROJECT_FACTS[key]).strip()
    except ImportError:
        pass
    return facts


def _fmt_time(t: int) -> str:
    return f"{t // 60:02d}:{t % 60:02d}"


class _Deck:
    def __init__(self, animations: bool = True, brand: str = PROJECT_NAME):
        from pptx import Presentation
        from pptx.util import Inches
        self.prs = Presentation()
        self.prs.slide_width = Inches(W)
        self.prs.slide_height = Inches(H)
        self.blank = self.prs.slide_layouts[6]
        self.animations = animations
        self.brand = brand
        self.clock = 0

    def _shapes(self, slide_or_shapes: Any):
        return slide_or_shapes.shapes if hasattr(slide_or_shapes, "shapes") else slide_or_shapes

    def shape(self, target: Any, x: float, y: float, w: float, h: float, *,
              color: str, stroke: str | None = None, radius: bool = False,
              kind: Any = None, name: str | None = None):
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.util import Inches, Pt
        from pptx.oxml.xmlchemy import OxmlElement
        if kind is None:
            kind = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
        s = self._shapes(target).add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
        if radius and len(s.adjustments):
            s.adjustments[0] = .12
        s.fill.solid()
        s.fill.fore_color.rgb = _rgb(color)
        s._element.spPr.append(OxmlElement("a:effectLst"))
        if stroke:
            s.line.color.rgb = _rgb(stroke)
            s.line.width = Pt(1.1)
        else:
            s.line.fill.background()
        if name:
            s.name = name
        return s

    def line(self, target: Any, x1: float, y1: float, x2: float, y2: float,
             color: str, width: float = 1.5):
        from pptx.enum.shapes import MSO_CONNECTOR
        from pptx.util import Inches, Pt
        s = self._shapes(target).add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1),
                                               Inches(x2), Inches(y2))
        s.line.color.rgb = _rgb(color)
        s.line.width = Pt(width)
        return s

    def text(self, target: Any, text: str, x: float, y: float, w: float, h: float,
             *, size: float = 21, bold: bool = False, color: str = INK,
             align: str = "right", rtl: bool | None = None,
             name: str | None = None, valign: str = "middle"):
        from pptx.enum.text import PP_ALIGN, MSO_ANCHOR, MSO_AUTO_SIZE
        from pptx.util import Inches, Pt
        from pptx.oxml.xmlchemy import OxmlElement
        s = self._shapes(target).add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        if name:
            s.name = name
        tf = s.text_frame
        tf.clear()
        tf.word_wrap = True
        tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.margin_left = tf.margin_right = Inches(.045)
        tf.margin_top = tf.margin_bottom = Inches(.025)
        tf.vertical_anchor = MSO_ANCHOR.TOP if valign == "top" else MSO_ANCHOR.MIDDLE
        for i, line in enumerate(str(text).split("\n")):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = {"right": PP_ALIGN.RIGHT, "left": PP_ALIGN.LEFT,
                           "center": PP_ALIGN.CENTER}[align]
            p.space_before = p.space_after = Pt(0)
            p.line_spacing = 1.08
            is_rtl = bool(re.search(r"[\u0600-\u06ff]", line)) if rtl is None else rtl
            p._p.get_or_add_pPr().set("rtl", "1" if is_rtl else "0")
            run = p.add_run()
            run.text = line
            f = run.font
            f.name = FONT
            f.size = Pt(size)
            f.bold = bold
            f.color.rgb = _rgb(color)
            rpr = run._r.get_or_add_rPr()
            rpr.set("lang", "ar-SA" if is_rtl else "en-US")
            # PowerPoint يستخدم خط complex-script عند عرض العربية.
            for tag in ("ea", "cs"):
                el = rpr.find(f"{{{A_NS}}}{tag}")
                if el is None:
                    el = OxmlElement("a:" + tag)
                    rpr.append(el)
                el.set("typeface", FONT)
        return s

    def group(self, slide: Any, name: str):
        g = slide.shapes.add_group_shape()
        g.name = name
        return g

    def circle(self, target: Any, x: float, y: float, d: float, color: str,
               stroke: str | None = None):
        from pptx.enum.shapes import MSO_SHAPE
        return self.shape(target, x,y,d,d,color=color,stroke=stroke,kind=MSO_SHAPE.OVAL)

    def arrow(self, target: Any, x: float, y: float, w: float, h: float, *,
              color: str = TEAL, direction: str = "left"):
        from pptx.enum.shapes import MSO_SHAPE
        kind = {"left": MSO_SHAPE.LEFT_ARROW, "right": MSO_SHAPE.RIGHT_ARROW,
                "down": MSO_SHAPE.DOWN_ARROW}[direction]
        return self.shape(target,x,y,w,h,color=color,kind=kind)

    def picture(self, target: Any, source: Any, x: float, y: float, w: float, h: float,
                *, cover: bool = False):
        """يحتوي الصورة داخل حدودها أو يقصها مركزياً، دون تشويه النسبة."""
        from PIL import Image
        from pptx.util import Inches
        src = BytesIO(source) if isinstance(source, bytes) else source
        with Image.open(src) as img:
            iw, ih = img.size
        if hasattr(src, "seek"):
            src.seek(0)
        shapes = self._shapes(target)
        if not cover:
            ratio = min(w / iw, h / ih)
            dw, dh = iw * ratio, ih * ratio
            return shapes.add_picture(src, Inches(x+(w-dw)/2), Inches(y+(h-dh)/2),
                                      width=Inches(dw), height=Inches(dh))
        sh = shapes.add_picture(src, Inches(x), Inches(y), width=Inches(w), height=Inches(h))
        src_ratio, dst_ratio = iw/ih, w/h
        if src_ratio > dst_ratio:
            sh.crop_left = sh.crop_right = (1 - dst_ratio/src_ratio) / 2
        else:
            sh.crop_top = sh.crop_bottom = (1 - src_ratio/dst_ratio) / 2
        return sh

    def new(self, title: str = "", subtitle: str = "", *, dark: bool = False,
            source: str = "", cover: bool = False):
        slide = self.prs.slides.add_slide(self.blank)
        bg = slide.background.fill
        bg.solid()
        bg.fore_color.rgb = _rgb(DEEP if dark else IVORY)
        if not cover:
            self.shape(slide, 12.78,.45,.08, .92, color=GOLD if dark else TEAL)
            self.text(slide, title, .62,.38,11.94,.74,size=32,bold=True,
                      color=WHITE if dark else NAVY,name="Title")
            if subtitle:
                self.text(slide,subtitle,.62,1.15,11.94,.47,size=17,
                          color=LIGHT if dark else MUTED,name="Subtitle",valign="top")
            self.shape(slide,.58,7.04,12.16,.018,color=PANEL if dark else LINE)
            self.text(slide,self.brand,.61,7.09,2.35,.23,size=10.5,
                      color=LIGHT if dark else MUTED,align="left",rtl=False)
            self.text(slide,str(len(self.prs.slides)).zfill(2),12.15,7.09,.56,.23,
                      size=10.5,bold=True,color=GOLD if dark else TEAL,align="right",rtl=False)
            if source:
                self.text(slide,source,3.0,7.07,8.93,.26,size=10.5,
                          color=LIGHT if dark else MUTED,name="Source")
        return slide

    def finish(self, slide: Any, seconds: int, script: str, sources: str, *,
               groups: list[Any] | None = None, demo: bool = False):
        start = self.clock
        self.clock += seconds
        label = f"{_fmt_time(start)} - {_fmt_time(self.clock)}"
        if demo:
            label += " تجربة حية، ثم 15:00 - 30:00 أسئلة ومناقشة"
        _set_speaker_notes(slide,label,
                           script + ("\n\nالمصادر: " + sources if sources else ""))
        if self.animations:
            _apply_cinematic_morph_v2(slide, shape_ids=[g.shape_id for g in groups] if groups else [])

    def callout(self, target: Any, title: str, body: str, x: float, y: float, w: float, h: float,
                *, accent: str = TEAL, dark: bool = False):
        self.shape(target,x,y,w,h,color=PANEL if dark else WHITE,stroke=None if dark else LINE,radius=True)
        self.shape(target,x+w-.10,y+.18,.05,h-.36,color=accent)
        self.text(target,title,x+.18,y+.14,w-.44,.49,size=23,bold=True,color=GOLD if dark else NAVY)
        self.text(target,body,x+.18,y+.72,w-.44,h-.84,size=17,color=LIGHT if dark else MUTED,valign="top")

    def icon(self, target: Any, kind: str, x: float, y: float, *, dark: bool = False):
        """أيقونة هندسية بسيطة من أشكال PowerPoint الأصلية (قابلة للتعديل)."""
        from pptx.enum.shapes import MSO_SHAPE
        accent = GOLD if dark else TEAL
        base = PANEL if dark else "E4F2EE"
        self.circle(target,x,y,.75,base)
        if kind in ("doc","research"):
            self.shape(target,x+.21,y+.15,.33,.44,color=accent,radius=False)
            for dy in (.24,.32,.40):
                self.line(target,x+.27,y+dy,x+.47,y+dy,base,1.7)
            if kind=="research":
                self.circle(target,x+.43,y+.38,.18,base,accent)
                self.line(target,x+.57,y+.52,x+.65,y+.61,accent,1.6)
        elif kind=="data":
            for i,h in enumerate((.16,.29,.41)):
                self.shape(target,x+.18+i*.14,y+.56-h,.09,h,color=accent)
        elif kind=="code":
            self.text(target,"</>",x+.06,y+.10,.63,.52,size=18,bold=True,color=accent,align="center",rtl=False)
        elif kind=="sound":
            for i,h in enumerate((.15,.31,.45,.31,.15)):
                self.shape(target,x+.12+i*.105,y+.375-h/2,.065,h,color=accent,radius=True)
        elif kind=="security":
            self.shape(target,x+.22,y+.32,.31,.23,color=accent,radius=True)
            self.shape(target,x+.29,y+.17,.17,.19,color=base,stroke=accent,radius=True)
        else:
            self.circle(target,x+.27,y+.27,.21,accent)
            for a,b in ((.16,.16),(.51,.16),(.16,.51),(.51,.51)):
                self.line(target,x+.375,y+.375,x+a+.04,y+b+.04,accent,1.2)
                self.circle(target,x+a,y+b,.08,accent)

    def art_network(self, slide: Any, *, x: float, y: float, w: float, h: float):
        """مشهد توضيحي رمزي للوكلاء، بديل آمن للصورة السحابية."""
        # نواة كبيرة ومجموعة عُقد حولها. الرسم تجريدي وليس لقطة من النظام.
        cx, cy = x+w/2, y+h/2
        for r, col in ((2.3,"17334B"),(1.65,"24465C")):
            self.circle(slide,cx-r/2,cy-r/2,r,DEEP,col)
        nodes = ((.16,.22),(.49,.10),(.83,.24),(.18,.76),(.51,.88),(.84,.72))
        for i,(px,py) in enumerate(nodes):
            xx,yy=x+w*px,y+h*py
            self.line(slide,cx,cy,xx,yy,"48667A",2)
            self.circle(slide,xx-.34,yy-.34,.68,PANEL,GOLD if i==1 else MINT)
            self.circle(slide,xx-.10,yy-.10,.20,GOLD if i==1 else MINT)
        self.circle(slide,cx-.74,cy-.74,1.48,TEAL,GOLD)
        self.circle(slide,cx-.51,cy-.51,1.02,NAVY)
        self.text(slide,"AI",cx-.5,cy-.34,1.0,.68,size=31,color=GOLD,bold=True,align="center",rtl=False)

    def check_geometry(self):
        # العناوين والبطاقات مصممة بأبعاد ثابتة. لا نتجاهل أي شكل خارج اللوحة.
        tol = 1900
        for index, slide in enumerate(self.prs.slides, 1):
            seen = set()
            for shape in slide.shapes:
                if shape.shape_id in seen:
                    raise ValueError(f"معرّف شكل متكرر في الشريحة {index}.")
                seen.add(shape.shape_id)
                if (shape.left < -tol or shape.top < -tol or
                        shape.left + shape.width > self.prs.slide_width + tol or
                        shape.top + shape.height > self.prs.slide_height + tol):
                    raise ValueError(f"عنصر خارج حدود الشريحة {index}: {shape.name}")

    def save(self, output: Path, *, defense: bool = True) -> str:
        self.check_geometry()
        if defense and (len(self.prs.slides) != 15 or self.clock != 900):
            raise RuntimeError("العرض يجب أن يكون 15 شريحة و15 دقيقة قبل النقاش.")
        output.parent.mkdir(parents=True,exist_ok=True)
        temp = output.with_name(f".{output.stem}.{uuid.uuid4().hex}.pptx")
        try:
            self.prs.save(str(temp))
            with ZipFile(temp) as z:
                if z.testzip() is not None:
                    raise RuntimeError("تعذر التحقق من سلامة ملف PowerPoint.")
            from pptx import Presentation
            verified = Presentation(str(temp))
            if len(verified.slides) != len(self.prs.slides) or not all(s.has_notes_slide for s in verified.slides):
                raise RuntimeError("ملف العرض غير مكتمل أو الملاحظات غير موجودة.")
            os.replace(temp,output)
        finally:
            temp.unlink(missing_ok=True)
        return str(output)


ASSET_DIR = Path(__file__).resolve().parent.parent / "assets" / "presentation"


# ٦. الشعارات الرسمية: ترتيب ثابت بحسب أسماء الملفات المعتمدة من صاحب المشروع.
_OFFICIAL_LOGO_NAMES = ("IMG_0486.jpeg", "IMG_0484.jpeg")  # المؤسسة، ثم الأكاديمية


def _logo_bytes() -> list[bytes]:
    """لا بحث خارجي ولا تعويض شعار مفقود بصورة أخرى."""
    from PIL import Image
    result = []
    seen = set()
    for filename in _OFFICIAL_LOGO_NAMES:
        path = ASSET_DIR.parent / "logos" / filename
        try:
            if not 500 < path.stat().st_size <= 10_000_000:
                raise ValueError("invalid size")
            data = path.read_bytes()
            with Image.open(BytesIO(data)) as image:
                if image.format != "JPEG" or image.width * image.height > 20_000_000:
                    raise ValueError("invalid image")
                image.verify()
            digest = hashlib.sha256(data).digest()
            if digest in seen:
                raise ValueError("duplicate image")
            seen.add(digest)
            result.append(data)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise ValueError(f"الشعار الرسمي غير صالح أو غير موجود: assets/logos/{filename}") from exc
    return result


def _project_logos() -> list[Any]:
    # نحافظ على واجهة الاستدعاء السابقة دون استخدام البحث التلقائي القديم.
    return _logo_bytes()


def build_cinematic_3d_defense_deck(
    out_path: str = "",
    *,
    animations: bool = True,
    use_ai_images: bool = False,
    cover_image: str = "",
    use_project_logos: bool = False,
) -> str:
    """توليد 15 شريحة، مع حفظ ذري وإرجاع مسار PPTX.

    الافتراضي لا يحتاج إلى اتصالات سحابية. استخدم use_ai_images=True اختيارياً
    لاستدعاء ai_generate_image في مشروعك أو cover_image لمسار صورة تملكها.
    الملاحظات تحوي نص إلقاء سعودي طبيعي ومصادر كل شريحة.
    """
    facts = _facts()
    d = _Deck(animations=animations)
    output = Path(out_path).expanduser() if out_path else (
        Path(tempfile.gettempdir()) / f"Albaraa_AI_OS_Defense_{uuid.uuid4().hex[:8]}.pptx"
    )
    if output.suffix.lower() != ".pptx":
        raise ValueError("مسار الإخراج يجب أن ينتهي بـ .pptx")
    temporary: list[str] = []
    try:
        # 1) الغلاف: اسم البحث كما ورد في Word + هيكل الجلسة في الملاحظات.
        s = d.new(dark=True,cover=True)
        # مساحة بصرية واحدة على اليسار، وبيانات البحث على اليمين.
        d.shape(s,0,0,5.18,H,color=NAVY)
        d.shape(s,5.18,0,.035,H,color=GOLD)
        art = cover_image
        if not art and use_ai_images:
            art = _generate_ai_3d_illustration(
                "A central computer orchestration node connecting several distinct small workstation "
                "modules, visual metaphor for a coordinated digital team, vertical composition", "cover")
            if art:
                temporary.append(art)
        if not art:
            art = str(ASSET_DIR / "cover.jpg") if (ASSET_DIR / "cover.jpg").is_file() else ""
        if art:
            try:
                d.picture(s,art,.03,.30,5.10,6.33,cover=False)
            except Exception:
                LOG.warning("تعذر إدراج صورة الغلاف؛ استُخدم الرسم الأصلي.")
                d.art_network(s,x=.55,y=1.55,w=4.05,h=4.3)
        else:
            d.art_network(s,x=.55,y=1.55,w=4.05,h=4.3)
        logos = _project_logos() if use_project_logos else _logo_bytes()
        for i, logo in enumerate(logos):
            xx=7.02-i*1.38
            d.shape(s,xx,.34,1.22,.82,color=WHITE,radius=True)
            d.picture(s,logo,xx+.07,.39,1.08,.72)
        d.text(s,"بحث التدريب التعاوني",8.6,.41,4.07,.64,size=17,color=GOLD,bold=True)
        d.text(s,RESEARCH_TITLE,5.64,1.38,7.04,1.80,size=33,bold=True,color=WHITE,name="Title")
        d.text(s,"دراسة حالة نظام",5.65,3.27,7.02,.44,size=21,color=LIGHT)
        d.text(s,PROJECT_NAME,5.64,3.76,7.04,.84,size=38,bold=True,color=GOLD,align="right",rtl=False)
        d.shape(s,5.65,4.72,7.02,.025,color="48667A")
        d.text(s,"إعداد المتدرب: "+facts["researcher_name"],5.66,4.90,7.01,.44,size=20,bold=True,color=WHITE)
        d.text(s,facts["degree"]+"\n"+facts["institution"],5.66,5.42,7.01,.75,size=18,color=LIGHT)
        d.text(s,facts["supervising_authority"]+"\nالإدارة العامة للتدريب الأهلي بالرياض",5.66,6.23,7.01,.60,size=13.5,color=LIGHT)
        d.text(s,"تاريخ التسليم: "+facts["submission_date_hijri"],5.66,6.94,7.01,.32,size=14,color=GOLD)
        d.text(s,"تصوّر توضيحي للمنظومة",.58,6.83,4.02,.31,size=12,color=LIGHT,align="center")
        d.text(s,"قالب تاريخي — ليس عرض البحث النهائي",.55,.05,4.1,.25,size=12,color=GOLD,align="center")
        d.finish(s,35,"السلام عليكم ورحمة الله وبركاته. معكم البراء بن إسماعيل ميان. خلال تدريبي التعاوني اشتغلت على فكرة نظام يساعد في إنجاز المهام البحثية والمكتبية عن طريق فريق من الوكلاء المتخصصين. بعرض لكم المشكلة والفكرة وطريقة العمل والنتائج خلال 12 دقيقة، وبعدها تجربة حية قصيرة، ثم نفتح باب الأسئلة.",
                 "Word: الغلاف والملخص. العرض السابق: توزيع الجلسة 12 + 3 + 15 دقيقة. مشهد الغلاف التوضيحي مولّد، وليس لقطة تشغيل حقيقية.")

        # 2) لماذا المشروع؟
        s=d.new("المشكلة: وقت طويل وعمل يدوي متكرر","هدف البحث هو تحسين كفاءة المهام مع الحفاظ على جودة المخرجات.",
                source="المصدر: البحث، الفصل الأول (مشكلة البحث وأهدافه)")
        metrics=[("180","دقيقة","زمن المهمة قبل التطبيق"),("100%","","الاعتماد على العمل اليدوي"),("68%","","دقة الهيكلة قبل التطبيق")]
        for i,(v,u,l) in enumerate(metrics):
            x=8.73-i*4.04
            d.shape(s,x,1.96,3.77,2.60,color=WHITE,stroke=LINE,radius=True)
            d.text(s,v,x+.17,2.22,3.43,.91,size=39,bold=True,color=TEAL,align="center",rtl=False)
            if u:d.text(s,u,x+.17,3.06,3.43,.35,size=17,color=MUTED,align="center")
            d.text(s,l,x+.18,3.49,3.41,.73,size=19,bold=True,color=NAVY,align="center")
        d.shape(s,.65,4.91,12.03,1.52,color=NAVY,radius=True)
        d.text(s,"السؤال البحثي",9.47,5.02,2.84,.38,size=19,bold=True,color=GOLD)
        d.text(s,"كيف نوزّع المهام على وكلاء لتقليل الوقت والجهد وتحسين التوثيق؟",
               .94,5.53,11.43,.68,size=23,bold=True,color=WHITE)
        d.finish(s,45,"الفكرة بدأت من مشكلة بسيطة. لما أجهز تقرير، أتنقل بين البحث والكتابة والتنسيق والمراجعة. البحث وثّق زمن 180 دقيقة ودقة هيكلة 68 بالمئة في الوضع السابق. هدفي كان أقلل الخطوات المتكررة وأرفع جودة العمل مع إبقاء الإشراف البشري.",
                 "Word: الفصل الأول، المقدمة والمشكلة والأهمية والأهداف. جدول مؤشرات الأداء.")

        # 3) الفكرة أولاً: رحلة واضحة من يمين الشاشة إلى اليسار.
        s=d.new("كيف يشتغل النظام؟","مثال توضيحي: «أبي تقريرًا مرتبًا عن موضوع تدريبي مع مراجع».",
                dark=True,source="المصدر: البحث، الفصل الثاني (التخطيط والتفويض والتوجيه)")
        steps=[("ترسل طلبك","باللغة التي تستخدمها يوميًا","doc"),("يفهم وينظّم","يحدد المطلوب ويوجّه المهمة","network"),
               ("الوكلاء ينفّذون","بحث أو كتابة أو برمجة","research"),("يفحص ويسلّم","يراجع المخرج قبل عرضه","security")]
        groups=[]
        for i,(label,body,ik) in enumerate(steps):
            x=9.72-i*3.04
            g=d.group(s,f"رحلة الطلب {i+1}");groups.append(g)
            d.shape(g,x,2.04,2.84,3.30,color=PANEL,radius=True)
            d.icon(g,ik,x+1.045,2.34,dark=True)
            d.text(g,label,x+.14,3.27,2.56,.59,size=21,bold=True,color=WHITE,align="center")
            d.text(g,body,x+.17,4.02,2.50,.89,size=16,color=LIGHT,align="center")
            if i<3:d.arrow(s,x-.19,3.65,.17,.24,color=GOLD)
        d.text(s,"المستخدم يبقى صاحب القرار النهائي",.76,5.76,11.82,.62,size=24,bold=True,color=GOLD,align="center")
        d.finish(s,60,"خلونا ناخذ مثال قريب من أي متدرب: أطلب تقرير مع مراجع. النظام يفهم طلبي ويوزع الشغل على الوكيل المناسب؛ ممكن يحتاج وكيل بحث ووكيل تنسيق ثم مراجعة. اللي يهمني هنا إني ما أضطر أتابع كل خطوة بنفسي. وفي النهاية أشوف الناتج وأراجعه قبل الاعتماد. الرسم تبسيط للفكرة وليس تسجيلًا لتشغيل حي.",
                 "Word: الفصل الثاني، 1.1 إلى 1.4، ومخطط الطبقات.",groups=groups)

        # 4) خدمات ثابتة في متن البحث وملحقه.
        s=d.new("وش يقدر يساعدني فيه؟","أمثلة من الخدمات والوحدات التي يصفها البحث.",
                source="المصدر: البحث، الفصل الثاني وملحق (2) دليل الوحدات")
        services=[("البحث والتوثيق","جمع المعلومات وفحص المراجع","research"),("التقارير والمستندات","إعداد وترتيب المخرجات المكتبية","doc"),
                  ("البيانات والتحليل","استخراج البيانات وهيكلتها","data"),("البرمجة","كتابة الأكواد وإعداد الاختبارات","code"),
                  ("اللغة والوسائط","معالجة العربية والصوت والصورة","sound"),("مراجعة الجودة","فحص الهيكلة والأخطاء","security")]
        for i,(label,body,ik) in enumerate(services):
            x=8.72-(i%3)*4.03;y=1.89+(i//3)*2.32
            d.shape(s,x,y,3.76,2.10,color=WHITE,stroke=LINE,radius=True)
            d.icon(s,ik,x+2.78,y+.23)
            d.text(s,label,x+.16,y+.29,2.53,.57,size=21,bold=True,color=NAVY)
            d.text(s,body,x+.17,y+1.03,3.42,.76,size=17,color=MUTED,align="right")
        d.finish(s,60,"بدل ما أعدد كل دالة برمجية، جمعت الخدمات في ست مجموعات واضحة. البحث يجمع المراجع، والمستندات ترتب المحتوى، والتحليل ينظم البيانات، والبرمجة تساعد في بناء الأكواد. وعندنا وحدات للعربية والوسائط ومراجعة الجودة. هذه مجموعات مبنية على ما ورد في متن البحث ودليل الوحدات.",
                 "Word: الفصل الثاني، المبحث الثاني؛ الملحق (2)؛ وصف عينة الاختبار.")

        # 5) توسع الخدمات في الملف القديم، لا مساواة مع نتائج القياس.
        s=d.new("مجالات استخدام إضافية","خدمات وردت في الكود السابق ولم تُقَس بصورة مستقلة في البحث.",
                source="المصدر: الكود السابق؛ لا توجد نتائج قياس مستقلة لهذه الأمثلة في Word")
        additional=[("الإنتاجية","Word، PDF، Excel، PowerPoint وPower BI"),
                    ("تطوير المواقع","توليد مواقع ورفع المشاريع إلى GitHub"),
                    ("التجارة والتسويق","سلة وزد، وصف المنتجات والحملات"),
                    ("أعمال متخصصة","عقارات، دراسات جدوى، مالية وموارد بشرية"),
                    ("الصوت والتخصيص","الصوت العربي، قواعد دائمة وتعلم مستمر")]
        for i,(label,body) in enumerate(additional):
            y=1.88+i*.88
            d.shape(s,.65,y,12.03,.73,color=WHITE,stroke=LINE,radius=True)
            d.text(s,label,9.46,y+.09,2.96,.54,size=19,bold=True,color=NAVY)
            d.text(s,body,.87,y+.07,8.31,.56,size=18,color=MUTED)
        d.text(s,"يذكر الكود 58 قدرة إجمالًا؛ العدد وتشغيل كل خدمة يحتاجان تحققًا مستقلًا.",.78,6.45,11.72,.37,size=17,bold=True,color=AMBER)
        d.finish(s,45,"الكود السابق يذكر مجالات استخدام أوسع مثل أدوات المكتب، المواقع والمتاجر والخدمات المتخصصة. حطيتها بصورة منفصلة لأن البحث ما يعرض اختبارًا مستقلًا لكل خدمة منها. كذلك رقم 58 قدرة مكتوب في الكود السابق، لكن ما عندي قائمة اختبار لكل واحدة في البحث، لذلك ما أقدمه كعدد مُثبت.",
                 "presentation_agent.py المقدم، الشريحتان 7 و8 في الكود القديم. ليست ادعاءً باختبار جميع الخدمات.")

        # 6) بيئة التشغيل.
        s=d.new("أين يشتغل النظام؟","بيئة تشغيل سحابية حسب وصف الدراسة.",
                dark=True,source="المصدر: البحث، الفصل الثاني (بيئة التشغيل Render + Supabase)")
        nodes=[("واجهة الطلب","واتساب أو الويب"),("Render","تشغيل تطبيق Python"),("Supabase","بيانات وسجلات ومراجع")]
        for i,(head,body) in enumerate(nodes):
            x=8.87-i*4.12
            d.shape(s,x,2.62,3.70,2.01,color=PANEL,stroke="48667A",radius=True)
            d.text(s,head,x+.17,2.90,3.36,.64,size=25,bold=True,color=GOLD,align="center")
            d.text(s,body,x+.18,3.72,3.34,.53,size=18,color=LIGHT,align="center")
            if i<2:d.arrow(s,x-.36,3.44,.30,.28,color=MINT)
        d.text(s,"المنسق والوكلاء يعملون داخل التطبيق، والبيانات تُحفظ بحسب الصلاحيات.",.72,5.26,11.89,.80,size=22,color=WHITE,align="center")
        d.finish(s,45,"حسب بيئة التشغيل اللي وصفتها في البحث، نستقبل الطلب من قناة التفاعل. Render يشغل تطبيق البايثون والوكلاء، وSupabase تحفظ السجلات والبيانات والمراجع بحسب التصميم. فصل التشغيل عن التخزين يساعدني في الصيانة ومتابعة الأخطاء.",
                 "Word: الفصل الثاني، دراسة العينة، وصف بيئة التشغيل. الرسم توضيحي لا يمثل رصدًا شبكيًا حيًا.")

        # 7) معمارية مبسطة ومفتاح للملفات.
        s=d.new("ست طبقات، وكل طبقة لها دور","تقسيم المنظومة حسب المخطط والملحق، وليس عدًّا مباشرًا لملفات المستودع.",
                source="المصدر: البحث، الفصل الثاني، المبحث الثاني والملحق (2)")
        for i,(label,module,desc) in enumerate(LAYERS):
            y=1.83+i*.73
            d.shape(s,.69,y,11.95,.64,color=WHITE,stroke=LINE,radius=True)
            d.shape(s,12.49,y,.09,.64,color=TEAL)
            d.text(s,label,9.29,y+.04,3.08,.56,size=18,bold=True,color=NAVY)
            d.text(s,desc,5.20,y+.04,3.91,.56,size=15.5,color=MUTED)
            d.text(s,module,.88,y+.05,4.10,.54,size=12.5,color=TEAL,align="left",rtl=False)
        d.text(s,"28 بندًا مرقّمًا في الملحق (2). بعض البنود تضم أكثر من ملف.",.73,6.38,11.91,.48,size=17,bold=True,color=AMBER)
        d.finish(s,60,"قسمت النظام إلى ست طبقات: القنوات تستقبل الطلب، الأمن يفحصه، النواة تدير التنفيذ، الذكاء يختار المسار، الوسائط تبني المخرج، والرصد يتابع الأداء. الملحق فيه 28 بندًا مرقّمًا، لكن فيه بند يجمع أكثر من ملف، لذلك ما أتعامل مع الرقم كجرد نهائي للمستودع. إذا احتجنا العدد الدقيق نطابقه مع نسخة المشروع.",
                 "Word: فصل 2، وصف المعمارية؛ مخطط الطبقات؛ جدول دليل التشغيل في الملحق (2).")

        # 8) الثقة من ضوابط قابلة للشرح، لا شهادات مطلقة.
        s=d.new("كيف نحافظ على الأمان وجودة المخرج؟","ضوابط يصفها البحث ضمن تصميم المنظومة.",
                source="المصدر: البحث، الفصل الثاني (الأمن والحوكمة)، الملحق (2)")
        checks=[("فحص الصلاحيات","iam_gateway.py","التحكم بمن يحق له الوصول"),
                ("فحص الطلب","safe_guard.py","رصد محاولات الحقن والتلاعب"),
                ("حماية البيانات","vault_masking.py","إخفاء البيانات الحساسة"),
                ("تدوير المفاتيح","core_ai.py","إدارة مفاتيح الربط"),
                ("سجل ومراجعة","audit_ledger.py / quality_engine.py","تسجيل العمليات وفحص المخرج")]
        groups=[]
        for i,(label,module,desc) in enumerate(checks):
            x=10.09-i*2.38
            g=d.group(s,f"ضابط {i+1}");groups.append(g)
            d.shape(g,x,2.10,2.22,3.48,color=WHITE,stroke=LINE,radius=True)
            d.icon(g,"security" if i in (0,2,3) else "doc",x+.735,2.36)
            d.text(g,label,x+.09,3.25,2.04,.55,size=18,bold=True,color=NAVY,align="center")
            d.text(g,desc,x+.13,3.88,1.96,.72,size=15.5,color=MUTED,align="center")
            d.text(g,module,x+.10,4.64,2.02,.71,size=11,color=TEAL,align="center",rtl=False)
        d.shape(s,.71,5.92,11.92,.68,color=NAVY,radius=True)
        d.text(s,"هذه الضوابط تدعم أهداف PDPL، والامتثال الكامل يحتاج تحققًا مستقلًا.",.92,6.00,11.49,.52,size=18,bold=True,color=WHITE,align="center")
        d.finish(s,60,"الثقة عندي تبدأ من معرفة كيف يتعامل النظام مع الطلب. فيه وحدات للصلاحيات وفحص المدخلات وإخفاء البيانات وتدوير مفاتيح الوصول، وفيه سجل تدقيق ومحرك للجودة. هذه ضوابط موصوفة في البحث، وهي تدعم حماية البيانات. ما أقول إنها شهادة امتثال قانوني أو ضمان بأن الأخطاء مستحيلة.",
                 "Word: الفصل الثاني، المبحث الثالث، والملحق (2). PDPL هدف تصميمي لا اعتماد قانوني مستقل.",groups=groups)

        # 9) ربط أكاديمي: جدول مختصر يشمل كل المقررات الـ16، مع النص الكامل في الملاحظات.
        s=d.new("16 مقررًا تحولت إلى تطبيقات عملية","نماذج الربط كما وردت في جدول المقررات في البحث.",
                source="المصدر: البحث، الفصل الثاني (جدول الربط الأكاديمي)")
        for i,(name,module) in enumerate(COURSES):
            col=i//8; j=i%8
            x=6.81 if col==0 else .61
            y=1.79+j*.625
            d.shape(s,x,y,5.91,.54,color=WHITE if j%2==0 else "EDF2F2",radius=False)
            d.text(s,name,x+2.56,y+.02,3.21,.50,size=13.5 if len(name)>30 else 14.5,bold=True,color=NAVY)
            d.text(s,module,x+.12,y+.02,2.34,.50,size=10.5,color=TEAL,align="left",rtl=False)
        course_notes="\n".join(f"- {n}: {m}" for n,m in COURSES)
        d.finish(s,45,"أهم جانب في المشروع بالنسبة لي كمتدرب هو تطبيق ما تعلمته. مثلًا التعلم المعزز مرتبط بموجه المهام، والبرمجة بالبايثون مرتبطة بمحرك التعافي، والروبوتية مرتبطة بجسر الأجهزة. الجدول يعرض المقررات الستة عشر وفق الربط الوارد في البحث، ولو احتجنا تفاصيل أي مقرر أقدر أشرح وحدته.\n"+course_notes,
                 "Word: الفصل الثاني، جدول الربط الأكاديمي (16 مقررًا).")

        # 10) المنهجية. المقارنة لا تدّعي حجم عينة غير مذكور.
        s=d.new("كيف قسنا الأداء؟","منهج تجريبي تطبيقي يقارن حزمة المهام نفسها قبل استخدام النظام وبعده.",
                source="المصدر: البحث، الفصل الثاني (منهجية الدراسة وتصميم العينة)")
        d.shape(s,3.69,1.90,5.95,.83,color=NAVY,radius=True)
        d.text(s,"حزمة مهام بحثية ومكتبية وبرمجية",3.84,2.04,5.65,.54,size=21,bold=True,color=WHITE,align="center")
        d.line(s,6.665,2.73,6.665,3.01,TEAL,2)
        d.line(s,3.60,3.01,9.74,3.01,TEAL,2)
        for xx in (3.60,9.74):
            d.arrow(s,xx-.13,3.01,.26,.26,direction="down")
        d.callout(s,"المسار الأول","تنفيذ يدوي بأدوات منفصلة: البحث والكتابة والتنسيق والمراجعة.",
                  6.91,3.35,5.65,1.98,accent=GRAYBAR)
        d.callout(s,"المسار الثاني","تنفيذ باستخدام النظام متعدد الوكلاء ومراجعة المخرجات.",
                  .78,3.35,5.65,1.98,accent=TEAL)
        d.text(s,"نقارن الوقت ودقة الهيكلة والجهد والتوثيق وتوافر الخدمة.",.80,5.59,11.74,.63,size=23,bold=True,color=NAVY,align="center")
        d.text(s,"البحث لا يحدد عدد المهام أو فترة رصد التوافر رقميًا؛ تُراجع سجلات القياس للتعميم.",
               .83,6.47,11.67,.34,size=15,color=AMBER)
        d.finish(s,55,"استخدمت في الدراسة منهج المقارنة قبل وبعد لنفس مجموعة المهام مثل خطط البحث وتلخيص المراجع والتقارير والبرمجة الاختبارية. سجلنا المؤشرات الخمسة. عدد المهام بالتحديد وفترة قياس التوافر ما هي مبينة بالأرقام في النص، ولهذا النتائج تخص الدراسة نفسها، ونحتاج السجلات الخام إذا بنعممها.",
                 "Word: الفصل الثاني، دراسة عينة على مشكلة البحث، تصميم العينة والاختبارات المعيارية.")

        # 11) زمن الإنجاز، بمقياس واحد وطول متناسب.
        s=d.new("زمن الإنجاز انخفض من 180 إلى 12 دقيقة","مقارنة المهمة البحثية والمكتبية قبل التطبيق وبعده، حسب نتائج الدراسة.",
                dark=True,source="المصدر: البحث، جدول مؤشرات الأداء في الفصل الثاني")
        k=KPI_SNAPSHOT[0]
        for i,(caption,value,col) in enumerate((("قبل التطبيق",k["before"],"60768B"),("بعد التطبيق",k["after"],MINT))):
            y=2.18+i*1.55
            d.text(s,caption,10.06,y-.07,2.47,.55,size=20,bold=True,color=WHITE)
            d.shape(s,.90,y+.56,11.40,.42,color=PANEL,radius=True)
            bw=11.40*value/k["before"]
            d.shape(s,12.30-bw,y+.56,bw,.42,color=col,radius=True)
            d.text(s,f"{value} دقيقة",.93,y-.07,3.6,.55,size=26,bold=True,color=WHITE,align="left")
        d.shape(s,3.00,5.35,7.32,1.20,color=PANEL,radius=True)
        d.text(s,"93.3%",3.24,5.49,2.52,.87,size=36,bold=True,color=GOLD,align="center",rtl=False)
        d.text(s,"انخفاض نسبي في الزمن",5.91,5.56,4.09,.65,size=21,bold=True,color=WHITE)
        d.finish(s,45,"أوضح نتيجة في البحث هي الزمن. 180 دقيقة قبل التطبيق مقابل 12 دقيقة بعده، يعني وفرنا 168 دقيقة وفق القياس المذكور. نسبة الانخفاض نحسبها بطرح 12 من 180 ثم القسمة على 180، فتساوي تقريبًا 93.3 بالمئة. هذا رقم الدراسة، مو وعد ثابت لكل طلب.",
                 "Word: الملخص والفصل الثاني، جدول مؤشرات الأداء. الحساب: (180-12)/180 × 100.")

        # 12) باقي مؤشرات الأداء، جميعها على مقياس 0 إلى 100%.
        s=d.new("تحسّن المؤشرات الأربعة الأخرى","قبل وبعد التطبيق، بوحدة النسبة المئوية. انخفاض الجهد هو المطلوب.",
                source="المصدر: البحث، جدول مؤشرات الأداء، الفصل الثاني")
        # الشريط السابق والمتأخر من نفس الأصل والنطاق. التسميات والقيم قابلة للتعديل.
        d.shape(s,8.76,1.77,.25,.21,color=GRAYBAR);d.text(s,"قبل",9.04,1.68,1.0,.38,size=14,color=MUTED)
        d.shape(s,10.42,1.77,.25,.21,color=TEAL);d.text(s,"بعد",10.71,1.68,1.0,.38,size=14,color=MUTED)
        d.text(s,"التحسن النسبي",.70,1.67,2.05,.45,size=14,bold=True,color=NAVY,align="center")
        for i,k in enumerate(KPI_SNAPSHOT[1:]):
            y=2.19+i*1.05
            d.text(s,k["label"],9.28,y+.02,3.19,.49,size=18,bold=True,color=NAVY)
            for j,(value,col) in enumerate(((k["before"],GRAYBAR),(k["after"],TEAL))):
                yy=y+j*.36
                d.shape(s,3.82,yy,5.21,.24,color="E3E9EB")
                d.shape(s,3.82,yy,5.21*value/100,.24,color=col)
                d.text(s,f"{value:g}%",2.76,yy-.08,.95,.40,size=15,bold=True,color=NAVY,align="right",rtl=False)
            d.text(s,f"{k['delta']:.1f}%",.80,y+.05,1.89,.60,size=23,bold=True,color=TEAL,align="center",rtl=False)
            if i<3:d.shape(s,.72,y+.82,11.91,.012,color=LINE)
        d.text(s,"الجهد: 100% عمل يدوي مقابل 10.5% إشراف. نسب التحسن محسوبة مقارنة بخط الأساس.",
               .70,6.52,11.94,.35,size=14,color=MUTED)
        d.finish(s,60,"في بقية المؤشرات، دقة الهيكلة ارتفعت من 68 إلى 96، والجهد انتقل من 100 بالمئة يدوي إلى 10.5 بالمئة إشراف. التوثيق ارتفع من 72 إلى 98.5، والتوافر من 85 إلى 99.8. الأرقام على اليسار هي التحسن النسبي كما ورد في البحث، وليست فروق نقاط مئوية. ومهم نرجع لسجلات الاختبار قبل تعميمها.",
                 "Word: الفصل الثاني، جدول مؤشرات الأداء. فروق النقاط: الهيكلة +28، التوثيق +26.5، التوافر +14.8؛ الجهد -89.5 نقطة.")

        # 13) ما تعلمناه من الفرق بين النظرية والتطبيق.
        s=d.new("ما الذي كشفه التطبيق العملي؟","نتائج الفصل الثالث: احتجنا ضوابط واضحة بدل ترك قرارات التنفيذ للنموذج وحده.",
                source="المصدر: البحث، الفصل الثالث (المقارنة بين النظرية والتطبيق)")
        pairs=[("توزيع المهام","تداخل أدوار وتكرار الاستعلامات","تحديد دور كل وكيل ومسار المهمة"),
               ("جودة المراجع","تشتت المخرجات عند الاعتماد على التوليد وحده","استرجاع المعلومات والتحقق من المصادر"),
               ("فهم العربية","استهلاك سياق أكبر وتنوع اللهجات","تطبيع اللغة وضبط السياق")]
        d.text(s,"المحور",10.11,1.79,2.33,.48,size=18,bold=True,color=NAVY)
        d.text(s,"ما ظهر أثناء التطبيق",5.36,1.79,4.38,.48,size=18,bold=True,color=NAVY)
        d.text(s,"المعالجة في التصميم",.86,1.79,4.06,.48,size=18,bold=True,color=TEAL)
        for i,(a,b,c) in enumerate(pairs):
            y=2.38+i*1.22
            d.shape(s,.70,y,11.93,1.04,color=WHITE,stroke=LINE,radius=True)
            d.text(s,a,10.10,y+.11,2.29,.82,size=19,bold=True,color=NAVY)
            d.text(s,b,5.42,y+.10,4.26,.84,size=17,color=MUTED)
            d.arrow(s,5.00,y+.39,.28,.23,color=TEAL)
            d.text(s,c,.84,y+.1,4.00,.84,size=17,bold=True,color=TEAL)
        d.text(s,"الخلاصة: التنسيق والتحقق والإشراف عوامل مهمة لثبات النتائج.",.86,6.22,11.60,.48,size=20,bold=True,color=NAVY)
        d.finish(s,45,"من أهم اللي تعلمته إن وجود وكلاء متعددين لحاله ما يكفي. لو الأدوار مفتوحة يصير تكرار وتداخل. ولو اعتمدنا على التوليد فقط ممكن تظهر مراجع غير دقيقة. لذلك ركزت على تحديد الاختصاص والاسترجاع والتحقق، وتحسين التعامل مع العربية. هذه الدروس موثقة في الفصل الثالث.",
                 "Word: الفصل الثالث، أولاً: مقارنة الدراسة النظرية والجوانب العملية.")

        # 14) توصيات وحدود وصلة واضحة للدفاع الأكاديمي.
        s=d.new("الخلاصة والخطوات القادمة","التطبيق أظهر تحسنًا في المؤشرات الخمسة ضمن نطاق دراسة الحالة.",
                dark=True,source="المصدر: البحث، الفصل الثالث (الخاتمة والتوصيات)")
        d.callout(s,"في التدريب","إدراج تمارين هندسة الوكلاء المتعددين وربطها بمهام واقعية.",
                  8.75,2.01,3.80,3.18,accent=GOLD,dark=True)
        d.callout(s,"في التطوير","زيادة اختبارات الجودة والأمان، وتوثيق كل تجربة بصورة قابلة للمراجعة.",
                  4.77,2.01,3.80,3.18,accent=MINT,dark=True)
        d.callout(s,"في التوسع","دراسة الاستخدام المؤسسي، والنماذج العربية المحلية والتكامل مع الأجهزة.",
                  .79,2.01,3.80,3.18,accent=GOLD,dark=True)
        d.text(s,"النتائج تخص بيئة التدريب، والتوسع يحتاج اختبارات مستقلة ومراجعة بشرية.",.85,5.64,11.64,.79,size=22,bold=True,color=WHITE,align="center")
        d.finish(s,60,"باختصار، المشروع يطبق فكرة توزيع العمل على وكلاء متخصصين في بيئة بحثية ومكتبية. نتائج الدراسة كانت مشجعة، لكن ما أبغى أعممها بدون اختبارات إضافية. أوصي بتوثيق القياسات وتوسيع الاختبارات وتطوير النماذج المحلية وصلاحيات الاستخدام. الآن ننتقل لتجربة بسيطة تشوفون فيها مسار الطلب بنفسكم.",
                 "Word: الفصل الثالث، مناقشة النتائج وخاتمة البحث والتوصيات والمقترحات.")

        # 15) التجربة الحية ثم أسئلة اللجنة؛ لا نسمي مثالًا توضيحيًا نتيجة مقاسة.
        s=d.new("تجربة النظام أمام اللجنة","3 دقائق للتجربة، ثم 15 دقيقة للمناقشة.",
                source="مرجع التجربة: آلية العمل في البحث؛ الاختبار الفعلي يُنفّذ وقت العرض")
        d.shape(s,6.75,1.89,5.77,2.14,color=NAVY,radius=True)
        d.text(s,"طلب مقترح للتجربة",7.01,2.06,5.25,.44,size=20,bold=True,color=GOLD)
        d.text(s,"«أبي خطة بحث مختصرة عن الوكلاء المتعددين، مع مرجعين قابلين للتحقق.»",
               7.01,2.60,5.25,1.18,size=23,bold=True,color=WHITE)
        d.callout(s,"وش نراقب؟","استقبال الطلب، ظهور المخرج، وفحص صحة المراجع أو أي معلومة تحتاج مراجعة.",
                  .76,1.89,5.65,2.14,accent=TEAL)
        d.shape(s,.76,4.36,11.76,1.17,color="E4F2EE",radius=True)
        d.text(s,"إذا تعذر الاتصال، أعرض نتيجة محفوظة مسبقًا مع توضيح أنها ليست تشغيلًا حيًا.",
               1.03,4.52,11.22,.80,size=21,bold=True,color=NAVY,align="center")
        d.text(s,"شكرًا لكم، ويسعدني أجاوب على أسئلتكم.",.84,5.85,11.62,.64,size=26,bold=True,color=TEAL,align="center")
        d.finish(s,180,"الحين بأرسل طلب صغير على القناة المتاحة وأوضح وش يطلع قدامنا. أراجع المرجعين وأوضح إن احتاجت النتيجة تحققًا. إذا الشبكة ما خدمتنا، أعرض مثالًا محفوظًا وأوضح إنه مو تشغيل مباشر. بعد ثلاث دقائق أشكركم وأفتح باب المناقشة لمدة 15 دقيقة.",
                 "Word: آلية الدراسة التطبيقية؛ العرض السابق: خطة التجربة الحية. لا توجد نتيجة تجريبية مصطنعة.",demo=True)

        return d.save(output)
    finally:
        for path in temporary:
            try:
                Path(path).unlink(missing_ok=True)
            except OSError:
                LOG.warning("تعذر حذف صورة مؤقتة.")


def build_presentation_from_docx(docx_path: str, out_path: str = "", *,
                                 title: str = "", animations: bool = True) -> str:
    """عرض نصي مستند إلى Word؛ لا يختلق معلومات ولا يلخص دلالياً.

    ينقل فقرات المتن وصفوف الجداول بالترتيب، ويقسم النص الطويل.
    لا ينقل الصور أو الحواشي أو الرؤوس والتذييلات أو المعادلات كعناصر مرئية.
    """
    from docx import Document
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph
    from docx.table import Table
    import textwrap
    source = Path(docx_path)
    doc = Document(str(source))
    _check_word_source(doc)
    sections = []
    heading = "محتوى المستند"
    items = []
    def flush():
        if items:
            sections.append((heading, list(items)))
            items.clear()
    for node in doc.element.body:
        if node.tag == qn("w:p"):
            p = Paragraph(node, doc)
            value = p.text.strip()
            if not value:
                continue
            style = p.style.name if p.style else ""
            if style.startswith("Heading") or style == "Title":
                flush()
                heading = value
                items.append(value)
            else:
                items.append(value)
        elif node.tag == qn("w:tbl"):
            for row in Table(node, doc).rows:
                value = " | ".join(cell.text.strip() for cell in row.cells)
                if value.strip(" |"):
                    items.append(value)
    flush()
    if not sections:
        raise ValueError("لا يوجد نص قابل للاستخراج من المستند.")
    d = _Deck(animations=animations, brand="Word → PPTX")
    cover = d.new(dark=True, cover=True)
    heading_title = title.strip() or doc.core_properties.title.strip() or source.stem
    d.text(cover, textwrap.shorten(heading_title, width=110, placeholder="…"), .8, 1.3, 11.7, 3.1,
           size=34, bold=True, color=WHITE, align="center")
    d.text(cover, "عرض مستخرج من مستند Word", .8, 5.1, 11.7, .7, size=22, color=GOLD, align="center")
    d.finish(cover, 20, heading_title, source.name)
    for label, blocks in sections:
        for block in blocks:
            lines = textwrap.wrap(block, width=58, break_long_words=True, break_on_hyphens=False)
            for offset in range(0, len(lines), 7):
                part = "\n".join(lines[offset:offset+7])
                if len(d.prs.slides) >= 250:
                    raise ValueError("المستند يتجاوز حد 250 شريحة؛ قسّمه إلى أجزاء.")
                slide = d.new(textwrap.shorten(label, width=65, placeholder="…"), source="المصدر: مستند Word المرفق")
                d.shape(slide,.7,1.9,11.93,4.75,color=WHITE,stroke=LINE,radius=True)
                d.text(slide,part,1.0,2.15,11.3,4.2,size=23,valign="top")
                d.finish(slide,30,part,source.name)
    output = Path(out_path).expanduser() if out_path else Path(tempfile.gettempdir()) / f"Word_{uuid.uuid4().hex}.pptx"
    if output.suffix.lower() != ".pptx":
        raise ValueError("مسار الإخراج يجب أن ينتهي بـ .pptx")
    return d.save(output, defense=False)


# ٢. فحص مصدر Word قبل أي تحويل؛ لا يُرسل النص إلى مزود خارجي.
def _check_word_source(doc: Any) -> None:
    from multimodal.quality_engine import validate_research_document
    # نضم أجزاء الفقرة معاً حتى لا تفلت رسالة تعذر موزعة على عدة runs.
    from docx.oxml.ns import qn
    lines = ["".join(n.text or "" for n in para.iter(qn("w:t")))
             for para in doc.element.body.iter(qn("w:p"))]
    report = validate_research_document("\n".join(lines), profile="general")
    if report.get("passed") is not True:
        raise ValueError("مستند Word لم يجتز الفحص النصي؛ صحح المحتوى قبل العرض.")


# ٣. عرض مناقشة مستخرج من النسخة التي وافق عليها صاحب البحث صراحة.
# لا نستخدم أرقام القالب التاريخي ولا نعيد صياغة النتائج بالنموذج.
# ٧. محاور المناقشة: كل محور مرتبط بعنوان حقيقي في متن Word، لا بفهرسه.
_DEFENSE_TOPICS = (
    ("مشكلة البحث", ("صياغة مشكلة البحث", "مشكلة البحث")),
    ("أهداف البحث", ("اهداف البحث الاجرائية", "اهداف البحث")),
    ("الفكرة العلمية", ("المفهوم الفلسفي والرياضي", "مفهوم الانظمة المتعددة الوكلاء", "التاصيل النظري", "الوكلاء المتعددين")),
    ("معمارية المنظومة", ("بنية الطبقات", "الهندسة المعمارية", "معمارية المنظومة", "معمارية النظام")),
    ("تدفق البيانات", ("تدفق البيانات بين المكونات", "تدفق البيانات", "مسار التنفيذ")),
    ("الوكلاء والخدمات", ("الوكلاء الذكيون ومهامهم", "الوكلاء المتخصصون", "خدمات المنظومة", "وظائفها")),
    ("اللغة العربية والأمان", ("تطبيع اللهجة السعودية", "معالجة اللغة العربية والامن", "الامن السيبراني", "حماية البيانات", "الامن والحوكمة")),
    ("منهجية الدراسة", ("المنهج التجريبي التطبيقي", "منهجية الدراسة", "تصميم العينة")),
    ("النتائج وحدودها", ("مراجعة حدود الادلة", "حدود الادلة", "النتائج الكمية", "مناقشة النتائج")),
    ("التوصيات", ("التوصيات والمقترحات", "توصيات للمطورين", "التوصيات")),
    ("الخاتمة", ("خلاصة علمية شاملة", "الخاتمة", "خاتمة البحث")),
)
_DEFENSE_INTROS = (
    "بدايةً، وش المشكلة اللي حاولت الدراسة تعالجها؟",
    "من هالمشكلة حددت أهداف البحث، وهنا أبرزها.",
    "الفكرة الأساسية هي توزيع الأدوار، بدل ما ننظر للذكاء الاصطناعي كأداة واحدة.",
    "هنا نشوف تقسيم المنظومة كما هو موضح في البحث.",
    "خلونا نشوف كيف ينتقل الطلب بين المكونات حسب وصف الدراسة.",
    "كل جزء له دور، وهذي أمثلة من الوصف الموجود في البحث.",
    "من الجوانب المهمة عندنا اللغة العربية وحماية البيانات. الوصف ما يعني شهادة امتثال.",
    "عشان نقارن الأداء، البحث يوضح المنهج المستخدم وحدوده.",
    "هنا نفرّق بين الأرقام المذكورة في الدراسة وبين القياسات المستقلة. ما أعتبرها قياسًا حيًا.",
    "وش الخطوة الجاية؟ هذي أبرز التوصيات الواردة في البحث.",
    "وفي الختام، هذي خلاصة الدراسة، مع أهمية التحقق والمراجعة البشرية.",
)


def _source_excerpt(text: str, limit: int = 230) -> str:
    import textwrap
    return textwrap.shorten(" ".join(text.split()), width=limit, placeholder=" …")


def _heading_candidate(p: Any) -> bool:
    t = p.text.strip()
    if not t or len(t) > 180 or t.startswith(("•", "│", "┌", "▼", ">")):
        return False
    if p.style.name.startswith("Heading"):
        return True
    if re.match(r"^(?:الفصل|المبحث|(?:اولا|ثانيا|ثالثا|رابعا|خامسا)\s*[:：]|[0-9٠-٩]+(?:[.‑-][0-9٠-٩]+)+\s*)", _normalized(t)):
        return True
    return bool(p.runs) and all(r.bold is True for r in p.runs if r.text.strip())


def _defense_blocks(doc: Any) -> list[tuple[str, str, list[str]]]:
    paragraphs = [p for p in doc.paragraphs if p.text.strip()]
    # نبدأ من الفصل الأول إذا وُجد؛ لا نختار نقاط الملخص أو الفهرس بالخطأ.
    start = next((i for i,p in enumerate(paragraphs) if _heading_candidate(p)
                  and _normalized(p.text).startswith("الفصل الاول")), 0)
    selected = []
    used = set()
    for label, aliases in _DEFENSE_TOPICS:
        candidates = []
        for rank, alias in enumerate(aliases):
            for i in range(start, len(paragraphs)):
                p = paragraphs[i]
                heading = p.text.strip()
                if i in used or not _heading_candidate(p) or alias not in _normalized(heading):
                    continue
                body = []
                multi = label in ("اللغة العربية والأمان", "منهجية الدراسة")
                current_heading = heading
                for q in paragraphs[i+1:i+15]:
                    t = q.text.strip()
                    if _heading_candidate(q) and not re.match(r"^\d+[.)]\s", t):
                        # بعض المحركات تكرر عنوان الفصل ثم تبدأ مباشرة بعنوان فرعي.
                        if multi and re.match(r"^\d+[.‑-]\d+\s", t):
                            current_heading = t
                            continue
                        if body:
                            break
                        continue
                    if len(t.split()) >= 8 and not re.search(r"[┌┐└┘│─▼]", t):
                        if multi:
                            # كل بطاقة من عنوان فرعي مختلف، لا نكرر فقرات التمهيد.
                            if any(x.startswith(current_heading+"\n") for x in body):
                                continue
                            body.append(current_heading+"\n"+t)
                        else:
                            body.append(t)
                    if len(body) >= (3 if multi else 8):
                        break
                if body and sum(len(t.split()) for t in body) >= 20:
                    candidates.append((rank, i, heading, body))
        if not candidates:
            # لا نخترع محوراً عند غياب النص؛ يطلب المستدعي مراجعة المستند.
            raise ValueError(f"لم نجد نص مصدر كافياً لموضوع: {label}")
        _, i, heading, body = min(candidates, key=lambda x: (x[0], x[1]))
        used.add(i)
        selected.append((label, heading, body))
    return selected


def _defense_passages(doc: Any) -> list[tuple[str, str, str]]:
    # الواجهة السابقة محفوظة، مع تحسين تحديد موضع الفقرة.
    return [(label, heading, "\n".join(body)) for label, heading, body in _defense_blocks(doc)]


def _approved_title(doc: Any, title: str) -> str:
    if title.strip():
        return title.strip()
    if doc.core_properties.title.strip():
        return doc.core_properties.title.strip()
    for table in doc.tables[:2]:
        for row in table.rows:
            for cell in row.cells:
                if PROJECT_NAME.lower() in cell.text.lower() and "دراسة" in cell.text:
                    return next((line.strip() for line in cell.text.splitlines() if PROJECT_NAME.lower() in line.lower()), " ".join(cell.text.split()))
    for p in doc.paragraphs[:15]:
        if PROJECT_NAME.lower() in p.text.lower() and "دراسة" in p.text:
            return " ".join(p.text.split())
    return RESEARCH_TITLE + ": دراسة حالة نظام " + PROJECT_NAME


def _metric_table(doc: Any) -> list[list[str]]:
    """ينقل خلايا جدول النتائج حرفياً؛ عند اختلاف الجداول لا ينتقي أرقاماً اعتباطية."""
    matches = []
    for table in doc.tables:
        if not table.rows or len(table.columns) < 4:
            continue
        header = [_normalized(c.text) for c in table.rows[0].cells]
        if not ("المؤشر" in header[0] and "السابق" in header[1] and "الحالي" in header[2] and "التحسن" in header[3]):
            continue
        rows = [[" ".join(c.text.split()) for c in r.cells[:4]] for r in table.rows[1:]]
        if 1 <= len(rows) <= 6 and all(all(r) and all(len(v)<=28 for v in r[1:]) for r in rows):
            matches.append(rows)
    if not matches:
        return []
    def signature(rows):
        # نتسامح مع المسافات والتشكيل فقط؛ الوحدات وأسماء المؤشرات جزء من البيانات.
        return [tuple(re.sub(r"\s+", "", _normalized(x)) for x in r) for r in rows]
    if any(signature(r) != signature(matches[0]) for r in matches[1:]):
        LOG.warning("تعارض محتمل بين جداول المؤشرات؛ لم تُعرض الأرقام آلياً.")
        return []
    return matches[0]


def _approved_cover(d: _Deck, doc: Any, title: str, digest: str, source_name: str):
    s = d.new(dark=True, cover=True)
    d.shape(s,0,0,4.75,H,color=NAVY)
    d.shape(s,4.75,0,.035,H,color=GOLD)
    d.art_network(s,x=.48,y=1.55,w=3.8,h=4.1)
    d.text(s,"تصوّر توضيحي للوكلاء",.35,6.45,4.05,.4,size=14,color=LIGHT,align="center")
    # المؤسسة يمين الأكاديمية؛ الشعاران لا يتغيران حسب ترتيب ملفات المجلد.
    for i, logo in enumerate(_logo_bytes()):
        x=6.95-i*1.65
        d.shape(s,x,.38,1.50,.95,color=WHITE,radius=True)
        d.picture(s,logo,x+.06,.43,1.38,.85)
    d.text(s,"بحث التدريب التعاوني",8.75,.45,3.9,.75,size=19,bold=True,color=GOLD)
    d.text(s,_source_excerpt(title,165),5.15,1.63,7.55,2.40,size=30,bold=True,color=WHITE,name="Title")
    facts = _facts()
    d.text(s,"إعداد المتدرب: "+facts["researcher_name"],5.15,4.33,7.55,.55,size=22,bold=True,color=WHITE)
    d.text(s,facts["degree"]+" | "+facts["institution"],5.15,4.95,7.55,.60,size=18,color=LIGHT)
    d.text(s,"12 دقيقة عرض  •  3 دقائق تجربة  •  15 دقيقة مناقشة",5.15,6.10,7.55,.58,size=17,color=GOLD)
    d.finish(s,60,"السلام عليكم ورحمة الله وبركاته. معكم "+facts["researcher_name"]+". بعرض لكم فكرة البحث وطريقة عمل المنظومة، وبعدها النتائج وحدودها، ثم نجرب ونفتح باب الأسئلة.",f"{source_name} | SHA-256: {digest}")


def _excerpt_cards(d: _Deck, slide: Any, body: list[str], *, icon: str = "research") -> list[Any]:
    # بطاقات قصيرة قابلة للتعديل؛ النص الكامل يبقى في ملاحظات المتحدث.
    bullets = [t for t in body if re.match(r"^\s*(?:[•*-]|\d+[.)]\s)",t)]
    chosen = bullets[:3] if len(bullets)>=3 else body[:3]
    # في الخاتمة نُبقي حدود الأدلة ظاهرة، لا نكتفي بأقوى ادعاء.
    limit = next((t for t in body if "حدود الادلة" in _normalized(t)), None)
    if limit and limit not in chosen and len(chosen)==3:
        chosen[-1]=limit
    groups = []
    for i, text in enumerate(chosen):
        y = (2.50 if len(chosen)==1 else 2.16 if len(chosen)==2 else 1.92)+i*1.55
        g = d.group(slide,f"Evidence {i+1}")
        d.shape(g,.72,y,11.90,1.37,color=WHITE,stroke=LINE,radius=True)
        d.icon(g,icon,11.58,y+.30)
        if "\n" in text:
            label, desc = text.split("\n",1)
            d.text(g,_source_excerpt(label,85),.98,y+.07,10.34,.40,size=20,bold=True,color=TEAL)
            d.text(g,_source_excerpt(desc,140),.98,y+.49,10.34,.77,size=17,color=NAVY)
        else:
            d.text(g,_source_excerpt(text,180),.98,y+.13,10.34,1.08,size=21,color=NAVY)
        groups.append(g)
    return groups


def _layer_diagram(d: _Deck, slide: Any, body: list[str]) -> list[Any]:
    # لا نرسم أسماء طبقات من القالب التاريخي؛ نستخرجها من تعداد المصدر.
    layers=[]
    for text in body:
        m=re.match(r"^\s*(?:[•*-]|\d+[.)])?\s*(طبقة\s+[^(:،]{2,40})",text)
        if m:
            label=m.group(1).strip()
            if label not in [x[0] for x in layers]:
                layers.append((label,text))
    if not 3 <= len(layers) <= 6:
        return _excerpt_cards(d,slide,body,icon="code")
    groups=[]
    for i,(label,text) in enumerate(layers):
        x=8.83-(i%3)*4.05; y=1.95+(i//3)*2.30
        g=d.group(slide,f"Layer {i+1}")
        d.shape(g,x,y,3.77,2.08,color=WHITE,stroke=LINE,radius=True)
        d.text(g,label,x+.15,y+.12,3.47,.65,size=21,bold=True,color=TEAL,align="center")
        files=re.findall(r"[A-Za-z_][A-Za-z_0-9/]*\.py",text)
        caption="\n".join(f.split("/")[-1] for f in files[:3]) if files else _source_excerpt(text,90)
        d.text(g,caption,x+.14,y+.83,3.49,1.10,size=15,color=NAVY,align="center")
        groups.append(g)
    return groups


def _agent_diagram(d: _Deck, slide: Any, body: list[str]) -> list[Any]:
    # نعرض جميع الأدوار المسماة في المبحث (حتى ستة)، لا نخترع أسماء وكلاء.
    roles = []
    for text in body:
        m = re.match(r"^\s*(?:[•*-]|\d+[.)])\s*([A-Za-z][A-Za-z0-9_]{2,45})\s*[:：–—]?\s*(.+)", text)
        if m and m.group(1) not in [x[0] for x in roles]:
            roles.append((m.group(1),m.group(2)))
    if not 3 <= len(roles) <= 6:
        return _excerpt_cards(d,slide,body)
    groups=[]
    for i,(name,desc) in enumerate(roles):
        row=i//3; count=min(3,len(roles)-row*3)
        x=8.83-(i%3)*4.05-(3-count)*2.025; y=1.95+row*2.30
        g=d.group(slide,f"Agent {i+1}")
        d.shape(g,x,y,3.77,2.08,color=WHITE,stroke=LINE,radius=True)
        d.text(g,name,x+.10,y+.15,3.57,.50,size=15,bold=True,color=TEAL,align="center",rtl=False)
        d.text(g,_source_excerpt(desc,78),x+.15,y+.74,3.47,1.17,size=16,color=NAVY,align="center")
        groups.append(g)
    return groups


def _flow_diagram(d: _Deck, slide: Any, body: list[str]) -> list[Any]:
    steps=[]
    for text in body:
        m=re.match(r"^\s*\d+[.)]\s*(.{3,55}?)\s*[–—:]\s*(.+)",text)
        if m:
            steps.append((m.group(1),m.group(2)))
    if len(steps)!=3:
        return _excerpt_cards(d,slide,body,icon="network")
    groups=[]
    for i,(label,desc) in enumerate(steps):
        x=8.84-i*4.05
        g=d.group(slide,f"Flow {i+1}")
        d.shape(g,x,2.25,3.72,3.40,color=WHITE,stroke=LINE,radius=True)
        d.icon(g,"network",x+1.48,2.50)
        d.text(g,_source_excerpt(label,55),x+.16,3.35,3.40,.72,size=20,bold=True,color=TEAL,align="center")
        d.text(g,_source_excerpt(desc,112),x+.18,4.12,3.36,1.25,size=17,color=NAVY,align="center")
        groups.append(g)
        if i<2:
            d.arrow(slide,x-.32,3.68,.28,.36,color=TEAL)
    return groups


def _results_visual(d: _Deck, slide: Any, rows: list[list[str]], body: list[str]) -> list[Any]:
    if not rows:
        return _excerpt_cards(d,slide,body,icon="data")
    # جدول بصري بأشكال قابلة للتحرير؛ لا نخلط الدقائق والنسب على محور رسم واحد.
    cols=[(8.10,4.47),(5.70,2.35),(3.30,2.35),(.78,2.47)]
    for (x,w),label in zip(cols,("المؤشر","السابق","الحالي","التحسن الوارد")):
        d.shape(slide,x,1.90,w,.53,color=NAVY)
        d.text(slide,label,x+.05,1.93,w-.10,.46,size=16,bold=True,color=WHITE,align="center")
    groups=[]
    for i,row in enumerate(rows):
        y=2.47+i*.61
        g=d.group(slide,f"Metric {i+1}")
        for j,((x,w),value) in enumerate(zip(cols,row)):
            d.shape(g,x,y,w,.57,color=WHITE if i%2==0 else "E4F2EE",stroke=LINE)
            if j==3:
                m=re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*%",value)
                percent=float(m.group(1).replace(",",".")) if m else -1
                if 0 <= percent <= 100:
                    d.text(g,value,x+.04,y+.015,w-.08,.37,size=16,bold=True,color=TEAL,align="center")
                    d.shape(g,x+.15,y+.43,w-.30,.07,color=LINE)
                    if percent:
                        d.shape(g,x+.15,y+.43,(w-.30)*percent/100,.07,color=TEAL)
                    continue
            d.text(g,_source_excerpt(value,65 if j==0 else 28),x+.04,y+.025,w-.08,.52,size=15 if j==0 else 17,bold=j==3,color=TEAL if j==3 else NAVY,align="center")
        groups.append(g)
    d.text(slide,"قيم من جدول البحث؛ أشرطة التحسن 0–100%، وليست قياسًا حيًا أو تحققًا مستقلاً.",.78,6.35,11.80,.40,size=17,bold=True,color=AMBER)
    return groups


def build_defense_from_approved_word(docx_path: str, out_path: str = "", *,
                                    human_reviewed: bool = False,
                                    animations: bool = True, title: str = "") -> str:
    """عرض مناقشة محلي من Word المراجع؛ لا يستدعي نموذجاً ولا يخترع نتائج."""
    from docx import Document
    from multimodal.quality_engine import audit_academic_content
    if human_reviewed is not True:
        raise ValueError("يلزم تأكيد مراجعة نسخة Word النهائية قبل إنشاء عرض المناقشة.")
    source = Path(docx_path)
    if source.suffix.lower() != ".docx" or source.stat().st_size > 25_000_000:
        raise ValueError("يلزم ملف DOCX صالح لا يتجاوز 25 ميغابايت.")
    data = source.read_bytes()
    with ZipFile(BytesIO(data)) as archive:
        if sum(item.file_size for item in archive.infolist()) > 100_000_000:
            raise ValueError("حجم محتويات Word بعد فك الضغط يتجاوز الحد المسموح.")
    digest = hashlib.sha256(data).hexdigest()
    doc = Document(BytesIO(data))
    _check_word_source(doc)
    if PROJECT_NAME.lower() not in _all_docx_text(doc).lower().replace("‑","-"):
        raise ValueError("نسخة البحث لا تشير إلى مشروع Albaraa-AI-OS؛ استخدم التحويل العام للبحوث الأخرى.")
    blocks = _defense_blocks(doc)
    metrics = _metric_table(doc)
    audit = audit_academic_content("\n".join(p.text for p in doc.paragraphs), min_references=8, require_reference_section=True)
    d = _Deck(animations=animations)
    _approved_cover(d,doc,_approved_title(doc,title),digest,source.name)
    for i,(label, section, body) in enumerate(blocks):
        slide = d.new(label,"من متن البحث المراجع — النص الكامل في ملاحظات الإلقاء",
                      source="المصدر: نسخة Word المراجعة")
        if label=="معمارية المنظومة":
            groups=_layer_diagram(d,slide,body)
        elif label=="تدفق البيانات":
            groups=_flow_diagram(d,slide,body)
        elif label=="الوكلاء والخدمات":
            groups=_agent_diagram(d,slide,body)
        elif label=="النتائج وحدودها":
            groups=_results_visual(d,slide,metrics,body)
        else:
            groups=_excerpt_cards(d,slide,body,icon="security" if label=="اللغة العربية والأمان" else "research")
        script=_DEFENSE_INTROS[i]+"\n\nمقتطفات المصدر للمراجعة قبل الإلقاء:\n"+"\n".join(body)
        if label=="النتائج وحدودها":
            if metrics:
                script+="\n\nجدول القيم كما ورد في Word:\n"+"\n".join(" | ".join(row) for row in metrics)
            script+="\n\nلم يتحقق المحرك من الأدلة أو القياسات أو المراجع خارجياً."
            if audit.get("finding_total"):
                script+=f"\nرصد التدقيق النصي {audit['finding_total']} ملاحظة تحتاج مراجعة بشرية؛ لا تعني الموافقة صحة كل ادعاء."
        d.finish(slide,60,script,f"{source.name} — {section}",groups=groups)
    # ٨. التجربة خطة وليست نتيجة: 12 دقيقة إلقاء + 3 تجربة + 15 مناقشة.
    if d.clock!=720:
        raise RuntimeError("توزيع وقت الإلقاء غير مطابق لـ 12 دقيقة.")
    slide = d.new("التجربة والمناقشة", "3 دقائق للتجربة ثم 15 دقيقة للأسئلة", dark=True)
    d.callout(slide,"التجربة","إرسال طلب قصير ومراجعة المخرج والمراجع أمام اللجنة.",
              6.8,2.0,5.7,2.6,accent=GOLD,dark=True)
    d.callout(slide,"عند تعذر الاتصال","نعرض مثالاً محفوظاً مع توضيح أنه ليس تشغيلًا حيًا.",
              .8,2.0,5.7,2.6,accent=MINT,dark=True)
    d.finish(slide,180,"الحين نجرب طلب بسيط ونراجع الناتج، وبعدها نفتح باب الأسئلة.",
             "خطة مقترحة للتجربة؛ ليست نتيجة قياس.",demo=True)
    output = Path(out_path) if out_path else Path(tempfile.gettempdir()) / f"Defense_{uuid.uuid4().hex}.pptx"
    if output.suffix.lower() != ".pptx":
        raise ValueError("مسار الإخراج يجب أن ينتهي بـ .pptx")
    return d.save(output, defense=False)


# ٥. منع الإرسال الصامت للقالب التاريخي؛ المسار القديم متاح للمعاينة الصريحة.
def deliver_defense_package(cid: str, *, docx_path: str = "",
                            human_reviewed: bool = False, historical_preview: bool = False) -> str:
    if not cid:
        raise ValueError("معرّف المحادثة مطلوب")
    if not docx_path and historical_preview is not True:
        raise ValueError("أرفق نسخة Word النهائية وأكد مراجعتها قبل طلب عرض المناقشة.")
    from multimodal.pro_capabilities import send_file
    with tempfile.TemporaryDirectory(prefix="defense_") as folder:
        filename = "Albaraa_AI_OS_Defense.pptx" if docx_path else "Historical_Preview.pptx"
        target = str(Path(folder) / filename)
        if docx_path:
            path = build_defense_from_approved_word(docx_path, target, human_reviewed=human_reviewed)
        else:
            path = build_cinematic_3d_defense_deck(target)
        if not send_file(cid, path, filename,
                         "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                         caption="عرض مناقشة من Word المراجع" if docx_path else "معاينة تاريخية غير نهائية"):
            raise RuntimeError("تعذر إرسال العرض التقديمي")
    return filename


def _main() -> None:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",default="",help="مسار PowerPoint النهائي")
    parser.add_argument("--no-animations",action="store_true")
    parser.add_argument("--ai-images",action="store_true",help="تفعيل صورة الغلاف من مزود المشروع")
    parser.add_argument("--cover-image",default="",help="صورة غلاف محلية اختيارية")
    parser.add_argument("--from-word",default="",help="تحويل متن Word إلى عرض نصي")
    parser.add_argument("--defense-word",default="",help="عرض مناقشة من Word المراجع")
    parser.add_argument("--human-reviewed",action="store_true",help="تأكيد المراجعة البشرية")
    parser.add_argument("--audit-word",default="",help="فحص Word فقط")
    parser.add_argument("--rendered-pages",type=int,default=None,help="العدد الفعلي بعد طباعة Word")
    parser.add_argument("--page-map",default="",help="خريطة فهرس مؤكدة JSON (فحص فقط)")
    args=parser.parse_args()
    if args.audit_word:
        page_map=json.loads(Path(args.page_map).read_text(encoding="utf-8")) if args.page_map else None
        print(json.dumps(inspect_research_docx(args.audit_word,rendered_pages=args.rendered_pages,
                                             page_map=page_map),ensure_ascii=False,indent=2))
    elif args.defense_word:
        print(build_defense_from_approved_word(args.defense_word,args.out,human_reviewed=args.human_reviewed,animations=not args.no_animations))
    elif args.from_word:
        print(build_presentation_from_docx(args.from_word,args.out,animations=not args.no_animations))
    else:
        print(build_cinematic_3d_defense_deck(args.out,animations=not args.no_animations,
                    use_ai_images=args.ai_images,cover_image=args.cover_image))



if __name__ == "__main__":
    _main()
