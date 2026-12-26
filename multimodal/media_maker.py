# -*- coding: utf-8 -*-
# محرك الوسائط: الشعارات والصور والصوت والملصقات والعروض.
import asyncio
import base64
import os
import hashlib
import ipaddress
import socket
import tempfile
from urllib.parse import urlsplit
import re
import uuid
from io import BytesIO
from typing import Any

import edge_tts
import numpy as np
from ddgs import DDGS
from fake_useragent import UserAgent
from PIL import Image, ImageDraw, ImageFont

from core.config import FISH_KEY, MY_VOICE_ID, URLS
from core.core_ai import SESSION, sb, send_msg
from intelligence.memory_engine import get_system_assets
from multimodal.office_tools import make_pptx
from multimodal.pro_capabilities import send_file

# ١. إعدادات الوسائط وحدود الموارد
MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000
MAX_VOICE_CHARS = 12000
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

VOICE_TRIGGER_RE = re.compile(r"^(?:اقرأ بصوت (?:نسائي|بنت|امرأة|أنثوي)|اقرأ بصوت|بصمة صوتية)[:\s]*")
STICKER_TRIGGER_RE = re.compile(r"^(?:صمم ملصق|ملصق)[:\s]*")

BANNED_LOGO_PATTERNS = (
    "shutterstock", "freepik", "vecteezy", "istock", "dreamstime", "123rf", "depositphotos",
    "template", "tagline", "company", "clipart", "vector", "placeholder", "sample", "mockup",
    "instagram", "twitter", "facebook", "linkedin", "youtube", "tiktok", "snapchat",
)


# ٢. أدوات التحقق والحفظ الآمن
def _cleanup_file(path: str) -> None:
    if path and os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass


def _norm_ar(text: str) -> str:
    """تطبيع أسماء الجهات دون حذف أجزاء من الكلمات عشوائياً."""
    s = re.sub(r"[أإآ]", "ا", str(text or "").lower().strip())
    s = re.sub(r"[\u064b-\u065f\u0670ـ]", "", s)
    return " ".join(re.sub(r"[^\w\s]", " ", s).split())


def _asset_path(save_dir: str, name: str, extension: str) -> str:
    # البصمة تمنع تصادم أسماء المواضيع الطويلة أو المتشابهة.
    label = "".join(c if c.isalnum() else "_" for c in name[:40]) or "asset"
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]
    return os.path.join(save_dir, f"{label}_{digest}.{extension}")


def _public_url(url: str) -> bool:
    # رفض العناوين المحلية والخاصة قبل الاتصال؛ لا يغني عن عزل الشبكة.
    try:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
            return False
        if parts.port not in (None, 80, 443):
            return False
        addresses = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM)
        return bool(addresses) and all(ipaddress.ip_address(a[4][0]).is_global for a in addresses)
    except (OSError, ValueError):
        return False


def _decode_image(raw: bytes) -> Image.Image:
    # التحقق من الحجم والصيغة قبل فك الصورة بالكامل.
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("حجم الصورة غير مقبول")
    with Image.open(BytesIO(raw)) as img:
        if img.width * img.height > MAX_IMAGE_PIXELS or img.format not in {"PNG", "JPEG", "WEBP", "GIF", "BMP"}:
            raise ValueError("صيغة الصورة أو أبعادها غير مقبولة")
        img.load()
        from PIL import ImageOps
        return ImageOps.exif_transpose(img).copy()


def _download_image(url: str, headers: dict | None = None, timeout: int = 6) -> Image.Image:
    # لا نتبع التحويلات تلقائياً حتى لا ننتقل إلى عنوان داخلي غير مفحوص.
    if not _public_url(url):
        raise ValueError("عنوان الصورة غير مسموح")
    with SESSION.get(url, headers=headers or {}, timeout=(timeout, timeout), stream=True, allow_redirects=False) as resp:
        if resp.status_code != 200 or not resp.headers.get("Content-Type", "").lower().startswith("image/"):
            raise ValueError("استجابة الصورة غير صالحة")
        raw = bytearray()
        for chunk in resp.iter_content(65536):
            raw.extend(chunk)
            if len(raw) > MAX_IMAGE_BYTES:
                raise ValueError("تجاوز حد تنزيل الصورة")
        return _decode_image(bytes(raw))


def _save_image(img: Image.Image, path: str, fmt: str, **kwargs: Any) -> None:
    # الحفظ الذري يمنع قراءة صورة ناقصة عند تنفيذ طلبات متزامنة.
    fd, temp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)))
    os.close(fd)
    try:
        img.save(temp, format=fmt, **kwargs)
        os.replace(temp, path)
    finally:
        _cleanup_file(temp)


def _cached_image(path: str, min_size: tuple[int, int] = (1, 1)) -> bool:
    try:
        with open(path, "rb") as f:
            img = _decode_image(f.read(MAX_IMAGE_BYTES + 1))
        return img.width >= min_size[0] and img.height >= min_size[1]
    except (OSError, ValueError, Image.DecompressionBombError):
        return False


def _make_transparent_bg(img: Image.Image, tolerance: int = 245) -> Image.Image:
    """إزالة الأبيض المتصل بحواف الصورة فقط، مع إبقاء الأبيض الداخلي."""
    rgba = img.convert("RGBA")
    data = np.array(rgba)
    white = np.all(data[..., :3] >= tolerance, axis=2) & (data[..., 3] > 0)
    mask = Image.fromarray(np.pad(white.astype(np.uint8) * 255, 1, constant_values=255)).copy()
    ImageDraw.floodfill(mask, (0, 0), 128)
    exterior = np.asarray(mask)[1:-1, 1:-1] == 128
    data[..., 3][exterior] = 0
    return Image.fromarray(data)


# ٣. جلب الشعارات والتحقق من مطابقة الجهة
def _is_valid_logo_image(img: Image.Image, title: str, url: str, entity_name: str) -> bool:
    w, h = img.size
    if w < 100 or h < 60 or w > 2500 or h > 2500:
        return False
    ratio = w / max(h, 1)
    if ratio < 0.45 or ratio > 4.5:
        return False

    meta_text = f"{title} {url}".lower()
    if any(bad in meta_text for bad in BANNED_LOGO_PATTERNS):
        return False
    if not any(k in meta_text for k in ("logo", "شعار", "brand", "emblem", "tvtc", "academy", "org", "gov", "edu", "aol")):
        return False

    rgba = img.convert("RGBA")
    arr = np.array(rgba)
    corners = [arr[0, 0], arr[0, -1], arr[-1, 0], arr[-1, -1]]
    clean_corners = sum(
        1 for c in corners if c[3] < 30 or (int(c[0]) > 235 and int(c[1]) > 235 and int(c[2]) > 235)
    )
    entity_words = set(_norm_ar(entity_name).split()) - {"شعار", "رسمي", "logo", "official", "of", "the"}
    meta_words = set(_norm_ar(meta_text).split())
    return clean_corners >= 3 and bool(entity_words) and len(entity_words & meta_words) >= min(2, len(entity_words))


def fetch_dynamic_logo(entity_name: str, save_dir: str = "/tmp/albaraa_logos") -> str | None:
    """تجلب الشعار من الأصول المحلية المعتمدة أو GitHub، ثم مكتبة Supabase، ثم الويب."""
    if not entity_name or not entity_name.strip():
        return None
    os.makedirs(save_dir, exist_ok=True)
    output_path = _asset_path(save_dir, entity_name.strip(), "png")
    if _cached_image(output_path, (60, 40)):
        return output_path

    norm_ent = _norm_ar(entity_name)

    # 0. التحقق أولاً من الشعارات الرسمية المحفوظة محلياً أو عبر روابط GitHub في memory_engine
    local_assets = [
        (("اكاديمية التعلم", "اكاديمية تعلم", "aol", "academy of learning"), "assets/logos/IMG_0484.jpeg"),
        (("التدريب التقني والمهني", "تدريب تقني", "tvtc", "technical and vocational training corporation"), "assets/logos/IMG_0486.jpeg"),
    ]
    for keys, local_file in local_assets:
        if any(re.search(r"(?<!\w)" + re.escape(k) + r"(?!\w)", norm_ent) for k in keys):
            relative_file = local_file
            local_file = os.path.join(ROOT_DIR, local_file)
            if not _cached_image(local_file):
                try:
                    os.makedirs(os.path.dirname(local_file), exist_ok=True)
                    for asset in get_system_assets().values():
                        if asset.get("local_path") == relative_file and asset.get("github_url"):
                            img = _download_image(asset["github_url"], timeout=10)
                            _save_image(img.convert("RGB"), local_file, "JPEG", quality=95)
                            break
                except Exception:
                    pass
            if _cached_image(local_file):
                try:
                    with open(local_file, "rb") as f:
                        img = _decode_image(f.read(MAX_IMAGE_BYTES + 1))
                    img = _make_transparent_bg(img)
                    _save_image(img, output_path, "PNG")
                    return output_path
                except Exception:
                    pass

    # 1. البحث الذكي في مكتبة الشعارات الدائمة (Supabase) مع دعم الفروع والمرادفات
    try:
        saved_logos = sb("GET", "self_learning_logs", q="?user_role=like.logo:*&is_active=eq.true&order=id.desc") or []
        aliases = {
            "تدريب اهلي": "تدريب تقني",
            "tvtc": "تدريب تقني",
            "technical and vocational": "تدريب تقني",
            "academy of learning": "اكاديمية تعلم",
        }
        for alias, target in aliases.items():
            if alias in norm_ent:
                norm_ent += f" {target}"

        stop_words = {"مؤسسة", "عامة", "ادارة", "بالرياض", "بجدة", "وزارة", "هيئة", "جمعية"}
        ent_words = {w for w in norm_ent.split() if len(w) > 3 and w not in stop_words}

        for item in saved_logos:
            if not isinstance(item, dict):
                continue
            raw_key = item.get("user_role", "").replace("logo:", "").strip()
            norm_key = _norm_ar(raw_key)
            key_words = {w for w in norm_key.split() if len(w) > 3 and w not in stop_words}

            if norm_key and (
                norm_key == norm_ent
                or (len(norm_key.split()) >= 2 and re.search(r"(?<!\w)" + re.escape(norm_key) + r"(?!\w)", norm_ent))
                or (ent_words and key_words and len(ent_words & key_words) >= 2 and ent_words == key_words)
            ):
                val = str(item.get("lesson_learned", "")).strip()
                if "," in val and val.startswith("data:image"):
                    val = val.split(",", 1)[1]
                if len(val) > MAX_IMAGE_BYTES * 2:
                    continue
                try:
                    raw_bytes = base64.b64decode(val, validate=True)
                    img = _decode_image(raw_bytes)
                except (ValueError, OSError, Image.DecompressionBombError):
                    continue
                if img.mode != "RGBA":
                    img = _make_transparent_bg(img)
                _save_image(img, output_path, "PNG")
                return output_path
    except Exception:
        pass
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        headers["User-Agent"] = UserAgent().random
    except Exception:
        pass
    en_map = {
        "أكاديمية التعلم": "Academy of Learning Saudi Arabia TVTC",
        "المؤسسة العامة للتدريب التقني والمهني": "TVTC Technical and Vocational Training Corporation",
        "رؤية 2030": "Saudi Vision 2030",
        "وزارة التجارة": "Ministry of Commerce Saudi Arabia",
        "هيئة الزكاة": "ZATCA Saudi Arabia",
    }
    en_hint = next((v for k, v in en_map.items() if k in entity_name), entity_name)
    queries = [
        f'"{en_hint}" official logo png -template -vector -freepik -shutterstock',
        f'"{entity_name}" شعار رسمي png',
    ]

    for query in queries:
        try:
            with DDGS() as ddgs:
                results = list(ddgs.images(query=query, max_results=6))

            for item in results:
                img_url = item.get("image") or ""
                img_title = item.get("title") or ""
                if not img_url or img_url.lower().endswith(".svg"):
                    continue
                try:
                    img = _download_image(img_url, headers)
                    if _is_valid_logo_image(img, img_title, img_url, en_hint) or _is_valid_logo_image(img, img_title, img_url, entity_name):
                        if img.mode != "RGBA":
                            img = _make_transparent_bg(img)
                        _save_image(img, output_path, "PNG")
                        return output_path
                except Exception:
                    continue
        except Exception as exc:
            print(f"تعذر البحث عن شعار: {type(exc).__name__}", flush=True)
            continue

    return None


# ٤. جلب الصور التوضيحية
def fetch_topic_illustration(topic: str, save_dir: str = "/tmp/albaraa_visuals") -> str | None:
    """تجلب صورة توضيحية تقنية حقيقية عالية الجودة تناسب موضوع الشريحة أو البحث."""
    if not topic or not topic.strip():
        return None

    os.makedirs(save_dir, exist_ok=True)
    output_path = _asset_path(save_dir, topic.strip(), "jpg")

    if _cached_image(output_path, (500, 300)):
        return output_path

    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        headers["User-Agent"] = UserAgent().random
    except Exception:
        pass
    query = f"{topic} technology architecture diagram"

    try:
        with DDGS() as ddgs:
            results = list(ddgs.images(query=query, max_results=5))

        for item in results:
            img_url = item.get("image")
            if not img_url or img_url.lower().endswith(".svg"):
                continue
            try:
                img = _download_image(img_url, headers).convert("RGB")
                if img.width >= 500 and img.height >= 300:
                    img.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
                    _save_image(img, output_path, "JPEG", quality=92, optimize=True)
                    return output_path
            except Exception:
                continue
    except Exception as exc:
        print(f"تعذر البحث عن صورة: {type(exc).__name__}", flush=True)

    return None


# ٥. تحويل النص إلى صوت سعودي
async def _edge_tts_saudi(text: str, out_mp3: str, female: bool = False) -> None:
    voice_name = "ar-SA-ZariyahNeural" if female else "ar-SA-HamedNeural"
    comm = edge_tts.Communicate(text, voice_name, rate="+4%")
    await comm.save(out_mp3)


def _run_async_safe(coro: Any) -> None:
    # دعم الاستدعاء من مسار متزامن أو من داخل حلقة أحداث نشطة.
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(coro)
        return
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(asyncio.run, coro).result()


def generate_saudi_voice(text: str, out_mp3: str, female: bool = False) -> str:
    if not text.strip() or len(text) > MAX_VOICE_CHARS:
        raise ValueError("النص الصوتي فارغ أو يتجاوز الحد")
    if FISH_KEY and MY_VOICE_ID and not female:
        try:
            headers = {"Authorization": f"Bearer {FISH_KEY}", "Content-Type": "application/json"}
            payload = {"text": text, "reference_id": MY_VOICE_ID, "format": "mp3", "mp3_bitrate": 128}
            res = SESSION.post(URLS["fish_tts"], json=payload, headers=headers, timeout=25)
            if res.status_code == 200 and len(res.content) > 1000 and (res.content.startswith(b"ID3") or res.content[:1] == b"\xff"):
                with open(out_mp3, "wb") as f:
                    f.write(res.content)
                return "cloned"
        except Exception as exc:
            print(f"تعذر الصوت المخصص؛ استخدام الصوت السعودي: {type(exc).__name__}", flush=True)

    _run_async_safe(_edge_tts_saudi(text, out_mp3, female=female))
    if not os.path.isfile(out_mp3) or os.path.getsize(out_mp3) < 100:
        raise RuntimeError("لم ينتج محرك الصوت ملفاً صالحاً")
    return "saudi_neural"


def make_voice_note(cid: str, msg: str) -> None:
    # نحدد الصوت من أمر المستخدم لا من الكلمات الموجودة داخل النص المقروء.
    is_female = bool(re.match(r"^اقرأ بصوت (?:نسائي|بنت|امرأة|أنثوي)(?:[:\s]|$)", msg.strip()))
    clean = VOICE_TRIGGER_RE.sub("", msg.strip()).strip()
    if not clean or len(clean) > MAX_VOICE_CHARS:
        send_msg(cid, "أرسل نصاً للقراءة لا يتجاوز 12000 حرف، ويمكن تقسيم النص الطويل إلى أجزاء.")
        return
    # القراءة تعني نقل النص كما هو، لا تلخيصه أو تغيير معناه.
    out_mp3 = f"/tmp/voice_{uuid.uuid4().hex}.mp3"
    try:
        generate_saudi_voice(clean, out_mp3, female=is_female)
        if not send_file(cid, out_mp3, "Voice_Message.mp3", "audio/mpeg", "🎙 تسجيل صوتي"):
            send_msg(cid, "تعذر تأكيد إرسال التسجيل الصوتي.")
    except Exception as exc:
        print(f"تعذر إنشاء الصوت: {type(exc).__name__}", flush=True)
        send_msg(cid, "تعذر إنشاء التسجيل الصوتي حالياً.")
    finally:
        _cleanup_file(out_mp3)


# ٦. صناعة الملصقات العربية وتسليم العروض


def make_sticker(cid: str, text_or_topic: str) -> None:
    from multimodal.quality_engine import format_arabic_plot_text, get_arabic_font_prop

    clean_txt = STICKER_TRIGGER_RE.sub("", text_or_topic.strip()).strip() or "تم الإنجاز"
    if len(clean_txt) > 100:
        send_msg(cid, "اختصر نص الملصق إلى 100 حرف أو أقل حتى يبقى واضحاً.")
        return
    out_webp = f"/tmp/sticker_{uuid.uuid4().hex}.webp"
    try:
        prop = get_arabic_font_prop()
        candidates = (prop.get_file(), os.path.join(ROOT_DIR, "assets", "Tajawal-Bold.ttf"),
                      "/tmp/Tajawal-Bold.ttf", "/tmp/Cairo-Bold.ttf", "/tmp/NotoSansArabic-Bold.ttf",
                      "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
                      "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
        font_path = next((fp for fp in candidates if fp and os.path.isfile(fp)), None)
        if not font_path:
            raise RuntimeError("لا يوجد خط عربي متاح")
        img = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([20, 20, 492, 492], radius=60, fill=(11, 25, 44, 255), outline=(255, 209, 102, 255), width=8)
        # التفاف النص بحسب العرض الفعلي، ثم اختيار أكبر حجم خط مناسب.
        from PIL import features
        native_rtl = features.check_feature("raqm")
        arabic = bool(re.search(r"[\u0600-\u06ff]", clean_txt))
        def visual(line):
            return line if native_rtl else format_arabic_plot_text(line)
        opts = {"direction": "rtl"} if native_rtl and arabic else {}
        for size in range(56, 19, -2):
            font = ImageFont.truetype(font_path, size)
            lines, line = [], ""
            for word in clean_txt.split():
                trial = f"{line} {word}".strip()
                if line and draw.textlength(visual(trial), font=font, **opts) > 400:
                    lines.append(line)
                    line = word
                else:
                    line = trial
            if line:
                lines.append(line)
            if len(lines) * (size + 14) <= 370 and all(draw.textlength(visual(x), font=font, **opts) <= 400 for x in lines):
                break
        else:
            raise ValueError("النص لا يتسع داخل الملصق")
        step = size + 14
        for i, line in enumerate(lines):
            y = 256 + (i - (len(lines) - 1) / 2) * step
            draw.text((256, y), visual(line), fill="white", font=font, anchor="mm", **opts)
        img.save(out_webp, "WEBP", lossless=True)
        if not send_file(cid, out_webp, "sticker.webp", "image/webp", ""):
            send_msg(cid, "تعذر تأكيد إرسال الملصق.")
    except Exception as exc:
        print(f"تعذر إنشاء الملصق: {type(exc).__name__}", flush=True)
        send_msg(cid, "تعذر إنشاء الملصق حالياً.")
    finally:
        _cleanup_file(out_webp)


def make_ppt(cid: str, msg: str) -> None:
    make_pptx(cid, msg)
