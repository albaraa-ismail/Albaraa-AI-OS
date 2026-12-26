# -*- coding: utf-8 -*-
import math
import re
import threading
import unicodedata
from collections import Counter
from typing import Any


# ============================================================
# 1. محرك تصنيف النوايا المحلي وقاموس الخدمات الأصلية
# ============================================================
class MLIntentAndAnomalyEngine:
    # التصنيف قائم على المفردات والأوزان الإحصائية، وليس نموذجاً مدرباً خارجياً.
    TRAINING_CORPUS: dict[str, list[str]] = {
        "profile_cv": [
            "سيره", "سيرة", "الذاتيه", "الذاتية", "cv", "resume", "البراء",
            "مؤهلات", "خبرات", "مهارات", "شعار", "شعارات", "هويه", "الهوية",
        ],
        "research": [
            "ابحث", "بحث", "معلومات", "مصادر", "مراجع", "تحليل", "مقارنه", "تقرير",
            "دراسه", "احصائيات", "اخبار", "تاريخ", "شرح", "فسر", "تخرج", "تعاوني",
            "فصل", "مبحث", "ملحق", "apa", "منهجيه", "بحث علمي", "مراجعة ادبيات", "دراسة حالة",
        ],
        "code": [
            "برمج", "كود", "بايثون", "python", "sql", "api", "خطا", "bug", "داله",
            "خوارزميه", "قاعده بيانات", "سكريبت", "تطبيق", "موقع", "github", "html",
            "docker", "supabase", "render", "تصحيح كود", "كود برمجي", "جافاسكريبت", "برمجة", "برمجية",
        ],
        "office": [
            "وورد", "word", "docx", "pdf", "اكسل", "excel", "بوربوينت", "pptx",
            "باور بي", "power bi", "dax", "لوحه قياده", "مؤشرات", "kpi",
            "رسم بياني", "عرض تقديمي", "فهرس", "جدول", "تنسيق", "باوربوينت", "powerpoint", "عرض مناقشة",
        ],
        "voice": [
            "صوت", "بصمه صوتيه", "اقرا بصوت", "تسجيل صوتي", "نطق", "تحدث", "رسالة صوتية", "تحويل النص الى صوت",
        ],
        "robotics": [
            "روبوت", "درون", "طائره", "حساس", "امر تحكم", "telemetry", "مسار", "حركه",
        ],
    }

    # ========================================================
    # 2. تهيئة القاموس والإحصاءات المشتركة
    # ========================================================
    MAX_ANALYSIS_CHARS = 100_000

    def __init__(self) -> None:
        self._lengths = [25, 40, 60, 80, 120, 180, 250]
        self._normalized_corpus: dict[str, list[str]] = {
            intent: list(dict.fromkeys(self._normalize_arabic(w) for w in words))
            for intent, words in self.TRAINING_CORPUS.items()
        }
        self._vocab = {w for words in self._normalized_corpus.values() for w in words}
        self._lock = threading.Lock()
        # تجهيز العبارات مرة واحدة لتقليل العمل المتكرر لكل رسالة.
        self._phrases = {
            intent: {tuple(self._tokenize(w)) for w in words if w.strip()}
            for intent, words in self._normalized_corpus.items()
        }
        self._phrase_index: dict[str, list[tuple[str, tuple[str, ...]]]] = {}
        for intent, phrases in self._phrases.items():
            for phrase in phrases:
                self._phrase_index.setdefault(phrase[0], []).append((intent, phrase))

    # ========================================================
    # 3. تطبيع العربية ومطابقة حدود الكلمات
    # ========================================================
    @staticmethod
    def _normalize_arabic(text: str) -> str:
        text = unicodedata.normalize("NFKC", text).casefold().strip()
        text = re.sub(r"[إأآٱ]", "ا", text)
        text = text.replace("ى", "ي").replace("ة", "ه").replace("ـ", "")
        return re.sub(r"[\u064B-\u065F\u0670]", "", text)

    @classmethod
    def _tokenize(cls, text: str) -> list[str]:
        return re.findall(r"[^\W_]+", cls._normalize_arabic(text))

    @staticmethod
    def _variants(token: str) -> set[str]:
        # إزالة بعض السوابق العربية فقط؛ لا نبحث عن جزء عشوائي داخل الكلمة.
        variants = {token}
        if re.fullmatch(r"[\u0621-\u064A]+", token):
            for prefix in ("وال", "بال", "فال", "كال", "لل", "ال", "و", "ف", "ب"):
                if token.startswith(prefix) and len(token) - len(prefix) >= 3:
                    variants.add(token[len(prefix):])
        return variants

    def _score_intents(self, tokens: list[str]) -> dict[str, float]:
        # العبارات المتجاورة أكثر دلالة من المفردات؛ تكرار الكلمة لا يرفع الثقة.
        variants = [self._variants(t) for t in tokens]
        hits: dict[str, set[tuple[str, ...]]] = {intent: set() for intent in self._phrases}
        for i, options in enumerate(variants):
            for first in options:
                for intent, phrase in self._phrase_index.get(first, ()):
                    if phrase not in hits[intent] and i + len(phrase) <= len(tokens):
                        if all(word in variants[i+j] for j, word in enumerate(phrase)):
                            hits[intent].add(phrase)
        return {
            intent: sum(1.0 if len(p) == 1 else 2.5 + 0.5 * (len(p)-2) for p in phrases)
            for intent, phrases in hits.items()
        }

    # ========================================================
    # 4. قياس طول الرسائل واكتشاف التكرار غير المعتاد
    # ========================================================
    def _compute_z_score(self, length: int) -> float:
        with self._lock:
            mean = sum(self._lengths) / len(self._lengths)
            variance = sum((x - mean) ** 2 for x in self._lengths) / len(self._lengths)
            std = max(math.sqrt(variance), 35.0)
            z = abs(length - mean) / std
            # لا نسمح للقيم المتطرفة بتغيير خط الأساس مباشرة.
            if 5 <= length <= 2500 and z <= 6.5:
                self._lengths.append(length)
                if len(self._lengths) > 200:
                    self._lengths.pop(0)
            return round(z, 2)

    @staticmethod
    def _is_repetitive(text: str, tokens: list[str]) -> bool:
        compact = re.sub(r"\s+", "", text)
        if len(compact) >= 40 and Counter(compact).most_common(1)[0][1] / len(compact) >= 0.85:
            return True
        return len(tokens) >= 20 and Counter(tokens).most_common(1)[0][1] / len(tokens) >= 0.85

    # ========================================================
    # 5. تصنيف الطلب وإرجاع الواجهة المتوافقة مع المنسق
    # ========================================================
    def predict(self, text: str) -> dict[str, Any]:
        if not isinstance(text, str) or not text.strip():
            return {"intent": "general", "confidence": 0.50,
                    "is_anomaly": False, "anomaly_score": 0.0}

        # الحد يخص التحليل المحلي فقط ولا يقتطع الطلب المرسل إلى بقية الوكلاء.
        sample = text[:self.MAX_ANALYSIS_CHARS]
        tokens = self._tokenize(sample)
        words = {v for t in set(tokens) for v in self._variants(t)}
        z_score = self._compute_z_score(len(text))
        # طول الطلب وحده ليس دليلاً على إساءة الاستخدام؛ الأبحاث قد تكون طويلة.
        is_anomaly = z_score > 6.5 or self._is_repetitive(sample, tokens)

        # المحافظة على أولوية طلب السيرة الذاتية الصريح دون تجاوز الصلاحيات.
        if words.intersection({"سيره", "cv", "resume"}) and words.intersection({"براء", "البراء", "ذاتيه", "الذاتيه", "ميان"}):
            return {"intent": "profile_cv", "confidence": 0.99,
                    "is_anomaly": is_anomaly, "anomaly_score": z_score}

        scores = self._score_intents(tokens)
        ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        best_intent, best_score = ranked[0]
        second_score = ranked[1][1] if len(ranked) > 1 else 0.0
        if best_score == 0:
            best_intent, confidence = "general", 0.55
        elif best_score == second_score:
            # عند تعادل الأدلة لا نفرض مساراً تخصصياً بلا قرينة.
            best_intent, confidence = "general", 0.50
        else:
            # درجة إرشادية تعتمد على الأدلة والفارق، وليست احتمالاً معايراً.
            confidence = round(min(0.98, 0.55 + 0.06 * min(best_score, 5) + 0.05 * min(best_score-second_score, 3)), 2)
        return {"intent": best_intent, "confidence": confidence,
                "is_anomaly": is_anomaly, "anomaly_score": z_score}


# ============================================================
# 6. النسخة المشتركة مع المنسق ومحرك الاختبارات
# ============================================================
INTENT_CLASSIFIER = MLIntentAndAnomalyEngine()
