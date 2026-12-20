import math
import re
import threading
from collections import Counter
from typing import Any


class MLIntentAndAnomalyEngine:
    TRAINING_CORPUS: dict[str, list[str]] = {
        "profile_cv": [
            "سيره", "سيرة", "الذاتيه", "الذاتية", "cv", "resume", "البراء",
            "مؤهلات", "خبرات", "مهارات", "شعار", "شعارات", "هويه", "الهوية",
        ],
        "research": [
            "ابحث", "بحث", "معلومات", "مصادر", "مراجع", "تحليل", "مقارنه", "تقرير",
            "دراسه", "احصائيات", "اخبار", "تاريخ", "شرح", "فسر", "تخرج", "تعاوني",
            "فصل", "مبحث", "ملحق", "apa", "منهجيه",
        ],
        "code": [
            "برمج", "كود", "بايثون", "python", "sql", "api", "خطا", "bug", "داله",
            "خوارزميه", "قاعده بيانات", "سكريبت", "تطبيق", "موقع", "github", "html",
            "docker", "supabase", "render",
        ],
        "office": [
            "وورد", "word", "docx", "pdf", "اكسل", "excel", "بوربوينت", "pptx",
            "باور بي", "power bi", "dax", "لوحه قياده", "مؤشرات", "kpi",
            "رسم بياني", "عرض تقديمي", "فهرس", "جدول", "تنسيق",
        ],
        "voice": [
            "صوت", "بصمه صوتيه", "اقرا بصوت", "تسجيل صوتي", "نطق", "تحدث",
        ],
        "robotics": [
            "روبوت", "درون", "طائره", "حساس", "امر تحكم", "telemetry", "مسار", "حركه",
        ],
    }

    def __init__(self) -> None:
        self._lengths = [25, 40, 60, 80, 120, 180, 250]
        self._normalized_corpus: dict[str, list[str]] = {
            intent: [self._normalize_arabic(w) for w in words]
            for intent, words in self.TRAINING_CORPUS.items()
        }
        self._vocab = {w for words in self._normalized_corpus.values() for w in words}
        self._lock = threading.Lock()

    @staticmethod
    def _normalize_arabic(text: str) -> str:
        text = text.lower().strip()
        text = re.sub(r"[إأآا]", "ا", text)
        text = re.sub(r"ى", "ي", text)
        text = re.sub(r"ة", "ه", text)
        text = re.sub(r"[\u064B-\u065F]", "", text)  # إزالة التشكيل
        return text

    @classmethod
    def _tokenize(cls, text: str) -> list[str]:
        normalized = cls._normalize_arabic(text)
        return re.findall(r"[\w\u0600-\u06FF]+", normalized)

    def _compute_z_score(self, length: int) -> float:
        with self._lock:
            mean = sum(self._lengths) / len(self._lengths)
            variance = sum((x - mean) ** 2 for x in self._lengths) / max(len(self._lengths), 1)
            std = max(math.sqrt(variance), 35.0)
            z = abs(length - mean) / std
            if 5 <= length <= 2500:
                self._lengths.append(length)
                if len(self._lengths) > 200:
                    self._lengths.pop(0)
            return round(z, 2)

    def predict(self, text: str) -> dict[str, Any]:
        if not text or not text.strip():
            return {
                "intent": "general",
                "confidence": 0.50,
                "is_anomaly": False,
                "anomaly_score": 0.0,
            }

        normalized_full = self._normalize_arabic(text)
        tokens = self._tokenize(text)
        token_counts = Counter(tokens)
        v_size = max(len(self._vocab), 1)

        # أولوية مباشرة لطلب السيرة الذاتية للبراء
        if ("سيره" in normalized_full or "cv" in normalized_full) and (
            "البراء" in normalized_full or "الذاتيه" in normalized_full or "ميان" in normalized_full
        ):
            return {
                "intent": "profile_cv",
                "confidence": 0.99,
                "is_anomaly": False,
                "anomaly_score": self._compute_z_score(len(text)),
            }

        scores: dict[str, tuple[int, float]] = {}
        num_intents = len(self._normalized_corpus)

        for intent, keywords in self._normalized_corpus.items():
            kw_set = set(keywords)
            log_prob = math.log(1.0 / num_intents)
            hits = 0
            denom = len(keywords) + v_size

            for tok, cnt in token_counts.items():
                if tok in kw_set or any(k in tok for k in kw_set if len(k) > 3):
                    hits += cnt
                    log_prob += cnt * math.log(2.5 / denom)
                else:
                    log_prob += cnt * math.log(1.0 / denom)

            scores[intent] = (hits, log_prob)

        best_intent = "general"
        best_hits = 0
        best_log_prob = float("-inf")

        for intent, (hits, log_prob) in scores.items():
            if hits > best_hits or (hits == best_hits and hits > 0 and log_prob > best_log_prob):
                best_hits = hits
                best_log_prob = log_prob
                best_intent = intent

        z_score = self._compute_z_score(len(text))
        unique_ratio = len(set(text)) / max(len(text), 1)
        is_anomaly = (z_score > 6.5) or (len(text) > 40 and unique_ratio < 0.06)

        confidence = 0.55 if best_hits == 0 else round(min(0.60 + (best_hits * 0.12), 0.98), 2)

        return {
            "intent": best_intent,
            "confidence": confidence,
            "is_anomaly": is_anomaly,
            "anomaly_score": z_score,
        }


INTENT_CLASSIFIER = MLIntentAndAnomalyEngine()
