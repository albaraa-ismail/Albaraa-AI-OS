# -*- coding: utf-8 -*-
import math
import time
import threading
import re
from copy import deepcopy
from collections import defaultdict, deque
from typing import Any, Optional
from core.event_bus import BUS
from security.audit_ledger import AUDIT_LEDGER


# ==================== 1. التحقق من القياسات الجغرافية ====================
def _number(value: Any, low: float, high: float) -> float:
    if isinstance(value, bool):
        raise ValueError("قيمة رقمية غير صالحة")
    result = float(value)
    if not math.isfinite(result) or not low <= result <= high:
        raise ValueError("قيمة خارج النطاق")
    return result


def _geo_metrics(lat1: float, lon1: float, lat2: float, lon2: float, speed_mps: float = 12.0) -> dict[str, float]:
    from geopy.distance import geodesic
    lat1, lat2 = _number(lat1, -90, 90), _number(lat2, -90, 90)
    lon1, lon2 = _number(lon1, -180, 180), _number(lon2, -180, 180)
    speed = _number(speed_mps, 0.5, 1000)
    distance = geodesic((lat1, lon1), (lat2, lon2)).meters
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_lon = math.radians(lon2 - lon1)
    y = math.sin(d_lon) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(d_lon)
    bearing = (math.degrees(math.atan2(y, x)) + 360) % 360
    return {"distance_m": round(distance, 2), "bearing_deg": round(bearing, 1) % 360,
            "eta_sec": round(distance / speed, 1)}


# ==================== 2. إعداد جسر المحاكاة وحدود الموارد ====================
class RoboticsAndMCPBridge:
    """جسر محاكاة محلي؛ لا ينفذ أوامر مادية ولا يوفر خادم MCP فعليًا."""

    COMMAND_MATRIX: dict[str, dict[str, Any]] = {
        "TAKEOFF": {"min_battery": 30, "requires_coords": False, "desc": "إقلاع عمودي افتراضي"},
        "LAND": {"min_battery": 0, "requires_coords": False, "desc": "هبوط افتراضي"},
        "HOVER": {"min_battery": 15, "requires_coords": False, "desc": "تثبيت الموقع افتراضيًا"},
        "MOVE_FORWARD": {"min_battery": 20, "requires_coords": False, "desc": "تقدم افتراضي"},
        "GOTO_WAYPOINT": {"min_battery": 25, "requires_coords": True, "desc": "هدف جغرافي افتراضي"},
        "SCAN_AREA": {"min_battery": 30, "requires_coords": False, "desc": "مسح افتراضي"},
        "TURN_LEFT": {"min_battery": 15, "requires_coords": False, "desc": "انعطاف يسار افتراضي"},
        "TURN_RIGHT": {"min_battery": 15, "requires_coords": False, "desc": "انعطاف يمين افتراضي"},
        "RETURN_HOME": {"min_battery": 0, "requires_coords": False, "desc": "عودة افتراضية"},
        "STOP": {"min_battery": 0, "requires_coords": False, "desc": "إيقاف المحاكاة"},
    }
    MAX_GEOFENCE_METERS = 5000.0
    MAX_DEVICES = 64
    MAX_QUEUE = 50
    TELEMETRY_TTL = 30.0
    COMMAND_TTL = 30.0
    MODE = "simulation"
    _SAFE_COMMANDS = frozenset({"STOP", "LAND", "RETURN_HOME"})

    def __init__(self) -> None:
        self._devices: dict[str, dict[str, Any]] = {}
        self._queues: dict[str, deque[dict[str, Any]]] = defaultdict(deque)
        self._seen: dict[str, float] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _valid_id(device_id: str) -> bool:
        return isinstance(device_id, str) and bool(re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", device_id))

    @staticmethod
    def _error(message: str) -> dict[str, Any]:
        return {"ok": False, "error": message, "mode": "simulation", "physical_execution": False}

    def _notify(self, event: str, device_id: str, **details: Any) -> None:
        # لا تُنشر الإحداثيات أو حزم التحكم أو هوية المشغل عبر الناقل.
        try:
            BUS.publish(event, {"device_id": device_id, "mode": self.MODE,
                                "physical_execution": False, **details})
        except Exception:
            pass  # الناقل اختياري ولا يؤكد تسليم الأوامر.

    def _audit(self, actor: str, action: str, device_id: str, command: str) -> None:
        try:
            AUDIT_LEDGER.append(actor, action, {"device": device_id, "cmd": command, "mode": self.MODE})
        except Exception:
            pass  # سجل المحاكاة ليس ضمانًا للتسليم أو التنفيذ.

    def _prune(self, device_id: str, now: float) -> None:
        queue = self._queues[device_id]
        while queue and now - queue[0]["_queued_at"] >= self.COMMAND_TTL:
            queue.popleft()

    def _packet(self, device_id: str, cmd: str, actor: str, params: dict, nav: dict) -> dict:
        return {"device_id": device_id, "command": cmd, "params": params, "nav": nav,
                "issued_by": actor, "timestamp": time.time(), "_queued_at": time.monotonic(),
                "mode": self.MODE, "physical_execution": False}

    @staticmethod
    def _public_packet(packet: dict) -> dict:
        return deepcopy({k: v for k, v in packet.items() if k != "_queued_at"})

    # ==================== 3. استقبال القياسات الافتراضية ====================
    def register_telemetry(self, device_id: str, telemetry: dict[str, Any]) -> dict[str, Any]:
        if not self._valid_id(device_id) or not isinstance(telemetry, dict):
            return self._error("معرف الجهاز أو القياسات غير صالحة")
        try:
            raw = telemetry["coords"]
            coords = {"lat": _number(raw["lat"], -90, 90), "lon": _number(raw["lon"], -180, 180),
                      "alt": _number(raw.get("alt", 0), -1000, 20000)}
            battery = _number(telemetry["battery"], 0, 100)
        except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
            return self._error("يلزم إدخال إحداثيات وبطارية صالحة")
        with self._lock:
            now = time.monotonic()
            prev = self._devices.get(device_id)
            if prev is None and len(self._devices) >= self.MAX_DEVICES:
                return self._error("بلغت المحاكاة الحد الأقصى للأجهزة")
            home = prev["home_coords"] if prev else dict(coords)
            geo = _geo_metrics(home["lat"], home["lon"], coords["lat"], coords["lon"])
            failsafe = battery < 20 or geo["distance_m"] > self.MAX_GEOFENCE_METERS
            stopped = bool(prev and prev.get("stopped"))
            dev = {"device_id": device_id, "status": "stopped" if stopped else "failsafe_rth" if failsafe else "online",
                   "battery": battery, "coords": coords, "home_coords": home,
                   "distance_from_home_m": geo["distance_m"], "bearing_from_home_deg": geo["bearing_deg"],
                   "last_seen": time.time(), "failsafe": failsafe, "stopped": stopped, "mode": self.MODE}
            self._devices[device_id], self._seen[device_id] = dev, now
            self._prune(device_id, now)
            # انتقال واحد إلى حالة الحماية، دون تكرار أوامر العودة عند كل قياس.
            if failsafe and not stopped and not (prev and prev.get("failsafe")):
                self._queues[device_id].clear()
                self._queues[device_id].append(self._packet(device_id, "RETURN_HOME", "simulation_failsafe", {}, {}))
            result = deepcopy(dev)
        self._notify("robotics.telemetry", device_id, failsafe=failsafe)
        return {"ok": True, "device": result, "mode": self.MODE, "physical_execution": False}

    # ==================== 4. فحص الأوامر وإضافتها لطابور المحاكاة ====================
    def dispatch_command(self, actor: str, device_id: str, command: str, params: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        # اسم المشغل للتوثيق فقط؛ لا يمثل مصادقة أو صلاحية وصول عن بعد.
        if not self._valid_id(device_id) or not isinstance(actor, str) or not actor.strip() or len(actor) > 128:
            return self._error("معرف الجهاز أو المشغل غير صالح")
        cmd = command.strip().upper() if isinstance(command, str) else ""
        spec = self.COMMAND_MATRIX.get(cmd)
        if not spec:
            self._audit(actor, "ROBOTICS_CMD_REJECTED", device_id, "UNKNOWN")
            return self._error("أمر غير مدرج في مصفوفة المحاكاة")
        if params is None:
            params = {}
        if not isinstance(params, dict) or set(params) - ({"lat", "lon"} if spec["requires_coords"] else set()):
            return self._error("معاملات الأمر غير مدعومة في المحاكاة")
        try:
            clean = {"lat": _number(params["lat"], -90, 90), "lon": _number(params["lon"], -180, 180)} if spec["requires_coords"] else {}
        except (KeyError, TypeError, ValueError, OverflowError):
            return self._error("إحداثيات الهدف غير صالحة أو ناقصة")
        with self._lock:
            now = time.monotonic()
            dev = self._devices.get(device_id)
            if dev is None:
                return self._error("الجهاز غير مسجل في المحاكاة")
            if now - self._seen[device_id] >= self.TELEMETRY_TTL and cmd != "STOP":
                return self._error("قياسات الجهاز قديمة")
            if dev["stopped"] and cmd != "STOP":
                return self._error("المحاكاة متوقفة لهذا الجهاز")
            if dev["failsafe"] and cmd not in self._SAFE_COMMANDS:
                return self._error("الجهاز في حالة الحماية الافتراضية")
            if dev["battery"] < spec["min_battery"]:
                return self._error("البطارية أقل من الحد المحدد للأمر")
            nav = {}
            if spec["requires_coords"]:
                home, cur = dev["home_coords"], dev["coords"]
                if _geo_metrics(home["lat"], home["lon"], clean["lat"], clean["lon"])["distance_m"] > self.MAX_GEOFENCE_METERS:
                    return self._error("الهدف خارج نطاق المحاكاة حول نقطة البداية")
                nav = _geo_metrics(cur["lat"], cur["lon"], clean["lat"], clean["lon"])
            self._prune(device_id, now)
            queue = self._queues[device_id]
            if cmd in self._SAFE_COMMANDS:
                queue.clear()
            elif len(queue) >= self.MAX_QUEUE:
                return self._error("طابور المحاكاة ممتلئ")
            if cmd == "STOP":
                dev["stopped"], dev["status"] = True, "stopped"
            packet = self._packet(device_id, cmd, actor, clean, nav)
            queue.append(packet)
            result = self._public_packet(packet)
        self._audit(actor, "ROBOTICS_SIM_QUEUED", device_id, cmd)
        self._notify("robotics.command", device_id, queued=True)
        return {"ok": True, "dispatched": result, "mode": self.MODE, "physical_execution": False}

    # ==================== 5. قراءة الطابور وحالة الأجهزة الافتراضية ====================
    def pull_commands(self, device_id: str) -> list[dict[str, Any]]:
        if not self._valid_id(device_id):
            return []
        with self._lock:
            if device_id not in self._devices:
                return []
            now = time.monotonic()
            self._prune(device_id, now)
            queue = self._queues[device_id]
            if now - self._seen[device_id] >= self.TELEMETRY_TTL:
                result = [self._public_packet(p) for p in queue if p["command"] == "STOP"]
            else:
                result = [self._public_packet(p) for p in queue]
            queue.clear()
            return result

    def fleet_status(self) -> dict[str, Any]:
        with self._lock:
            now = time.monotonic()
            summary = {}
            for key, dev in self._devices.items():
                self._prune(key, now)
                summary[key] = {**deepcopy(dev), "online": now - self._seen[key] < self.TELEMETRY_TTL,
                                "pending_cmds": len(self._queues[key])}
            return {"connected_units": len(summary), "online_units": sum(d["online"] for d in summary.values()),
                    "devices": summary, "mode": self.MODE, "physical_execution": False}


# ==================== 6. نقطة الربط المحلية ====================
ROBOTICS_BRIDGE = RoboticsAndMCPBridge()
