# -*- coding: utf-8 -*-
import time
import logging
import threading
from copy import deepcopy
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

logger = logging.getLogger("AlbaraaEventBus")


# ============================================================
# 1. ناقل الأحداث المركزي وإعداد حدود الموارد
# ============================================================
class EventBus:
    def __init__(self, max_workers: int = 4) -> None:
        self._subs: dict[str, list[Callable[[dict[str, Any]], None]]] = defaultdict(list)
        self._history: deque[dict[str, Any]] = deque(maxlen=200)
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="EventBus")
        # تحديد مجموع المهام المنتظرة والجارية لمنع نمو الطابور بلا حدود.
        self._capacity = max_workers * 16
        self._slots = threading.BoundedSemaphore(self._capacity)
        self._stats = {"published": 0, "completed": 0, "failed": 0,
                       "dropped": 0, "pending": 0}
        self._last_warning = None

    # ========================================================
    # 2. تسجيل المشتركين وإلغاء الاشتراك
    # ========================================================
    def subscribe(self, event_type: str, handler: Callable[[dict[str, Any]], None]) -> None:
        if not isinstance(event_type, str) or not event_type.strip():
            raise ValueError("نوع الحدث غير صالح")
        if not callable(handler):
            raise TypeError("معالج الحدث غير قابل للاستدعاء")
        with self._lock:
            if handler not in self._subs[event_type]:
                self._subs[event_type].append(handler)

    def unsubscribe(self, event_type: str, handler: Callable[[dict[str, Any]], None]) -> bool:
        # إلغاء الاشتراك لا يلغي المهام التي سبق إرسالها للتنفيذ.
        with self._lock:
            handlers = self._subs.get(event_type)
            if not handlers or handler not in handlers:
                return False
            handlers.remove(handler)
            if not handlers:
                self._subs.pop(event_type, None)
            return True

    # ========================================================
    # 3. نشر الأحداث وتوزيعها على المعالجات
    # ========================================================
    def publish(self, event_type: str, payload: dict[str, Any], async_exec: bool = True) -> None:
        if not isinstance(event_type, str) or not event_type.strip():
            raise ValueError("نوع الحدث غير صالح")
        if not isinstance(payload, dict):
            raise TypeError("بيانات الحدث يجب أن تكون قاموسًا")
        # نسخ البيانات حتى لا يؤدي تعديلها بعد النشر إلى تغيير السجل.
        record = {"event": event_type, "timestamp": time.time(), "payload": deepcopy(payload)}
        with self._lock:
            self._history.append(record)
            self._stats["published"] += 1
            handlers = list(self._subs.get(event_type, []))
            if event_type != "*":
                handlers.extend(self._subs.get("*", []))
        # عدم الاحتفاظ بالقفل أثناء تشغيل المعالجات أو انتظارها.
        for handler in handlers:
            if async_exec:
                self._submit(handler, record)
            else:
                self._invoke(handler, record)

    emit = publish

    # ========================================================
    # 4. التحكم في ضغط الطابور وعزل أخطاء التنفيذ
    # ========================================================
    def _submit(self, handler: Callable[[dict[str, Any]], None], record: dict[str, Any]) -> None:
        # عدم تعطيل الطلب الرئيسي عند امتلاء الطابور أو عند النشر المتداخل.
        if not self._slots.acquire(blocking=False):
            self._mark_dropped()
            return
        with self._lock:
            self._stats["pending"] += 1
        try:
            future = self._pool.submit(self._invoke, handler, record)
        except Exception:
            self._release_slot()
            self._mark_dropped()
            return
        # تحرير الحجز حتى لو ألغيت المهمة قبل بدء تنفيذها.
        future.add_done_callback(self._on_done)

    def _on_done(self, future: Any) -> None:
        self._release_slot()
        if future.cancelled():
            self._mark_dropped()

    def _release_slot(self) -> None:
        with self._lock:
            self._stats["pending"] -= 1
        self._slots.release()

    def _mark_dropped(self) -> None:
        # تسجيل عدد المهام المتجاوزة مع الحد من تكرار التحذيرات.
        now = time.monotonic()
        with self._lock:
            self._stats["dropped"] += 1
            warn = self._last_warning is None or now - self._last_warning >= 30
            if warn:
                self._last_warning = now
        if warn:
            logger.warning("ناقل الأحداث: تعذر جدولة معالج؛ راجع إحصاءات الناقل")

    def _invoke(self, handler: Callable[[dict[str, Any]], None], record: dict[str, Any]) -> None:
        try:
            # نسخة مستقلة لكل معالج لحماية السجل وبقية المشتركين.
            handler(deepcopy(record))
        except Exception as exc:
            with self._lock:
                self._stats["failed"] += 1
            # عدم طباعة نص الاستثناء لأنه قد يتضمن أسرارًا أو بيانات خاصة.
            logger.warning("ناقل الأحداث: فشل معالج (%s)", type(exc).__name__)
        else:
            with self._lock:
                self._stats["completed"] += 1

    # ========================================================
    # 5. قراءة السجل ومؤشرات التشغيل الفعلية
    # ========================================================
    def recent_events(self, limit: int = 20) -> list[dict[str, Any]]:
        if not isinstance(limit, int):
            raise TypeError("حد الأحداث يجب أن يكون عددًا صحيحًا")
        if limit <= 0:
            return []
        with self._lock:
            records = list(self._history)[-limit:]
        # عدم إتاحة مراجع مباشرة للسجل الداخلي.
        return deepcopy(records)

    def stats(self) -> dict[str, int]:
        # العدادات تخص استدعاءات المعالجات، وليس نجاح الخدمة كاملة.
        with self._lock:
            return {**self._stats, "capacity": self._capacity,
                    "history_size": len(self._history),
                    "subscriptions": sum(len(items) for items in self._subs.values())}

    # ========================================================
    # 6. إيقاف عامل التنفيذ عند إنهاء النظام أو الاختبارات
    # ========================================================
    def shutdown(self, wait: bool = True) -> None:
        # يستدعى من خارج المعالجات عند الإنهاء النهائي للناقل.
        self._pool.shutdown(wait=wait)


# النسخة المشتركة بين الوكلاء والمحركات؛ لا يتغير اسمها أو مسارها.
BUS = EventBus()
