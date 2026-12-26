# -*- coding: utf-8 -*-
import hashlib
import hmac
import os
import re
from typing import Any


# ==================== ١. بوابة الهوية والصلاحيات ====================
class IAMGateway:
    ROLE_PERMISSIONS: dict[str, set[str]] = {
        "admin": {"read", "write", "execute", "spawn_agent", "export", "audit"},
        "partner": {"read", "write", "execute", "export"},
        "trainee": {"read", "execute"},
        "guest": {"read"},
    }

    def __init__(self) -> None:
        # قراءة إعدادات الهوية من البيئة دون تخزين أسرار ثابتة داخل الكود.
        self.admin_phone = self._normalize_phone(os.environ.get("ADMIN_PHONE", ""))
        self.partner_phone = self._normalize_phone(os.environ.get("AHMED_PHONE", ""))
        self.allowed_group = os.environ.get("ALLOWED_GROUP", "").strip()
        self.admin_secret = os.environ.get("ADMIN_SECRET", "").strip()
        self.owner_lid = os.environ.get("WA_OWNER_LID", "").strip()
        self.partner_lid = os.environ.get("WA_PARTNER_LID", "").strip()

    # ==================== ٢. توحيد الهوية والتحقق منها ====================
    @staticmethod
    def _normalize_phone(value: str) -> str:
        # قبول الصيغ الهاتفية المعروفة فقط، دون استخراج أرقام من معرفات عشوائية.
        if not isinstance(value, str):
            return ""
        value = value.strip()
        if value.endswith("@c.us"):
            value = value[:-5]
        if not re.fullmatch(r"\+?[0-9][0-9 ()-]*", value):
            return ""
        digits = re.sub(r"[^0-9]", "", value)
        if len(digits) == 10 and digits.startswith("05"):
            digits = "966" + digits[1:]
        elif digits.startswith("00966") and len(digits) == 14:
            digits = digits[2:]
        return digits if 7 <= len(digits) <= 15 else ""

    @staticmethod
    def _phones_match(phone_a: str, phone_b: str) -> bool:
        # المطابقة الكاملة بعد التوحيد؛ لا يكفي تطابق آخر تسعة أرقام.
        a = IAMGateway._normalize_phone(phone_a)
        b = IAMGateway._normalize_phone(phone_b)
        return bool(a and b and a == b)

    def _identity_role(self, identity: str) -> str:
        # معرف واتساب البديل مستقل عن رقم الهاتف ولا يُعامل كرقم اتصال.
        if identity.endswith("@lid"):
            if self.owner_lid and identity == self.owner_lid:
                return "admin"
            if self.partner_lid and identity == self.partner_lid:
                return "partner"
        elif self._phones_match(self.admin_phone, identity):
            return "admin"
        elif self._phones_match(self.partner_phone, identity):
            return "partner"
        return "guest"

    def _valid_token(self, token: str) -> bool:
        # مقارنة رمز المسؤول دون مقارنة نصية مباشرة أو تسجيل قيمته.
        return bool(self.admin_secret and isinstance(token, str) and token and
                    hmac.compare_digest(token.encode("utf-8"), self.admin_secret.encode("utf-8")))

    # ==================== ٣. معرفات الذاكرة والمستأجرين ====================
    def _tenant_hash(self, raw_id: str) -> str:
        # الحفاظ على معرفات المحادثات الهاتفية القديمة لتجنب فقدان الوصول للذاكرة.
        if raw_id.endswith("@c.us") and re.fullmatch(r"[0-9]+@c\.us", raw_id):
            clean = raw_id[:-5]
        else:
            # المعرفات غير الهاتفية تُحفظ كاملة قبل التجزئة لمنع خلطها بالأرقام.
            clean = raw_id
        return "tenant_" + hashlib.sha256(clean.encode("utf-8")).hexdigest()[:12]

    # ==================== ٤. تحديد الجلسة والصلاحيات ====================
    def resolve_session(
        self, cid: str, requested_role: str = "trainee", sender: str = "", token: str = ""
    ) -> dict[str, Any]:
        cid = cid.strip() if isinstance(cid, str) else ""
        sender = sender.strip() if isinstance(sender, str) else ""
        role, auth = "guest", False
        tenant_id = self._tenant_hash(cid)

        if re.fullmatch(r"[0-9]+@(?:c\.us|lid)", cid):
            # لا يُرفع الدور في المحادثة الخاصة بمجرد طلب صلاحية المسؤول.
            role = self._identity_role(cid)
            auth = role != "guest"
            if sender and self._identity_role(sender) != role:
                role, auth = "guest", False
        elif re.fullmatch(r"[0-9-]+@g\.us", cid):
            # المجموعة المعتمدة فقط؛ لا يُقبل التطابق الجزئي للمعرف.
            if self.allowed_group and cid == self.allowed_group:
                if sender:
                    role = self._identity_role(sender)
                    auth = role != "guest"
                elif requested_role in ("admin", "partner"):
                    # توافق مؤقت مع المنسق الحالي الذي لا يمرر هوية المرسل.
                    # يجب أن يسبق هذا المسار تحقق بوابة واتساب؛ لا نمنح دور المسؤول هنا.
                    role, auth = "partner", True
                if auth:
                    tenant_id = "tenant_shared_ops"
        elif cid == "web_cli_admin" and requested_role == "admin":
            # مسار المحاكاة المحلي الحالي؛ لا يجوز عرضه كواجهة عامة.
            role, auth = "admin", True
        elif cid and "@" not in cid and self._valid_token(token):
            # الجلسات غير الهاتفية تحتاج رمز المسؤول الصالح.
            role = requested_role if isinstance(requested_role, str) and requested_role in self.ROLE_PERMISSIONS else "trainee"
            auth = True

        # الجلسة المرفوضة لا تحمل أي صلاحيات قابلة للتنفيذ.
        return {
            "authorized": auth,
            "role": role,
            "tenant_id": tenant_id,
            "permissions": sorted(self.ROLE_PERMISSIONS[role]) if auth else [],
        }

    # ==================== ٥. فحص صلاحية الإجراء ====================
    def check_permission(self, role: str, action: str) -> bool:
        if not isinstance(role, str) or not isinstance(action, str):
            return False
        return action in self.ROLE_PERMISSIONS.get(role, set())


# ==================== ٦. نقطة الربط مع المنسق المركزي ====================
IAM_GATEWAY = IAMGateway()
