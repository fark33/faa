# -*- coding: utf-8 -*-
"""
تشخیص محتوای مستهجن
  • متن: کلمات، عبارات تبلیغاتی و سایت‌های پورن (فارسی، فینگلیش، انگلیسی)
  • تصویر: مدل هوش مصنوعی NudeNet (به‌صورت محلی، بدون ارسال عکس به جایی)
  • ویدیو/گیف: چند فریم از وسط فیلم با ffmpeg استخراج و بررسی می‌شود

نصب بخش تصویر:  pip install nudenet
(اگر نصب نباشد، فقط بررسی متن انجام می‌شود)
"""

import asyncio
import logging
import os
import re
import shutil
import tempfile
from functools import lru_cache

log = logging.getLogger("antiporn")

# ───────────── مدل تصویر ─────────────
try:
    from nudenet import NudeDetector
    _detector = NudeDetector()
    IMAGE_ENABLED = True
except Exception as e:  # نصب نیست یا مشکل دارد
    _detector = None
    IMAGE_ENABLED = False
    log.warning("NudeNet فعال نیست؛ فقط متن بررسی می‌شود (%s)", e)

FFMPEG = shutil.which("ffmpeg")

# حداقل اطمینان مدل برای هر برچسب. عدد کمتر = سخت‌گیرتر (و خطای بیشتر)
PORN_THRESHOLDS = {
    "FEMALE_GENITALIA_EXPOSED": 0.40,
    "MALE_GENITALIA_EXPOSED": 0.40,
    "ANUS_EXPOSED": 0.40,
    "FEMALE_BREAST_EXPOSED": 0.50,
    "BUTTOCKS_EXPOSED": 0.65,
}

MAX_VIDEO_BYTES = 20 * 1024 * 1024     # سقف دانلود ربات‌ها در تلگرام ۲۰ مگابایت است
VIDEO_FRAMES = (0.15, 0.35, 0.55, 0.75, 0.9)   # کجای ویدیو بررسی شود (درصد از طول)

# ───────────── متن ─────────────
# کلماتی که فقط به‌صورت «کلمه‌ی کامل» (با پسوندهای رایج) حساب می‌شوند
# تا کلماتی مثل «سکسکه» یا «هیچ‌کس» اشتباهی پاک نشوند.
WORD_TERMS = {
    "سکس", "پورن", "پورنو", "کص", "کیر", "جنده", "جندە", "گاییدن", "گاییدم", "سوپرسکس",
    "sex", "sexy", "porn", "porno", "xxx", "nude", "nudes", "nsfw", "hentai",
    "kir", "kos", "jende", "kiri", "koskesh",
}
SUFFIXES = ("", "ی", "ها", "های", "ای", "م", "ت", "ش", "و", "ه", "اش", "ام",
            "s", "y", "ی‌ها")

# سایت‌ها و کلماتی که «داخل» یک کلمه هم پیدا شوند کافی است (مثل www.pornhub.com)
INSIDE_TERMS = (
    "pornhub", "xvideos", "xnxx", "xhamster", "brazzers", "onlyfans", "youporn",
    "redtube", "spankbang", "chaturbate", "stripchat", "porn", "sexy", "xxx",
)

# عبارت‌های چندکلمه‌ای فارسی (بین کلمات فاصله، نقطه یا خط تیره مجاز است)
PHRASES = ("فیلم سوپر", "شماره خاله", "خاله یابی", "کانال سوپر")
_FA = "؀-ۿ"
_PHRASE_RES = [re.compile(rf"(?<![{_FA}])" + r"[\s._\-]*".join(p.split()) + rf"(?![{_FA}])")
               for p in PHRASES]

_WORD_RE = re.compile(r"[0-9a-z؀-ۿ]+")
_REPEAT_RE = re.compile(r"([^x])\1{2,}")                       # «سکسسسس» ← «سکس»
_INNER_SEP_RE = re.compile(r"(?<=\w)[._\-*+|]+(?=\w)")      # «s.e.x» ← «sex»
_SPACED_RE = re.compile(r"(?<!\w)(?:\w\s+){2,}\w(?!\w)")     # «p o r n» ← «porn»


def _prep(text: str) -> str:
    t = (text.lower()
             .replace("ي", "ی").replace("ك", "ک").replace("‌", "")
             .replace("@", "a").replace("0", "o").replace("$", "s"))
    return _REPEAT_RE.sub(r"\1", t)


def text_is_porn(text: str):
    """خروجی: کلمه‌ی پیدا شده یا None"""
    if not text:
        return None
    t = _prep(text)
    for rx, phrase in zip(_PHRASE_RES, PHRASES):
        if rx.search(t):
            return phrase
    t = _INNER_SEP_RE.sub("", t)
    t = _SPACED_RE.sub(lambda m: re.sub(r"\s+", "", m.group()), t)
    for word in _WORD_RE.findall(t):
        for term in INSIDE_TERMS:
            if term in word:
                return term
        for term in WORD_TERMS:
            if word.startswith(term) and word[len(term):] in SUFFIXES:
                return term
    return None


# ───────────── فیلتر کلمات دلخواه مدیران ─────────────
_L = "0-9a-z؀-ۿ"
_SUFFIX_ALT = "|".join(sorted((re.escape(x) for x in SUFFIXES if x), key=len, reverse=True))


def normalize_for_match(text: str) -> str:
    t = _INNER_SEP_RE.sub("", _prep(text))
    return _SPACED_RE.sub(lambda m: re.sub(r"\s+", "", m.group()), t)


@lru_cache(maxsize=4096)
def _filter_re(word: str):
    w = normalize_for_match(word).strip()
    if not w:
        return None
    body = r"[\s._\-]*".join(re.escape(part) for part in w.split())
    # کلمه‌ی کامل + پسوندهای رایج؛ پس «بد» با «بدون» یکی نیست ولی «سکسی‌ها» = «سکسی»
    return re.compile(rf"(?<![{_L}]){body}(?:{_SUFFIX_ALT})?(?![{_L}])")


def find_filtered(text: str, words):
    """اولین کلمه‌ی فیلترشده‌ای که در متن آمده، یا None"""
    if not text or not words:
        return None
    variants = {_prep(text), normalize_for_match(text)}
    for w in words:
        rx = _filter_re(w)
        if rx and any(rx.search(v) for v in variants):
            return w
    return None


# ───────────── تصویر و ویدیو ─────────────
def _scan_image_sync(path):
    hits = []
    for r in _detector.detect(path) or []:
        cls, score = r.get("class"), float(r.get("score", 0))
        if score >= PORN_THRESHOLDS.get(cls, 2):
            hits.append((cls, round(score, 2)))
    return hits


async def scan_image(path):
    if not IMAGE_ENABLED:
        return []
    try:
        return await asyncio.to_thread(_scan_image_sync, path)
    except Exception as e:
        log.info("scan failed: %s", e)
        return []


async def _extract_frames(video_path, duration, out_dir):
    frames = []
    if not FFMPEG:
        return frames
    duration = duration or 10
    for i, pos in enumerate(VIDEO_FRAMES):
        out = os.path.join(out_dir, f"f{i}.jpg")
        proc = await asyncio.create_subprocess_exec(
            FFMPEG, "-loglevel", "error", "-y", "-ss", f"{duration * pos:.2f}", "-i", video_path,
            "-frames:v", "1", "-vf", "scale=640:-2", out,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        try:
            await asyncio.wait_for(proc.wait(), timeout=20)
        except asyncio.TimeoutError:
            proc.kill()
            continue
        if os.path.exists(out):
            frames.append(out)
    return frames


def _pick_photo(sizes):
    """کوچک‌ترین اندازه‌ای که حداقل ۶۴۰ پیکسل باشد (سریع ولی دقیق)"""
    for p in sizes:
        if max(p.width, p.height) >= 640:
            return p
    return sizes[-1]


def collect_media(msg):
    """
    لیست چیزهایی که باید بررسی شوند: [(file_id, kind, duration, size)]
    kind: image یا video
    """
    items = []
    if msg.photo:
        items.append((_pick_photo(msg.photo).file_id, "image", 0, 0))
    st = msg.sticker
    if st:
        if not (st.is_animated or st.is_video):
            items.append((st.file_id, "image", 0, 0))
        elif st.thumbnail:
            items.append((st.thumbnail.file_id, "image", 0, 0))
        if st.is_video:
            items.append((st.file_id, "video", 3, st.file_size or 0))
    for media in (msg.video, msg.animation, msg.video_note):
        if media is None:
            continue
        if getattr(media, "thumbnail", None):
            items.append((media.thumbnail.file_id, "image", 0, 0))
        items.append((media.file_id, "video", getattr(media, "duration", 0) or 0, media.file_size or 0))
    doc = msg.document
    if doc and not msg.animation:
        mime = doc.mime_type or ""
        if mime.startswith("image/") and (doc.file_size or 0) <= MAX_VIDEO_BYTES:
            items.append((doc.file_id, "image", 0, 0))
        elif mime.startswith("video/"):
            if doc.thumbnail:
                items.append((doc.thumbnail.file_id, "image", 0, 0))
            items.append((doc.file_id, "video", 0, doc.file_size or 0))
    return items


async def media_is_porn(bot, msg):
    """خروجی: لیست برچسب‌های پیدا شده (خالی = سالم)"""
    if not IMAGE_ENABLED:
        return []
    items = collect_media(msg)
    if not items:
        return []
    with tempfile.TemporaryDirectory() as tmp:
        # اول تصاویر و کاورها (سریع)، بعد ویدیوها
        for n, (file_id, kind, duration, size) in enumerate(sorted(items, key=lambda x: x[1] != "image")):
            if kind == "video" and (not FFMPEG or size > MAX_VIDEO_BYTES):
                continue
            path = os.path.join(tmp, f"m{n}")
            try:
                f = await bot.get_file(file_id)
                await f.download_to_drive(path)
            except Exception as e:
                log.info("download failed: %s", e)
                continue
            paths = [path] if kind == "image" else await _extract_frames(path, duration, tmp)
            for p in paths:
                hits = await scan_image(p)
                if hits:
                    return hits
    return []


async def user_photo_is_porn(bot, user_id):
    """بررسی عکس پروفایل (برای اعضای تازه‌وارد)"""
    if not IMAGE_ENABLED:
        return []
    try:
        photos = await bot.get_user_profile_photos(user_id, limit=1)
        if not photos.total_count:
            return []
        size = _pick_photo(photos.photos[0])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "avatar")
            f = await bot.get_file(size.file_id)
            await f.download_to_drive(path)
            return await scan_image(path)
    except Exception as e:
        log.info("avatar check failed: %s", e)
        return []
