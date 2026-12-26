# -*- coding: utf-8 -*-
# المنسق المركزي لمنظومة البراء للذكاء الاصطناعي.
# يستقبل الطلب، ويتحقق من الصلاحيات، ويوجه الوكلاء، ويتابع المخرجات.
# ==================== ١. استيراد المكتبات ووحدات النظام ====================
import re
import logging
import time
from core.core_ai import ai_ask, ai_ask_json, send_msg
from core.event_bus import BUS
from intelligence.builder_agent import BuilderAgent
from intelligence.learning_agent import QualityReviewerAgent
from intelligence.memory_engine import (
    get_albaraa_cv_text,
    get_context,
    get_last_output,
    get_system_assets,
    save_last_output,
    save_memory,
    save_permanent_rule,
)
from intelligence.ml_intent_anomaly import INTENT_CLASSIFIER
from intelligence.research_agent import ResearchAgent
from intelligence.rl_router import RL_ROUTER
from multimodal.arabic_nlp import normalize_arabic_dialect, polish_human_style
from multimodal.office_tools import make_excel, make_live_powerbi, make_pptx, make_word
from multimodal.pro_capabilities import make_pdf_report
from security.audit_ledger import AUDIT_LEDGER
from security.iam_gateway import IAM_GATEWAY
from security.safe_guard import apply_saudi_governance, inspect_prompt_injection
from security.vault_masking import PII_MASKER
from telemetry.evolution_engine import log_kpi
from telemetry.realtime_monitor import MONITOR
# ==================== ٢. إعداد التسجيل وكلمات توجيه البحث ====================

LOG = logging.getLogger(__name__)

MARKET_RESEARCH_TRIGGERS = (
    "سوق", "منافس", "سعر", "أسعار", "تكلفة", "جدوى", "مشروع", "شركة", "نظام", "لائحة",
    "توطين", "زكاة", "ضريبة", "سلة", "زد", "تمويل", "استثمار", "دراسة", "خطة", "تقنية",
    "ذكاء اصطناعي", "تطبيق", "منصة", "السعودية", "الرياض", "بحث", "تحليل", "مقارنة",
    "عقد", "عقارية", "كميات", "وظيفي", "حقيبة تدريبية", "تخرج", "تدريب تعاوني",
)


# تشغيل نموذج سريع لمراجعة جودة إجابات الوكلاء.
def _fast_reviewer_llm(prompt: str, system: str = "", **kwargs) -> str:
    return ai_ask(prompt, system=system, temperature=0.2, mode="agent_fast", max_tokens=2200)


# ==================== ٣. المنسق المركزي وإدارة الوكلاء ====================
class ChiefOrchestrator:
    # تهيئة وكلاء البحث والبناء ومراجعة الجودة.
    def __init__(self) -> None:
        self.researcher = ResearchAgent()
        self.builder = BuilderAgent()
        self.reviewer = QualityReviewerAgent(llm_callable=_fast_reviewer_llm)

    # إنهاء الطلب المرفوض وتسجيل سبب الرفض ومؤشر الأداء.
    def _abort(self, cid: str, t0: float, event: str, meta: dict, reply: str) -> str:
        MONITOR.record_end("chief_orchestrator", time.monotonic() - t0, success=False)
        AUDIT_LEDGER.append(cid, event, meta)
        return reply

    # اختصار السياق الطويل ضمن الحد المحدد لتقليل استهلاك الموارد.
    def _compress_context(self, text: str, max_chars: int = 1800) -> str:
        clean = (text or "").strip()
        return clean if len(clean) <= max_chars else clean[:max_chars] + "\n...[تم ضغط السياق لحفظ الموارد]"

    # إثراء طلب المستند بالقواعد الدائمة وسياق المحادثات.
    def _enrich_doc_prompt(self, tenant_id: str, prompt: str) -> str:
        hist = get_context(tenant_id, prompt)
        # محرك المستندات يتولى تحميل الشعارات؛ لا نرسل المسارات الداخلية للنموذج.
        if not hist:
            return prompt
        return f"{prompt}\n\nالقواعد الدائمة وسياق المحادثات السابقة:\n{self._compress_context(hist, 2200)}"

    # معالجة طلب السيرة الذاتية وإنتاج النص أو الملف المطلوب.
    def _handle_cv_request(self, cid: str, text: str, notify_whatsapp: bool = True) -> str:
        """تنفيذ طلبات السيرة الذاتية للبراء فوراً سواء كنص أو كملف Word/PDF."""
        low = text.lower()
        cv_text = get_albaraa_cv_text()
        if any(k in low for k in ("ملف", "word", "وورد", "docx")):
            make_word(cid, f"السيرة الذاتية الرسمية\n\n{cv_text}")
            return "تم تشغيل مولد ملف السيرة الذاتية؛ تحقق من وصول الملف."
        if "pdf" in low:
            make_pdf_report(cid, f"السيرة الذاتية الرسمية\n\n{cv_text}")
            return "تم تشغيل مولد PDF للسيرة الذاتية؛ تحقق من وصول الملف."
        if notify_whatsapp:
            send_msg(cid, cv_text)
        return cv_text

    # استخراج كلمات مفتاحية قصيرة لتوجيه البحث.
    def _extract_search_query(self, text: str) -> str:
        clean = " ".join((text or "").split())
        if len(clean) <= 90:
            return clean
        keywords = ai_ask(
            f"استخرج 4 إلى 6 كلمات مفتاحية للبحث في جوجل من الطلب التالي (الكلمات فقط بدون شرح):\n{clean[:500]}",
            mode="agent_fast",
            max_tokens=40,
        )
        if not keywords or "عذراً" in keywords or len(keywords) > 100:
            return " ".join(clean.split()[:6])
        return keywords.strip().replace('"', "")

    # تحديد ما إذا كان الطلب يحتاج إلى بحث إضافي.
    def _needs_market_research(self, text: str, intent: str) -> bool:
        if len(text) > 450 and intent != "research":
            return False
        if intent == "research":
            return True
        low = text.lower()
        return len(low) > 25 and any(k in low for k in MARKET_RESEARCH_TRIGGERS)

    # بناء خطة تنفيذ استناداً إلى الهدف ونتائج البحث المتاحة.
    def build_execution_plan(self, goal: str, intent: str, research_brief: str = "") -> str:
        sys_prompt = (
            "أنت المنسق التنفيذي الأعلى (Chief Planner) في منظومة Albaraa-AI-OS. "
            "حلل الهدف وبيانات البحث، وضع خطة عمل تنفيذية من 3 إلى 4 خطوات دقيقة ومحددة تواكب متطلبات السوق السعودي دون أي مقدمات."
        )
        body = f"النية: {intent}\nالهدف: {goal}"
        if research_brief:
            body += f"\n\nمخرجات الوكيل الباحث:\n{self._compress_context(research_brief, 1400)}"
        return ai_ask(body, sys_prompt, temperature=0.2, mode="agent_fast", max_tokens=650)

    # ==================== ٤. تحديد المخرجات وإنشاء الملفات ====================
    def _auto_produce_deliverables(self, cid: str, requirements: str, plan_or_answer: str) -> list[str]:
        judge_prompt = (
            "حلل المتطلبات التالية وحدد جميع الملفات أو الأنظمة الملموسة المطلوب تسليمها في المشروع.\n"
            "اختر من القائمة فقط: word, excel, pptx, pdf, dashboard\n"
            'أرجع JSON فقط بهذا الشكل: {"deliverables": ["word", ...], "topic": "عنوان المشروع المختصر"}\n\n'
            f"المتطلبات:\n{self._compress_context(requirements, 1800)}"
        )
        decision = ai_ask_json(judge_prompt, "أنت مدير مشاريع تقني تحدد مخرجات التسليم بدقة.", mode="agent_fast")
        items = decision.get("deliverables") if isinstance(decision, dict) else []
        if not isinstance(decision, dict):
            return []
        topic = str(decision.get("topic") or requirements[:60]).strip()
        if not isinstance(items, list) or not items:
            return []

        rich_task = f"{topic}\n\nالمتطلبات والتفاصيل المعتمدة:\n{self._compress_context(plan_or_answer, 4500)}"
        produced: list[str] = []
        builders = {
            "word": ("مستند Word", lambda: make_word(cid, rich_task)),
            "pdf": ("تقرير PDF", lambda: make_pdf_report(cid, rich_task)),
            "excel": ("ملف Excel", lambda: make_excel(cid, rich_task)),
            "pptx": ("عرض PowerPoint", lambda: make_pptx(cid, rich_task)),
            "dashboard": ("لوحة قيادة حية", lambda: make_live_powerbi(cid, rich_task)),
        }
        for key in dict.fromkeys(str(x).lower().strip() for x in items):
            if key in builders:
                label, fn = builders[key]
                try:
                    result = fn()
                    # الدوال القديمة لا تعيد حالة التسليم؛ لا نعدّها تسليماً مؤكداً.
                    if result is not False:
                        produced.append(label)
                except Exception as exc:
                    LOG.warning("تعذر تنفيذ مخرج %s: %s", key, type(exc).__name__)
        return produced

    # ==================== ٥. تنسيق الوكلاء ومراجعة الإجابات ====================
    def _run_collaborative_pipeline(self, normalized: str, intent: str, chosen_agent: str, memory_ctx: str) -> tuple[str, list[str]]:
        active_agents: list[str] = []
        compact_mem = self._compress_context(memory_ctx, 1600)
        research_findings = ""
        # الاستعانة بالباحث عند الحاجة إلى معلومات إضافية.

        if self._needs_market_research(normalized, intent) or chosen_agent == "research":
            active_agents.append("ResearchAgent")
            short_query = self._extract_search_query(normalized)
            research_findings = self.researcher.deep_research(short_query)
            if intent == "research" and len(normalized) < 80 and not any(w in normalized for w in ("صمم", "ابني", "اكتب", "خطة", "دراسة", "كود")):
                return research_findings, active_agents
        # إعداد خطة للطلبات المركبة أو المدعومة بنتائج البحث.

        plan = ""
        if len(normalized) > 60 or research_findings:
            active_agents.append("PlannerAgent")
            plan = self.build_execution_plan(normalized, intent, research_findings)
        # توجيه مهام البرمجة إلى وكيل البناء.

        if chosen_agent == "code" or intent == "code":
            active_agents.append("BuilderAgent")
            combined_ctx = "\n\n".join(
                p for p in (
                    compact_mem,
                    f"معطيات البحث:\n{self._compress_context(research_findings, 1500)}" if research_findings else "",
                    f"خطة التنفيذ:\n{plan}" if plan else "",
                ) if p
            )
            raw_answer = self.builder.build_solution(normalized, context=combined_ctx)
        else:
            active_agents.append("ExecutiveAgent")
            sys_prompt = (
                "أنت العقل المدبر ومساعد الأعمال والبحث والتقنية في منظومة Albaraa-AI-OS. "
                "تعمل ضمن فريق وكلاء متعاونين لتقديم مخرجات احترافية جاهزة للسوق السعودي (متوافقة مع الأنظمة المحلية، الأسعار بالريال السعودي، وجداول وأمثلة عملية قابلة للتطبيق فوراً). "
                "إذا طلب المستخدم تنفيذ شيء نوقش سابقاً (مثل 'أنشئها الآن' أو 'نفذها')، فاعتمد على سياق المحادثات السابقة ونفذه فوراً دون طلب تفاصيل إضافية."
            )
            sections = [f"الطلب الأساسي:\n{normalized}"]
            if plan:
                sections.append(f"خطة التنفيذ المعتمدة:\n{plan}")
            if research_findings:
                sections.append(f"بيانات وحقائق الوكيل الباحث:\n{self._compress_context(research_findings, 1800)}")
            if compact_mem:
                sections.append(f"القواعد الدائمة وسياق المحادثات السابقة:\n{compact_mem}")

            raw_answer = ai_ask("\n\n".join(sections), sys_prompt, temperature=0.35, mode="agent_deep", max_tokens=3000)

        if not isinstance(raw_answer, str) or not raw_answer.strip():
            raise RuntimeError("لم يرجع الوكيل محتوى صالحاً")
        # مراجعة الإجابات الطويلة مع الاحتفاظ بالمخرج الأصلي عند تعذر المراجعة.
        if intent != "code" and len(raw_answer) > 750 and "⚠️" not in raw_answer and "عذراً" not in raw_answer:
            active_agents.append("QualityReviewerAgent")
            try:
                reviewed = self.reviewer.review_and_refine(normalized, raw_answer)
                if isinstance(reviewed, str) and reviewed.strip() and "عذراً" not in reviewed and "⚠️" not in reviewed:
                    raw_answer = reviewed
            except Exception as exc:
                LOG.warning("تعذرت مراجعة الجودة: %s", type(exc).__name__)

        return raw_answer, active_agents

    # ==================== ٦. أوامر التخصيص والتطوير الذاتي ====================
    def _handle_meta_commands(self, cid: str, raw_msg: str, session: dict, t0: float) -> str | None:
        """معالجة أوامر التخصيص والحوكمة الذاتية: (قاعدة:)، (ملاحظة:)، (تعديل:)، (اقترح تطوير)"""
        clean_msg = raw_msg.strip()

        # 1. حفظ قاعدة أو ملاحظة دائمة
        if re.match(r"^[\(\[]?(قاعدة|ملاحظة)\s*[:：]", clean_msg):
            if session.get("role") not in ("admin", "partner"):
                return self._abort(cid, t0, "RULE_DENIED", {}, "حفظ القواعد العامة متاح للمسؤول والشريك فقط.")
            cleaned = clean_msg.strip("()[]")
            saved = save_permanent_rule(cleaned, role=session["role"])
            elapsed = time.monotonic() - t0
            MONITOR.record_end("chief_orchestrator", elapsed, success=saved)
            return "✅ تم حفظ القاعدة في الذاكرة الدائمة وسيتم الالتزام بها في جميع المخرجات القادمة." if saved else "⚠️ تعذّر حفظ القاعدة، تأكد من كتابة نص واضح بعد النقطتين."

        # 2. اقتراح تطوير وفحص ذاتي للنظام
        if "اقترح تطوير" in clean_msg:
            ctx = get_context(session["tenant_id"], "تطوير وتحسين الأداء")
            diag_prompt = (
                "بصفتك مهندس النظم في Albaraa-AI-OS، قدّم 4 مقترحات تطوير عملية ومحددة لرفع كفاءة الوكلاء والسرعة وجودة المخرجات بناءً على سجل النظام:\n"
                f"{self._compress_context(ctx, 1500)}"
            )
            suggestions = ai_ask(diag_prompt, "أنت خبير هندسة نظم ذكاء اصطناعي.", temperature=0.3, mode="agent_fast", max_tokens=900)
            elapsed = time.monotonic() - t0
            MONITOR.record_end("chief_orchestrator", elapsed, success=True)
            return f"🛠️ *مقترحات التطوير الذاتي لمنظومة Albaraa-AI-OS:*\n\n{suggestions}"

        return None

    # ==================== ٧. استقبال الطلب وتنفيذه ====================
    def execute(
        self,
        cid: str,
        raw_msg: str,
        role: str = "admin",
        sname: str = "User",
        notify_whatsapp: bool = True,
    ) -> str:
        t0 = time.monotonic()
        MONITOR.record_start("chief_orchestrator")

        try:
            # التحقق من صحة الطلب وصلاحية الجلسة قبل التنفيذ.
            if not isinstance(raw_msg, str) or not raw_msg.strip():
                MONITOR.record_end("chief_orchestrator", time.monotonic() - t0, success=False)
                return "اكتب طلبك أولاً."
            session = IAM_GATEWAY.resolve_session(cid, requested_role=role)
            if not session.get("authorized"):
                return self._abort(cid, t0, "ACCESS_DENIED", {"role": role}, "عذراً، لا تملك صلاحية الوصول إلى هذه الوحدة.")

            # نشر حدث الاستقبال وفحص محاولات التلاعب بالتعليمات.
            BUS.publish("task.received", {"cid": session["tenant_id"]})
            sec = inspect_prompt_injection(raw_msg, cid)
            if not sec.get("is_safe", True):
                return self._abort(cid, t0, "SECURITY_BLOCK", {"rule": sec.get("matched_rule")}, "تم حظر هذا الطلب لمخالفته ضوابط الأمن السيبراني والحوكمة.")

            # تنفيذ أوامر التخصيص الدائمة والتطوير الذاتي قبل المعالجة
            meta_reply = self._handle_meta_commands(cid, raw_msg, session, t0)
            if meta_reply is not None:
                return meta_reply

            # استجابة فورية لطلب السيرة الذاتية للبراء (بدون إخفاء بياناته بـ PII_MASKER)
            pred_preview = INTENT_CLASSIFIER.predict(raw_msg)
            if pred_preview.get("intent") == "profile_cv" and any(
                k in raw_msg.lower() for k in ("سيرة", "سيره", "الذاتية", "الذاتيه", "cv")
            ):
                if session.get("role") != "admin":
                    return self._abort(cid, t0, "CV_DENIED", {}, "السيرة الذاتية الخاصة متاحة للمسؤول فقط.")
                cv_reply = self._handle_cv_request(cid, raw_msg, notify_whatsapp=notify_whatsapp)
                elapsed = time.monotonic() - t0
                MONITOR.record_end("chief_orchestrator", elapsed, success=True)
                AUDIT_LEDGER.append(cid, "CV_SERVED", {"intent": "profile_cv"})
                return cv_reply

            # معالجة أمر التعديل الفوري على آخر مخرج
            working_msg = raw_msg.strip()
            if re.match(r"^[\(\[]?تعديل\s*[:：]", working_msg):
                edit_note = re.sub(r"^[\(\[]?تعديل\s*[:：]\s*", "", working_msg).rstrip(")]").strip()
                last_out = get_last_output(cid)
                if last_out:
                    working_msg = (
                        f"قم بتعديل المخرج السابق بناءً على الملاحظة التالية بدقة وأعد إنتاجه بالكامل:\n"
                        f"الملاحظة: {edit_note}\n"
                        f"الطلب الأصلي: {last_out.get('prompt', '')}\n"
                        f"المحتوى السابق:\n{self._compress_context(last_out.get('content', ''), 3000)}"
                    )
            # إخفاء البيانات الحساسة وتوحيد صياغة الطلب.

            masked_msg, pii_map = PII_MASKER.mask(working_msg)
            normalized = normalize_arabic_dialect(masked_msg)
            low_norm = normalized.lower()
            if notify_whatsapp:
                # لا نعيد مفاتيح الوصول إلى الطلب المرسل لمحركات المستندات.
                doc_mapping = {k: v for k, v in pii_map.items() if not k.startswith("[REDACTED_API_KEY_")}
                full_task = self._enrich_doc_prompt(session["tenant_id"], PII_MASKER.unmask(normalized, doc_mapping))
                # مسار إنشاء لوحات التحكم التفاعلية.

                if any(k in low_norm for k in ("لوحة تحكم", "لوحة بيانات", "لوحه تحكم", "داشبورد", "dashboard", "باور بي اي", "power bi")):
                    make_live_powerbi(cid, full_task)
                    elapsed = time.monotonic() - t0
                    save_last_output(cid, "dashboard", masked_msg, "لوحة قيادة Power BI حية")
                    save_memory(session["tenant_id"], session["role"], sname, masked_msg, "تم إنشاء لوحة التحكم التفاعلية الحية.")
                    log_kpi(session["role"], "orchestrator:live_dashboard", elapsed, "dashboard")
                    MONITOR.record_end("chief_orchestrator", elapsed, success=True)
                    return "تم تشغيل مولد لوحة التحكم؛ تحقق من وصول الرابط."
                # مسار عرض المناقشة الأكاديمية المخصص.
                
                if any(k in low_norm for k in ("عرض المناقشة", "مناقشة 3d", "عرض سينمائي", "عرض 3d", "حقيبة المناقشة")):
                    from intelligence.presentation_agent import deliver_defense_package
                    deliver_defense_package(cid)
                    elapsed = time.monotonic() - t0
                    save_last_output(cid, "pptx", masked_msg, "العرض التقديمي السينمائي 3D للمناقشة")
                    save_memory(session["tenant_id"], session["role"], sname, masked_msg, "تم توليد وإرسال العرض التقديمي السينمائي 3D للمناقشة (30 دقيقة).")
                    log_kpi(session["role"], "orchestrator:defense_3d_deck", elapsed, "pptx")
                    MONITOR.record_end("chief_orchestrator", elapsed, success=True)
                    return "🎬 تم توليد العرض التقديمي السينمائي 3D للمناقشة وإرساله بنجاح."
                # مسار إنشاء العروض التقديمية العامة.

                if any(k in low_norm for k in ("عرض تقديمي", "عرض بوربوينت", "بوربوينت", "pptx", "شرائح عرض")):
                    make_pptx(cid, full_task)
                    elapsed = time.monotonic() - t0
                    save_last_output(cid, "pptx", masked_msg, "عرض تقديمي PowerPoint")
                    save_memory(session["tenant_id"], session["role"], sname, masked_msg, "تم تصميم العرض التقديمي الاحترافي وإرساله.")
                    log_kpi(session["role"], "orchestrator:pptx_deck", elapsed, "pptx")
                    MONITOR.record_end("chief_orchestrator", elapsed, success=True)
                    return "تم تشغيل مولد العرض التقديمي؛ تحقق من وصول الملف."
                # مسار إنشاء جداول البيانات.

                if any(k in low_norm for k in ("ملف اكسل", "ملف إكسل", "جدول اكسل", "لوحة إكسل", "لوحة اكسل", "excel", "xlsx")):
                    make_excel(cid, full_task)
                    elapsed = time.monotonic() - t0
                    save_last_output(cid, "excel", masked_msg, "ملف لوحة قيادة Excel")
                    save_memory(session["tenant_id"], session["role"], sname, masked_msg, "تم إعداد ملف Excel ولوحة المؤشرات وإرساله.")
                    log_kpi(session["role"], "orchestrator:excel_sheet", elapsed, "excel")
                    MONITOR.record_end("chief_orchestrator", elapsed, success=True)
                    return "تم تشغيل مولد Excel؛ تحقق من وصول الملف."
                # مسار إنشاء التقارير بصيغة المستند المحمول.

                if any(k in low_norm for k in ("تقرير pdf", "ملف pdf", "pdf رسمي")):
                    make_pdf_report(cid, full_task)
                    elapsed = time.monotonic() - t0
                    save_last_output(cid, "pdf", masked_msg, "تقرير PDF رسمي")
                    save_memory(session["tenant_id"], session["role"], sname, masked_msg, "تم إصدار تقرير PDF الرسمي وإرساله.")
                    log_kpi(session["role"], "orchestrator:pdf_report", elapsed, "pdf")
                    MONITOR.record_end("chief_orchestrator", elapsed, success=True)
                    return "تم تشغيل مولد PDF؛ تحقق من وصول الملف."

                if any(k in low_norm for k in ("ملف وورد", "وثيقة وورد", "تقرير وورد", "word", "بحث تدريب", "بحث بديل", "بحث تخرج", "مشروع تخرج", "بحث علمي", "دراسة أكاديمية", "40 صفحة")):
                    # لا نصحح أرقام الطلب قبل تسليمه لمحرك البحث.
                    make_word(cid, full_task)
                    elapsed = time.monotonic() - t0
                    save_last_output(cid, "word", masked_msg, "مستند Word / بحث أكاديمي")
                    save_memory(session["tenant_id"], session["role"], sname, masked_msg, "تم تشغيل مولد Word؛ التسليم غير متحقق.")
                    log_kpi(session["role"], "orchestrator:word_doc", elapsed, "word")
                    MONITOR.record_end("chief_orchestrator", elapsed, success=True)
                    return "تم تشغيل مولد Word؛ تحقق من وصول الملف ومراجعته قبل الاعتماد."
            # تصنيف النية واختيار الوكيل المناسب وتسجيل الحالات الشاذة.

            ml_pred = INTENT_CLASSIFIER.predict(normalized)
            intent = ml_pred.get("intent", "general")
            if ml_pred.get("is_anomaly"):
                AUDIT_LEDGER.append(cid, "ANOMALY_DETECTED", {"score": ml_pred.get("anomaly_score")})

            candidates = [intent] + [c for c in ("research", "code", "general") if c != intent] if intent in ("research", "code", "general") else ["general", "research", "code"]
            chosen_agent = RL_ROUTER.select_agent(intent, candidates)
            memory_ctx = get_context(session["tenant_id"], normalized)

            raw_answer, active_agents = self._run_collaborative_pipeline(normalized, intent, chosen_agent, memory_ctx)
            # تحسين الصياغة وتطبيق الحوكمة وإعادة البيانات المخفية.

            styled = raw_answer if intent == "code" else polish_human_style(raw_answer)
            governed = apply_saudi_governance(normalized, styled)
            final_answer = PII_MASKER.unmask(governed, pii_map)

            elapsed = time.monotonic() - t0
            reward = 1.0 if "⚠️" not in final_answer and "عذراً" not in final_answer and len(final_answer) > 40 else 0.2
            RL_ROUTER.update_reward(intent, chosen_agent, reward)
            # تسجيل المخرجات ومؤشرات الأداء وتحديث الذاكرة.

            agents_chain = " → ".join(active_agents) if active_agents else chosen_agent
            masked_reply, _ = PII_MASKER.mask(final_answer)
            save_last_output(cid, intent, masked_msg, masked_reply)
            save_memory(session["tenant_id"], session["role"], sname, masked_msg, masked_reply)
            log_kpi(session["role"], f"agents:{agents_chain}", elapsed, intent)
            AUDIT_LEDGER.append(session["tenant_id"], "AGENTS_COMPLETED", {"chain": agents_chain, "sec": round(elapsed, 2)})
            MONITOR.record_end("chief_orchestrator", elapsed, success=True)
            BUS.publish("task.completed", {"cid": session["tenant_id"], "agents": active_agents, "elapsed": round(elapsed, 2)})

            # إرسال الرد وتشغيل مولدات الملفات المطلوبة عند تفعيل الإرسال.
            if notify_whatsapp:
                send_msg(cid, final_answer)
                built_files = self._auto_produce_deliverables(cid, normalized, final_answer)
                if built_files:
                    send_msg(cid, f"📦 *تم تشغيل مولدات المخرجات التالية؛ تحقق من وصول الملفات:* {' + '.join(built_files)}")
            return final_answer

        # تسجيل فشل المهمة دون إظهار تفاصيل الاستثناء الحساسة.
        except Exception as exc:
            MONITOR.record_end("chief_orchestrator", time.monotonic() - t0, success=False)
            AUDIT_LEDGER.append(cid, "TASK_FAILED", {"error_type": type(exc).__name__})
            raise


# ==================== ٨. نقطة الدخول العامة للنظام ====================
ORCHESTRATOR = ChiefOrchestrator()


def run_task(cid: str, raw_msg: str, role: str = "admin", sname: str = "User", notify_whatsapp: bool = True) -> str:
    return ORCHESTRATOR.execute(cid, raw_msg, role=role, sname=sname, notify_whatsapp=notify_whatsapp)
