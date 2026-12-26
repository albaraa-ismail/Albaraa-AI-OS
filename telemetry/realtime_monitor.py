# -*- coding: utf-8 -*-
import math
import os
import time
import threading
from datetime import datetime, timezone
from typing import Dict, Any
from core.failover_cache import SMART_CACHE


# ============================================================
# ١. تهيئة محرك الرصد ومؤشرات عملية التشغيل
# ============================================================
class RealtimeAgentMonitor:
    """رصد الطلبات المسجلة وموارد عملية Python دون اتصالات خارجية."""

    def __init__(self):
        self._stats: Dict[str, Dict[str, Any]] = {}
        self._start_time = time.monotonic()
        self._start_cpu = time.process_time()
        self._lock = threading.Lock()
        self._unmatched_ends = 0

    # ========================================================
    # ٢. تسجيل بداية الطلب ونهايته تحت قفل مشترك
    # ========================================================
    def record_start(self, agent_name: str):
        # الاسم معرف داخلي ثابت للوكيل وليس نص الطلب أو هوية المستخدم.
        with self._lock:
            st = self._stats.setdefault(agent_name, {
                "calls": 0, "success": 0, "failures": 0, "total_sec": 0.0,
                "active": 0, "latency_samples": 0, "invalid_latency": 0,
                "max_latency_sec": None,
            })
            st["calls"] += 1
            st["active"] += 1

    def record_end(self, agent_name: str, elapsed_sec: float, success: bool = True):
        # لا نحتسب قياسات سالبة أو غير منتهية ضمن المتوسط.
        try:
            elapsed = float(elapsed_sec)
            valid = math.isfinite(elapsed) and elapsed >= 0
        except (TypeError, ValueError, OverflowError):
            elapsed, valid = 0.0, False
        with self._lock:
            st = self._stats.get(agent_name)
            if st is None or st["active"] == 0:
                self._unmatched_ends += 1
                return
            st["active"] -= 1
            st["success" if success else "failures"] += 1
            if valid and math.isfinite(st["total_sec"] + elapsed):
                st["total_sec"] += elapsed
                st["latency_samples"] += 1
                previous = st["max_latency_sec"]
                st["max_latency_sec"] = elapsed if previous is None else max(previous, elapsed)
            else:
                st["invalid_latency"] += 1

    # ========================================================
    # ٣. قراءة موارد العملية عند الطلب دون عامل خلفي
    # ========================================================
    def _resource_snapshot(self) -> Dict[str, Any]:
        wall = max(0.0, time.monotonic() - self._start_time)
        cpu = max(0.0, time.process_time() - self._start_cpu)
        rss = None
        # لينكس: الذاكرة المقيمة الحالية للعملية، وليست ذاكرة الخادم كاملة.
        try:
            with open("/proc/self/statm", encoding="ascii") as stream:
                pages = int(stream.read(256).split()[1])
            rss = round(pages * os.sysconf("SC_PAGE_SIZE") / (1024 ** 2), 3)
        except (OSError, ValueError, IndexError, AttributeError):
            pass
        return {
            "scope": "current_python_process",
            "cpu_time_sec": round(cpu, 6),
            # ١٠٠٪ تعادل نواة واحدة؛ قد تتجاوز النسبة ذلك مع تعدد الأنوية.
            "cpu_avg_one_core_pct": round(cpu / wall * 100, 2) if wall >= 0.01 else None,
            "rss_mib": rss,
        }

    # ========================================================
    # ٤. تجميع المؤشرات مع فصل القياسات غير المتاحة
    # ========================================================
    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            agents_view = {}
            for name, st in self._stats.items():
                done = st["success"] + st["failures"]
                samples = st["latency_samples"]
                agents_view[name] = {
                    "calls": st["calls"],
                    "active": st["active"],
                    "completed": done,
                    "success": st["success"],
                    "failures": st["failures"],
                    "success_rate_pct": round(st["success"] / done * 100, 1) if done else None,
                    "avg_latency_sec": round(st["total_sec"] / samples, 6) if samples else None,
                    "max_latency_sec": round(st["max_latency_sec"], 6) if samples else None,
                    "latency_samples": samples,
                    "invalid_latency_samples": st["invalid_latency"],
                }
            unmatched = self._unmatched_ends
        # قراءة الذاكرة المؤقتة خارج قفل الرصد لتجنب تداخل الأقفال.
        errors = {}
        try:
            cache = dict(SMART_CACHE.stats())
            if cache.get("hits") == 0 and cache.get("misses") == 0:
                cache["hit_rate_pct"] = None
        except Exception as exc:
            cache = {}
            errors["cache"] = type(exc).__name__
        return {
            "uptime_sec": round(max(0.0, time.monotonic() - self._start_time), 3),
            "sampled_at_utc": datetime.now(timezone.utc).isoformat(),
            "cache": cache,
            "agents": agents_view,
            "resources": self._resource_snapshot(),
            "unmatched_ends": unmatched,
            "errors": errors,
            "scope": "monitor_instance_since_initialization",
        }


# ============================================================
# ٥. الكائن المشترك مع المنسق المركزي والتقرير التشغيلي
# ============================================================
MONITOR = RealtimeAgentMonitor()
