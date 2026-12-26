# -*- coding: utf-8 -*-
import argparse
import json
import os
import tempfile
import time
from pathlib import Path

from core.event_bus import BUS
from core.orchestrator import ChiefOrchestrator
from intelligence.ml_intent_anomaly import INTENT_CLASSIFIER
from intelligence.rl_router import RL_ROUTER
from security.audit_ledger import AUDIT_LEDGER
from security.iam_gateway import IAM_GATEWAY
from security.vault_masking import PII_MASKER
from telemetry.benchmark_lab import run_benchmark_suite
from telemetry.realtime_monitor import MONITOR


# ==================== ١. إعدادات المحاكاة المحلية ====================
DEFAULT_QUERY = "البحث عن أدوات ذكاء اصطناعي لبناء المنصة وتوليد الأكواد"
DEFAULT_CONSTRAINTS = "الالتزام بالأدوات المجانية ومفتوحة المصدر فقط"
REPORT_PATH = Path("shared_memory/project_draft.txt")


# ==================== ٢. أدوات القياس وحفظ التقرير ====================
def _capture_stage(name, operation, errors):
    """عزل فشل وحدة القياس دون إخفاء حالة الفشل في التقرير."""
    try:
        result = operation()
        if not isinstance(result, dict):
            raise TypeError("Expected dictionary")
        return result
    except Exception as exc:
        errors[name] = type(exc).__name__
        print(f"-> تعذر إكمال مرحلة {name}: {type(exc).__name__}")
        return {"status": "ERROR"}


def _write_report(report, path=REPORT_PATH):
    """حفظ التقرير ذرياً حتى لا يتلف التقرير السابق عند انقطاع الكتابة."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        # الملف المؤقت بصلاحيات مقيدة، وفي المجلد نفسه لضمان الاستبدال الذري.
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".demo-", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(report, handle, ensure_ascii=False, indent=4, allow_nan=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


# ==================== ٣. واجهة المحاكاة والتشغيل الموحدة ====================
class MultiAgentSystem:
    """واجهة المحاكاة المحلية لمنظومة Albaraa-AI-OS، وليست خادم واتساب."""

    def __init__(self) -> None:
        self.orchestrator = ChiefOrchestrator()
        self.last_report = None

    def run_live_demo(self, query: str, constraints: str = "") -> None:
        self.last_report = None
        if not isinstance(query, str) or not query.strip():
            raise ValueError("يجب إدخال طلب نصي غير فارغ.")
        if not isinstance(constraints, str):
            raise TypeError("يجب أن تكون القيود نصاً.")
        started = time.monotonic()
        errors = {}
        print("\n--- تشغيل محاكاة Albaraa-AI-OS ---")

        # ١. فحص الهوية: هذه هوية محلية فقط ولا تستخدم كمدخل عام عبر الويب.
        session = IAM_GATEWAY.resolve_session("web_cli_admin", requested_role="admin")
        if not session.get("authorized") or session.get("role") != "admin" or "execute" not in session.get("permissions", []):
            raise PermissionError("لم تُمنح جلسة المحاكاة صلاحية التنفيذ.")
        print(f"-> بوابة الهوية: الدور={session['role']}")

        # ٢. تصنيف النوايا بعد إخفاء البيانات التي يتعرف عليها محرك الخصوصية.
        full_prompt = f"{query}\nالقيود والشروط: {constraints}".strip() if constraints else query.strip()
        masked_query, _ = PII_MASKER.mask(full_prompt)
        ml_pred = _capture_stage("تصنيف النوايا", lambda: INTENT_CLASSIFIER.predict(masked_query), errors)
        print(f"-> مصنف النوايا: {ml_pred.get('intent', 'غير متاح')}")

        # ٣. تشغيل الاختبارات المعيارية؛ نتيجتها ليست اعتماداً للبحث أو العرض.
        bench = _capture_stage("الاختبارات المعيارية", run_benchmark_suite, errors)
        print(f"-> مختبر المقارنات: {bench.get('status', 'UNKNOWN')} | زمن المحرك={bench.get('llm_latency_ms', 'غير متاح')}ms")

        # ٤. تنفيذ المهمة عبر المنسق دون طلب إرسال واتساب من المسار المعتاد.
        # لا تعد هذه محاكاة معزولة: المنسق قد يستخدم الشبكة والذاكرة وقاعدة البيانات.
        reply = ""
        execution_status = "RETURNED"
        try:
            reply = self.orchestrator.execute(
                "web_cli_admin", masked_query, role="admin", sname="Albaraa", notify_whatsapp=False
            )
            if not isinstance(reply, str) or not reply.strip():
                raise ValueError("Empty response")
        except Exception as exc:
            errors["تنفيذ المهمة"] = type(exc).__name__
            execution_status = "ERROR"
            print(f"-> تعذر تنفيذ المهمة: {type(exc).__name__}")

        # ٥. جمع مؤشرات التوجيه والرصد وسلامة سجل التدقيق كل على حدة.
        policy = _capture_stage("سياسة التوجيه", RL_ROUTER.policy_snapshot, errors)
        telemetry = _capture_stage("الرصد اللحظي", MONITOR.snapshot, errors)
        integrity = _capture_stage("سلامة السجل", AUDIT_LEDGER.verify_integrity, errors)
        # لا نحفظ نص الطلب أو الرد في التقرير المحلي، فقد يتضمن معلومات خاصة.
        # رجوع رد نصي لا يثبت صحة المحتوى أو نجاح إنشاء وتسليم الملفات.
        status = "ERROR" if execution_status == "ERROR" else (
            "WARN" if errors or bench.get("status") != "PASS" or integrity.get("valid") is not True
            or not integrity.get("blocks_checked") else "COMPLETED_UNVERIFIED"
        )
        final_output = {
            "system": "Albaraa-AI-OS",
            "version": "3.0",
            "status": status,
            "session": {"role": session["role"], "authorized": True},
            "ml_prediction": {k: ml_pred[k] for k in ("intent", "confidence", "is_anomaly", "anomaly_score", "status") if k in ml_pred},
            "rl_policy": policy,
            "benchmark": {k: v for k, v in bench.items() if k != "llm_sample_reply"},
            "telemetry": telemetry,
            "forensic_integrity": integrity,
            "execution_status": execution_status,
            "sample_output": "[لم يُحفظ النص حفاظاً على الخصوصية]",
            "output_length": len(reply) if isinstance(reply, str) else 0,
            "elapsed_sec": round(time.monotonic() - started, 3),
            "stage_errors": errors,
            "delivery_verified": False,
        }
        # ٦. حفظ التقرير أولاً ثم نشر حدث اكتمال المحاكاة بحالتها الحقيقية.
        _write_report(final_output)
        self.last_report = final_output
        BUS.publish("demo.completed", {"status": status, "benchmark_status": bench.get("status"), "execution_status": execution_status})
        print(f"--- تم حفظ تقرير المحاكاة في {REPORT_PATH} | الحالة: {status} ---")


# ==================== ٤. نقطة الدخول المحلية ====================
def main() -> int:
    """تشغيل المثال الأصلي محلياً، مع إتاحة تخصيص الطلب من الطرفية."""
    parser = argparse.ArgumentParser(description="محاكاة محلية لمنظومة Albaraa-AI-OS")
    parser.add_argument("--query", default=DEFAULT_QUERY, help="نص الطلب")
    parser.add_argument("--constraints", default=DEFAULT_CONSTRAINTS, help="القيود والشروط")
    args = parser.parse_args()
    try:
        os_system = MultiAgentSystem()
        os_system.run_live_demo(args.query, args.constraints)
        status = os_system.last_report["status"]
        return 0 if status == "COMPLETED_UNVERIFIED" else 1
    except Exception as exc:
        print(f"تعذر إكمال المحاكاة: {type(exc).__name__}")
        return 1


# ==================== ٥. التشغيل المباشر دون تغيير نقطة دخول Render ====================
if __name__ == "__main__":
    raise SystemExit(main())
