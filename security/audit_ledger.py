# -*- coding: utf-8 -*-
"""سجل التدقيق الداخلي والتحقق من سلامة سلسلة العمليات."""

# 1. المكتبات والإعدادات
import copy
import hashlib
import hmac
import json
import math
import queue
import re
import secrets
import threading
import time
from typing import Any, Optional

from core.config import PROJECT_FACTS
from core.core_ai import sb

_ZERO_HASH = "0" * 64
_MAX_BLOCKS = 500
_MAX_PENDING = 128
_SECRET_FIELD = re.compile(r"password|passwd|secret|token|api.?key|authorization|cookie|مفتاح|كلمة.?مرور", re.I)
_PRIVATE_TEXT = re.compile(
    r"https?://[^\s<>]+|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|"
    r"(?:\+?966|0)5\d{8}|\b[12]\d{9}\b|\bSA\d{2}[A-Z0-9]{18,20}\b|"
    r"(?:sk-|gsk_|AIza)[A-Za-z0-9_-]{16,}|Bearer\s+\S+", re.I
)


# 2. تجهيز بيانات التدقيق دون حفظ الأسرار المعروفة
class ForensicAuditLedger:
    def __init__(self) -> None:
        self._chain: list[dict[str, Any]] = []
        self._prev_hash = _ZERO_HASH
        self._anchor_hash = _ZERO_HASH
        self._anchor_index = 0
        self._lock = threading.Lock()
        self._actor_key = secrets.token_bytes(32)
        self._pending = queue.Queue(maxsize=_MAX_PENDING)
        self._worker = None
        self._persisted = 0
        self._failed = 0
        self._dropped = 0

    @staticmethod
    def _clean_text(value: str) -> str:
        return _PRIVATE_TEXT.sub("[محجوب]", value[:2048])

    @classmethod
    def _clean_details(cls, value: Any, depth: int = 0, budget: Optional[list[int]] = None) -> Any:
        # تحديد العمق والحجم وتجنب حفظ التمثيل النصي للكائنات المجهولة.
        if budget is None:
            budget = [128]
        if budget[0] <= 0:
            return "[حد الحجم]"
        budget[0] -= 1
        if depth >= 6:
            return "[حد العمق]"
        if isinstance(value, dict):
            result = {}
            for key, item in list(value.items())[:64]:
                if not isinstance(key, str):
                    continue
                safe_key = cls._clean_text(key)
                result[safe_key] = "[محجوب]" if _SECRET_FIELD.search(key) else cls._clean_details(item, depth + 1, budget)
            return result
        if isinstance(value, (list, tuple)):
            return [cls._clean_details(item, depth + 1, budget) for item in value[:64]]
        if isinstance(value, str):
            return cls._clean_text(value)
        if value is None or isinstance(value, (bool, int)):
            return value
        if isinstance(value, float):
            return value if math.isfinite(value) else None
        return "[نوع غير مدعوم]"

    @staticmethod
    def _compute_hash(
        index: int, timestamp: float, actor: str, action: str, details_json: str, prev_hash: str
    ) -> str:
        # ترميز منظم يمنع التباس حدود الحقول عند وجود الفواصل في النص.
        raw = json.dumps([index, timestamp, actor, action, details_json, prev_hash],
                         ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    # 3. إضافة العمليات مع حماية التزامن والحد من استهلاك الذاكرة
    def append(self, actor: str, action: str, details: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        safe_details = self._clean_details(details if isinstance(details, dict) else {})
        details_json = json.dumps(safe_details, ensure_ascii=False, sort_keys=True, allow_nan=False)
        # معرف مستعار ثابت داخل عملية التشغيل فقط، ولا يحفظ رقم المستخدم الأصلي.
        safe_actor = hmac.new(self._actor_key, str(actor).encode("utf-8"), hashlib.sha256).hexdigest()
        safe_action = self._clean_text(str(action))[:120]
        with self._lock:
            idx = (self._chain[-1]["index"] + 1) if self._chain else self._anchor_index + 1
            ts = time.time()
            block_hash = self._compute_hash(idx, ts, safe_actor, safe_action, details_json, self._prev_hash)
            entry = {
                "index": idx, "timestamp": ts, "actor": safe_actor, "action": safe_action,
                "details": safe_details, "details_json": details_json,
                "prev_hash": self._prev_hash, "hash": block_hash,
            }
            self._chain.append(entry)
            self._prev_hash = block_hash
            if len(self._chain) > _MAX_BLOCKS:
                removed = self._chain.pop(0)
                self._anchor_hash = removed["hash"]
                self._anchor_index = removed["index"]
            # عامل خلفي واحد وطابور محدود بدلاً من إنشاء خيط لكل طلب.
            try:
                if self._worker is None or not self._worker.is_alive():
                    self._worker = threading.Thread(target=self._drain, daemon=True, name="audit-persist")
                    self._worker.start()
                self._pending.put_nowait((block_hash, "", safe_action, ""))
            except (queue.Full, RuntimeError):
                self._dropped += 1
            # لا نعيد مرجعاً مباشراً إلى السجل الداخلي.
            return copy.deepcopy(entry)

    # 4. حفظ بصمة العملية في قاعدة البيانات الحالية دون النصوص الخاصة
    def _drain(self) -> None:
        while True:
            item = self._pending.get()
            try:
                result = self._persist_async(*item)
                with self._lock:
                    if result:
                        self._persisted += 1
                    else:
                        self._failed += 1
            except Exception:
                with self._lock:
                    self._failed += 1
            finally:
                self._pending.task_done()

    @staticmethod
    def _persist_async(block_hash: str, actor: str, action: str, details_json: str) -> bool:
        # المحافظة على الجدول الحالي؛ لا تحفظ تفاصيل الطلب أو هوية صاحبه خارج الذاكرة.
        try:
            result = sb("POST", "self_learning_logs", {
                "user_role": "forensic_audit",
                "task_type": action if re.fullmatch(r"[A-Z0-9_]{1,80}", action) else "AUDIT_EVENT",
                "lesson_learned": f"sha256={block_hash}",
            })
            return result is not None
        except Exception:
            return False

    # 5. فحص السلسلة المحلية والتمييز بين السلامة والحفظ الخارجي
    def verify_integrity(self) -> dict[str, Any]:
        with self._lock:
            report = {
                "valid": True, "blocks_checked": 0, "latest_hash": self._prev_hash,
                "scope": "current_process_retained_blocks", "anchor_index": self._anchor_index,
                "persisted": self._persisted, "persistence_failed": self._failed,
                "persistence_dropped": self._dropped, "persistence_pending": self._pending.unfinished_tasks,
            }
            prev_hash, index = self._anchor_hash, self._anchor_index
            for curr in self._chain:
                try:
                    canonical = json.dumps(curr["details"], ensure_ascii=False, sort_keys=True, allow_nan=False)
                    expected = self._compute_hash(curr["index"], curr["timestamp"], curr["actor"],
                                                  curr["action"], curr["details_json"], curr["prev_hash"])
                    valid = (curr["index"] == index + 1 and curr["prev_hash"] == prev_hash
                             and canonical == curr["details_json"] and curr["hash"] == expected)
                except (KeyError, TypeError, ValueError):
                    valid = False
                if not valid:
                    report.update(valid=False, corrupted_at_index=index + 1)
                    return report
                prev_hash, index = curr["hash"], curr["index"]
                report["blocks_checked"] += 1
            if prev_hash != self._prev_hash:
                report.update(valid=False, corrupted_at_index=index)
            return report

    # 6. تسجيل قرار المراجعة الأكاديمية دون ادعاء اعتماد رسمي أو امتثال قانوني
    def certify_research_compliance(
        self,
        document_title: str,
        quality_score: float,
        page_count_estimate: int,
        pdpl_compliant: bool = False,
        key_rotation_active: bool = False,
    ) -> dict[str, Any]:
        """تسجيل نتيجة بوابة داخلية؛ الأدلة والفحص النهائي مسؤولية المراجع."""
        score_ok = (type(quality_score) in (int, float) and quality_score == 100)
        pages_ok = type(page_count_estimate) is int and page_count_estimate >= 40
        approved = (score_ok and pages_ok and pdpl_compliant is True
                    and key_rotation_active is True and self.verify_integrity()["valid"])
        payload = {
            "system": PROJECT_FACTS["system_name"],
            "trainee": PROJECT_FACTS["researcher_name"],
            "institution": PROJECT_FACTS["institution"],
            "submission_date": PROJECT_FACTS["submission_date_hijri"],
            "document_title": document_title,
            "quality_score": quality_score,
            "page_count_estimate": page_count_estimate,
            "pdpl_compliant": pdpl_compliant is True,
            "key_rotation_active": key_rotation_active is True,
            "certified_for_presentation": approved,
            "review_scope": "internal_gate_based_on_supplied_values",
        }
        entry = self.append(actor="quality_and_governance_gate", action="RESEARCH_CERTIFICATION", details=payload)
        return {
            "approved": approved, "certificate_hash": entry["hash"], "block_index": entry["index"],
            "payload": payload, "status": "internal_review_only",
        }


# النسخة المشتركة التي تستخدمها الوكلاء ومحركات النظام.
AUDIT_LEDGER = ForensicAuditLedger()
