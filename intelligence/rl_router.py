# -*- coding: utf-8 -*-
"""توجيه الوكلاء باستخدام خوارزمية الحد الأعلى للثقة (UCB).

يتعلم المحرك من المكافآت التي يرسلها المنسق المركزي، ولا يختار مزود
النموذج مباشرة. الإحصاءات محلية لعملية التشغيل وليست تخزيناً دائماً.
"""

import math
import threading
from collections import defaultdict
from typing import Any


class ReinforcementLearningRouter:
    # ==================== ١. القيم الأولية وضوابط التوجيه ====================
    DEFAULT_PRIORS: dict[str, dict[str, float]] = {
        "code": {"code": 0.92, "general": 0.45, "research": 0.25},
        "research": {"research": 0.92, "general": 0.50, "code": 0.20},
        "general": {"general": 0.88, "research": 0.55, "code": 0.35},
    }

    # هذه القيود تعكس مسارات المنسق الحالي؛ لا نحول طلباً عاماً إلى بناء كود.
    # المنسق ينفذ البحث عند نية البحث والبرمجة عند نية البرمجة حتى مع الوكيل العام.
    _COMPATIBLE = {
        "code": ("code", "general"),
        "research": ("research", "general"),
        "general": ("general",),
        "office": ("general",),
        "profile_cv": ("general",),
        "voice": ("general",),
        "robotics": ("general",),
    }

    # ==================== ٢. تهيئة المحرك والإحصاءات ====================
    def __init__(self, exploration_c: float = 0.65) -> None:
        # منع معاملات الاستكشاف غير الصالحة من إفساد درجات الاختيار.
        self.c = float(exploration_c)
        if not math.isfinite(self.c) or self.c < 0:
            raise ValueError("معامل الاستكشاف يجب أن يكون عدداً محدوداً وغير سالب")
        self._q_values: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        self._counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        self._total_pulls: dict[str, int] = defaultdict(int)
        self._lock = threading.Lock()
        self._seed_priors()

    def _seed_priors(self) -> None:
        # القيم الأولية افتراضات وليست نتائج قياس فعلية؛ لا نكرر احتسابها.
        with self._lock:
            for state, agents in self.DEFAULT_PRIORS.items():
                for agent, score in agents.items():
                    if agent not in self._counts[state]:
                        self._q_values[state][agent] = score
                        self._counts[state][agent] = 2
                        self._total_pulls[state] += 2

    # ==================== ٣. تجهيز النية والوكلاء المتاحين ====================
    @staticmethod
    def _state_key(state_intent: str) -> str:
        # توحيد النوايا المعروفة دون تعديل نص الطلب أو تخزينه.
        if not isinstance(state_intent, str):
            return "general"
        return state_intent.strip().lower() or "general"

    def _eligible_candidates(self, state: str, candidates: list[str]) -> list[str]:
        # استبعاد الأسماء الفارغة والتكرار مع المحافظة على ترتيب المرشحين.
        unique = list(dict.fromkeys(a.strip() for a in candidates if isinstance(a, str) and a.strip()))
        if not unique:
            return []
        compatible = self._COMPATIBLE.get(state, ("general",))
        # المحافظة على الوكلاء المخصصين الذين يضيفهم المستدعي مستقبلاً.
        standard = {"general", "research", "code"}
        eligible = [a for a in unique if a in compatible or a not in standard]
        # إذا لم يرسل المستدعي بديلاً متوافقاً، نلتزم بالمرشحين المتاحين فقط.
        return eligible or unique

    # ==================== ٤. اختيار الوكيل بخوارزمية الثقة ====================
    def select_agent(self, state_intent: str, candidates: list[str]) -> str:
        state = self._state_key(state_intent)
        eligible = self._eligible_candidates(state, candidates or [])
        if not eligible:
            return "general"
        with self._lock:
            # حساب الاستكشاف من المرشحين المتاحين فقط، دون تغيير الإحصاءات بالقراءة.
            counts = self._counts.get(state, {})
            values = self._q_values.get(state, {})
            total = max(sum(counts.get(a, 0) for a in eligible), 1)
            best_agent = eligible[0]
            best_ucb = -math.inf
            for agent in eligible:
                n = counts.get(agent, 0)
                q = values.get(agent, 0.5) if n > 0 else 0.5
                # تجربة الوكيل الجديد عند تفعيل الاستكشاف؛ لا نجبر التجربة عند تعطيله.
                if n == 0 and self.c > 0:
                    ucb = math.inf
                else:
                    bonus = self.c * math.sqrt(math.log1p(total) / max(n, 1))
                    ucb = q + bonus
                # عند تساوي الدرجات نحافظ على ترتيب المستدعي.
                if ucb > best_ucb:
                    best_ucb = ucb
                    best_agent = agent
            return best_agent

    # ==================== ٥. التعلم من نتيجة التنفيذ ====================
    def update_reward(self, state_intent: str, agent: str, reward: float) -> None:
        state = self._state_key(state_intent)
        if not isinstance(agent, str) or not agent.strip():
            raise ValueError("اسم الوكيل غير صالح")
        agent = agent.strip()
        score = float(reward)
        # المكافأة في المنسق الحالي بين صفر وواحد؛ نرفض القيم غير الصالحة قبل التحديث.
        if not math.isfinite(score) or not 0.0 <= score <= 1.0:
            raise ValueError("المكافأة يجب أن تكون عدداً بين صفر وواحد")
        with self._lock:
            n = self._counts[state][agent] + 1
            old_q = self._q_values[state][agent]
            # تحديث المتوسط التراكمي داخل قفل واحد لحماية الطلبات المتزامنة.
            self._q_values[state][agent] = old_q + (score - old_q) / n
            self._counts[state][agent] = n
            self._total_pulls[state] += 1

    # ==================== ٦. التقارير والتشخيص ====================
    def policy_snapshot(self) -> dict[str, Any]:
        # المحافظة على شكل التقرير الأصلي الذي تعتمد عليه واجهة النظام.
        with self._lock:
            return {
                state: {ag: round(val, 3) for ag, val in agents.items()}
                for state, agents in self._q_values.items()
            }

    def diagnostics_snapshot(self) -> dict[str, Any]:
        # فصل عدد المكافآت الفعلية عن العينات الافتراضية المستخدمة عند التهيئة.
        with self._lock:
            states = {}
            for state, agents in self._counts.items():
                states[state] = {}
                for agent, count in agents.items():
                    prior_count = 2 if agent in self.DEFAULT_PRIORS.get(state, {}) else 0
                    states[state][agent] = {
                        "score": round(self._q_values[state][agent], 3),
                        "prior_samples": prior_count,
                        "observed_rewards": max(0, count - prior_count),
                    }
            return {"algorithm": "UCB", "exploration_c": self.c, "states": states}


# نسخة مشتركة داخل عملية التشغيل الحالية، كما في بنية النظام الأصلية.
RL_ROUTER = ReinforcementLearningRouter()
