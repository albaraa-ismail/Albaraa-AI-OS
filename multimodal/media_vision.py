import base64
import os

from core.config import GEM_KEYS, URLS, rotated_keys
from core.core_ai import GEMINI_FAST_MODELS, SESSION
from security.safe_guard import mask_saudi_pii

TEXT_EXTENSIONS = (".pdf", ".docx", ".doc", ".xlsx", ".xls", ".txt", ".csv")


def extract_document_text(path: str) -> str:
    """استخراج النصوص من الملفات المحلية (PDF, Word, Excel, Text) بدقة عالية."""
    if not os.path.exists(path):
        return ""

    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(path)
            return "\n".join(page.extract_text() or "" for page in reader.pages[:20]).strip()

        if ext in (".docx", ".doc"):
            from docx import Document

            doc = Document(path)
            lines = [p.text for p in doc.paragraphs if p.text.strip()]
            for tbl in doc.tables[:10]:
                for row in tbl.rows:
                    lines.append(" | ".join(c.text.strip() for c in row.cells))
            return "\n".join(lines).strip()

        if ext in (".xlsx", ".xls"):
            import openpyxl

            wb = openpyxl.load_workbook(path, data_only=True)
            lines = [
                " | ".join(str(c) for c in row if c is not None)
                for ws in wb.worksheets[:4]
                for row in ws.iter_rows(max_row=80, values_only=True)
                if any(c is not None for c in row)
            ]
            return "\n".join(lines).strip()

        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read(14000)
    except Exception as exc:
        print(f"Doc Extract Err: {exc}", flush=True)
        return ""


def analyze_multimodal_file(path: str, mime_type: str = "image/jpeg", prompt: str = "") -> str:
    """قراءة وتحليل الصور والوثائق المحلية عبر استخراج النصوص أو الرؤية الحاسوبية."""
    if not os.path.exists(path):
        return "⚠ الملف غير موجود على الخادم."

    if path.lower().endswith(TEXT_EXTENSIONS):
        if text_content := extract_document_text(path):
            safe_txt = mask_saudi_pii(text_content[:8000])
            return f"📄 *المحتوى المستخرج من الوثيقة:*\n{safe_txt}"

    if not GEM_KEYS:
        return "⚠ مفاتيح محرك الرؤية غير مفعلة."

    with open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("utf-8")

    ask_txt = prompt or "حلل هذه الصورة أو الوثيقة بدقة واستخرج كافة البيانات والنصوص والأرقام باللغة العربية."
    payload = {
        "contents": [{
            "parts": [
                {"text": ask_txt},
                {"inline_data": {"mime_type": mime_type, "data": b64}},
            ]
        }]
    }

    for key in rotated_keys(GEM_KEYS):
        for model in GEMINI_FAST_MODELS:
            try:
                url = f"{URLS['gemini']}{model}:generateContent?key={key}"
                res = SESSION.post(url, json=payload, timeout=45)
                if res.status_code == 200:
                    answer = res.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                    return mask_saudi_pii(answer)
            except Exception:
                continue

    return "⚠ تعذر تحليل الصورة حالياً."
