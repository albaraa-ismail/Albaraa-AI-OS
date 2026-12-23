import asyncio
import base64
import os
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
from core.core_ai import SESSION, ai_ask, sb
from intelligence.memory_engine import get_system_assets
from multimodal.office_tools import make_pptx
from multimodal.pro_capabilities import send_file

VOICE_TRIGGER_RE = re.compile(r"^(?:اقرأ بصوت نسائي|اقرأ بصوت|بصمة صوتية)[:\s]*")
STICKER_TRIGGER_RE = re.compile(r"^(?:صمم ملصق|ملصق)[:\s]*")

BANNED_LOGO_PATTERNS = (
    "shutterstock", "freepik", "vecteezy", "istock", "dreamstime", "123rf", "depositphotos",
    "template", "tagline", "company", "clipart", "vector", "placeholder", "sample", "mockup",
    "instagram", "twitter", "facebook", "linkedin", "youtube", "tiktok", "snapchat",
)


def _cleanup_file(path: str) -> None:
    if path and os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass


def _norm_ar(text: str) -> str:
    """تطبيع النص العربي لتسهيل مطابقة أسماء الجهات وفروعها في مكتبة الشعارات."""
    s = re.sub(r"[أإآ]", "ا", str(text or "").lower().strip())
    s = re.sub(r"\b(?:ال|لل|بال|وال)", "", s)
    return re.sub(r"[^\w\s]", " ", s).strip()


def _make_transparent_bg(img: Image.Image, tolerance: int = 245) -> Image.Image:
    """
    تحويل الخلفية البيضاء في الشعارات إلى خلفية شفافة تلقائياً
    مع الحفاظ على تفاصيل الألوان الفاتحة داخل الشعار.
    """
    rgba = img.convert("RGBA")
    data = np.array(rgba)
    r, g, b, _ = data.T
    white_areas = (r > tolerance) & (g > tolerance) & (b > tolerance)
    data[..., :3][white_areas.T] = (255, 255, 255)
    data[..., 3][white_areas.T] = 0
    return Image.fromarray(data)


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
    return clean_corners >= 3


def fetch_dynamic_logo(entity_name: str, save_dir: str = "/tmp/albaraa_logos") -> str | None:
    """تجلب الشعار من الأصول المحلية المعتمدة أو GitHub، ثم مكتبة Supabase، ثم الويب."""
    if not entity_name or not entity_name.strip():
        return None
    os.makedirs(save_dir, exist_ok=True)
    safe_name = "".join(c if c.isalnum() else "_" for c in entity_name.strip())
    output_path = os.path.join(save_dir, f"{safe_name}_v4.png")
    if os.path.exists(output_path) and os.path.getsize(output_path) > 500:
        return output_path

    norm_ent = _norm_ar(entity_name)

    # 0. التحقق أولاً من الشعارات الرسمية المحفوظة محلياً أو عبر روابط GitHub في memory_engine
    local_assets = [
        (("اكاديمية", "تعلم", "aol", "academy"), "assets/logos/IMG_0484.jpeg"),
        (("تدريب", "تقني", "مهني", "اهلي", "tvtc"), "assets/logos/IMG_0486.jpeg"),
    ]
    for keys, local_file in local_assets:
        if any(k in norm_ent for k in keys):
            if not os.path.exists(local_file):
                try:
                    os.makedirs(os.path.dirname(local_file), exist_ok=True)
                    for asset in get_system_assets().values():
                        if asset.get("local_path") == local_file and asset.get("github_url"):
                            resp = SESSION.get(asset["github_url"], timeout=10)
                            if resp.status_code == 200 and len(resp.content) > 500:
                                with open(local_file, "wb") as f:
                                    f.write(resp.content)
                            break
                except Exception:
                    pass
            if os.path.exists(local_file) and os.path.getsize(local_file) > 500:
                try:
                    img = Image.open(local_file)
                    img = _make_transparent_bg(img)
                    img.save(output_path, format="PNG")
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
                norm_key in norm_ent
                or norm_ent in norm_key
                or (ent_words and key_words and len(ent_words & key_words) >= 1)
            ):
                val = str(item.get("lesson_learned", "")).strip()
                if "," in val and val.startswith("data:image"):
                    val = val.split(",", 1)[1]
                raw_bytes = base64.b64decode(val)
                img = Image.open(BytesIO(raw_bytes))
                if img.mode != "RGBA":
                    img = _make_transparent_bg(img)
                img.save(output_path, format="PNG")
                return output_path
    except Exception:
        pass
    ua = UserAgent()
    headers = {"User-Agent": ua.random}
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
                    resp = SESSION.get(img_url, headers=headers, timeout=6)
                    if resp.status_code == 200 and "image" in resp.headers.get("Content-Type", ""):
                        img = Image.open(BytesIO(resp.content))
                        if _is_valid_logo_image(img, img_title, img_url, entity_name):
                            if img.mode != "RGBA":
                                img = _make_transparent_bg(img)
                            img.save(output_path, format="PNG")
                            return output_path
                except Exception:
                    continue
        except Exception as exc:
            print(f"[Logo Fetcher Warning] {entity_name}: {exc}", flush=True)
            continue

    return None


def fetch_topic_illustration(topic: str, save_dir: str = "/tmp/albaraa_visuals") -> str | None:
    """تجلب صورة توضيحية تقنية حقيقية عالية الجودة تناسب موضوع الشريحة أو البحث."""
    if not topic or not topic.strip():
        return None

    os.makedirs(save_dir, exist_ok=True)
    safe_name = "".join(c if c.isalnum() else "_" for c in topic.strip()[:40])
    output_path = os.path.join(save_dir, f"{safe_name}.jpg")

    if os.path.exists(output_path):
        return output_path

    ua = UserAgent()
    headers = {"User-Agent": ua.random}
    query = f"{topic} technology architecture diagram"

    try:
        with DDGS() as ddgs:
            results = list(ddgs.images(query=query, max_results=5))

        for item in results:
            img_url = item.get("image")
            if not img_url or img_url.lower().endswith(".svg"):
                continue
            try:
                resp = SESSION.get(img_url, headers=headers, timeout=6)
                if resp.status_code == 200 and "image" in resp.headers.get("Content-Type", ""):
                    img = Image.open(BytesIO(resp.content)).convert("RGB")
                    if img.width >= 500 and img.height >= 300:
                        img.save(output_path, format="JPEG", quality=90)
                        return output_path
            except Exception:
                continue
    except Exception as exc:
        print(f"[Visual Fetcher Warning] {topic}: {exc}", flush=True)

    return None


async def _edge_tts_saudi(text: str, out_mp3: str, female: bool = False) -> None:
    voice_name = "ar-SA-ZariyahNeural" if female else "ar-SA-HamedNeural"
    comm = edge_tts.Communicate(text, voice_name, rate="+4%")
    await comm.save(out_mp3)


def _run_async_safe(coro: Any) -> None:
    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(coro)
    finally:
        loop.close()


def generate_saudi_voice(text: str, out_mp3: str, female: bool = False) -> str:
    if FISH_KEY and MY_VOICE_ID and not female:
        try:
            headers = {"Authorization": f"Bearer {FISH_KEY}", "Content-Type": "application/json"}
            payload = {"text": text, "reference_id": MY_VOICE_ID, "format": "mp3", "mp3_bitrate": 128}
            res = SESSION.post(URLS["fish_tts"], json=payload, headers=headers, timeout=25)
            if res.status_code == 200 and len(res.content) > 1000:
                with open(out_mp3, "wb") as f:
                    f.write(res.content)
                return "cloned"
        except Exception as exc:
            print(f"Fish TTS fallback: {exc}", flush=True)

    _run_async_safe(_edge_tts_saudi(text, out_mp3, female=female))
    return "saudi_neural"


def make_voice_note(cid: str, msg: str) -> None:
    is_female = any(k in msg for k in ("نسائي", "بنت", "امرأة", "أنثوي"))
    clean = VOICE_TRIGGER_RE.sub("", msg.strip()).strip()
    if not clean:
        return
    if len(clean) > 500:
        clean = ai_ask(clean, "لخص النص التالي في 3 جمل عربية فصيحة مناسبة للإلقاء الصوتي الواضح:", mode="arabic").strip() or clean[:450]

    out_mp3 = f"/tmp/voice_{uuid.uuid4().hex[:8]}.mp3"
    try:
        generate_saudi_voice(clean, out_mp3, female=is_female)
        send_file(cid, out_mp3, "Voice_Message.mp3", "audio/mpeg", "🎙 تسجيل صوتي")
    finally:
        _cleanup_file(out_mp3)


def make_sticker(cid: str, text_or_topic: str) -> None:
    from multimodal.quality_engine import format_arabic_plot_text, get_arabic_font_prop

    get_arabic_font_prop()
    clean_txt = STICKER_TRIGGER_RE.sub("", text_or_topic.strip()).strip()[:30] or "تم الإنجاز"
    reshaped = format_arabic_plot_text(clean_txt)

    img = Image.new("RGBA", (512, 512), (11, 25, 44, 245))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([20, 20, 492, 492], radius=60, outline=(255, 209, 102, 255), width=8)
    font = None
    for fp in (
        "/tmp/Tajawal-Bold.ttf",
        "/tmp/Cairo-Bold.ttf",
        "/tmp/NotoSansArabic-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ):
        if os.path.exists(fp):
            font = ImageFont.truetype(fp, 44)
            break
    draw.text((256, 256), reshaped, fill=(255, 255, 255, 255), font=font, anchor="mm")

    out_webp = f"/tmp/sticker_{uuid.uuid4().hex[:8]}.webp"
    try:
        img.save(out_webp, "WEBP")
        send_file(cid, out_webp, "sticker.webp", "image/webp", "")
    finally:
        _cleanup_file(out_webp)


def make_ppt(cid: str, msg: str) -> None:
    make_pptx(cid, msg)
