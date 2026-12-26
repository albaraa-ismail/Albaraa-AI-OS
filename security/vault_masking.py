# -*- coding: utf-8 -*-
import base64
import hashlib
import os
import re
from threading import RLock


# === 1. قبو الأسرار المؤقت والمفتاح المستقل ===
class EncryptedSecretVault:
    def __init__(self, master_seed: str = "") -> None:
        # لا نستخدم مفتاح قاعدة البيانات أو مفتاحاً افتراضياً ثابتاً للتشفير.
        seed = master_seed or os.environ.get("VAULT_MASTER_SEED", "")
        self._key_bytes = hashlib.sha256(seed.encode("utf-8")).digest() if seed else os.urandom(32)
        self._vault: dict[str, str] = {}
        self._lock = RLock()

    def _cipher(self):
        # الاستيراد عند الحاجة حتى تظل خدمة الإخفاء النصي متاحة إن غابت المكتبة.
        try:
            from cryptography.fernet import Fernet
        except ImportError as exc:
            raise RuntimeError("مكتبة تشفير القبو غير متاحة") from exc
        return Fernet(base64.urlsafe_b64encode(self._key_bytes))

    def _transform(self, raw: bytes) -> bytes:
        # تشفير موثق السلامة بدلاً من عملية XOR القابلة للعكس بالمفتاح المكرر.
        return self._cipher().encrypt(raw)

    # === 2. حفظ الأسرار واسترجاعها دون كشفها في السجلات ===
    def store_secret(self, name: str, plaintext: str) -> None:
        if not plaintext:
            return
        if not isinstance(name, str) or not name or not isinstance(plaintext, str):
            raise ValueError("اسم السر أو قيمته غير صالح")
        enc = self._transform(plaintext.encode("utf-8"))
        with self._lock:
            self._vault[name] = enc.decode("ascii")

    def retrieve_secret(self, name: str) -> str:
        with self._lock:
            token = self._vault.get(name)
        # متغيرات البيئة تبقى مصدر الإعدادات عند عدم وجود سر مخزن.
        if token is None:
            return os.environ.get(name, "").strip()
        try:
            return self._cipher().decrypt(token.encode("ascii")).decode("utf-8")
        except Exception:
            # لا نستبدل السر التالف بقيمة أخرى بصمت ولا نعرض تفاصيله.
            raise ValueError("تعذر التحقق من سلامة السر المخزن") from None


# === 3. أنماط البيانات الشخصية ومفاتيح الاتصال ===
class SensitiveDataMasker:
    # نحافظ على أسماء الأنماط السابقة لتوافق المنسق ومحرك القياس.
    # الأولوية للمفاتيح والبريد والحسابات قبل الأرقام العامة لتجنب التداخل.
    PATTERNS = [
        ("API_KEY", r"(?<![\w-])(?:sk-|gsk_|AIza|ghp_|github_pat_|xox[baprs]-)[A-Za-z0-9_\-]{16,}(?![\w-])"),
        ("API_KEY", r"(?<![\w-])eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+(?![\w-])"),
        ("EMAIL", r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![A-Za-z0-9_-])"),
        ("IBAN", r"(?<![\w])SA\d{2}(?:[ \t]?[A-Z0-9]){18,20}(?![\w])"),
        ("SA_PHONE", r"(?<![\d+])(?:\+?966|00966|0)[ \t-]?5(?:[ \t-]?\d){8}(?!\d)"),
        ("NATIONAL_ID", r"(?<!\d)[12]\d{9}(?!\d)"),
    ]
    _PLACEHOLDER = re.compile(r"\[REDACTED_[A-Z0-9_]+\]", re.IGNORECASE)
    _DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

    # === 4. إخفاء البيانات مع حفظ النص الأصلي وخريطة الاسترجاع ===
    def mask(self, text: str) -> tuple[str, dict[str, str]]:
        if not text:
            return text, {}
        mapping: dict[str, str] = {}
        reverse_map: dict[str, str] = {}
        # التطبيع لأغراض المطابقة فقط؛ لا نغير النص أو الأرقام الأصلية.
        normalized = text.translate(self._DIGITS)
        occupied = [(m.start(), m.end()) for m in self._PLACEHOLDER.finditer(text)]
        reserved = {m.group().upper() for m in self._PLACEHOLDER.finditer(text)}
        matches = []
        for label, pattern in self.PATTERNS:
            for match in re.finditer(pattern, normalized, flags=re.IGNORECASE):
                start, end = match.span()
                if any(start < right and end > left for left, right in occupied):
                    continue
                occupied.append((start, end))
                matches.append((start, end, label))
        # الاستبدال حسب موضع المطابقة، وليس كل ظهور جزئي للقيمة في النص.
        parts = []
        cursor = 0
        counter = 1
        for start, end, label in sorted(matches):
            original = text[start:end]
            placeholder = reverse_map.get(original)
            if placeholder is None:
                while True:
                    placeholder = f"[REDACTED_{label}_{counter}]"
                    counter += 1
                    if placeholder not in reserved:
                        break
                reserved.add(placeholder)
                mapping[placeholder] = original
                reverse_map[original] = placeholder
            parts.extend((text[cursor:start], placeholder))
            cursor = end
        parts.append(text[cursor:])
        return "".join(parts), mapping

    # === 5. استرجاع البيانات من خريطة الطلب نفسه فقط ===
    def unmask(self, text: str, mapping: dict[str, str]) -> str:
        if not text or not mapping:
            return text
        # استبدال مرة واحدة لمنع الاستبدال المتسلسل أو تفسير القيم كتعابير نمطية.
        lookup = {key.upper(): value for key, value in mapping.items()
                  if isinstance(key, str) and isinstance(value, str) and self._PLACEHOLDER.fullmatch(key)}
        return self._PLACEHOLDER.sub(lambda m: lookup.get(m.group().upper(), m.group()), text)


# === 6. الواجهات المشتركة مع بقية محركات النظام ===
SECRET_VAULT = EncryptedSecretVault()
PII_MASKER = SensitiveDataMasker()
