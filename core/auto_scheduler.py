# -*- coding: utf-8 -*-
"""جدولة المهام ومراجعة مقترحات التطوير دون نشر تلقائي افتراضي."""
import ast
import base64
import json
import logging
import os
import re
import threading
import time
import urllib.request
import uuid
from datetime import datetime
from typing import Any
from urllib.parse import quote

from core.config import ADMIN_PHONE, GITHUB_API, GITHUB_TOKEN, RENDER_URL, RIYADH_TZ
from core.core_ai import ai_ask_json, sb, send_msg
from core.event_bus import BUS

# ==================== 1. ضوابط التطوير والموارد ====================
UPGRADABLE_FILES = {
    "whatsapp_server.py", "core/config.py", "core/core_ai.py",
    "core/orchestrator.py", "core/auto_scheduler.py",
    "intelligence/research_agent.py", "intelligence/memory_engine.py",
    "intelligence/learning_agent.py", "intelligence/builder_agent.py",
    "multimodal/office_tools.py", "multimodal/media_maker.py",
    "multimodal/pro_capabilities.py", "multimodal/quality_engine.py",
    "security/safe_guard.py", "telemetry/evolution_engine.py",
}
_LOG = logging.getLogger(__name__)
_UPGRADE_LOCK = threading.Lock()
_START_LOCK = threading.Lock()
_STARTED = False
_MAX_CODE = 250_000


def _validate_python_ast(code_str: str) -> tuple[bool, str]:
    # الفحص النحوي لا يثبت سلامة المنطق أو أمان الكود.
    if not isinstance(code_str, str) or not code_str.strip() or len(code_str) > _MAX_CODE:
        return False, "INVALID_CODE_SIZE"
    try:
        compile(code_str, "<proposal>", "exec", flags=ast.PyCF_ONLY_AST)
        compile(code_str, "<proposal>", "exec")
        return True, "AST_VALID"
    except (SyntaxError, ValueError, RecursionError) as exc:
        return False, f"INVALID_SYNTAX line {getattr(exc, 'lineno', '?')}"


def _saved(result: Any) -> bool:
    # نطلب السجل المعاد من قاعدة البيانات لإثبات الحفظ.
    return isinstance(result, list) and bool(result)


def _publish(event: str, payload: dict) -> None:
    try:
        BUS.publish(event, payload)
    except Exception:
        _LOG.warning("تعذر نشر حدث المجدول")


# ==================== 2. إنشاء مقترحات التطوير ====================
def propose_system_upgrade(admin_note: str = "") -> str:
    note = str(admin_note or "تحسين الأداء العام والاستقرار").strip()
    if len(note) > 4000:
        return "يرجى اختصار ملاحظة التطوير إلى 4000 حرف."
    prompt = (
        f"ملاحظة المشرف: {note}\n"
        f"الملفات المسموحة: {', '.join(sorted(UPGRADABLE_FILES))}\n"
        "اقترح تحسيناً للمراجعة البشرية، ولا تفترض أنك اطلعت على الكود الحالي. "
        "حافظ على الخدمات ولا تدرج أسراراً أو أوامر نشر. أرجع JSON فقط:\n"
        '{"target_file":"مسار الملف","title":"العنوان","summary":"الفائدة والقيود",'
        '"risk_level":"low","new_code":"مسودة الكود للمراجعة"}'
    )
    try:
        prop = ai_ask_json(prompt, "أنت مهندس برمجيات. المقترح مسودة غير معتمدة.", mode="coding")
        if not isinstance(prop, dict):
            return "تعذر إعداد المقترح."
        target = str(prop.get("target_file", "")).strip()
        if target not in UPGRADABLE_FILES:
            return "تم رفض المسار غير المسموح."
        code = str(prop.get("new_code", "")).strip()
        if code.startswith("```"):
            code = re.sub(r"^```(?:python)?\s*|\s*```$", "", code, flags=re.I).strip()
        ok, reason = _validate_python_ast(code)
        if not ok:
            return f"فشل الفحص النحوي: {reason}"
        pid = f"UPG-{uuid.uuid4().hex[:6].upper()}"
        data = {"id": pid, "target_file": target, "title": str(prop.get("title", "تحسين النظام"))[:200],
                "summary": str(prop.get("summary", ""))[:1500], "risk_level": str(prop.get("risk_level", "unknown"))[:30],
                "new_code": code, "status": "pending"}
        result = sb("POST", "self_learning_logs", {"user_role": f"upgrade_proposal:{pid}",
                    "task_type": "upgrade_proposal", "lesson_learned": json.dumps(data, ensure_ascii=False), "is_active": True})
        if not _saved(result):
            return "لم يتأكد حفظ المقترح؛ لم يُعتمد أي تعديل."
        row_id = result[0].get("id")
        _publish("system.upgrade_proposed", {"id": pid, "target": target})
        # نعرض رقم قاعدة البيانات لأن بوابة واتساب الحالية تستخرج الأرقام فقط.
        display = row_id if row_id is not None else pid
        msg = (f"مقترح تطوير للمراجعة: {display}\nالملف: {target}\n{data['summary']}\n"
               f"عرض كود {display}\nاعتماد التطوير {display}\nرفض التطوير {display}\n"
               "نجح الفحص النحوي فقط؛ لا يوجد اعتماد لجودة الكود أو توافقه.")
        if ADMIN_PHONE:
            accepted = send_msg(f"{ADMIN_PHONE}@c.us", msg)
            return f"تم حفظ المقترح {display}. " + ("قُبل طلب إرسال التنبيه." if accepted else "لم يتأكد إرسال التنبيه.")
        return msg
    except Exception:
        return "تعذر إعداد المقترح أو حفظه؛ لم يُنفذ أي تعديل."


# ==================== 3. قراءة المقترحات والتحقق منها ====================
def _load_proposal(pid: int | str):
    key = str(pid).strip().upper()
    if re.fullmatch(r"[0-9]{1,20}", key):
        query = f"id=eq.{key}"
    elif re.fullmatch(r"UPG-[0-9A-F]{6}", key):
        query = f"user_role=eq.upgrade_proposal:{key}"
    else:
        return None, None
    rows = sb("GET", "self_learning_logs", q=f"?{query}&task_type=eq.upgrade_proposal&limit=1")
    if not isinstance(rows, list) or not rows:
        return None, None
    row = rows[0]
    try:
        data = json.loads(row.get("lesson_learned", ""))
        if not isinstance(data, dict) or data.get("target_file") not in UPGRADABLE_FILES:
            return None, None
        if row.get("user_role") != f"upgrade_proposal:{data.get('id')}":
            return None, None
        return row, data
    except (ValueError, TypeError, AttributeError):
        return None, None


def _push_file_to_github(path: str, content: str, message: str) -> tuple[bool, str]:
    # لا ننشر مسودات مولدة مباشرة؛ تبقى واجهة الدالة للتوافق مع النظام القديم.
    # الاعتماد اليدوي عبر GitHub يمنع الكتابة فوق الملفات دون مراجعة الفرق.
    return False, "النشر المباشر معطل؛ راجع الفرق وانشر يدوياً عبر GitHub."


def apply_approved_upgrade(pid: str, approve: bool = True) -> str:
    with _UPGRADE_LOCK:
        row, data = _load_proposal(pid)
        if not row or not data or row.get("is_active") is not True:
            return "المقترح غير موجود أو سبق إغلاقه."
        if approve:
            ok, reason = _validate_python_ast(data.get("new_code", ""))
            if not ok:
                return f"فشل الفحص النحوي: {reason}"
        data["status"] = "approved_for_manual_review" if approve else "rejected"
        identifier = quote(str(row["id"]), safe="")
        result = sb("PATCH", "self_learning_logs", {"is_active": False, "lesson_learned": json.dumps(data, ensure_ascii=False)},
                    q=f"?id=eq.{identifier}&task_type=eq.upgrade_proposal&is_active=eq.true")
        if not _saved(result):
            return "لم يتأكد تسجيل القرار؛ لم يُعدّل أي ملف."
        _publish("system.upgrade_reviewed", {"id": data["id"], "approved": approve})
        if not approve:
            return "تم رفض المقترح دون تعديل الملفات."
        return "تم تسجيل الموافقة للمراجعة اليدوية. لم يُنشر الكود ولم يُعدّل أي ملف. راجع الفرق واختبره قبل رفعه."


def propose_safe_upgrade(admin_note: str = "") -> str:
    return propose_system_upgrade(admin_note)


def get_proposal_code(pid: int | str) -> str:
    row, data = _load_proposal(pid)
    if not row or not data:
        return "لم يتم العثور على المقترح."
    code = str(data.get("new_code", ""))
    if len(code) > 3000:
        return f"مسودة {data['target_file']} تتجاوز حد المعاينة؛ هذه أول 3000 حرف فقط وليست ملفاً كاملاً:\n{code[:3000]}"
    return f"مسودة للمراجعة: {data['target_file']}\n```python\n{code}\n```"


def approve_and_deploy_upgrade(pid: int | str) -> str:
    return apply_approved_upgrade(str(pid), approve=True)


def rollback_upgrade(pid: int | str) -> str:
    row, data = _load_proposal(pid)
    if not row or not data:
        return "لم يتم العثور على المقترح."
    return "لم يُنفذ تراجع تلقائي. إن نُشر تعديل يدوياً، راجع سجل GitHub واسترجع الإصدار السابق بعد التحقق."


# ==================== 4. إرسال التذكيرات وإعادة المحاولة ====================
def _deliver_reminder(rem: dict) -> bool:
    # محرك التطور يحجز السجل قبل إرساله. نعيد تفعيله عند فشل قبول الإرسال.
    try:
        if rem.get("cid") and rem.get("text"):
            result = send_msg(rem["cid"], f"⏰ *تذكير مجدول:*\n{rem['text']}")
            if isinstance(result, dict) and result.get("idMessage"):
                return True
    except Exception:
        pass
    if rem.get("id") is not None:
        try:
            identifier = quote(str(rem["id"]), safe="")
            restored = sb("PATCH", "self_learning_logs", {"is_active": True},
                          q=f"?id=eq.{identifier}&task_type=eq.reminder&is_active=eq.false")
            if not _saved(restored):
                _LOG.warning("لم يتأكد إعادة تفعيل تذكير بعد فشل الإرسال")
        except Exception:
            _LOG.warning("تعذر إعادة تفعيل التذكير")
    return False


# ==================== 5. دورة الجدولة والتقرير اليومي ====================
def _scheduler_loop() -> None:
    last_daily_report = ""
    last_report_attempt = 0.0
    while True:
        try:
            from telemetry.evolution_engine import analyze_system_evolution, check_due_reminders
            for rem in check_due_reminders():
                _deliver_reminder(rem)
        except Exception:
            _LOG.warning("تعذر فحص التذكيرات في هذه الدورة")
        try:
            now = datetime.now(RIYADH_TZ)
            today_key = now.strftime("%Y-%m-%d")
            # نافذة ساعة بدلاً من دقيقة واحدة، مع مهلة بين محاولات التقرير.
            if ADMIN_PHONE and now.hour == 21 and last_daily_report != today_key and time.monotonic() - last_report_attempt >= 180:
                last_report_attempt = time.monotonic()
                result = send_msg(f"{ADMIN_PHONE}@c.us", analyze_system_evolution())
                if isinstance(result, dict) and result.get("idMessage"):
                    last_daily_report = today_key
        except Exception:
            _LOG.warning("تعذر إرسال تقرير الأداء")
        # لا نرسل طلبات إبقاء الخادم مستيقظاً؛ المجدول يعمل فقط أثناء تشغيل الخدمة.
        time.sleep(45)


# ==================== 6. بدء المجدول مرة واحدة ====================
def start_background_scheduler() -> None:
    global _STARTED
    with _START_LOCK:
        if _STARTED:
            return
        worker = threading.Thread(target=_scheduler_loop, name="AlbaraaScheduler", daemon=True)
        worker.start()
        _STARTED = True


start_scheduler = start_background_scheduler
