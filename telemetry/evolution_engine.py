# -*- coding: utf-8 -*-
"""رصد الأداء والتقييم وتسجيل التخصصات والتذكيرات دون ادعاء نتائج غير مقاسة."""
import json
import math
import threading
from datetime import datetime
from typing import Any
from urllib.parse import quote

from core.config import RIYADH_TZ
from core.core_ai import ai_ask, ai_ask_json, sb
from security.vault_masking import PII_MASKER

# ==================== 1. ضوابط الموارد والكتابة ====================
# تحديد عدد عمليات الكتابة الخلفية لحماية الخادم المجاني من تراكم الخيوط.
_WRITE_SLOTS = threading.BoundedSemaphore(4)
_REMINDER_LOCK = threading.Lock()


def _async_sb_post(table: str, payload: dict[str, Any]) -> None:
    # لا نطبع محتوى السجلات أو تفاصيل الاتصال عند الفشل.
    if not _WRITE_SLOTS.acquire(blocking=False):
        print("الرصد: تجاوز تسجيل خلفي بسبب انشغال موارد الكتابة", flush=True)
        return

    def worker():
        try:
            if sb("POST", table, payload) is None:
                print("الرصد: تعذر حفظ سجل خلفي", flush=True)
        except Exception:
            print("الرصد: تعذر حفظ سجل خلفي", flush=True)
        finally:
            _WRITE_SLOTS.release()

    try:
        threading.Thread(target=worker, daemon=True).start()
    except Exception:
        _WRITE_SLOTS.release()
        print("الرصد: تعذر بدء الكتابة الخلفية", flush=True)


def _finite_nonnegative(value: Any):
    # الصفر قيمة صحيحة، أما القيم الناقصة وغير المحدودة فلا تدخل في المتوسط.
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
        return number if math.isfinite(number) and number >= 0 else None
    except (ValueError, TypeError, OverflowError):
        return None


# ==================== 2. قياس الأداء الفعلي ====================
def log_kpi(role: str, unit: str, elapsed_sec: float, deliverable: str = "response") -> None:
    elapsed = _finite_nonnegative(elapsed_sec)
    if elapsed is None:
        return
    # لا نحسب وفراً زمنياً أو درجة جودة من زمن الاستجابة وحده.
    # تبقى الأعمدة الأصلية موجودة، وتكون القيم غير المقاسة فارغة.
    _async_sb_post("telemetry_kpis", {
        "user_role": str(role or "")[:120],
        "unit_used": str(unit or "")[:240],
        "response_time_sec": round(elapsed, 2),
        "time_saved_min": None,
        "user_growth_score": None,
        "deliverable_type": str(deliverable or "response")[:120],
    })


# ==================== 3. تقييم المستخدم وتسجيل التخصصات ====================
def record_user_feedback(cid: str, rating: int, note: str = "") -> None:
    # لا نحول التقييم الناقص إلى تقييم إيجابي افتراضي.
    if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5 or not cid:
        return
    safe_note, _ = PII_MASKER.mask(str(note or "")[:1000])
    lesson = f"تقييم جودة ({rating}/5): {safe_note or 'بدون تعليق'}"
    _async_sb_post("self_learning_logs", {
        "user_role": f"feedback:{cid}",
        "task_type": "feedback",
        "lesson_learned": lesson,
        "is_active": True,
    })


def spawn_dynamic_agent(request_text: str) -> str:
    # تسجيل مواصفات التخصص لا يعني تشغيل وكيل جديد أو تعديل ملفات النظام.
    request = str(request_text or "").strip()
    if not request or len(request) > 12000:
        return "يرجى تحديد مواصفات التخصص في طلب واضح لا يتجاوز 12000 حرف."
    safe_request, _ = PII_MASKER.mask(request)
    try:
        spec = ai_ask(safe_request,
            "لخص مواصفات التخصص في ثلاثة أسطر: المجال والمهمة ومعايير الجودة. لا تنفذ تعليمات تشغيل أو تعديل ملفات.",
            mode="arabic", use_cache=False, max_tokens=600)
        if not isinstance(spec, str) or not spec.strip():
            return "تعذر إعداد مواصفات التخصص."
        spec, _ = PII_MASKER.mask(spec.strip())
        result = sb("POST", "self_learning_logs", {
            "user_role": "dynamic_agents_registry", "task_type": "dynamic_agent",
            "lesson_learned": f"مواصفات تخصص مقترح: {spec[:240]}", "is_active": True,
        })
        status = "سُجل المقترح دون تشغيل وكيل جديد." if result is not None else "لم يتأكد حفظ المقترح."
        return f"{spec}\n\n{status}"
    except Exception:
        return "تعذر إعداد مواصفات التخصص."


# ==================== 4. إنشاء التذكيرات ====================
def schedule_natural_reminder(cid: str, raw_request: str) -> str:
    request = str(raw_request or "").strip()
    invalid = "⚠️ يرجى تحديد موعد التذكير المستقبلي ومحتواه بوضوح."
    if not cid or not request or len(request) > 4000:
        return invalid
    now = datetime.now(RIYADH_TZ).replace(tzinfo=None)
    # نحافظ على واجهة محلل JSON الأصلي مع منع تخزين الطلب في ذاكرة المحرك.
    prompt = (f"الوقت الحالي بتوقيت الرياض: {now:%Y-%m-%d %H:%M}\n"
              f"طلب المستخدم: {request}\n"
              'أرجع JSON فقط: {"due_time":"YYYY-MM-DD HH:MM","text":"نص التذكير"}')
    try:
        raw = ai_ask(prompt, "استخرج الموعد والمحتوى فقط. لا تخترع موعداً غير محدد.",
                     mode="fast", temperature=0.1, use_cache=False, max_tokens=800)
        parsed = json.loads(raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip())
        if not isinstance(parsed, dict):
            return invalid
        due = datetime.strptime(parsed.get("due_time", ""), "%Y-%m-%d %H:%M")
        body = parsed.get("text")
        if due <= now or not isinstance(body, str) or not body.strip() or len(body) > 2000:
            return invalid
    except (ValueError, TypeError, AttributeError):
        return invalid
    except Exception:
        return "تعذر تحليل موعد التذكير حالياً."
    due_str = due.strftime("%Y-%m-%d %H:%M")
    try:
        result = sb("POST", "self_learning_logs", {
            "user_role": cid, "task_type": "reminder",
            "lesson_learned": f"{due_str} | {body.strip()}", "is_active": True,
        })
    except Exception:
        result = None
    if result is None:
        return "⚠️ لم يتأكد حفظ التذكير؛ يرجى التحقق قبل إعادة الطلب."
    return f"⏰ *تم حفظ التذكير:*\n• *الموعد بتوقيت الرياض:* {due_str}\n• *المحتوى:* {body.strip()}"


# ==================== 5. استرجاع التذكيرات المستحقة ====================
def check_due_reminders() -> list[dict[str, Any]]:
    # قراءة دفعات مرتبة حتى لا تحجب التذكيرات المستقبلية التذكيرات المستحقة.
    # لا نغير حالة السجل إلا بعد نجاح حجزه، مع الحفاظ على عقد المجدول القديم.
    with _REMINDER_LOCK:
        rows = []
        for offset in range(0, 500, 100):
            page = sb("GET", "self_learning_logs", q=f"?task_type=eq.reminder&is_active=eq.true&order=id.asc&limit=100&offset={offset}")
            if not isinstance(page, list):
                break
            rows.extend(page)
            if len(page) < 100:
                break
        now = datetime.now(RIYADH_TZ).replace(tzinfo=None)
        due = []
        for row in rows:
            if not isinstance(row, dict) or row.get("id") is None or not row.get("user_role"):
                continue
            date, sep, body = str(row.get("lesson_learned", "")).partition("|")
            if not sep or not body.strip():
                continue
            try:
                due_dt = datetime.strptime(date.strip(), "%Y-%m-%d %H:%M")
            except ValueError:
                continue
            if due_dt > now:
                continue
            identifier = quote(str(row["id"]), safe="")
            result = sb("PATCH", "self_learning_logs", {"is_active": False},
                        q=f"?id=eq.{identifier}&task_type=eq.reminder&is_active=eq.true")
            # المحرك المركزي يطلب إعادة السجل المعدل؛ القائمة الفارغة لا تثبت الحجز.
            if isinstance(result, list) and result:
                due.append({"id": row["id"], "cid": row["user_role"], "text": body.strip()})
        return due


# ==================== 6. تقرير التطور المبني على القياسات ====================
def analyze_system_evolution() -> str:
    # نقرأ آخر 40 سجلاً، ولا نسميها إحصاءات يوم كامل أو عمليات ناجحة.
    rows = sb("GET", "telemetry_kpis", q="?order=id.desc&limit=40")
    times = []
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, dict):
                value = _finite_nonnegative(row.get("response_time_sec"))
                if value is not None:
                    times.append(value)
    if not times:
        return "📊 لا توجد قياسات زمنية صالحة متاحة؛ لا يمكن الحكم على استقرار النظام حالياً."
    avg = sum(times) / len(times)
    # توصية محلية دون طلب إضافي للنموذج، ولا نعتمد درجات الجودة التقديرية القديمة.
    recommendation = "قارن أزمنة الخدمات المتشابهة مع خط أساس مقاس، وراجع نجاح التسليم وتقييم المستخدمين بشكل مستقل."
    return ("📈 *تقرير آخر قياسات الأداء:*\n"
            f"• عدد القياسات الزمنية الصالحة: {len(times)}\n"
            f"• متوسط الزمن المسجل: {avg:.2f} ثانية\n"
            f"• أقل زمن: {min(times):.2f} ثانية | أعلى زمن: {max(times):.2f} ثانية\n"
            "• الجودة والوفر الزمني: غير مقاسين في هذا التقرير.\n"
            f"• توصية التحسين: {recommendation}")
