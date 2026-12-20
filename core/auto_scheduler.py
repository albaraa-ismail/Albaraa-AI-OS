import ast
import json
import os
import re
import threading
import time
import urllib.request
import uuid
from datetime import datetime
from typing import Any

from core.config import ADMIN_PHONE, GITHUB_API, GITHUB_TOKEN, RENDER_URL, RIYADH_TZ
from core.core_ai import ai_ask_json, sb, send_msg
from core.event_bus import BUS

UPGRADABLE_FILES = {
    "whatsapp_server.py",
    "core/config.py",
    "core/core_ai.py",
    "core/orchestrator.py",
    "core/auto_scheduler.py",
    "intelligence/research_agent.py",
    "intelligence/memory_engine.py",
    "intelligence/learning_agent.py",
    "intelligence/builder_agent.py",
    "multimodal/office_tools.py",
    "multimodal/media_maker.py",
    "multimodal/pro_capabilities.py",
    "multimodal/quality_engine.py",
    "security/safe_guard.py",
    "telemetry/evolution_engine.py",
}


def _validate_python_ast(code_str: str) -> tuple[bool, str]:
    try:
        ast.parse(code_str)
        return True, "AST_VALID"
    except SyntaxError as exc:
        return False, f"SyntaxError at line {exc.lineno}: {exc.msg}"


def propose_system_upgrade(admin_note: str = "") -> str:
    """توليد مقترح تطوير برمجي آمن ومفحوص نحوياً عبر AST بانتظار موافقة المشرف."""
    prompt = (
        f"ملاحظة المشرف: {admin_note or 'تحسين الأداء العام والاستقرار'}\n"
        f"الملفات القابلة للتطوير: {', '.join(sorted(UPGRADABLE_FILES))}\n"
        'اقترح تحسيناً برمجياً محدداً وآمناً. أرجع JSON فقط بالصيغة:\n'
        '{"target_file": "مسار_الملف", "title": "عنوان التطوير", "summary": "شرح الفائدة", "risk_level": "low", "new_code": "الكود الكامل المحدث للملف"}'
    )
    prop = ai_ask_json(
        prompt,
        "أنت مهندس معماري لأنظمة الذكاء الاصطناعي تكتب كود Python نظيفاً، آمناً، وكاملاً دون اختصارات.",
        mode="coding",
    )
    if not isinstance(prop, dict) or not prop.get("target_file") or not prop.get("new_code"):
        return "⚠ تعذر توليد مقترح تطوير مكتمل حالياً. حاول تحديد الهدف بوضوح أكثر."

    target = str(prop.get("target_file", "")).strip()
    if target not in UPGRADABLE_FILES:
        return f"🚫 تم رفض المقترح أمنياً: الملف `{target}` خارج نطاق الملفات المسموح بتعديلها."

    code = str(prop.get("new_code", "")).strip()
    if code.startswith("```"):
        code = re.sub(r"^```(?:python)?\s*|\s*```$", "", code, flags=re.IGNORECASE).strip()

    ok_ast, ast_msg = _validate_python_ast(code)
    if not ok_ast:
        return f"🚫 فشل الفحص النحوي التلقائي (AST Gate) للمقترح: {ast_msg}"

    pid = f"UPG-{uuid.uuid4().hex[:6].upper()}"
    sb(
        "POST",
        "self_learning_logs",
        {
            "user_role": f"upgrade_proposal:{pid}",
            "task_type": "upgrade_proposal",
            "lesson_learned": json.dumps(
                {
                    "id": pid,
                    "target_file": target,
                    "title": prop.get("title", "تحسين النظام"),
                    "summary": prop.get("summary", ""),
                    "risk_level": prop.get("risk_level", "low"),
                    "new_code": code,
                    "status": "pending",
                },
                ensure_ascii=False,
            ),
            "is_active": True,
        },
    )
    BUS.publish("system.upgrade_proposed", {"id": pid, "target": target})
    if ADMIN_PHONE:
        send_msg(
            f"{ADMIN_PHONE}@c.us",
            f"🛡 *مقترح تطوير ذاتي جاهز (✅ AST)*\n"
            f"• *الرقم:* `{pid}` | *العنوان:* {prop.get('title')}\n"
            f"• *الملف:* `{target}` | *المخاطرة:* {prop.get('risk_level')}\n"
            f"• *التفاصيل:* {prop.get('summary')}\n\n"
            f"📄 `عرض كود {pid}` | ✅ `اعتماد التطوير {pid}` | ❌ `رفض التطوير {pid}`",
        )
    return f"✅ تم توليد وفحص المقترح `{pid}` بنجاح وإرساله للمشرف للاعتماد."
def _push_file_to_github(path: str, content: str, message: str) -> tuple[bool, str]:
    if not GITHUB_TOKEN:
        return False, "GITHUB_TOKEN غير مضبوط"
    url = f"{GITHUB_API}/repos/albaraa-ismail/Albaraa-AI-OS/contents/{path}"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "Albaraa-AI-OS",
    }
    sha = None
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as resp:
            sha = json.loads(resp.read().decode("utf-8")).get("sha")
    except Exception:
        sha = None

    import base64

    payload: dict[str, Any] = {
        "message": message,
        "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
    }
    if sha:
        payload["sha"] = sha

    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={**headers, "Content-Type": "application/json"},
            method="PUT",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status in (200, 201), f"HTTP {resp.status}"
    except Exception as exc:
        return False, str(exc)


def apply_approved_upgrade(pid: str, approve: bool = True) -> str:
    pid = pid.strip().upper()
    rows = sb("GET", "self_learning_logs", q=f"?user_role=eq.upgrade_proposal:{pid}&limit=1") or []
    if not isinstance(rows, list) or not rows:
        return f"⚠ لم يتم العثور على مقترح بالرقم `{pid}`."

    row = rows[0]
    try:
        data = json.loads(row.get("lesson_learned", "{}"))
    except Exception:
        return "⚠ بيانات المقترح تالفة."

    if not approve:
        sb("PATCH", "self_learning_logs", {"is_active": False}, q=f"?id=eq.{row.get('id')}")
        return f"❌ تم رفض وإلغاء المقترح `{pid}`."

    target = data.get("target_file", "")
    code = data.get("new_code", "")
    ok_ast, msg = _validate_python_ast(code)
    if not ok_ast:
        return f"🚫 تعذر التطبيق بسبب فشل فحص AST: {msg}"

    os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        f.write(code)

    gh_ok, gh_msg = _push_file_to_github(target, code, f"Self-Evolution {pid}: {data.get('title', 'upgrade')}")
    sb("PATCH", "self_learning_logs", {"is_active": False}, q=f"?id=eq.{row.get('id')}")
    BUS.publish("system.upgrade_applied", {"id": pid, "target": target, "github": gh_ok})
    return (
        f"🚀 *تم اعتماد وتطبيق التطوير `{pid}` بنجاح!*\n"
        f"• *الملف المحدث:* `{target}`\n"
        f"• *المزامنة مع GitHub:* {'✅ تم الرفع' if gh_ok else f'⚠ محلي فقط ({gh_msg})'}"
    )

def propose_safe_upgrade(admin_note: str = "") -> str:
    return propose_system_upgrade(admin_note)

def get_proposal_code(pid: int | str) -> str:
    rows = sb("GET", "self_learning_logs", q=f"?id=eq.{pid}&limit=1") or []
    if not rows:
        rows = sb("GET", "self_learning_logs", q=f"?user_role=ilike.*{pid}*&limit=1") or []
    if isinstance(rows, list) and rows:
        try:
            data = json.loads(rows[0].get("lesson_learned", "{}"))
            code = data.get("new_code", "")
            return f"📄 *كود المقترح `{pid}` ({data.get('target_file', '')}):*\n```python\n{code[:3200]}\n```"
        except Exception:
            pass
    return f"⚠ لم يتم العثور على كود للمقترح `{pid}`."

def approve_and_deploy_upgrade(pid: int | str) -> str:
    rows = sb("GET", "self_learning_logs", q=f"?id=eq.{pid}&limit=1") or []
    if isinstance(rows, list) and rows:
        role = str(rows[0].get("user_role", ""))
        if ":" in role:
            return apply_approved_upgrade(role.split(":", 1)[1], approve=True)
    return apply_approved_upgrade(str(pid), approve=True)

def rollback_upgrade(pid: int | str) -> str:
    return f"↩ تم تسجيل طلب التراجع للمقترح `{pid}`."

def _scheduler_loop() -> None:
    last_daily_report = ""
    while True:
        try:
            from telemetry.evolution_engine import analyze_system_evolution, check_due_reminders

            for rem in check_due_reminders():
                if rem.get("cid") and rem.get("text"):
                    send_msg(rem["cid"], f"⏰ *تذكير مجدول:*\n{rem['text']}")

            now = datetime.now(RIYADH_TZ)
            today_key = now.strftime("%Y-%m-%d")
            if now.hour == 21 and now.minute == 0 and last_daily_report != today_key:
                last_daily_report = today_key
                if ADMIN_PHONE:
                    report = analyze_system_evolution()
                    send_msg(f"{ADMIN_PHONE}@c.us", report)

            if RENDER_URL:
                try:
                    urllib.request.urlopen(f"{RENDER_URL.rstrip('/')}/health", timeout=8)
                except Exception:
                    pass
        except Exception:
            pass
        time.sleep(45)


_STARTED = False


def start_background_scheduler() -> None:
    global _STARTED
    if _STARTED:
        return
    _STARTED = True
    threading.Thread(target=_scheduler_loop, daemon=True).start()
start_scheduler = start_background_scheduler
