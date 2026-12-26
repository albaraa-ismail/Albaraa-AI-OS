# -*- coding: utf-8 -*-
import time
import hashlib
import threading
import json
import math
from copy import deepcopy
from typing import Any, Callable, Optional
from cachetools import TTLCache


# ============================================================
# ١. التخزين المؤقت الذكي وحدود استهلاك الذاكرة
# ============================================================
class SmartSemanticCache:
    def __init__(self, ttl_seconds: int = 3600, max_items: int = 1500):
        self._cache: TTLCache = TTLCache(maxsize=max_items, ttl=ttl_seconds)
        self._lock = threading.Lock()
        self._max_entry_bytes = 16 * 1024
        self.hits = 0
        self.misses = 0

    def _make_key(self, prompt: str, system: str = "", mode: str = "general") -> str:
        # لا نحذف التشكيل أو المسافات أو حالة الأحرف؛ فقد تكون جزءاً من كود أو نتيجة علمية.
        # ترميز الحقول منفصلة يمنع التداخل عند وجود فواصل داخل الطلب.
        raw = json.dumps([mode, system, prompt], ensure_ascii=False, separators=(",", ":"))
        return hashlib.blake2b(raw.encode("utf-8"), digest_size=20).hexdigest()

    def get(self, prompt: str, system: str = "", mode: str = "general") -> Optional[Any]:
        key = self._make_key(prompt, system, mode)
        with self._lock:
            val = self._cache.get(key)
            if val is not None:
                self.hits += 1
                # نسخة مستقلة حتى لا يغير المستدعي محتوى الذاكرة المشتركة.
                return deepcopy(val)
            self.misses += 1
            return None

    def set(self, prompt: str, value: Any, system: str = "", mode: str = "general") -> None:
        # لا نحفظ رسائل الفشل أو القيم الكبيرة؛ لا يؤثر ذلك على الرد المرسل للمستخدم.
        text = str(value or "").strip()
        if len(text) < 3 or any(word in text for word in ("عذراً", "عذرًا", "تعذر", "تعذّر")):
            return
        try:
            encoded = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
            if len(encoded) > self._max_entry_bytes:
                return
            snapshot = deepcopy(value)
        except (TypeError, ValueError, OverflowError, RecursionError):
            return
        key = self._make_key(prompt, system, mode)
        with self._lock:
            self._cache[key] = snapshot

    def stats(self) -> dict[str, Any]:
        # نحافظ على أسماء المؤشرات التي يستخدمها محرك المراقبة.
        with self._lock:
            total = max(self.hits + self.misses, 1)
            return {
                "cached_entries": len(self._cache),
                "hits": self.hits,
                "misses": self.misses,
                "hit_rate_pct": round((self.hits / total) * 100, 1),
            }


# ============================================================
# ٢. قاطع الأعطال ومتابعة حالة المزودين
# ============================================================
class CircuitBreakerFailover:
    def __init__(self, failure_threshold: int = 2, base_cooldown_sec: int = 90):
        if failure_threshold < 1 or base_cooldown_sec <= 0:
            raise ValueError("حد الأعطال ومدة الانتظار يجب أن يكونا موجبين")
        self.threshold = failure_threshold
        self.base_cooldown = base_cooldown_sec
        self._failures: dict[str, int] = {}
        self._open_until: dict[str, float] = {}
        self._latencies: dict[str, float] = {}
        self._lock = threading.Lock()

    def _key_id(self, prov: Any) -> str:
        # بصمة المفتاح بدلاً من إظهار جزء منه أو استخدامه مباشرة في السجل.
        if isinstance(prov, tuple) and len(prov) == 2:
            digest = hashlib.sha256(str(prov[1]).encode("utf-8")).hexdigest()
            return f"{prov[0]}:{digest}"
        return str(prov)

    def is_available(self, key_id: str) -> bool:
        with self._lock:
            deadline = self._open_until.get(key_id)
            # إصلاح الخلل القديم: الاستعلام لا يصفر عداد الأعطال المتتالية.
            if deadline is None:
                return True
            if time.monotonic() < deadline:
                return False
            # بعد انتهاء المهلة نسمح بالمحاولة مع إبقاء العداد لتصعيد الانتظار عند الفشل.
            self._open_until.pop(key_id, None)
            return True

    def record_success(self, key_id: str, latency_ms: float = 500.0) -> None:
        with self._lock:
            self._failures.pop(key_id, None)
            self._open_until.pop(key_id, None)
            # لا ندخل قياسات سالبة أو غير منتهية في متوسط زمن الاستجابة.
            try:
                latency = float(latency_ms)
            except (TypeError, ValueError, OverflowError):
                return
            if not math.isfinite(latency) or latency < 0:
                return
            prev = self._latencies.get(key_id, latency)
            self._latencies[key_id] = round(prev * 0.65 + latency * 0.35, 1)

    def record_failure(self, key_id: str) -> None:
        with self._lock:
            # تحديد الأس يمنع تضخم الحساب عند استمرار الأعطال لفترة طويلة.
            count = min(self._failures.get(key_id, 0) + 1, self.threshold + 10)
            self._failures[key_id] = count
            if count >= self.threshold:
                backoff = min(self.base_cooldown * (2 ** (count - self.threshold)), 600)
                self._open_until[key_id] = max(self._open_until.get(key_id, 0.0), time.monotonic() + backoff)

    # ========================================================
    # ٣. تنفيذ سلسلة البدائل دون تجاوز فترة الحماية
    # ========================================================
    def execute_chain(self, providers: list[Any], runner: Callable[[Any], Optional[str]]) -> Optional[str]:
        if not providers:
            return None
        available = [p for p in providers if self.is_available(self._key_id(p))]
        with self._lock:
            pool = sorted(available, key=lambda p: self._latencies.get(self._key_id(p), 800.0))

        for prov in pool:
            kid = self._key_id(prov)
            # إعادة الفحص لاحتمال تعطل المزود أثناء تنفيذ طلب متزامن.
            if not self.is_available(kid):
                continue
            t0 = time.monotonic()
            try:
                res = runner(prov)
                if isinstance(res, str) and len(res.strip()) > 1:
                    self.record_success(kid, (time.monotonic() - t0) * 1000.0)
                    return res.strip()
            except Exception as exc:
                # لا نطبع عنوان الاتصال أو المفتاح أو نص الاستثناء.
                print(f"تعذر تنفيذ طلب المزود: {type(exc).__name__}", flush=True)
            self.record_failure(kid)
        # لا نتجاوز القاطع إذا كانت جميع البدائل في فترة الانتظار.
        return None


# ============================================================
# ٤. الكائنات المشتركة مع النواة ومحرك المراقبة
# ============================================================
SMART_CACHE = SmartSemanticCache(ttl_seconds=3600, max_items=1500)
FAILOVER = CircuitBreakerFailover(failure_threshold=2, base_cooldown_sec=90)
