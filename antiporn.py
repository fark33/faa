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
PORN_THRESHOLDS = {                 # روی تصویر کامل
    "FEMALE_GENITALIA_EXPOSED": 0.40,
    "MALE_GENITALIA_EXPOSED": 0.40,
    "ANUS_EXPOSED": 0.40,
    "FEMALE_BREAST_EXPOSED": 0.50,
    "BUTTOCKS_EXPOSED": 0.60,
}
GRAY_MIN = 0.75                     # عکس سیاه‌وسفید: تشخیص رنگ پوست بی‌اعتبار است؛ فقط تشخیص خیلی قوی
HUGE_BOX_RATIO = 0.35               # باکسی که بیش از این درصد عکس را بگیرد (نمای نزدیک پوست/چشم) مشکوک است
HUGE_BOX_MIN = 0.85                 # ... و فقط با اطمینان خیلی بالا قبول می‌شود
TILE_THRESHOLDS = {                 # روی برش‌ها (بزرگ‌نمایی پوست خطای کاذب می‌دهد؛ پس سخت‌گیرتر)
    "FEMALE_GENITALIA_EXPOSED": 0.50,
    "MALE_GENITALIA_EXPOSED": 0.50,
    "ANUS_EXPOSED": 0.50,
    "FEMALE_BREAST_EXPOSED": 0.55,
    "BUTTOCKS_EXPOSED": 0.65,
}
FACE_CLASSES = ("FACE_FEMALE", "FACE_MALE")
FACE_BIG_RATIO = 0.08               # چهره‌ی درشت (نمای نزدیک صورت/چشم/پوست) ← فقط تشخیص قوی قبول است
WEAK_BELOW = 0.65

# امتیاز «تحریک‌آمیز بودن»: وقتی هیچ عضو صریحی با اطمینان بالا پیدا نشد، چند نشانه‌ی ضعیف با هم جمع می‌شوند
# (مثلاً بالاتنه‌ی برهنه‌ی مرد + سینه‌ی پوشیده + شکم/زیربغل برهنه در یک عکس صمیمی).
SUSPECT_WEIGHTS = {
    "FEMALE_BREAST_EXPOSED": 1.0, "FEMALE_GENITALIA_EXPOSED": 1.0, "MALE_GENITALIA_EXPOSED": 1.0,
    "ANUS_EXPOSED": 1.0, "BUTTOCKS_EXPOSED": 0.8,
    "FEMALE_GENITALIA_COVERED": 0.35, "FEMALE_BREAST_COVERED": 0.2, "BUTTOCKS_COVERED": 0.15,
    "MALE_BREAST_EXPOSED": 0.3, "BELLY_EXPOSED": 0.15, "ARMPITS_EXPOSED": 0.1,
}
SUSPECT_MIN_SCORE = 0.5         # بالاتر = ملایم‌تر (خطای کمتر)؛ پایین‌تر = سخت‌گیرتر
SUSPECT_MIN_CLASSES = 3         # حداقل چند نوع نشانه‌ی مختلف لازم است
SUSPECT_MIN_CONF = 0.30         # نشانه‌های ضعیف با اطمینان کمتر از این حساب نمی‌شوند
MAX_TILES = 7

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
def _tiles(img):
    """تصویر کامل + برش‌های هم‌پوشان؛ اشیای کوچک (اسکرین‌شات، عکس‌های بلند) در مدل ۳۲۰ پیکسلی گم می‌شوند"""
    h, w = img.shape[:2]
    out = [("full", img)]
    side = min(h, w)
    if max(h, w) / max(1, side) >= 1.3:                      # عکس بلند/پهن: مربع‌های هم‌پوشان در امتداد ضلع بلند
        n = min(MAX_TILES - 1, max(2, round(max(h, w) / side * 2) - 1))
        for i in range(n):
            off = int((max(h, w) - side) * i / (n - 1))
            out.append((f"t{i}", img[off:off + side, :side] if h > w else img[:side, off:off + side]))
    else:                                                    # تقریباً مربع: چهار ربع هم‌پوشان + مرکز
        ch, cw = int(h * 0.62), int(w * 0.62)
        for name, (y, x) in {"tl": (0, 0), "tr": (0, w - cw), "bl": (h - ch, 0), "br": (h - ch, w - cw),
                             "c": ((h - ch) // 2, (w - cw) // 2)}.items():
            out.append((name, img[y:y + ch, x:x + cw]))
    return out


def _merge(best, dets):
    for r in dets or []:
        cls, score = r.get("class"), float(r.get("score", 0))
        if score > best.get(cls, 0):
            best[cls] = score


def _big_face(dets, img_area):
    for r in dets or []:
        if r.get("class") in FACE_CLASSES and float(r.get("score", 0)) >= 0.4:
            box = r.get("box") or [0, 0, 0, 0]
            if img_area and box[2] * box[3] / img_area >= FACE_BIG_RATIO:
                return True
    return False


def _explicit(best, thresholds, face_big, gray=False, huge=()):
    hits = []
    for c, v in best.items():
        if v < thresholds.get(c, 2):
            continue
        if face_big and v < WEAK_BELOW:
            continue
        if gray and v < GRAY_MIN:
            continue
        if c in huge and v < HUGE_BOX_MIN:
            continue
        hits.append((c, round(v, 2)))
    return hits


def _huge_classes(dets, img_area):
    out = set()
    for r in dets or []:
        box = r.get("box") or [0, 0, 0, 0]
        if img_area and box[2] * box[3] / img_area >= HUGE_BOX_RATIO:
            out.add(r.get("class"))
    return out


def _is_gray(img):
    try:
        import numpy as np
        b, g, r = [img[:, :, i].astype("int16") for i in range(3)]
        return float(np.mean(np.abs(r - g) + np.abs(g - b))) < 8
    except Exception:
        return False


def _suggestive(best, face_big):
    """چند نشانه‌ی ضعیف با هم (فقط روی تصویر کامل؛ نه روی برش‌ها و نه وقتی نمای نزدیک صورت است)"""
    if face_big:
        return []
    seen = {c: v for c, v in best.items() if c in SUSPECT_WEIGHTS and v >= SUSPECT_MIN_CONF}
    total = sum(SUSPECT_WEIGHTS[c] * v for c, v in seen.items())
    covered = any(c.endswith("_COVERED") for c in seen)       # فقط بالاتنه‌ی برهنه‌ی یک مرد (ساحل/باشگاه) مشکوک نیست
    if covered and len(seen) >= SUSPECT_MIN_CLASSES and total >= SUSPECT_MIN_SCORE:
        return [("SUGGESTIVE", round(total, 2))]
    return []


def _scan_image_sync(path):
    full = _detector.detect(path) or []
    best = {}
    _merge(best, full)
    img = None
    try:
        import cv2
        img = cv2.imread(path)
    except Exception:
        pass
    area = img.shape[0] * img.shape[1] if img is not None else 0
    face_big = _big_face(full, area)
    gray = img is not None and _is_gray(img)
    huge = _huge_classes(full, area)
    if gray:
        log.info("grayscale image: stricter thresholds")
    hits = _explicit(best, PORN_THRESHOLDS, face_big, gray, huge) or (_suggestive(best, face_big) if not gray else [])
    log.info("nudenet: %s", {k: round(v, 2) for k, v in best.items() if k in SUSPECT_WEIGHTS or k in FACE_CLASSES})
    if hits or img is None or face_big:
        return hits                          # نمای نزدیک صورت: برش‌زدن فقط خطای کاذب می‌سازد
    tbest = {}
    tmp = path + "_t.jpg"
    try:
        import cv2
        for name, tile in _tiles(img)[1:]:
            if min(tile.shape[:2]) < 64:
                continue
            cv2.imwrite(tmp, tile)
            _merge(tbest, _detector.detect(tmp))
            hits = _explicit(tbest, TILE_THRESHOLDS, False, gray)
            if hits:
                break
    except Exception as e:
        log.info("tile scan failed: %s", e)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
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
        items.append((msg.photo[-1].file_id, "image", 0, 0))      # بزرگ‌ترین اندازه؛ برای برش‌ها جزئیات لازم است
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
