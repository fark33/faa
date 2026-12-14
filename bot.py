# -*- coding: utf-8 -*-
"""
ربات مدیریت گروه تلگرام (فارسی)
کتابخانه: python-telegram-bot نسخه 21 به بالا
اجرا:  BOT_TOKEN=xxxx python bot.py
"""

import asyncio
import html
import inspect
import json
import logging
import os
import random
import re
import sqlite3
import time

import antiporn as ap
import chat_data
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from telegram import (ChatPermissions, InlineKeyboardButton, InlineKeyboardMarkup, InlineQueryResultArticle,
                      InputTextMessageContent, LinkPreviewOptions, Message, MessageEntity, Update)
from telegram.constants import ChatMemberStatus
from telegram.error import RetryAfter, TelegramError
from telegram.ext import (Application, CallbackQueryHandler, ChatMemberHandler, ContextTypes,
                          InlineQueryHandler, MessageHandler, filters)

# ───────────────────────── تنظیمات ─────────────────────────
BOT_TOKEN = os.environ.get("BOT_TOKEN", "6975247999:AAGr3QKIfax0Tp0GxW38c9mlO1bWKE-cOQU")
DB_PATH = os.environ.get("DB_PATH", "group_manager.db")

MAX_WARNS = 3                # تعداد اخطار تا بن خودکار
FLOOD_LIMIT = 6              # حداکثر پیام ...
FLOOD_WINDOW = 7             # ... در این چند ثانیه
FLOOD_MUTE_MINUTES = 10      # مدت سکوت خودکار برای اسپمر
ADMIN_CACHE_SECONDS = 300
ANON_ADMIN_BOT_ID = 1087968824   # GroupAnonymousBot

DEFAULT_SETTINGS = {
    "lock_link": False,
    "lock_voice": False,
    "lock_command": False,
    "lock_audio": False,
    "lock_location": False,
    "lock_gif": False,
    "lock_video": False,
    "lock_photo": False,
    "lock_hashtag": False,
    "lock_forward": False,
    "lock_username": False,
    "lock_hyperlink": False,
    "lock_sticker": False,
    "lock_bots": False,
    "lock_file": False,
    "lock_story": False,
    "lock_poll": False,
    "lock_videonote": False,
    "lock_contact": False,
    "lock_botadder": False,
    "lock_tabchi": False,
    "lock_public_cmds": True,
    "installed": False,
    "limit_enabled": False,
    "chat_bot": False,
    "limit_count": 10,            # حداکثر پیام ...
    "limit_window": 60,           # ... در این چند ثانیه
    "limit_mode": "delete",       # delete | tmute | kick
    "limit_tmute_min": 10,
    "welcome": True,
    "welcome_text": "سلام {name} 🌹\nبه گروه {group} خوش اومدی!",
    "antiflood": True,
    "antiporn": True,
    "max_warns": 3,
    "warn_mode": "kick",          # kick | mute | tmute
    "warn_tmute_min": 60,
    "autolock_enabled": False,
    "autolock_list": [],          # [{"s": "22:00", "e": "06:00"}]
    "autolock_active": False,
    "autolock_saved": None,
    "autolock_notified": {},      # {"22:00-06:00": "2026-12-11"} ← اطلاعیه‌ی پیش از قفل برای این روز داده شده
    "force_join": False,
    "force_channel": "",
    "force_channel_id": 0,
    "clean_service": False,
}

# ترتیب همین است که در پنل تنظیمات نمایش داده می‌شود (هر ردیف: نام + وضعیت)
LOCK_NAMES = {
    "لینک": "lock_link",
    "ویس": "lock_voice",
    "دستورات": "lock_command",
    "آهنگ": "lock_audio",
    "مکان": "lock_location",
    "گیف": "lock_gif",
    "فیلم": "lock_video",
    "عکس": "lock_photo",
    "هشتگ": "lock_hashtag",
    "فروارد": "lock_forward",
    "یوزرنیم": "lock_username",
    "هایپر لینک": "lock_hyperlink",
    "استیکر": "lock_sticker",
    "فایل": "lock_file",
    "استوری": "lock_story",
    "نظرسنجی": "lock_poll",
    "فیلم سلفی": "lock_videonote",
    "مخاطب": "lock_contact",
    "سرویس تلگرام": "clean_service",
    "ورود ربات": "lock_bots",
    "اد کننده ربات": "lock_botadder",
    "تبچی": "lock_tabchi",
    "دستورات عمومی": "lock_public_cmds",
}
# نام‌های دیگری که مدیرها ممکن است بنویسند
LOCK_ALIASES = {
    "استوری ها": "استوری", "story": "استوری", "داستان": "استوری",
    "نظر سنجی": "نظرسنجی", "poll": "نظرسنجی", "رای گیری": "نظرسنجی", "پول": "نظرسنجی",
    "فیلم دایره ای": "فیلم سلفی", "فیلم دایره‌ای": "فیلم سلفی", "ویدیو سلفی": "فیلم سلفی", "ویدئو سلفی": "فیلم سلفی",
    "ویدیو مسیج": "فیلم سلفی", "سلفی": "فیلم سلفی", "ویدیو دایره ای": "فیلم سلفی", "فیلم گرد": "فیلم سلفی",
    "ارسال مخاطب": "مخاطب", "کانتکت": "مخاطب", "ارسال کانتکت": "مخاطب", "شماره": "مخاطب", "contact": "مخاطب",
    "سند": "فایل", "داکیومنت": "فایل", "فایل ها": "فایل",
    "سرویس": "سرویس تلگرام", "پیام سرویس": "سرویس تلگرام", "سرویس تلگرام": "سرویس تلگرام",
    "ربات": "ورود ربات", "ربات ها": "ورود ربات", "ورود ربات ها": "ورود ربات",
    "اضافه کننده ربات": "اد کننده ربات", "ادکننده ربات": "اد کننده ربات", "اد ربات": "اد کننده ربات",
    "تبلیغ": "تبچی", "تبلیغات": "تبچی", "تبچی ها": "تبچی",
    "دستور عمومی": "دستورات عمومی", "دستورات همگانی": "دستورات عمومی",
    "هایپرلینک": "هایپر لینک", "هایپر": "هایپر لینک", "لینک مخفی": "هایپر لینک",
    "دستور": "دستورات", "کامند": "دستورات",
    "موزیک": "آهنگ", "موسیقی": "آهنگ", "صوت": "آهنگ",
    "ویدیو": "فیلم", "ویدئو": "فیلم", "کلیپ": "فیلم",
    "لوکیشن": "مکان", "موقعیت": "مکان",
    "هشتک": "هشتگ", "هشتاگ": "هشتگ", "تگ": "هشتگ",
    "فوروارد": "فروارد", "فورواد": "فروارد", "فروارد": "فروارد",
    "ویس": "ویس", "پیام صوتی": "ویس",
    "آیدی": "یوزرنیم", "ایدی": "یوزرنیم", "منشن": "یوزرنیم",
    "gif": "گیف", "جیف": "گیف", "تصویر": "عکس", "پیکچر": "عکس",
}
# کلیدهایی که در پنل هست ولی قفل نیستند: (نام نمایشی، کلید)
TOGGLE_ITEMS = [("خوش‌آمد", "welcome"), ("ضد اسپم", "antiflood"), ("ضد پورن", "antiporn")]
OFF_WORDS = ("غیرفعال", "غیر فعال", "خاموش", "off", "باز", "آزاد")
ON_WORDS = ("فعال", "روشن", "on")

logging.basicConfig(format="%(asctime)s | %(levelname)s | %(message)s", level=logging.INFO)
log = logging.getLogger("group-manager")

# ───────────────────────── دیتابیس ─────────────────────────
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.executescript("""
CREATE TABLE IF NOT EXISTS users   (user_id INTEGER PRIMARY KEY, username TEXT, name TEXT);
CREATE INDEX IF NOT EXISTS idx_username ON users(username);
CREATE TABLE IF NOT EXISTS warns   (chat_id INTEGER, user_id INTEGER, count INTEGER, PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS bans    (chat_id INTEGER, user_id INTEGER, PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS mutes   (chat_id INTEGER, user_id INTEGER, until INTEGER, PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS filters (chat_id INTEGER, word TEXT, PRIMARY KEY(chat_id, word));
CREATE TABLE IF NOT EXISTS settings(chat_id INTEGER PRIMARY KEY, data TEXT);
CREATE TABLE IF NOT EXISTS msg_log (chat_id INTEGER, msg_id INTEGER, ts INTEGER, PRIMARY KEY(chat_id, msg_id));
CREATE TABLE IF NOT EXISTS chats   (chat_id INTEGER PRIMARY KEY, first_seen INTEGER);
CREATE TABLE IF NOT EXISTS user_stats (chat_id INTEGER, user_id INTEGER, msgs INTEGER DEFAULT 0, joined INTEGER, exact INTEGER DEFAULT 0, PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS whispers (id TEXT PRIMARY KEY, sender_id INTEGER, sender_name TEXT, target_id INTEGER,
                       target_username TEXT, text TEXT, created INTEGER, seen INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS day_users (chat_id INTEGER, day TEXT, user_id INTEGER, msgs INTEGER DEFAULT 0, PRIMARY KEY(chat_id, day, user_id));
CREATE TABLE IF NOT EXISTS day_kinds (chat_id INTEGER, day TEXT, kind TEXT, n INTEGER DEFAULT 0, PRIMARY KEY(chat_id, day, kind));
CREATE TABLE IF NOT EXISTS scores  (chat_id INTEGER, user_id INTEGER, points INTEGER, PRIMARY KEY(chat_id, user_id));
""")
db.commit()


def db_exec(sql, params=()):
    cur = db.execute(sql, params)
    db.commit()
    return cur


def save_user(user):
    if user is None:
        return
    db_exec(
        "INSERT INTO users(user_id, username, name) VALUES(?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, name=excluded.name",
        (user.id, (user.username or "").lower() or None, user.full_name),
    )


def user_by_username(username):
    row = db.execute("SELECT user_id, name FROM users WHERE username=?",
                     (username.lower().lstrip("@"),)).fetchone()
    return row  # (user_id, name) یا None


def user_name(user_id):
    row = db.execute("SELECT name FROM users WHERE user_id=?", (user_id,)).fetchone()
    return row[0] if row else str(user_id)


def get_settings(chat_id):
    row = db.execute("SELECT data FROM settings WHERE chat_id=?", (chat_id,)).fetchone()
    data = dict(DEFAULT_SETTINGS)
    if row:
        data.update(json.loads(row[0]))
    return data


def set_setting(chat_id, key, value):
    data = get_settings(chat_id)
    data[key] = value
    db_exec("INSERT OR REPLACE INTO settings(chat_id, data) VALUES(?,?)",
            (chat_id, json.dumps(data, ensure_ascii=False)))


# ───────────────────────── ابزارهای متن ─────────────────────────
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def norm(text: str) -> str:
    """یکسان‌سازی متن؛ طول متن عوض نمی‌شود تا ایندکس‌ها با متن اصلی یکی بماند."""
    return (text.translate(DIGITS)
                .replace("ي", "ی").replace("ك", "ک")
                .replace("\u200c", " "))


def mention(user_id, name=None):
    name = name or user_name(user_id)
    return f'<a href="tg://user?id={user_id}">{html.escape(name)}</a>'


UNITS = {"دقیقه": 1, "ساعت": 60, "روز": 1440, "m": 1, "h": 60, "d": 1440}


def parse_duration(tokens):
    """['60'] -> 60 ، ['2','ساعت'] -> 120 ، [] -> None (یعنی دائمی)"""
    if not tokens or not tokens[0].isdigit():
        return None
    minutes = int(tokens[0])
    if len(tokens) > 1 and tokens[1] in UNITS:
        minutes *= UNITS[tokens[1]]
    return minutes


def fmt_minutes(m):
    if m % 1440 == 0:
        return f"{m // 1440} روز"
    if m % 60 == 0:
        return f"{m // 60} ساعت"
    return f"{m} دقیقه"


LINK_RE = re.compile(r"(https?://|www\.|t\.me/|telegram\.me/|telegram\.dog/|\w+\.(com|ir|org|net|me)\b)", re.I)


# ───────────────────────── مدیران ─────────────────────────
_admin_cache = {}  # chat_id -> (time, set(ids))


async def get_admins(context, chat_id):
    cached = _admin_cache.get(chat_id)
    if cached and time.time() - cached[0] < ADMIN_CACHE_SECONDS:
        return cached[1]
    try:
        admins = await context.bot.get_chat_administrators(chat_id)
        ids = {a.user.id for a in admins}
    except TelegramError:
        ids = set()
    _admin_cache[chat_id] = (time.time(), ids)
    return ids


async def is_admin(context, msg: Message):
    if msg.sender_chat and msg.sender_chat.id == msg.chat.id:   # مدیر ناشناس
        return True
    if msg.from_user is None:
        return False
    if msg.from_user.id == ANON_ADMIN_BOT_ID:
        return True
    return msg.from_user.id in await get_admins(context, msg.chat.id)


# ───────────────────────── پیدا کردن کاربر هدف ─────────────────────────
@dataclass
class Target:
    user_id: int
    name: str
    is_channel: bool = False


def real_reply(msg: Message):
    r = msg.reply_to_message
    if r is None or r.forum_topic_created:   # در گروه‌های تاپیک‌دار
        return None
    return r


async def resolve_target(context, msg: Message, tokens):
    """
    خروجی: (Target یا None, توکن‌های باقی‌مانده, پیام خطا یا None)
    اولویت: ریپلای ← منشن متنی ← یوزرنیم ← آیدی عددی
    """
    reply = real_reply(msg)
    if reply:
        if reply.sender_chat and reply.sender_chat.id != msg.chat.id:
            return Target(reply.sender_chat.id, reply.sender_chat.title or "کانال", True), tokens, None
        u = reply.from_user
        return Target(u.id, u.full_name), tokens, None

    for ent in msg.entities or []:
        if ent.type == MessageEntity.TEXT_MENTION and ent.user:
            # هر چه بعد از منشن آمده، آرگومان‌های بعدی است
            after = norm(msg.text[ent.offset + ent.length:]).split()
            return Target(ent.user.id, ent.user.full_name), after, None

    if not tokens:
        return None, tokens, "usage"

    first = tokens[0]
    if first.isdigit() and len(first) < 5:   # مثلاً «سکوت 60» بدون ریپلای
        return None, tokens, "usage"
    if first.lstrip("-").isdigit():
        uid = int(first)
        return Target(uid, user_name(uid)), tokens[1:], None

    if re.fullmatch(r"@?[A-Za-z][A-Za-z0-9_]{3,31}", first):
        row = user_by_username(first)
        if row:
            return Target(row[0], row[1]), tokens[1:], None
        try:
            chat = await context.bot.get_chat("@" + first.lstrip("@"))
            return Target(chat.id, chat.full_name or chat.title or first), tokens[1:], None
        except TelegramError:
            return None, tokens, (f"❗️ کاربر <b>@{html.escape(first.lstrip('@'))}</b> را نمی‌شناسم.\n"
                                  "تلگرام به ربات اجازه نمی‌دهد از روی یوزرنیم آیدی را پیدا کند، "
                                  "مگر اینکه آن کاربر قبلاً در گروه پیامی داده باشد.\n"
                                  "روی پیامش ریپلای کنید یا آیدی عددی‌اش را بنویسید.")
    return None, tokens, "ignore"


async def protect(context, msg, target: Target):
    """جلوگیری از اعمال دستور روی مدیرها و خود ربات"""
    if target.is_channel:
        return None
    if target.user_id == context.bot.id:
        return "😅 نمی‌تونم این کار رو با خودم بکنم."
    if target.user_id in await get_admins(context, msg.chat.id):
        return "🛡 این کاربر مدیر گروه است و نمی‌شود روی او این کار را انجام داد."
    return None


# ───────────────────────── دستورات ─────────────────────────
@dataclass
class Cmd:
    update: Update
    context: ContextTypes.DEFAULT_TYPE
    msg: Message
    args: str          # متن بعد از دستور (اصلی)
    tokens: list       # توکن‌های نرمال‌شده

    @property
    def chat_id(self):
        return self.msg.chat.id

    async def reply(self, text):
        await self.reply_msg(text)

    async def reply_msg(self, text):
        try:
            return await self.msg.reply_html(text, link_preview_options=LinkPreviewOptions(is_disabled=True))
        except TelegramError as e:
            log.warning("reply failed: %s", e)
            return None


async def need_target(c: Cmd, usage: str):
    target, rest, err = await resolve_target(c.context, c.msg, c.tokens)
    if err == "usage":
        await c.reply(usage)
    elif err and err != "ignore":
        await c.reply(err)
    return target, rest


async def cmd_ban(c: Cmd):
    target, rest = await need_target(c, "طرز استفاده:\n<code>بن 123456789</code>\n<code>بن @username</code>\nیا ریپلای روی پیام کاربر و نوشتن <code>بن</code>")
    if not target:
        return
    if (p := await protect(c.context, c.msg, target)):
        return await c.reply(p)
    try:
        if target.is_channel:
            await c.context.bot.ban_chat_sender_chat(c.chat_id, target.user_id)
        else:
            await c.context.bot.ban_chat_member(c.chat_id, target.user_id)
    except TelegramError as e:
        return await c.reply(f"❌ خطا: {html.escape(e.message)}\n(ربات باید ادمین با دسترسی «بن کاربران» باشد)")
    db_exec("INSERT OR IGNORE INTO bans VALUES(?,?)", (c.chat_id, target.user_id))
    reason = " ".join(rest)
    text = f"⛔️ {mention(target.user_id, target.name)} از گروه مسدود شد."
    if reason:
        text += f"\n📝 دلیل: {html.escape(reason)}"
    await c.reply(text)


async def cmd_unban(c: Cmd):
    target, _ = await need_target(c, "طرز استفاده:\n<code>رهایی 123456789</code>\n<code>رهایی @username</code>\nیا ریپلای روی پیام کاربر")
    if not target:
        return
    if not target.is_channel:
        # اول وضعیت واقعی کاربر را از تلگرام بپرسیم؛ فقط کسی که واقعاً مسدود است آزاد می‌شود
        in_db = db.execute("SELECT 1 FROM bans WHERE chat_id=? AND user_id=?", (c.chat_id, target.user_id)).fetchone()
        try:
            status = (await c.context.bot.get_chat_member(c.chat_id, target.user_id)).status
        except TelegramError:
            status = None
        who = mention(target.user_id, target.name)
        if status is not None and status != ChatMemberStatus.BANNED:
            db_exec("DELETE FROM bans WHERE chat_id=? AND user_id=?", (c.chat_id, target.user_id))
            note = {
                ChatMemberStatus.MEMBER: "هم‌اکنون عضو گروه است",
                ChatMemberStatus.ADMINISTRATOR: "ادمین گروه است",
                ChatMemberStatus.OWNER: "سازنده‌ی گروه است",
                ChatMemberStatus.RESTRICTED: "مسدود نیست؛ در سکوت/محدودیت است (برای برداشتن: <code>رفع سکوت</code>)",
                ChatMemberStatus.LEFT: "گروه را ترک کرده و مسدود نیست",
            }.get(status, "مسدود نیست")
            return await c.reply(f"ℹ️ {who} در لیست مسدودها نیست؛ {note}.")
        if status is None and not in_db:
            return await c.reply(f"ℹ️ {who} در لیست مسدودها نیست.")
    try:
        if target.is_channel:
            await c.context.bot.unban_chat_sender_chat(c.chat_id, target.user_id)
        else:
            await c.context.bot.unban_chat_member(c.chat_id, target.user_id, only_if_banned=True)
    except TelegramError as e:
        return await c.reply(f"❌ خطا: {html.escape(e.message)}")
    db_exec("DELETE FROM bans WHERE chat_id=? AND user_id=?", (c.chat_id, target.user_id))
    db_exec("DELETE FROM warns WHERE chat_id=? AND user_id=?", (c.chat_id, target.user_id))
    await c.reply(f"✅ {mention(target.user_id, target.name)} از لیست مسدودها خارج شد و می‌تواند دوباره عضو شود.")


async def cmd_kick(c: Cmd):
    """اخراج بدون مسدودیت دائمی (می‌تواند با لینک برگردد)"""
    target, _ = await need_target(c, "طرز استفاده: ریپلای + <code>کیک</code> یا <code>کیک @username</code>")
    if not target or target.is_channel:
        return
    if (p := await protect(c.context, c.msg, target)):
        return await c.reply(p)
    try:
        await c.context.bot.ban_chat_member(c.chat_id, target.user_id)
        await c.context.bot.unban_chat_member(c.chat_id, target.user_id, only_if_banned=True)
    except TelegramError as e:
        return await c.reply(f"❌ خطا: {html.escape(e.message)}")
    await c.reply(f"👢 {mention(target.user_id, target.name)} از گروه بیرون انداخته شد (می‌تواند دوباره بیاید).")


async def mute_user(context, chat_id, user_id, minutes):
    until = datetime.now(timezone.utc) + timedelta(minutes=minutes) if minutes else None
    await context.bot.restrict_chat_member(
        chat_id, user_id, ChatPermissions.no_permissions(), until_date=until)
    db_exec("INSERT OR REPLACE INTO mutes VALUES(?,?,?)",
            (chat_id, user_id, int(until.timestamp()) if until else 0))


async def cmd_mute(c: Cmd):
    target, rest = await need_target(
        c, "طرز استفاده:\nریپلای + <code>سکوت 60</code>  (۶۰ دقیقه)\n"
           "<code>سکوت @username 2 ساعت</code>\n<code>سکوت 123456789</code>  (دائمی)")
    if not target or target.is_channel:
        return
    if (p := await protect(c.context, c.msg, target)):
        return await c.reply(p)
    minutes = parse_duration(rest)
    if minutes is not None and minutes < 1:
        return await c.reply("❗️ مدت سکوت باید حداقل ۱ دقیقه باشد.")
    if minutes and minutes > 366 * 1440:
        minutes = None  # تلگرام بیش از ۳۶۶ روز را دائمی حساب می‌کند
    try:
        await mute_user(c.context, c.chat_id, target.user_id, minutes)
    except TelegramError as e:
        return await c.reply(f"❌ خطا: {html.escape(e.message)}\n(ربات باید ادمین با دسترسی «محدود کردن کاربران» باشد)")
    dur = f"به مدت {fmt_minutes(minutes)}" if minutes else "به صورت دائمی"
    await c.reply(f"🔇 {mention(target.user_id, target.name)} {dur} سکوت شد.")


async def cmd_unmute(c: Cmd):
    target, _ = await need_target(c, "طرز استفاده: ریپلای + <code>رفع سکوت</code> یا <code>رفع سکوت @username</code>")
    if not target or target.is_channel:
        return
    try:
        chat = await c.context.bot.get_chat(c.chat_id)
        perms = chat.permissions or ChatPermissions.all_permissions()
        saved = get_settings(c.chat_id)
        if saved.get("autolock_active") and saved.get("autolock_saved"):
            perms = perms_from_saved(saved["autolock_saved"])
        await c.context.bot.restrict_chat_member(c.chat_id, target.user_id, perms)
    except TelegramError as e:
        return await c.reply(f"❌ خطا: {html.escape(e.message)}")
    db_exec("DELETE FROM mutes WHERE chat_id=? AND user_id=?", (c.chat_id, target.user_id))
    await c.reply(f"🔊 سکوت {mention(target.user_id, target.name)} برداشته شد.")


async def cmd_warn(c: Cmd):
    target, rest = await need_target(c, "طرز استفاده: ریپلای + <code>اخطار</code> یا <code>اخطار @username دلیل</code>")
    if not target or target.is_channel:
        return
    if (p := await protect(c.context, c.msg, target)):
        return await c.reply(p)
    row = db.execute("SELECT count FROM warns WHERE chat_id=? AND user_id=?",
                     (c.chat_id, target.user_id)).fetchone()
    count = (row[0] if row else 0) + 1
    reason = " ".join(rest)
    limit = warn_limit(c.chat_id)
    if count >= limit:
        ok, phrase = await apply_warn_penalty(c.context, c.chat_id, target.user_id)
        if not ok:
            return await c.reply("❌ به حداکثر اخطار رسید ولی ربات اجازه‌ی اعمال مجازات را ندارد (دسترسی بن/محدود کردن).")
        return await c.reply(f"⛔️ {mention(target.user_id, target.name)} به {fa(limit)} اخطار رسید و {phrase}.")
    db_exec("INSERT OR REPLACE INTO warns VALUES(?,?,?)", (c.chat_id, target.user_id, count))
    text = f"⚠️ {mention(target.user_id, target.name)} اخطار گرفت ({fa(count)}/{fa(limit)})."
    if reason:
        text += f"\n📝 دلیل: {html.escape(reason)}"
    await c.reply(text)


async def cmd_unwarn(c: Cmd):
    target, _ = await need_target(c, "طرز استفاده: ریپلای + <code>حذف اخطار</code>")
    if not target:
        return
    db_exec("DELETE FROM warns WHERE chat_id=? AND user_id=?", (c.chat_id, target.user_id))
    await c.reply(f"♻️ اخطارهای {mention(target.user_id, target.name)} پاک شد.")


async def cmd_banlist(c: Cmd):
    rows = db.execute("SELECT user_id FROM bans WHERE chat_id=?", (c.chat_id,)).fetchall()
    if not rows:
        return await c.reply("لیست مسدودها خالی است.")
    lines = [f"{i}. {mention(r[0])} — <code>{r[0]}</code>" for i, r in enumerate(rows[:50], 1)]
    await c.reply("⛔️ <b>لیست مسدودها:</b>\n" + "\n".join(lines))


async def cmd_mutelist(c: Cmd):
    now = int(time.time())
    db_exec("DELETE FROM mutes WHERE until!=0 AND until<?", (now,))
    rows = db.execute("SELECT user_id, until FROM mutes WHERE chat_id=?", (c.chat_id,)).fetchall()
    if not rows:
        return await c.reply("هیچ کاربری در سکوت نیست.")
    lines = []
    for i, (uid, until) in enumerate(rows[:50], 1):
        left = "دائمی" if until == 0 else f"{max(1, (until - now) // 60)} دقیقه مانده"
        lines.append(f"{i}. {mention(uid)} — {left}")
    await c.reply("🔇 <b>کاربران در سکوت:</b>\n" + "\n".join(lines))


MAX_DELETE = 1000


def _secs(v):
    return v.total_seconds() if hasattr(v, "total_seconds") else float(v)


async def bot_can_delete(c):
    """True اگر ربات حق «حذف پیام‌ها» دارد؛ وگرنه پیام خطا می‌دهد و False برمی‌گرداند"""
    try:
        me = await c.context.bot.get_chat_member(c.chat_id, c.context.bot.id)
    except TelegramError:
        return True                       # نتوانستیم بفهمیم؛ خود حذف را امتحان می‌کنیم
    if me.status == ChatMemberStatus.ADMINISTRATOR and getattr(me, "can_delete_messages", False):
        return True
    await c.reply("❌ ربات اجازه‌ی «حذف پیام‌ها» ندارد. این دسترسی را به ربات بدهید.")
    return False


async def delete_ids(bot, chat_id, ids):
    """حذف دسته‌ای (۱۰۰تا ۱۰۰تا) با رعایت محدودیت سرعت تلگرام"""
    ids = list(ids)
    for i in range(0, len(ids), 100):
        chunk = ids[i:i + 100]
        for _ in range(3):
            try:
                await bot.delete_messages(chat_id, chunk)
                break
            except RetryAfter as e:
                await asyncio.sleep(_secs(e.retry_after) + 1)
            except TelegramError as e:
                log.info("delete chunk error: %s", e)
                break


def auto_delete(msg, seconds):
    async def _job():
        await asyncio.sleep(seconds)
        try:
            await msg.delete()
        except TelegramError:
            pass
    asyncio.create_task(_job())


async def delete_last(c: Cmd, n: int):
    n = max(1, min(n, MAX_DELETE))
    cur = c.msg.message_id
    rows = db.execute("SELECT msg_id FROM msg_log WHERE chat_id=? AND msg_id<? ORDER BY msg_id DESC LIMIT ?",
                      (c.chat_id, cur, n)).fetchall()
    # از روی پیام‌های ثبت‌شده دقیقاً n پیام را پیدا می‌کنیم (پیام‌های ربات بینشان هم پاک می‌شود)
    start = rows[-1][0] if len(rows) == n else max(1, cur - n)
    await delete_ids(c.context.bot, c.chat_id, range(start, cur + 1))
    db_exec("DELETE FROM msg_log WHERE chat_id=? AND msg_id>=?", (c.chat_id, start))
    m = await c.context.bot.send_message(c.chat_id, f"🧹 {fa(n)} پیام آخر حذف شد.")
    auto_delete(m, 5)


async def cmd_delete(c: Cmd):
    """حذف 50  ← ۵۰ پیام آخر   |   ریپلای + حذف ← همان پیام"""
    if not await bot_can_delete(c):
        return
    if c.tokens and c.tokens[0].isdigit():
        return await delete_last(c, int(c.tokens[0]))
    reply = real_reply(c.msg)
    if reply and not c.tokens:
        return await delete_ids(c.context.bot, c.chat_id, [reply.message_id, c.msg.message_id])
    if not c.tokens:
        await c.reply(f"طرز استفاده:\n<code>حذف 50</code> — حذف ۵۰ پیام آخر (حداکثر {fa(MAX_DELETE)})\n"
                      "ریپلای + <code>حذف</code> — حذف همان پیام\n<code>پاکسازی</code> — حذف همه‌ی پیام‌ها")


# ── پاکسازی کامل ──
_pending_wipe = {}   # chat_id -> (user_id, expires)
_wipe_tasks = {}     # chat_id -> asyncio.Task


def _sender_id(msg):
    return msg.from_user.id if msg.from_user else 0


async def cmd_wipe(c: Cmd):
    if not await bot_can_delete(c):
        return
    if c.tokens and c.tokens[0].isdigit():          # «پاکسازی 50» هم مثل «حذف 50»
        return await delete_last(c, int(c.tokens[0]))
    if c.chat_id in _wipe_tasks:
        return await c.reply("⏳ پاکسازی در حال انجام است. برای توقف: <code>توقف پاکسازی</code>")
    _pending_wipe[c.chat_id] = (_sender_id(c.msg), time.time() + 60)
    await c.reply("⚠️ <b>همه‌ی پیام‌های گروه حذف می‌شود و قابل برگشت نیست!</b>\n"
                  "برای تأیید ظرف ۶۰ ثانیه بنویسید:\n<code>تایید پاکسازی</code>\n\n"
                  "ℹ️ تلگرام به ربات‌ها اجازه‌ی حذف پیام‌های قدیمی‌تر از ۴۸ ساعت را نمی‌دهد؛ "
                  "آن پیام‌ها را باید دستی پاک کرد.")


def _wipe_floor(chat_id, top_id):
    """پایین‌ترین شماره پیامی که ارزش امتحان دارد (پیام‌های قدیمی‌تر از ۴۸ ساعت قابل حذف نیستند)"""
    row = db.execute("SELECT first_seen FROM chats WHERE chat_id=?", (chat_id,)).fetchone()
    if not row or time.time() - row[0] < 48 * 3600:
        return 1          # ربات تازه آمده؛ از اول همه را امتحان می‌کنیم
    r = db.execute("SELECT MIN(msg_id) FROM msg_log WHERE chat_id=? AND ts>=?",
                   (chat_id, int(time.time()) - 48 * 3600)).fetchone()
    return max(1, (r[0] if r and r[0] else top_id) - 500)


async def _run_wipe(bot, chat_id, top_id, status):
    floor = _wipe_floor(chat_id, top_id)
    total = top_id - floor + 1
    cur, batches, fails = top_id, 0, 0
    try:
        while cur >= floor:
            lo = max(floor, cur - 99)
            try:
                await bot.delete_messages(chat_id, list(range(lo, cur + 1)))
                fails = 0
            except RetryAfter as e:
                await asyncio.sleep(_secs(e.retry_after) + 1)
                continue
            except TelegramError as e:
                fails += 1
                log.info("wipe chunk error: %s", e)
                if fails >= 30:
                    break
            cur = lo - 1
            batches += 1
            if batches % 50 == 0:
                done = top_id - cur
                try:
                    await status.edit_text(f"🧹 در حال پاکسازی... {fa(done * 100 // max(total, 1))}٪\n"
                                           "برای توقف: توقف پاکسازی")
                except TelegramError:
                    pass
            await asyncio.sleep(0.05)
        db_exec("DELETE FROM msg_log WHERE chat_id=?", (chat_id,))
        text = "✅ پاکسازی گروه تمام شد."
    except asyncio.CancelledError:
        text = "⏹ پاکسازی متوقف شد."
    finally:
        _wipe_tasks.pop(chat_id, None)
    try:
        await status.edit_text(text)
        auto_delete(status, 15)
    except TelegramError:
        pass


async def cmd_wipe_confirm(c: Cmd):
    pending = _pending_wipe.pop(c.chat_id, None)
    if not pending or pending[1] < time.time():
        return await c.reply("اول بنویسید <code>پاکسازی</code>.")
    if pending[0] != _sender_id(c.msg):
        _pending_wipe[c.chat_id] = pending
        return await c.reply("فقط مدیری که درخواست پاکسازی داده می‌تواند تأیید کند.")
    status = await c.context.bot.send_message(c.chat_id, "🧹 پاکسازی شروع شد...\nبرای توقف: توقف پاکسازی")
    _wipe_tasks[c.chat_id] = asyncio.create_task(
        _run_wipe(c.context.bot, c.chat_id, c.msg.message_id, status))


async def cmd_wipe_stop(c: Cmd):
    task = _wipe_tasks.get(c.chat_id)
    if not task:
        return await c.reply("پاکسازی‌ای در جریان نیست.")
    task.cancel()


def _pin_error(e: TelegramError) -> str:
    m = (e.message or "").lower()
    if "not enough rights" in m or "admin" in m:
        return "❌ ربات اجازه‌ی «سنجاق پیام» ندارد. در تنظیمات ادمین‌ها این دسترسی را به ربات بدهید."
    if "not found" in m:
        return "❌ پیام پیدا نشد (شاید پاک شده باشد)."
    return f"❌ خطا: {html.escape(e.message)}"


async def cmd_pin(c: Cmd):
    """ریپلای + پین/سنجاق ← سنجاق بی‌صدا   |   ریپلای + پین اعلان ← سنجاق با اعلان برای همه"""
    reply = real_reply(c.msg)
    if not reply:
        return await c.reply("📌 روی پیامی که می‌خواهید سنجاق شود <b>ریپلای</b> کنید و بنویسید <code>پین</code> یا <code>سنجاق</code>.\n"
                             "برای اینکه به همه اعلان برود: <code>پین اعلان</code>")
    notify = any(t in ("اعلان", "با", "نوتیف", "notify") for t in c.tokens)
    try:
        await reply.pin(disable_notification=not notify)
    except TelegramError as e:
        return await c.reply(_pin_error(e))
    done = await c.reply_msg(f"📌 پیام سنجاق شد{' و به همه اعلان رفت' if notify else ''}.")
    # دستور مدیر و پیام تأیید بعد از چند ثانیه پاک می‌شوند تا گروه شلوغ نشود
    auto_delete(c.msg, 5)
    if done:
        auto_delete(done, 5)


async def cmd_unpin(c: Cmd):
    reply = real_reply(c.msg)
    try:
        if reply:
            await reply.unpin()
        else:
            await c.context.bot.unpin_chat_message(c.chat_id)   # آخرین پیام سنجاق‌شده
    except TelegramError as e:
        return await c.reply(_pin_error(e))
    await c.reply("📍 سنجاق برداشته شد.")


async def cmd_unpin_all(c: Cmd):
    try:
        await c.context.bot.unpin_all_chat_messages(c.chat_id)
    except TelegramError as e:
        return await c.reply(_pin_error(e))
    await c.reply("📍 همه‌ی پیام‌های سنجاق‌شده برداشته شد.")


def find_lock(tokens):
    """«فروارد غیرفعال» ← ('فروارد', 'lock_forward', False)؛ بدون وضعیت: value=None"""
    toks = list(tokens)
    value = None
    if len(toks) >= 2 and toks[-2] == "غیر" and toks[-1] == "فعال":
        toks = toks[:-2] + ["غیرفعال"]
    if toks and toks[-1].lower() in OFF_WORDS:
        value, toks = False, toks[:-1]
    elif toks and toks[-1].lower() in ON_WORDS:
        value, toks = True, toks[:-1]
    if len(toks) >= 2 and toks[-1] == "شود":
        toks = toks[:-1]
    name = " ".join(toks).strip().lower()
    name = LOCK_ALIASES.get(name, name)
    return name, LOCK_NAMES.get(name), value


def _lock_help():
    return ("قفل‌های موجود: " + "، ".join(LOCK_NAMES) +
            "\nمثال:\n<code>قفل لینک</code> (فعال)\n<code>قفل لینک غیرفعال</code>\n"
            "<code>باز کردن لینک</code>\nیا از دکمه‌های <code>تنظیمات</code> استفاده کنید.")


async def _lock(c: Cmd, default: bool):
    name, key, value = find_lock(c.tokens)
    if not key:
        return await c.reply(_lock_help())
    if value is None:
        value = default
    elif default is False:      # «باز کردن لینک فعال» بی‌معنی است؛ همان باز کردن حساب می‌شود
        value = False
    set_setting(c.chat_id, key, value)
    await c.reply(f"{'🔒' if value else '🔓'} قفل {name} {'✓ فعال شد' if value else '✗ غیرفعال شد'}.")
    await refresh_panel(c.context.bot, c.chat_id)


async def cmd_lock(c: Cmd):
    await _lock(c, True)


async def cmd_unlock(c: Cmd):
    await _lock(c, False)


# ───────────────────────── پنل تنظیمات (دکمه‌ای) ─────────────────────────
_panels = {}   # chat_id -> message_id آخرین پنل تنظیمات


def panel_items():
    return [(f"قفل {n}", k) for n, k in LOCK_NAMES.items()] + TOGGLE_ITEMS


def panel_markup(chat_id, back=False):
    s = get_settings(chat_id)
    btns = []
    for label, key in panel_items():
        cur = bool(s.get(key))
        # یک دکمه برای هر مورد: «قفل لینک : ✓»؛ با کلیک به «قفل لینک : ✗» تبدیل می‌شود
        # مقدار جدید داخل دکمه است؛ پنل کهنه هم خراب نمی‌شود
        btns.append(InlineKeyboardButton(f"{label} : {'✓' if cur else '✗'}",
                                         callback_data=f"tg:{key}:{0 if cur else 1}"))
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]          # هر ردیف دو دکمه
    if back:
        rows.append([InlineKeyboardButton("🔙 بازگشت", callback_data="mn:main")])
    else:
        rows.append([InlineKeyboardButton("❌ بستن", callback_data="tg:close")])
    return InlineKeyboardMarkup(rows)


def panel_text(chat_id=0):
    return ("⚙️ <b>تنظیمات گروه</b>\n"
            "روی هر دکمه بزنید تا فعال/غیرفعال شود.\n"
            "✓ = فعال    ✗ = غیرفعال\n"
            f"🛡 تشخیص عکس مستهجن: {'✓' if ap.IMAGE_ENABLED else '✗'}   ⚠️ حداکثر اخطار: {fa(warn_limit(chat_id)) if chat_id else fa(MAX_WARNS)}")


async def cmd_settings(c: Cmd):
    old = _panels.pop(c.chat_id, None)
    if old:                                    # فقط یک پنل زنده داشته باشیم
        try:
            await c.context.bot.delete_message(c.chat_id, old[0])
        except TelegramError:
            pass
    try:
        m = await c.msg.reply_html(panel_text(c.chat_id), reply_markup=panel_markup(c.chat_id))
        _panels[c.chat_id] = (m.message_id, False)
    except TelegramError as e:
        log.warning("panel failed: %s", e)


async def refresh_panel(bot, chat_id):
    """بعد از تغییر با دستور متنی، پنل باز را هم به‌روز می‌کند"""
    entry = _panels.get(chat_id)
    if not entry:
        return
    mid, back = entry
    try:
        await bot.edit_message_reply_markup(chat_id, mid, reply_markup=panel_markup(chat_id, back=back))
    except TelegramError:
        pass    # پیام پاک شده یا تغییری نکرده


async def on_panel_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not q or not q.message:
        return
    chat_id = q.message.chat.id
    uid = q.from_user.id
    admins = await get_admins(context, chat_id)
    if uid not in admins:
        _admin_cache.pop(chat_id, None)        # شاید تازه ادمین شده
        admins = await get_admins(context, chat_id)
    if uid not in admins:
        return await q.answer("⛔️ فقط مدیران گروه می‌توانند تنظیمات را تغییر دهند.", show_alert=True)
    parts = q.data.split(":")
    if parts[1] == "close":
        _panels.pop(chat_id, None)
        await q.answer()
        try:
            await q.message.delete()
        except TelegramError:
            pass
        return
    key, value = parts[1], parts[2] == "1"
    labels = {k: l for l, k in panel_items()}
    if key not in labels:
        return await q.answer()
    set_setting(chat_id, key, value)
    kbd = q.message.reply_markup.inline_keyboard if q.message.reply_markup else []
    back = any(b.callback_data == "mn:main" for r in kbd for b in r)
    _panels[chat_id] = (q.message.message_id, back)
    await q.answer(f"{labels[key]}: {'✓ فعال' if value else '✗ غیرفعال'}")
    try:
        await q.edit_message_reply_markup(reply_markup=panel_markup(chat_id, back=back))
    except TelegramError:
        pass


def _split_words(text):
    """«فیلتر کلمه۱، کلمه۲» ← چند کلمه با یک دستور"""
    return [w.strip().lower() for w in re.split(r"[،,\n]+", text) if w.strip()]


async def cmd_filter(c: Cmd):
    words = _split_words(c.args)
    if not words:
        return await c.reply("مثال:\n<code>فیلتر سکسی</code>\n<code>فیلتر کلمه۱، کلمه۲، کلمه۳</code>\n"
                             f"پیام‌های دارای این کلمات پاک می‌شود و فرستنده اخطار می‌گیرد؛ "
                             f"با {fa(warn_limit(c.chat_id))} اخطار مجازات اعمال می‌شود (منو ← تنظیم اخطار).")
    for w in words:
        db_exec("INSERT OR IGNORE INTO filters VALUES(?,?)", (c.chat_id, w))
    shown = "، ".join(f"«{html.escape(w)}»" for w in words)
    await c.reply(f"🚫 {shown} فیلتر شد.\nهر کس بنویسد: پیامش پاک می‌شود + اخطار؛ "
                  f"با {fa(warn_limit(c.chat_id))} اخطار مجازات اعمال می‌شود (منو ← تنظیم اخطار).")


async def cmd_unfilter(c: Cmd):
    words = _split_words(c.args)
    if not words:
        return await c.reply("مثال: <code>حذف فیلتر سکسی</code>")
    removed = 0
    for w in words:
        removed += db_exec("DELETE FROM filters WHERE chat_id=? AND word=?", (c.chat_id, w)).rowcount
    if not removed:
        return await c.reply("این کلمه در لیست فیلتر نبود. لیست: <code>لیست فیلتر</code>")
    await c.reply("✅ " + "، ".join(f"«{html.escape(w)}»" for w in words) + " از فیلتر خارج شد.")


async def cmd_filterlist(c: Cmd):
    rows = db.execute("SELECT word FROM filters WHERE chat_id=?", (c.chat_id,)).fetchall()
    if not rows:
        return await c.reply("هیچ کلمه‌ای فیلتر نشده.")
    await c.reply("🚫 <b>کلمات فیلتر شده:</b>\n" + "\n".join(f"• {html.escape(r[0])}" for r in rows))


def _on_off(tokens):
    t = " ".join(tokens).lower().strip()
    if t in ("روشن", "فعال", "on"):
        return True
    if t in ("خاموش", "غیرفعال", "غیر فعال", "off"):
        return False
    return None


async def cmd_welcome(c: Cmd):
    v = _on_off(c.tokens)
    if v is None:
        return await c.reply("مثال: <code>خوش آمد روشن</code> یا <code>خوش آمد خاموش</code>")
    set_setting(c.chat_id, "welcome", v)
    await c.reply(f"👋 پیام خوش‌آمد {'✓ فعال' if v else '✗ غیرفعال'} شد.")
    await refresh_panel(c.context.bot, c.chat_id)


async def cmd_set_welcome(c: Cmd):
    if not c.args.strip():
        return await c.reply("مثال:\n<code>تنظیم خوش آمد سلام {name} به {group} خوش اومدی</code>")
    set_setting(c.chat_id, "welcome_text", c.args.strip())
    await c.reply("✅ متن خوش‌آمد ذخیره شد.")


async def cmd_antiflood(c: Cmd):
    v = _on_off(c.tokens)
    if v is None:
        return await c.reply("مثال: <code>ضد اسپم روشن</code> یا <code>ضد اسپم خاموش</code>")
    set_setting(c.chat_id, "antiflood", v)
    await c.reply(f"🛡 ضد اسپم {'✓ فعال' if v else '✗ غیرفعال'} شد.")
    await refresh_panel(c.context.bot, c.chat_id)


def fa_date(ts):
    n = datetime.fromtimestamp(ts, TEHRAN)
    jy, jm, jd = gregorian_to_jalali(n.year, n.month, n.day)
    return f"{fa(jd)} {J_MONTHS[jm - 1]} {fa(jy)}"


def _in_group(cm):
    return (cm.status in (ChatMemberStatus.OWNER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.MEMBER)
            or (cm.status == ChatMemberStatus.RESTRICTED and getattr(cm, "is_member", False)))


INSTALL_DEFAULTS = {"lock_link": True, "lock_file": True, "clean_service": True, "lock_bots": True,
                    "lock_botadder": True, "lock_tabchi": True, "lock_public_cmds": True, "welcome": True}


async def on_my_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """وقتی خود ربات در گروه ادمین شد: فعال‌سازی قفل‌های پیش‌فرض (فقط بار اول) و پیام نصب"""
    cm = update.my_chat_member
    if not cm or cm.chat.type not in ("group", "supergroup"):
        return
    new, old = cm.new_chat_member.status, cm.old_chat_member.status
    if new != ChatMemberStatus.ADMINISTRATOR or old == ChatMemberStatus.ADMINISTRATOR:
        return
    chat_id = cm.chat.id
    s = get_settings(chat_id)
    if not s.get("installed"):
        for k, v in INSTALL_DEFAULTS.items():
            set_setting(chat_id, k, v)
        set_setting(chat_id, "installed", True)
        s = get_settings(chat_id)
    owner, admins = None, []
    try:
        for a in await context.bot.get_chat_administrators(chat_id):
            if a.user.is_bot:
                continue
            if a.status == ChatMemberStatus.OWNER:
                owner = a.user.id
            else:
                admins.append(a.user.id)
    except TelegramError as e:
        log.info("get admins failed: %s", e)
    ico = lambda k: "✅" if s.get(k) else "❌"
    st = lambda k: "فعال" if s.get(k) else "غیرفعال"
    rows = [("قفل لینک", "lock_link"), ("قفل فایل", "lock_file"), ("قفل سرویس تلگرام", "clean_service"),
            ("قفل ورود ربات", "lock_bots"), ("قفل اد کننده ربات", "lock_botadder"), ("قفل تبچی", "lock_tabchi"),
            ("قفل دستورات عمومی", "lock_public_cmds"), ("خوش‌آمدگویی", "welcome")]
    text = ["🔰 <b>ربات با موفقیت در گروه نصب شد</b>", ""]
    text.append(f"👤 مالک گروه : <code>{owner}</code>" if owner else "👤 مالک گروه : نامشخص")
    if admins:
        shown = admins[:15]
        extra = f" و {fa(len(admins) - 15)} نفر دیگر" if len(admins) > 15 else ""
        text.append("👮 ادمین‌ها : " + "، ".join(f"<code>{a}</code>" for a in shown) + extra)
    text += ["", "🛠 بطور پیشفرض قفل های زیر در گروه شما فعال شد :", ""]
    text += [f"{ico(k)} {n} {st(k)}" for n, k in rows]
    text += ["", "📚 برای مشاهده راهنما از دستور <code>راهنما</code> استفاده نمایید",
             "⚙️ برای دریافت پنل تنظیمات دستور <code>پنل</code> را ارسال نمایید."]
    try:
        await context.bot.send_message(chat_id, "\n".join(text), parse_mode="HTML")
    except TelegramError as e:
        log.info("install message failed: %s", e)


async def on_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """هر بار کسی عضو گروه شد (با لینک، افزوده شدن، ...) تاریخ دقیقش ثبت می‌شود"""
    cm = update.chat_member
    if not cm or cm.chat.type not in ("group", "supergroup"):
        return
    user = cm.new_chat_member.user
    if user.is_bot or _in_group(cm.old_chat_member) or not _in_group(cm.new_chat_member):
        return
    save_user(user)
    db_exec("INSERT INTO user_stats(chat_id,user_id,msgs,joined,exact) VALUES(?,?,0,?,1) "
            "ON CONFLICT(chat_id,user_id) DO UPDATE SET joined=excluded.joined, exact=1",
            (cm.chat.id, user.id, int(cm.date.timestamp())))


def user_stats(chat_id, user_id):
    row = db.execute("SELECT msgs, joined, exact FROM user_stats WHERE chat_id=? AND user_id=?",
                     (chat_id, user_id)).fetchone()
    return row or (0, None, 0)


def _msg_kinds(msg):
    k = ["total"]
    if msg.forward_origin:
        k.append("forward")
    if msg.video:
        k.append("video")
    if msg.video_note:
        k.append("videonote")
    if msg.audio:
        k.append("audio")
    if msg.voice:
        k.append("voice")
    if msg.photo:
        k.append("photo")
    if msg.animation:
        k.append("gif")
    if msg.sticker:
        k.append("astick" if (msg.sticker.is_animated or msg.sticker.is_video) else "sticker")
    return k


def count_daily(msg):
    """آمار امروز (به وقت تهران): تعداد پیام هر نفر و هر نوع پیام"""
    if msg.new_chat_members or msg.left_chat_member or msg.pinned_message:
        return
    day = now_tehran().strftime("%Y-%m-%d")
    cid = msg.chat.id
    db.execute("INSERT INTO day_users VALUES(?,?,?,1) ON CONFLICT(chat_id,day,user_id) DO UPDATE SET msgs=msgs+1",
               (cid, day, msg.from_user.id))
    for kind in _msg_kinds(msg):
        db.execute("INSERT INTO day_kinds VALUES(?,?,?,1) ON CONFLICT(chat_id,day,kind) DO UPDATE SET n=n+1",
                   (cid, day, kind))
    if random.random() < 0.01:        # گاهی آمار قدیمی‌تر از ۶۰ روز را پاک کن
        old = (now_tehran() - timedelta(days=60)).strftime("%Y-%m-%d")
        db.execute("DELETE FROM day_users WHERE day<?", (old,))
        db.execute("DELETE FROM day_kinds WHERE day<?", (old,))


WEEKDAYS = ["دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه"]   # Monday=0
RANK_ICONS = [("🥇", "اول"), ("🥈", "دوم"), ("🥉", "سوم")]


async def cmd_stats(c: Cmd):
    n = now_tehran()
    day = n.strftime("%Y-%m-%d")
    top = db.execute("SELECT user_id, msgs FROM day_users WHERE chat_id=? AND day=? ORDER BY msgs DESC LIMIT 3",
                     (c.chat_id, day)).fetchall()
    kinds = dict(db.execute("SELECT kind, n FROM day_kinds WHERE chat_id=? AND day=?", (c.chat_id, day)).fetchall())
    g = lambda k: kinds.get(k, 0)
    lines = ["✅ <b>فعالیت های امروز :</b>", "",
             f"▪️ {WEEKDAYS[n.weekday()]} {fa_date(n.timestamp())}",
             f"▪️ ساعت : {fa(n.strftime('%H:%M:%S'))}", "",
             "✅ <b>فعال ترین اعضای گروه:</b>", ""]
    for i, (icon, word) in enumerate(RANK_ICONS):
        if i < len(top):
            uid, cnt = top[i]
            nm = user_name(uid) or "--"
            who = mention(uid, nm) if nm != "--" else "--"
            lines += [f"{icon} نفر {word} : {who}", f" \u200f┘─ ( {cnt} پیام  )", ""]
        elif i < 2:
            lines += [f"{icon} نفر {word} : --", " \u200f┘─ ( 0 پیام  )", ""]
    lines += [f"▪️ کل پیام ها : {g('total')}",
              f"▪️ پیام فورواردی : {g('forward')}",
              f"▪️ فیلم : {g('video')}",
              f"▪️ فیلم سلفی : {g('videonote')}",
              f"▪️ آهنگ : {g('audio')}",
              f"▪️ ویس : {g('voice')}",
              f"▪️ عکس : {g('photo')}",
              f"▪️ گیف : {g('gif')}",
              f"▪️ استیکر : {g('sticker')}",
              f"▪️ استیکر متحرک : {g('astick')}"]
    await c.reply("\n".join(lines))


async def cmd_id(c: Cmd):
    reply = real_reply(c.msg)
    username = None
    if reply and reply.from_user:
        u = reply.from_user
        uid, name, username = u.id, u.full_name, u.username
    elif c.tokens:
        target, _, err = await resolve_target(c.context, c.msg, c.tokens)
        if not target or target.is_channel:
            return await c.reply(err if err not in (None, "usage", "ignore") else
                                 "طرز استفاده: <code>آیدی</code> یا ریپلای + <code>آیدی</code> یا <code>آیدی @username</code>")
        uid, name = target.user_id, target.name
        row = db.execute("SELECT username FROM users WHERE user_id=?", (uid,)).fetchone()
        username = row[0] if row else None
    else:
        u = c.msg.from_user
        uid, name, username = u.id, u.full_name, u.username
    msgs, joined, exact = user_stats(c.chat_id, uid)
    text = (f"👤 {mention(uid, name)}\n"
            f"🆔 آیدی عددی کاربر : <code>{uid}</code>\n"
            f"🔗 یوزرنیم : {'@' + html.escape(username) if username else 'ندارد'}\n"
            f"✉️ تعداد پیام ها : {fa(msgs)}\n"
            f"📅 تاریخ عضویت در گروه : {fa_date(joined) if joined else 'نامشخص'}")
    if not exact:
        text += ("\n\nℹ️ تلگرام تاریخ عضویت اعضای قدیمی را به ربات نمی‌دهد"
                 + ("؛ این تاریخ، اولین باری است که ربات این کاربر را در گروه دیده." if joined else ".")
                 + "\nعضوهایی که از حالا به بعد وارد گروه شوند با تاریخ دقیق ثبت می‌شوند.")
    await c.reply(text)


async def cmd_info(c: Cmd):
    target, _ = await need_target(c, "ریپلای + <code>اطلاعات</code> یا <code>اطلاعات @username</code>")
    if not target:
        return
    warns = db.execute("SELECT count FROM warns WHERE chat_id=? AND user_id=?",
                       (c.chat_id, target.user_id)).fetchone()
    try:
        member = await c.context.bot.get_chat_member(c.chat_id, target.user_id)
        status = {
            ChatMemberStatus.OWNER: "سازنده 👑", ChatMemberStatus.ADMINISTRATOR: "مدیر 🛡",
            ChatMemberStatus.MEMBER: "عضو", ChatMemberStatus.RESTRICTED: "محدود/سکوت 🔇",
            ChatMemberStatus.LEFT: "خارج شده", ChatMemberStatus.BANNED: "مسدود ⛔️",
        }.get(member.status, member.status)
    except TelegramError:
        status = "نامشخص"
    await c.reply(f"👤 {mention(target.user_id, target.name)}\n🆔 <code>{target.user_id}</code>\n"
                  f"📊 وضعیت: {status}\n⚠️ اخطار: {warns[0] if warns else 0}/{warn_limit(c.chat_id)}")


# ───────────────────────── ارتقا / عزل ادمین ─────────────────────────
ADMIN_RIGHTS = ["can_manage_chat", "can_delete_messages", "can_restrict_members",
                "can_pin_messages", "can_invite_users", "can_manage_video_chats"]


async def sender_can_promote(c: Cmd):
    """فقط سازنده یا ادمینی که حق «افزودن ادمین» دارد"""
    u = c.msg.from_user
    if c.msg.sender_chat or u is None or u.id == ANON_ADMIN_BOT_ID:
        await c.reply("🕶 برای این دستور باید از حالت «ادمین ناشناس» خارج شوید.")
        return False
    try:
        m = await c.context.bot.get_chat_member(c.chat_id, u.id)
    except TelegramError:
        return False
    if m.status == ChatMemberStatus.OWNER or (
            m.status == ChatMemberStatus.ADMINISTRATOR and getattr(m, "can_promote_members", False)):
        return True
    await c.reply("⛔️ فقط سازنده‌ی گروه یا ادمین‌هایی که اجازه‌ی «افزودن ادمین» دارند می‌توانند این کار را بکنند.")
    return False


async def cmd_promote(c: Cmd):
    target, rest = await need_target(
        c, "طرز استفاده:\nریپلای + <code>ارتقا ادمین</code>\n<code>افزودن ادمین @username</code>\n"
           "با لقب: <code>ارتقا ادمین @username ناظر</code>")
    if not target or target.is_channel:
        return
    if target.user_id == c.context.bot.id:
        return await c.reply("😄 من خودم ادمینم!")
    if not await sender_can_promote(c):
        return
    bot = c.context.bot
    try:
        member = await bot.get_chat_member(c.chat_id, target.user_id)
        if member.status in (ChatMemberStatus.OWNER, ChatMemberStatus.ADMINISTRATOR):
            return await c.reply(f"ℹ️ {mention(target.user_id, target.name)} از قبل ادمین است.")
        if member.status in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED):
            return await c.reply("❗️ این کاربر عضو گروه نیست.")
        me = await bot.get_chat_member(c.chat_id, bot.id)
        if not getattr(me, "can_promote_members", False):
            return await c.reply("❌ ربات اجازه‌ی «افزودن ادمین» ندارد. این دسترسی را به ربات بدهید.")
        # فقط دسترسی‌هایی را می‌دهیم که خود ربات دارد (وگرنه تلگرام خطا می‌دهد)
        rights = {r: bool(getattr(me, r, False)) for r in ADMIN_RIGHTS}
        rights["can_manage_chat"] = True
        await bot.promote_chat_member(c.chat_id, target.user_id, **rights)
    except TelegramError as e:
        return await c.reply(f"❌ خطا: {html.escape(e.message)}")
    _admin_cache.pop(c.chat_id, None)
    text = f"⭐️ {mention(target.user_id, target.name)} ادمین گروه شد."
    title = " ".join(rest)[:16]
    if title:
        try:
            await bot.set_chat_administrator_custom_title(c.chat_id, target.user_id, title)
            text += f"\n🏷 لقب: {html.escape(title)}"
        except TelegramError:
            text += "\n(تنظیم لقب ممکن نشد)"
    await c.reply(text)


async def cmd_demote(c: Cmd):
    target, _ = await need_target(c, "طرز استفاده: ریپلای + <code>عزل ادمین</code> یا <code>حذف ادمین @username</code>")
    if not target or target.is_channel:
        return
    if target.user_id == c.context.bot.id:
        return await c.reply("😅 نمی‌تونم خودم رو عزل کنم.")
    if not await sender_can_promote(c):
        return
    bot = c.context.bot
    try:
        member = await bot.get_chat_member(c.chat_id, target.user_id)
        if member.status == ChatMemberStatus.OWNER:
            return await c.reply("👑 سازنده‌ی گروه را نمی‌شود عزل کرد.")
        if member.status != ChatMemberStatus.ADMINISTRATOR:
            return await c.reply(f"ℹ️ {mention(target.user_id, target.name)} ادمین نیست.")
        await bot.promote_chat_member(c.chat_id, target.user_id)  # بدون هیچ دسترسی = عزل
    except TelegramError as e:
        return await c.reply(f"❌ خطا: {html.escape(e.message)}\n"
                             "(ربات فقط ادمین‌هایی را می‌تواند عزل کند که خودش ارتقا داده باشد)")
    _admin_cache.pop(c.chat_id, None)
    await c.reply(f"🔻 {mention(target.user_id, target.name)} از ادمینی عزل شد.")


# ───────────────────────── لقب ادمین ─────────────────────────
async def _title_target(c: Cmd, usage):
    target, rest = await need_target(c, usage)
    if not target or target.is_channel:
        return None, None
    if not await sender_can_promote(c):
        return None, None
    try:
        member = await c.context.bot.get_chat_member(c.chat_id, target.user_id)
    except TelegramError as e:
        await c.reply(f"❌ خطا: {html.escape(e.message)}")
        return None, None
    if member.status == ChatMemberStatus.OWNER:
        await c.reply("👑 لقب سازنده‌ی گروه را فقط خودش می‌تواند تغییر دهد.")
        return None, None
    if member.status != ChatMemberStatus.ADMINISTRATOR:
        await c.reply(f"ℹ️ تلگرام فقط برای ادمین‌ها لقب می‌گذارد.\n"
                      f"اول {mention(target.user_id, target.name)} را با <code>ارتقا ادمین</code> ادمین کنید.")
        return None, None
    return target, rest


async def cmd_set_title(c: Cmd):
    usage = ("طرز استفاده:\nریپلای + <code>تنظیم لقب ناظر</code>\n"
             "<code>تنظیم لقب @username ناظر</code>\n(حداکثر ۱۶ حرف، بدون ایموجی)")
    reply = real_reply(c.msg)
    if reply and not c.args.strip():
        return await c.reply(usage)
    target, rest = await _title_target(c, usage)
    if not target:
        return
    title = c.args.strip() if reply else " ".join(rest).strip()
    if not title:
        return await c.reply(usage)
    if len(title) > 16:
        return await c.reply(f"❗️ لقب حداکثر ۱۶ حرف می‌تواند باشد (این {fa(len(title))} حرف است).")
    try:
        await c.context.bot.set_chat_administrator_custom_title(c.chat_id, target.user_id, title)
    except TelegramError as e:
        return await c.reply(f"❌ خطا: {html.escape(e.message)}\n"
                             "(ربات فقط برای ادمین‌هایی که خودش ارتقا داده می‌تواند لقب بگذارد؛ ایموجی هم مجاز نیست)")
    await c.reply(f"🏷 لقب {mention(target.user_id, target.name)} شد: <b>{html.escape(title)}</b>")


async def cmd_del_title(c: Cmd):
    target, _ = await _title_target(c, "طرز استفاده: ریپلای + <code>حذف لقب</code> یا <code>حذف لقب @username</code>")
    if not target:
        return
    try:
        await c.context.bot.set_chat_administrator_custom_title(c.chat_id, target.user_id, "")
    except TelegramError as e:
        return await c.reply(f"❌ خطا: {html.escape(e.message)}\n"
                             "(ربات فقط لقب ادمین‌هایی را که خودش ارتقا داده می‌تواند تغییر دهد)")
    await c.reply(f"🏷 لقب {mention(target.user_id, target.name)} حذف شد.")


# ───────────────────────── ضد پورن ─────────────────────────
WARN_MODES = {"kick": "حالت اخراج", "mute": "حالت سکوت دائم", "tmute": "حالت سکوت موقت"}
LIMIT_MODES = {"delete": "حذف پیام‌های اضافه", "tmute": "سکوت موقت", "kick": "اخراج"}
LIMIT_WINDOWS = [10, 30, 60, 300, 600, 1800, 3600]   # ثانیه


def fmt_seconds(sec):
    sec = int(sec)
    return f"{sec} ثانیه" if sec < 60 else fmt_minutes(sec // 60)


TMUTE_PRESETS = [10, 30, 60, 180, 360, 720, 1440]   # دقیقه


TG_LINK_RE = re.compile(r"(?:https?://)?(?:t|telegram)\.me/|telegram\.dog/|tg://|t\.me\b", re.I)


def is_tabchi(msg, ents, content):
    """تبلیغ کانال/گروه: لینک تلگرامی (متن یا هایپرلینک) یا فوروارد از کانال"""
    if TG_LINK_RE.search(content):
        return True
    for e in ents:
        if e.type == MessageEntity.TEXT_LINK and e.url and TG_LINK_RE.search(e.url):
            return True
    fo = getattr(msg, "forward_origin", None)
    return bool(fo and getattr(fo, "type", "") in ("channel", "chat"))


def warn_limit(chat_id):
    return max(1, int(get_settings(chat_id).get("max_warns") or MAX_WARNS))


def warn_consequence(chat_id):
    s = get_settings(chat_id)
    mode = s.get("warn_mode", "kick")
    if mode == "mute":
        return "برای همیشه ساکت می‌شوید"
    if mode == "tmute":
        return f"{fa(fmt_minutes(int(s.get('warn_tmute_min', 60))))} ساکت می‌شوید"
    return "اخراج می‌شوید"


async def apply_warn_penalty(context, chat_id, user_id):
    """مجازات رسیدن به حداکثر اخطار طبق «تنظیم اخطار». خروجی: (موفق؟، عبارت نتیجه)"""
    s = get_settings(chat_id)
    mode = s.get("warn_mode", "kick")
    try:
        if mode == "mute":
            await mute_user(context, chat_id, user_id, None)
            phrase = "برای همیشه سکوت شد"
        elif mode == "tmute":
            m = int(s.get("warn_tmute_min", 60))
            await mute_user(context, chat_id, user_id, m)
            phrase = f"{fa(fmt_minutes(m))} سکوت شد"
        else:
            await context.bot.ban_chat_member(chat_id, user_id)
            db_exec("INSERT OR IGNORE INTO bans VALUES(?,?)", (chat_id, user_id))
            phrase = "اخراج و مسدود شد"
    except TelegramError as e:
        log.info("warn penalty failed: %s", e)
        return False, ""
    db_exec("DELETE FROM warns WHERE chat_id=? AND user_id=?", (chat_id, user_id))
    return True, phrase


def add_warn(chat_id, user_id):
    row = db.execute("SELECT count FROM warns WHERE chat_id=? AND user_id=?", (chat_id, user_id)).fetchone()
    count = (row[0] if row else 0) + 1
    db_exec("INSERT OR REPLACE INTO warns VALUES(?,?,?)", (chat_id, user_id, count))
    return count


async def warn_user(context, chat_id, user_id, name, why):
    """اخطار به کاربر (بدون حذف پیام) + مجازات در صورت رسیدن به حد + اطلاع‌رسانی موقت"""
    count = add_warn(chat_id, user_id)
    limit = warn_limit(chat_id)
    who = mention(user_id, name)
    if count >= limit:
        ok, phrase = await apply_warn_penalty(context, chat_id, user_id)
        text = f"🚫 {who} به دلیل {why} {phrase}." if ok else f"⚠️ {who} به حد اخطار رسید ({why}) اما اجرای مجازات ممکن نشد."
    else:
        text = f"⚠️ {who} اخطار ({fa(count)}/{fa(limit)}): {why}"
    try:
        n = await context.bot.send_message(chat_id, text, parse_mode="HTML")
        asyncio.get_event_loop().call_later(30, lambda: asyncio.ensure_future(_safe_delete(n)))
    except TelegramError:
        pass


async def _safe_delete(m):
    try:
        await m.delete()
    except TelegramError:
        pass


async def punish(context, msg, why: str, icon: str = "🚫"):
    """حذف پیام + اخطار؛ با رسیدن به MAX_WARNS بن"""
    chat_id = msg.chat.id
    try:
        await msg.delete()
    except TelegramError as e:
        log.info("delete failed: %s", e)
    u = msg.from_user
    if not u:
        return
    who = mention(u.id, u.full_name)
    count = add_warn(chat_id, u.id)
    limit = warn_limit(chat_id)
    if count >= limit:
        ok, phrase = await apply_warn_penalty(context, chat_id, u.id)
        if ok:
            text = f"{icon}⛔️ پیام {who} به دلیل {why} حذف شد.\nبه {fa(limit)} اخطار رسید و <b>{phrase}</b>."
        else:
            text = f"{icon} پیام {who} به دلیل {why} حذف شد. (اعمال مجازات ممکن نشد؛ ربات دسترسی ندارد)"
    else:
        text = (f"{icon} پیام {who} به دلیل {why} حذف شد.\n"
                f"⚠️ اخطار {fa(count)} از {fa(limit)} — با {fa(limit)} اخطار {warn_consequence(chat_id)}.")
    try:
        notice = await context.bot.send_message(chat_id, text, parse_mode="HTML")
        auto_delete(notice, 30)
    except TelegramError:
        pass


async def punish_porn(context, msg, media: bool, detail=None):
    why = "محتوای مستهجن" if media else "کلمات نامناسب"
    if media and detail:        # برای تنظیم دقیق‌تر: برچسب و امتیاز مدل را هم نشان می‌دهیم
        why += " (" + "، ".join(f"{c} {sc}" for c, sc in detail[:3]) + ")"
    await punish(context, msg, why, icon="🔞")


async def cmd_antiporn(c: Cmd):
    v = _on_off(c.tokens)
    if v is None:
        state = "✅ فعال" if ap.IMAGE_ENABLED else "❌ غیرفعال (پکیج nudenet نصب نیست)"
        return await c.reply("مثال: <code>ضد پورن روشن</code> یا <code>ضد پورن خاموش</code>\n"
                             f"تشخیص تصویر با هوش مصنوعی: {state}")
    set_setting(c.chat_id, "antiporn", v)
    extra = "" if ap.IMAGE_ENABLED or not v else \
        "\n⚠️ پکیج nudenet نصب نیست؛ فعلاً فقط متن و لینک بررسی می‌شود."
    await c.reply(f"🔞 ضد پورن {'✓ فعال' if v else '✗ غیرفعال'} شد.{extra}")
    await refresh_panel(c.context.bot, c.chat_id)


# ───────────────────────── نجوا (اینلاین) ─────────────────────────
# نوشتن:  @یوزرنیم‌ربات  متن پیام  @یوزرنیم‌گیرنده  (یا آیدی عددی)
WHISPER_MAX = 190          # تلگرام برای پنجره‌ی هشدار حداکثر ۲۰۰ کاراکتر اجازه می‌دهد
_WH_TARGET = re.compile(r"^(?:@([A-Za-z0-9_]{4,32})|(\d{5,15}))$")


def parse_whisper(query: str):
    """خروجی: (متن, یوزرنیم یا None, آیدی عددی یا None) یا None اگر قالب درست نباشد"""
    parts = norm(query).strip().rsplit(None, 1)
    if len(parts) != 2:
        return None
    m = _WH_TARGET.match(parts[1])
    if not m:
        return None
    text = query.strip()[:len(query.strip()) - len(parts[1])].strip()
    if not text:
        return None
    return text, (m.group(1).lower() if m.group(1) else None), (int(m.group(2)) if m.group(2) else None)


def whisper_target_label(username, uid):
    if username:
        row = db.execute("SELECT name FROM users WHERE LOWER(username)=?", (username,)).fetchone()
        return html.escape(row[0]) if row and row[0] else f"@{username}"
    row = db.execute("SELECT name FROM users WHERE user_id=?", (uid,)).fetchone()
    return html.escape(row[0]) if row and row[0] else f"<code>{uid}</code>"


async def on_inline_query(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.inline_query
    if not q:
        return
    parsed = parse_whisper(q.query or "")
    if not parsed:
        hint = InlineQueryResultArticle(
            id="help", title="🤫 نجوا",
            description="مثال:  سلام، قول بدم‌ها!  @username   (یا آیدی عددی)",
            input_message_content=InputTextMessageContent(
                "🤫 برای فرستادن نجوا بنویسید:\n<code>@یوزرنیم‌ربات متن پیام @یوزرنیم‌گیرنده</code>",
                parse_mode="HTML"))
        return await q.answer([hint], cache_time=0, is_personal=True)
    text, username, uid = parsed
    if len(text) > WHISPER_MAX:
        err = InlineQueryResultArticle(
            id="long", title="❌ متن نجوا خیلی بلند است",
            description=f"حداکثر {WHISPER_MAX} کاراکتر",
            input_message_content=InputTextMessageContent(f"❌ متن نجوا باید حداکثر {WHISPER_MAX} کاراکتر باشد."))
        return await q.answer([err], cache_time=0, is_personal=True)
    import hashlib
    wid = hashlib.sha1(f"{q.from_user.id}|{text}|{username}|{uid}".encode()).hexdigest()[:14]
    db_exec("INSERT OR IGNORE INTO whispers(id, sender_id, sender_name, target_id, target_username, text, created) "
            "VALUES(?,?,?,?,?,?,?)", (wid, q.from_user.id, q.from_user.full_name, uid, username, text, int(time.time())))
    db_exec("DELETE FROM whispers WHERE created<?", (int(time.time()) - 7 * 86400,))
    label = whisper_target_label(username, uid)
    res = InlineQueryResultArticle(
        id=wid, title=f"📬 نجوا برای {'@' + username if username else uid}",
        description=text[:60],
        input_message_content=InputTextMessageContent(f"📬 یک نجوا برای {label} ارسال شد", parse_mode="HTML"),
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("👁 نمایش", callback_data=f"wh:{wid}")]]))
    await q.answer([res], cache_time=0, is_personal=True)


async def on_whisper_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    wid = q.data.split(":", 1)[1]
    row = db.execute("SELECT sender_id, sender_name, target_id, target_username, text, seen FROM whispers WHERE id=?",
                     (wid,)).fetchone()
    if not row:
        return await q.answer("⌛️ این نجوا دیگر موجود نیست.", show_alert=True)
    sender_id, sender_name, target_id, target_username, text, seen = row
    u = q.from_user
    is_target = (target_id is not None and u.id == target_id) or \
                (target_username and (u.username or "").lower() == target_username)
    if is_target:
        if target_username and not target_id:
            db_exec("UPDATE whispers SET target_id=? WHERE id=?", (u.id, wid))
        await q.answer(text, show_alert=True)
        if not seen:
            db_exec("UPDATE whispers SET seen=1 WHERE id=?", (wid,))
            try:
                await q.edit_message_text(f"📭 نجوای {html.escape(sender_name)} مشاهده شد 🟢", parse_mode="HTML")
            except TelegramError as e:
                log.info("whisper edit failed: %s", e)
        return
    if u.id == sender_id:
        return await q.answer(text, show_alert=True)       # فرستنده هم می‌تواند متن خودش را ببیند (بدون «مشاهده شد»)
    await q.answer("⛔️ این نجوا برای شما نیست.", show_alert=True)


# ───────────────────────── لینک گروه ─────────────────────────
async def _group_link(bot, chat_id, renew=False):
    """لینک عمومی (اگر گروه یوزرنیم دارد) یا لینک دعوت. خروجی: (لینک, پیام خطا)"""
    chat = await bot.get_chat(chat_id)
    if chat.username:
        return f"https://t.me/{chat.username}", None
    s = get_settings(chat_id)
    old = s.get("invite_link")
    if old and not renew:
        return old, None
    try:
        if renew and old:
            try:
                await bot.revoke_chat_invite_link(chat_id, old)   # لینک قبلی باطل شود
            except TelegramError:
                pass
        link = None if renew else chat.invite_link
        if not link:
            # ساخت لینک جداگانه؛ لینک اصلی گروه که دست مدیرهاست باطل نمی‌شود
            link = (await bot.create_chat_invite_link(chat_id, name="لینک ربات")).invite_link
        set_setting(chat_id, "invite_link", link)
        return link, None
    except TelegramError as e:
        return None, ("❌ ربات نمی‌تواند لینک بسازد. دسترسی «دعوت کاربران با لینک» را به ربات بدهید.\n"
                      f"({html.escape(e.message)})")


async def cmd_link(c: Cmd):
    try:
        link, err = await _group_link(c.context.bot, c.chat_id)
    except TelegramError as e:
        return await c.reply(f"❌ خطا: {html.escape(e.message)}")
    if err:
        return await c.reply(err)
    title = html.escape(c.msg.chat.title or "گروه")
    await c.reply(f"🔗 لینک گروه <b>{title}</b>:\n{html.escape(link)}")


async def cmd_new_link(c: Cmd):
    chat = await c.context.bot.get_chat(c.chat_id)
    if chat.username:
        return await c.reply(f"ℹ️ این گروه عمومی است و لینکش ثابت است:\nhttps://t.me/{chat.username}")
    link, err = await _group_link(c.context.bot, c.chat_id, renew=True)
    if err:
        return await c.reply(err)
    await c.reply(f"♻️ لینک قبلی باطل شد. لینک جدید:\n{html.escape(link)}")


# ───────────────────────── تاریخ و ساعت ─────────────────────────
try:
    from zoneinfo import ZoneInfo
    TEHRAN = ZoneInfo("Asia/Tehran")
except Exception:  # ویندوز بدون پکیج tzdata
    TEHRAN = timezone(timedelta(hours=3, minutes=30))

FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
J_MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
            "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]
G_MONTHS = ["ژانویه", "فوریه", "مارس", "آوریل", "مه", "ژوئن",
            "ژوئیه", "اوت", "سپتامبر", "اکتبر", "نوامبر", "دسامبر"]
WEEKDAYS = ["دوشنبه", "سه‌شنبه", "چهارشنبه", "پنج‌شنبه", "جمعه", "شنبه", "یکشنبه"]


def fa(x):
    return str(x).translate(FA_DIGITS)


def gregorian_to_jalali(gy, gm, gd):
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = (355666 + 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100
            + (gy2 + 399) // 400 + gd + g_d_m[gm - 1])
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm, jd = 1 + days // 31, 1 + days % 31
    else:
        jm, jd = 7 + (days - 186) // 30, 1 + (days - 186) % 30
    return jy, jm, jd


def now_tehran():
    return datetime.now(TEHRAN)


async def cmd_date(c: Cmd):
    n = now_tehran()
    jy, jm, jd = gregorian_to_jalali(n.year, n.month, n.day)
    await c.reply(f"📅 امروز <b>{WEEKDAYS[n.weekday()]}</b>\n"
                  f"🇮🇷 شمسی: <b>{fa(jd)} {J_MONTHS[jm - 1]} {fa(jy)}</b>  ({fa(f'{jy}/{jm:02}/{jd:02}')})\n"
                  f"🌍 میلادی: {fa(n.day)} {G_MONTHS[n.month - 1]} {fa(n.year)}  ({n:%Y-%m-%d})")


async def cmd_time(c: Cmd):
    n = now_tehran()
    await c.reply(f"🕰 ساعت به وقت تهران: <b>{fa(n.strftime('%H:%M:%S'))}</b>")


# ───────────────────────── چالش (بازی) ─────────────────────────
CHALLENGE_SECONDS = 60
QUIZ = [
    ("پایتخت ژاپن کجاست؟", ["توکیو"]),
    ("بلندترین قله‌ی ایران چه نام دارد؟", ["دماوند"]),
    ("بزرگ‌ترین سیاره‌ی منظومه‌ی شمسی؟", ["مشتری", "ژوپیتر"]),
    ("شاعر کتاب «شاهنامه» کیست؟", ["فردوسی"]),
    ("نزدیک‌ترین سیاره به خورشید؟", ["عطارد", "تیر"]),
    ("پایتخت فرانسه کجاست؟", ["پاریس"]),
    ("یک هفته چند ساعت است؟", ["168"]),
    ("بزرگ‌ترین اقیانوس جهان؟", ["آرام", "اقیانوس آرام", "کبیر"]),
    ("نویسنده‌ی «گلستان» و «بوستان»؟", ["سعدی"]),
    ("طولانی‌ترین رود جهان؟", ["نیل"]),
    ("پایتخت ترکیه کجاست؟", ["آنکارا"]),
    ("کدام حیوان به «کشتی صحرا» معروف است؟", ["شتر"]),
    ("فرمول شیمیایی آب؟", ["h2o"]),
    ("سریع‌ترین حیوان خشکی؟", ["یوزپلنگ", "یوز"]),
    ("پایتخت استرالیا کجاست؟", ["کانبرا"]),
    ("بزرگ‌ترین دریاچه‌ی جهان؟", ["خزر", "دریای خزر", "کاسپین"]),
    ("تخت جمشید در کدام استان است؟", ["فارس"]),
    ("رنگ ترکیب آبی و زرد؟", ["سبز"]),
    ("سال کبیسه چند روز دارد؟", ["366"]),
    ("مخترع لامپ (معروف‌ترین)؟", ["ادیسون", "توماس ادیسون"]),
    ("پایتخت کانادا کجاست؟", ["اتاوا"]),
    ("شاعر «دیوان حافظ»؟", ["حافظ"]),
    ("کوچک‌ترین عدد اول؟", ["2"]),
    ("بزرگ‌ترین کشور جهان از نظر مساحت؟", ["روسیه"]),
    ("پایتخت ایتالیا کجاست؟", ["رم"]),
]
WORDS = ["کتابخانه", "دانشگاه", "خورشید", "آسمان", "پرنده", "مهربانی", "زمستان", "فوتبال",
         "تلگرام", "کامپیوتر", "شکلات", "پنجره", "دریاچه", "ستاره", "بستنی", "پروانه",
         "تابستان", "ماشین", "هواپیما", "کوهستان", "گلدان", "فرودگاه", "مدرسه", "زرافه"]

_challenges = {}  # chat_id -> dict


def norm_answer(t):
    t = norm(t).lower().replace("آ", "ا").replace("ة", "ه").replace("أ", "ا")
    return re.sub(r"[\s؟?!.،,]", "", t)


def make_challenge():
    kind = random.choice(["math", "quiz", "word"])
    if kind == "math":
        op = random.choice(["+", "-", "×"])
        if op == "×":
            a, b = random.randint(3, 19), random.randint(3, 12)
            ans = a * b
        else:
            a, b = random.randint(10, 99), random.randint(10, 99)
            if op == "-" and b > a:
                a, b = b, a
            ans = a + b if op == "+" else a - b
        return f"🧮 <b>چالش ریاضی</b>\nحاصل <b>{fa(a)} {op} {fa(b)}</b> چند می‌شود؟", [str(ans)]
    if kind == "quiz":
        q, answers = random.choice(QUIZ)
        return f"🧠 <b>چالش اطلاعات عمومی</b>\n{q}", answers
    word = random.choice(WORDS)
    letters = list(word)
    while "".join(letters) == word:
        random.shuffle(letters)
    return f"🔤 <b>چالش کلمه</b>\nحروف را مرتب کن:\n<b>{' - '.join(letters)}</b>", [word]


async def start_game(c: Cmd, text, answers, seconds=CHALLENGE_SECONDS):
    """شروع یک بازی سؤال‌وجوابی (چالش، معما، چیستان) — در هر گروه یکی در آن واحد"""
    cur = _challenges.get(c.chat_id)
    if cur:
        return await c.reply("⏳ یک بازی در جریان است، اول این را جواب بدهید:\n\n" + cur["text"])
    ch = {"text": text, "answers": {norm_answer(a) for a in answers}, "show": answers[0]}
    _challenges[c.chat_id] = ch
    await c.reply(f"{text}\n\n⏱ {fa(seconds)} ثانیه وقت دارید! اولین جواب درست برنده است.")

    async def _timeout():
        await asyncio.sleep(seconds)
        if _challenges.get(c.chat_id) is ch:
            _challenges.pop(c.chat_id, None)
            try:
                await c.context.bot.send_message(
                    c.chat_id, f"⏰ وقت تمام شد! کسی جواب نداد.\n✅ جواب: <b>{html.escape(ch['show'])}</b>",
                    parse_mode="HTML")
            except TelegramError:
                pass
    asyncio.create_task(_timeout())


async def cmd_challenge(c: Cmd):
    text, answers = make_challenge()
    await start_game(c, text, answers)


# ───────────────────────── معما / چیستان / جوک / تاس ─────────────────────────
# معما: سؤال‌های فکری و منطقی (جواب‌های قابل قبول بعد از سؤال)
MOAMA = [
    ("پدر علی چهار پسر دارد: بهار، تابستان، پاییز. اسم پسر چهارم چیست؟", ["علی"]),
    ("مادر مریم سه دختر دارد: فروردین، اردیبهشت و ... ؟", ["مریم"]),
    ("در مسابقه‌ی دو، از نفر دوم جلو می‌زنی. حالا نفر چندمی؟", ["دوم", "2", "نفر دوم"]),
    ("کشاورزی ۱۷ گوسفند داشت. همه به‌جز ۹ تا مردند. چند گوسفند ماند؟", ["9", "نه"]),
    ("چند ماه از سال میلادی ۲۸ روز دارند؟", ["همه", "12", "دوازده", "همشون", "همه ماه ها"]),
    ("۵ دستگاه در ۵ دقیقه ۵ قطعه می‌سازند. ۱۰۰ دستگاه در چند دقیقه ۱۰۰ قطعه می‌سازند؟", ["5", "پنج"]),
    ("عدد بعدی چیست؟  ۲، ۴، ۸، ۱۶، ...", ["32"]),
    ("عدد بعدی چیست؟  ۱، ۱، ۲، ۳، ۵، ۸، ...", ["13"]),
    ("عدد بعدی چیست؟  ۱، ۴، ۹، ۱۶، ...", ["25"]),
    ("یک کیلو آهن سنگین‌تر است یا یک کیلو پنبه؟", ["مساوی", "هیچکدام", "برابر", "هردو", "یکی"]),
    ("از ۵ سیب، ۳ سیب برمی‌داری. تو چند سیب داری؟", ["3", "سه"]),
    ("در اتاقی تاریک یک کبریت داری، یک شمع، یک چراغ نفتی و یک بخاری. اول کدام را روشن می‌کنی؟", ["کبریت"]),
    ("یک خروس روی شیروانی تخم می‌گذارد. تخم به کدام طرف می‌افتد؟",
     ["خروس تخم نمی‌گذارد", "هیچ طرف", "خروس تخم نمیذاره", "هیچکدام"]),
    ("وزن یک آجر برابر است با یک کیلو به‌اضافه‌ی وزن نصف آجر. یک آجر چند کیلو است؟", ["2", "دو"]),
    ("سه برادر هرکدام یک خواهر دارند. این خانواده چند فرزند دارد؟", ["4", "چهار"]),
    ("هواپیمایی روی مرز دو کشور سقوط می‌کند. بازماندگان را کجا دفن می‌کنند؟",
     ["هیچ جا", "هیچ کجا", "دفن نمی‌کنند", "زنده اند"]),
    ("اگر دیروزِ فردا جمعه باشد، امروز چه روزی است؟", ["جمعه"]),
    ("چه عددی (غیر از صفر) اگر در خودش ضرب شود، باز خودش می‌شود؟", ["1", "یک"]),
]

# چیستان: «آن چیست که...»
CHISTAN = [
    ("آن چیست که هرچه از آن برداری بزرگ‌تر می‌شود؟", ["چاله", "گودال", "سوراخ"]),
    ("آن چیست که دندان دارد ولی گاز نمی‌گیرد؟", ["شانه"]),
    ("آن چیست که هرچه بیشتر خشک می‌کند، خیس‌تر می‌شود؟", ["حوله"]),
    ("آن چیست که گردن دارد ولی سر ندارد؟", ["بطری", "شیشه"]),
    ("آن چیست که چشم دارد ولی نمی‌بیند؟", ["سوزن"]),
    ("آن چیست که پر از سوراخ است ولی آب را نگه می‌دارد؟", ["اسفنج", "ابر"]),
    ("آن چیست که مال توست ولی دیگران بیشتر از تو استفاده‌اش می‌کنند؟", ["اسم", "نام"]),
    ("آن چیست که کلید دارد ولی هیچ قفلی را باز نمی‌کند؟", ["پیانو", "کیبورد", "صفحه کلید"]),
    ("آن چیست که اگر اسمش را بیاوری، می‌شکند؟", ["سکوت"]),
    ("آن چیست که همیشه بالا می‌رود و هیچ‌وقت پایین نمی‌آید؟", ["سن", "سن آدم"]),
    ("آن چیست که تا نشکنی‌اش نمی‌توانی از آن استفاده کنی؟", ["تخم مرغ", "تخم‌مرغ", "تخممرغ"]),
    ("آن چیست که صورت دارد و دو دست، ولی پا ندارد؟", ["ساعت"]),
    ("آن چیست که در آب به دنیا می‌آید و در آب می‌میرد؟", ["یخ", "نمک"]),
    ("آن چیست که همیشه جلوی توست ولی هیچ‌وقت آن را نمی‌بینی؟", ["آینده"]),
    ("آن چیست که بی‌پا راه می‌رود و بی‌زبان حرف می‌زند؟", ["نامه"]),
    ("آن چیست که شب‌ها می‌آید بی‌آنکه صدایش کنی و روزها گم می‌شود بی‌آنکه بدزدندش؟", ["ستاره", "ستاره ها"]),
    ("آن چیست که هر روز صبح بلند می‌شود و هر شب می‌خوابد ولی آدم نیست؟", ["خورشید", "آفتاب"]),
    ("آن چیست که هرچه بیشتر باشد، کمتر می‌بینی؟", ["تاریکی", "مه"]),
    ("آن چیست که پر است ولی وزن ندارد و هرچه بیشتر در آن بدمی سبک‌تر می‌شود؟", ["بادکنک"]),
    ("آن چیست که دنبالت می‌آید ولی هیچ‌وقت به تو نمی‌رسد و در تاریکی گم می‌شود؟", ["سایه"]),
]

JOKES = [
    "معلم: «چرا دیر اومدی؟»\nشاگرد: «آقا تابلو زده بود: مدرسه، آهسته برانید!» 😅",
    "به ماهی میگن چرا هیچ‌وقت حرف نمی‌زنی؟\nمیگه: «دهنم پر آبه!» 🐟",
    "معلم: «اگه ۵ تا سیب داشته باشی و ۲ تاش رو به برادرت بدی، چندتا می‌مونه؟»\nشاگرد: «۵ تا آقا! من به برادرم سیب نمی‌دم!» 🍎",
    "پسره به باباش میگه: «امروز یه پیرزن رو از خیابون رد کردم.»\nبابا: «آفرین! سخت بود؟»\nپسر: «خیلی! اصلاً نمی‌خواست رد بشه!» 👵",
    "از یه آدم تنبل پرسیدن بزرگ‌ترین آرزوت چیه؟\nگفت: «اینکه یکی بیاد به جای من آرزو کنه.» 😴",
    "به برق‌کار میگن چرا دیر اومدی؟\nمیگه: «شرمنده، تو راه یه کم اتصالی کرده بودم!» ⚡️",
    "دکتر: «باید سیگار رو ترک کنی.»\nمریض: «دیگه دیر شده دکتر.»\nدکتر: «برای ترک هیچ‌وقت دیر نیست!»\nمریض: «پس عجله‌ای نیست، بعداً ترک می‌کنم!» 🚬",
    "مامان: «اتاقت رو مرتب کردی؟»\nپسر: «آره، همه‌چی رو یه جا جمع کردم... زیر تخت!» 🛏",
    "معلم: «آب در چند درجه به جوش میاد؟»\nشاگرد: «بستگی داره آقا؛ خونه‌ی ما وقتی مامانم عصبانیه، خیلی زودتر!» 🔥",
    "اولی: «دیروز ۵ ساعت درس خوندم!»\nدومی: «واقعاً؟»\nاولی: «یه ساعتش رو درس خوندم، چهار ساعتش به این فکر کردم که چقدر درس دارم!» 📚",
    "کامپیوتره میره دکتر. دکتر: «چته؟»\nکامپیوتر: «ویروس گرفتم، همه‌ش هنگ می‌کنم.»\nدکتر: «برو خونه یه کم ری‌استارت کن، خوب میشی!» 💻",
    "به اینترنت میگن چرا انقدر کندی؟\nمیگه: «دارم با احتیاط رانندگی می‌کنم، جاده خیلی شلوغه!» 🐢",
    "معلم: «چرا تکلیفت رو ننوشتی؟»\nشاگرد: «برق رفته بود آقا.»\nمعلم: «خب با شمع می‌نوشتی!»\nشاگرد: «کبریت تو کمد بود، کمد هم تو تاریکی پیدا نمی‌شد!» 🕯",
    "به ساعت میگن چرا همیشه دور خودت می‌چرخی؟\nمیگه: «دنبال وقت آزاد می‌گردم، پیدا نمی‌کنم!» ⏰",
    "یارو گوشیش افتاد تو آب.\nدوستش: «خراب شد؟»\nمیگه: «نه بابا، تازه آنتنش بهتر شده، کلی موج داره!» 📱",
    "پسره به دوستش میگه: «من هر روز ورزش می‌کنم.»\n«چه ورزشی؟»\n«صبحا از رو تخت می‌پرم پایین، چون دیرم شده!» 🏃",
    "مشتری: «آقا این کفش‌ها تنگه!»\nفروشنده: «عیبی نداره، دو روز بپوشی گشاد میشه.»\nمشتری: «پس دو روز دیگه میام می‌خرم!» 👟",
    "به یه مداد میگن چرا انقدر غمگینی؟\nمیگه: «هر کاری می‌کنم آخرش یکی پاکم می‌کنه!» ✏️",
    "معلم: «یه جمله بگو که توش ‹شاید› باشه.»\nشاگرد: «شاید فردا تعطیل باشه!»\nمعلم: «آفرین، حالا یه جمله با ‹حتماً›.»\nشاگرد: «حتماً فردا امتحان داریم!» 📝",
    "اولی: «چرا ساعتت رو از پنجره انداختی بیرون؟»\nدومی: «می‌خواستم ببینم زمان واقعاً پرواز می‌کنه یا نه!» 🕊",
]


async def cmd_moama(c: Cmd):
    q, answers = random.choice(MOAMA)
    await start_game(c, f"🧩 <b>معما</b>\n{q}", answers, seconds=90)


async def cmd_chistan(c: Cmd):
    q, answers = random.choice(CHISTAN)
    await start_game(c, f"❓ <b>چیستان</b>\n{q}", answers, seconds=90)


_last_joke = {}


async def cmd_joke(c: Cmd):
    i = random.randrange(len(JOKES))
    if len(JOKES) > 1 and i == _last_joke.get(c.chat_id):   # جوک تکراری پشت سر هم نیاید
        i = (i + 1) % len(JOKES)
    _last_joke[c.chat_id] = i
    await c.reply(f"😂 <b>جوک</b>\n\n{html.escape(JOKES[i])}")


ROBOT_REPLIES = ["جونم🥰", "من فعالم ⚡️", "باز چی شد.😐", "در خدمتم رفیق!😘", "جانم؟ 😍", "بله بفرمایید 🤖",
                 "من اینجام، امر کن 😎", "هوم؟ صدام کردی؟ 👀", "همیشه آماده‌ام 💪"]


async def cmd_robot(c: Cmd):
    await c.msg.reply_text(random.choice(ROBOT_REPLIES))


async def cmd_dice(c: Cmd):
    try:
        dice_msg = await c.msg.reply_dice(emoji="🎲")
    except TelegramError as e:
        return await c.reply(f"❌ خطا: {html.escape(e.message)}")
    value = dice_msg.dice.value
    name = c.msg.from_user.full_name if c.msg.from_user else "شما"

    async def _announce():
        await asyncio.sleep(4)   # صبر تا انیمیشن تاس تمام شود
        extra = " 🎉 شش آوردی!" if value == 6 else ""
        try:
            await dice_msg.reply_html(f"🎲 {html.escape(name)}، عدد تاس: <b>{fa(value)}</b>{extra}")
        except TelegramError:
            pass
    asyncio.create_task(_announce())


async def check_challenge_answer(msg: Message):
    ch = _challenges.get(msg.chat.id)
    if not ch or not msg.text or not msg.from_user:
        return False
    if norm_answer(msg.text) not in ch["answers"]:
        return False
    _challenges.pop(msg.chat.id, None)
    u = msg.from_user
    db_exec("INSERT INTO scores VALUES(?,?,1) ON CONFLICT(chat_id, user_id) DO UPDATE SET points=points+1",
            (msg.chat.id, u.id))
    pts = db.execute("SELECT points FROM scores WHERE chat_id=? AND user_id=?", (msg.chat.id, u.id)).fetchone()[0]
    try:
        await msg.reply_html(f"🎉 آفرین {mention(u.id, u.full_name)}! جواب درست بود.\n"
                             f"🏅 +۱ امتیاز (مجموع: {fa(pts)})")
    except TelegramError:
        pass
    return True


async def cmd_scores(c: Cmd):
    rows = db.execute("SELECT user_id, points FROM scores WHERE chat_id=? ORDER BY points DESC LIMIT 10",
                      (c.chat_id,)).fetchall()
    if not rows:
        return await c.reply("هنوز کسی امتیاز نگرفته. با <code>چالش</code> شروع کنید!")
    medals = ["🥇", "🥈", "🥉"]
    lines = [f"{medals[i] if i < 3 else fa(i + 1) + '.'} {mention(uid)} — {fa(p)} امتیاز"
             for i, (uid, p) in enumerate(rows)]
    await c.reply("🏆 <b>جدول امتیازات چالش</b>\n" + "\n".join(lines))


HELP = f"""📖 <b>راهنمای ربات مدیریت گروه</b>
(همه دستورات با ریپلای، یوزرنیم یا آیدی عددی کار می‌کنند)

⛔️ <b>مسدودسازی</b>
<code>بن</code> / <code>سیک</code> / <code>اخراج</code> — مسدود کردن کاربر
<code>رهایی</code> — آزاد کردن کاربر مسدود
<code>کیک</code> — بیرون انداختن بدون مسدودیت

🔇 <b>سکوت</b>
<code>سکوت 60</code> — ۶۰ دقیقه سکوت (بدون عدد = دائمی)
<code>سکوت 2 ساعت</code> / <code>سکوت 1 روز</code>
<code>رفع سکوت</code> — برداشتن سکوت

⚠️ <b>اخطار</b>
<code>اخطار</code> — با رسیدن به حداکثر اخطار مجازات اعمال می‌شود (تعداد و حالت: <code>منو</code> ← تنظیمات پیشرفته)
<code>حذف اخطار</code>

📋 <b>لیست‌ها</b>
<code>لیست بن</code> ، <code>لیست سکوت</code> ، <code>لیست فیلتر</code>

🔒 <b>قفل‌ها</b>
<code>قفل لینک</code> / <code>باز کردن لینک</code>
قفل‌ها: {"، ".join(LOCK_NAMES)}
<code>قفل فروارد غیرفعال</code> — غیرفعال کردن
<code>تنظیمات</code> — پنل دکمه‌ای

🚫 <b>فیلتر کلمات</b>
<code>فیلتر کلمه</code> / <code>حذف فیلتر کلمه</code>
پیام حذف + اخطار؛ ۳ اخطار = بن

🧹 <b>متفرقه</b>
<code>حذف 50</code> — حذف ۵۰ پیام آخر (ریپلای + حذف = همان پیام)
<code>پاکسازی</code> — حذف همه‌ی پیام‌ها (با تأیید)
<code>ضد پورن روشن|خاموش</code> — حذف خودکار محتوای مستهجن
<code>پین</code> یا <code>سنجاق</code> (با ریپلای) — <code>پین اعلان</code> = با اعلان برای همه
<code>حذف پین</code> ، <code>حذف همه پین ها</code>
<code>لینک جدید</code> — باطل کردن لینک قبلی و ساخت لینک تازه
<code>خوش آمد روشن|خاموش</code> ، <code>تنظیم خوش آمد متن</code>
<code>ضد اسپم روشن|خاموش</code>
<code>منو</code> / <code>پنل</code> — منوی کامل (قفل‌ها و تنظیمات پیشرفته)
<code>تنظیمات</code> ، <code>اطلاعات</code> ، <code>آیدی</code>

⭐️ <b>ادمین‌ها</b> (فقط سازنده یا ادمین با حق افزودن ادمین)
<code>ارتقا ادمین</code> / <code>افزودن ادمین</code> — می‌شود لقب هم نوشت
<code>عزل ادمین</code> / <code>حذف ادمین</code>
<code>تنظیم لقب ناظر</code> / <code>حذف لقب</code>

🎲 <b>برای همه</b>
<code>لینک</code> / <code>دریافت لینک</code> — لینک گروه
<code>تاریخ</code> — تاریخ شمسی و میلادی
<code>ساعت</code> — ساعت به وقت تهران
<code>چالش</code> — بازی سؤال (ریاضی، اطلاعات عمومی، کلمه)
<code>معما</code> — معمای فکری
<code>چیستان</code> — «آن چیست که...»
<code>جوک</code> — یک جوک
<code>تاس</code> — انداختن تاس 🎲
<code>امتیازات</code> — جدول برترین‌های چالش و معما
"""


async def cmd_help(c: Cmd):
    await c.reply(HELP)


# ═════════════════════════ منو / پنل ═════════════════════════
def btn(text, data):
    return InlineKeyboardButton(text, callback_data=data)


def _yn(b):
    return "✓" if b else "✗"


BACK_ADV = [btn("🔙 بازگشت", "mn:adv")]
_await = {}        # (chat_id, user_id) -> {"kind", "mid", "exp"}  ← منتظر پیام بعدی مدیر


def page_main(chat_id=0):
    return ("• لطفا بخش مورد نظر را انتخاب کنید :",
            InlineKeyboardMarkup([[btn("🔒 قفل ها", "mn:locks"), btn("⚙️ تنظیمات پیشرفته", "mn:adv")],
                                  [btn("❌ بستن", "mn:close")]]))


def page_locks(chat_id):
    return panel_text(chat_id), panel_markup(chat_id, back=True)


def page_adv(chat_id=0):
    return ("⚙️ <b>تنظیمات پیشرفته</b>\n• لطفا بخش مورد نظر را انتخاب کنید :",
            InlineKeyboardMarkup([
                [btn("💬 خوش آمد", "mn:wl"), btn("🔒 قفل خودکار", "mn:al")],
                [btn("⚠️ تنظیم اخطار", "mn:wr"), btn("📮 عضویت اجباری", "mn:fj")],
                [btn("🧹 پاکسازی خودکار", "mn:cl"), btn("🚦 قفل لیمیت", "mn:lm")],
                [btn("💭 چت ربات", "mn:ct")],
                [btn("🔙 بازگشت", "mn:main")]]))


def page_welcome(chat_id):
    s = get_settings(chat_id)
    text = ("💬 <b>خوش آمد</b>\n• در این بخش متن پیام خوش‌آمد کاربران جدید را تنظیم می‌کنید.\n\n"
            f"📝 متن فعلی:\n<blockquote>{html.escape(s['welcome_text'])}</blockquote>\n"
            "متغیرها: <code>{name}</code> = نام کاربر ، <code>{group}</code> = نام گروه")
    rows = [[btn(f"پیام خوش آمد : {_yn(s['welcome'])}", "mn:wl_toggle")]]
    if s["welcome"]:                                   # دکمه‌ی تنظیم فقط وقتی فعال است، زیر دکمه‌ی وضعیت
        rows.append([btn("📝 تنظیم متن خوش آمد", "mn:wl_set")])
    rows.append(BACK_ADV)
    return text, InlineKeyboardMarkup(rows)


def page_prompt(kind):
    if kind == "welcome":
        return ("📝 متن جدید خوش آمد را همین‌جا بفرستید.\n"
                "متغیرها: <code>{name}</code> و <code>{group}</code>\n\nبرای انصراف دکمه‌ی زیر را بزنید.",
                InlineKeyboardMarkup([[btn("❌ انصراف", "mn:wl")]]))
    return ("📮 یوزرنیم کانال را بفرستید؛ مثلاً <code>@mychannel</code>\n"
            "⚠️ ربات باید در آن کانال <b>ادمین</b> باشد.\n\nبرای انصراف دکمه‌ی زیر را بزنید.",
            InlineKeyboardMarkup([[btn("❌ انصراف", "mn:fj")]]))


# ── قفل خودکار ──
def hm_to_min(x):
    h, m = x.split(":")
    return int(h) * 60 + int(m)


def in_window(now_min, s_min, e_min):
    if s_min == e_min:
        return False
    if s_min < e_min:
        return s_min <= now_min < e_min
    return now_min >= s_min or now_min < e_min          # از شب تا صبح (مثل 22:00 تا 06:00)


def should_lock(s, now=None):
    if not s.get("autolock_enabled"):
        return False
    n = now or now_tehran()
    nm = n.hour * 60 + n.minute
    return any(in_window(nm, hm_to_min(x["s"]), hm_to_min(x["e"])) for x in s.get("autolock_list") or [])


def perms_from_saved(saved):
    ok = set(inspect.signature(ChatPermissions.__init__).parameters) - {"self", "api_kwargs"}
    kwargs = {k: v for k, v in (saved or {}).items() if k in ok and isinstance(v, bool)}
    if not kwargs.get("can_send_messages"):      # ذخیره‌ی ناقص/قفل‌شده: گروه نباید برای همیشه بسته بماند
        return ChatPermissions.all_permissions()
    try:
        return ChatPermissions(**kwargs)
    except TypeError:
        return ChatPermissions.all_permissions()


_autolock_err = {}
AUTOLOCK_WARN_MIN = 5          # چند دقیقه قبل از شروع قفل، در گروه اطلاع بدهد


def _current_end(s):
    nm = now_tehran().hour * 60 + now_tehran().minute
    return next((x["e"] for x in s.get("autolock_list") or []
                 if in_window(nm, hm_to_min(x["s"]), hm_to_min(x["e"]))), None)


async def autolock_reconcile(bot, chat_id, quiet=False):
    """وضعیت واقعی گروه را با زمان‌بندی هماهنگ می‌کند (قفل یا باز).
    خروجی: None اگر همه‌چیز درست بود، وگرنه متن خطا.
    quiet=True: خطا را در گروه اعلام نمی‌کند (برای وقتی که مدیر از منو تغییر می‌دهد و خطا را همان‌جا می‌بیند)"""
    s = get_settings(chat_id)
    want, active = should_lock(s), bool(s.get("autolock_active"))
    if want == active:
        return None
    try:
        if want:
            chat = await bot.get_chat(chat_id)
            saved = chat.permissions.to_dict() if chat.permissions else {}
            await bot.set_chat_permissions(chat_id, ChatPermissions.no_permissions())
            set_setting(chat_id, "autolock_saved", saved)
            set_setting(chat_id, "autolock_active", True)
            end = _current_end(s)
            note = ("🔒 گروه طبق زمان‌بندی خودکار قفل شد؛ فقط مدیران می‌توانند پیام بدهند."
                    + (f"\n🕒 باز شدن گروه: ساعت {fa(end)}" if end else ""))
            log.info("autolock: chat %s locked", chat_id)
        else:
            await bot.set_chat_permissions(chat_id, perms_from_saved(s.get("autolock_saved")))
            set_setting(chat_id, "autolock_active", False)
            set_setting(chat_id, "autolock_saved", None)
            note = "🔓 زمان قفل خودکار تمام شد؛ گروه باز شد."
            log.info("autolock: chat %s unlocked", chat_id)
    except TelegramError as e:
        log.warning("autolock failed for chat %s: %s", chat_id, e)
        err = f"ربات دسترسی «محدود کردن کاربران» ندارد. ({e.message})"
        if not quiet and time.time() - _autolock_err.get(chat_id, 0) > 600:      # هر ۱۰ دقیقه یک بار
            _autolock_err[chat_id] = time.time()
            try:
                await bot.send_message(chat_id, "❌ قفل خودکار انجام نشد: " + err)
            except TelegramError:
                pass
        return err
    try:
        await bot.send_message(chat_id, note)
    except TelegramError:
        pass
    return None


async def cmd_open_group(c: Cmd):
    """رفع قفل گروه: دسترسی ارسال پیام را برای همه‌ی اعضا برمی‌گرداند و قفل خودکار را از حالت فعال خارج می‌کند"""
    try:
        saved = get_settings(c.chat_id).get("autolock_saved")
        await c.context.bot.set_chat_permissions(c.chat_id, perms_from_saved(saved))
    except TelegramError as e:
        return await c.reply(f"❌ خطا: {html.escape(e.message)}\n(ربات باید دسترسی «محدود کردن کاربران» داشته باشد)")
    set_setting(c.chat_id, "autolock_active", False)
    set_setting(c.chat_id, "autolock_saved", None)
    await c.reply("🔓 دسترسی ارسال پیام برای اعضای گروه باز شد.")


async def autolock_notify(bot, chat_id):
    """۵ دقیقه قبل از شروع هر قفل، در گروه اطلاع می‌دهد (هر زمان‌بندی، یک بار در روز)"""
    s = get_settings(chat_id)
    if not s.get("autolock_enabled") or s.get("autolock_active"):
        return
    n = now_tehran()
    nm = n.hour * 60 + n.minute
    done = dict(s.get("autolock_notified") or {})
    changed = False
    for x in s.get("autolock_list") or []:
        if x["s"] == x["e"]:
            continue
        delta = (hm_to_min(x["s"]) - nm) % 1440          # چند دقیقه تا شروع قفل
        if not 1 <= delta <= AUTOLOCK_WARN_MIN:
            continue
        key, day = f"{x['s']}-{x['e']}", (n + timedelta(minutes=delta)).strftime("%Y-%m-%d")
        if done.get(key) == day:
            continue
        done[key], changed = day, True
        try:
            await bot.send_message(
                chat_id, f"⏰ <b>اطلاعیه</b>\nگروه {fa(delta)} دقیقه دیگر (ساعت {fa(x['s'])}) به‌صورت خودکار قفل می‌شود "
                         f"و تا ساعت {fa(x['e'])} فقط مدیران می‌توانند پیام بدهند.", parse_mode="HTML")
        except TelegramError as e:
            log.info("autolock notify failed: %s", e)
    if changed:
        set_setting(chat_id, "autolock_notified", done)


async def autolock_loop(bot):
    log.info("Autolock scheduler running")
    await asyncio.sleep(5)
    while True:
        try:
            for chat_id, data in db.execute("SELECT chat_id, data FROM settings").fetchall():
                try:
                    d = json.loads(data)
                    if d.get("autolock_enabled") or d.get("autolock_active"):
                        await autolock_reconcile(bot, chat_id)
                        await autolock_notify(bot, chat_id)
                except Exception:                      # خطا در یک گروه، بقیه را متوقف نکند
                    log.exception("autolock error in chat %s", chat_id)
        except Exception:
            log.exception("autolock loop error")
        await asyncio.sleep(20)


def ensure_autolock(context):
    """اگر زمان‌بند به هر دلیلی اجرا نیست (یا متوقف شده)، دوباره راهش می‌اندازد"""
    app = getattr(context, "application", None)
    if app is None:
        return
    t = app.bot_data.get("autolock_task")
    if t is None or t.done():
        app.bot_data["autolock_task"] = asyncio.create_task(autolock_loop(app.bot))
        log.info("autolock scheduler (re)started")


def page_autolock(chat_id):
    s = get_settings(chat_id)
    lst = s.get("autolock_list") or []
    on = bool(s["autolock_enabled"])
    text = ("🔒 <b>قفل خودکار</b>\n• در این بخش شما قادر هستید\n\n"
            "⋆ زمان و حالت قفل خودکار را تنظیم نمایید\n⋆ گروه هر روز در ساعت تنظیمی قفل می‌شود")
    if lst:
        text += "\n\n🕒 زمان‌بندی‌ها (به وقت تهران):\n" + "\n".join(
            f"{fa(i + 1)}. از {x['s']} تا {x['e']}" for i, x in enumerate(lst))
    elif on:
        text += "\n\n⚠️ هنوز زمانی تعیین نشده؛ با دکمه‌ی زیر اضافه کنید."
    if on:
        text += (f"\n\n⏱ ساعت فعلی (تهران): {now_tehran():%H:%M}\n"
                 f"وضعیت گروه: {'🔒 قفل است' if s.get('autolock_active') else '🔓 باز است'}")
    rows = [[btn(f"قفل خودکار گروه : {_yn(on)}", "mn:al_toggle")]]
    if on:                                             # تنظیمات فقط وقتی فعال است، زیر دکمه‌ی وضعیت
        for i, x in enumerate(lst):
            rows.append([btn(f"🕒 {x['s']} تا {x['e']}", "mn:al_info"), btn("🗑 حذف", f"mn:al_del:{i}")])
        rows.append([btn("➕ افزودن قفل خودکار جدید", "mn:alp:")])
    rows.append(BACK_ADV)
    return text, InlineKeyboardMarkup(rows)


def page_al_pick(picks):
    n = len(picks)
    two = lambda i: f"{picks[i]:02d}" if n > i else "--"
    prompts = ["• ساعت شروع قفل خودکار را انتخاب نمایید", "• دقیقه شروع قفل خودکار را انتخاب نمایید",
               "• ساعت پایان قفل خودکار را انتخاب نمایید", "• دقیقه پایان قفل خودکار را انتخاب نمایید"]
    text = f"{prompts[n]}\n\nشروع قفل {two(0)}:{two(1)} و پایان قفل {two(2)}:{two(3)}"
    count, per = (24, 4) if n in (0, 2) else (60, 6)
    prefix = ",".join(str(x) for x in picks)
    prefix = prefix + "," if prefix else ""
    btns = [btn(str(v), f"mn:alp:{prefix}{v}") for v in range(count)]
    rows = [btns[i:i + per] for i in range(0, count, per)]
    rows.append([btn("❌ انصراف", "mn:al")])
    return text, InlineKeyboardMarkup(rows)


# ── تنظیم اخطار ──
def page_warn(chat_id):
    s = get_settings(chat_id)
    mode, lim = s.get("warn_mode", "kick"), warn_limit(chat_id)
    text = "⚠️ <b>تنظیم اخطار</b>\n• در این بخش شما قادر هستید\nتعداد اخطار و حالت اخطار را تنظیم کنید!"
    rows = [[btn(f"تعداد اخطار : {fa(lim)}", "mn:wr:info")],
            [btn("➕", "mn:wr:inc"), btn("➖", "mn:wr:dec")]]
    for k, label in WARN_MODES.items():
        rows.append([btn(f"{label} ✓" if mode == k else label, f"mn:wr:mode:{k}")])
    if mode == "tmute":
        m = int(s.get("warn_tmute_min", 60))
        rows.append([btn(f"⏱ مدت سکوت موقت : {fa(fmt_minutes(m))}", "mn:wr:info")])
        rows.append([btn("➕ مدت", "mn:wr:t+"), btn("➖ مدت", "mn:wr:t-")])
    rows.append(BACK_ADV)
    return text, InlineKeyboardMarkup(rows)


# ── چت ربات ──
def page_chat(chat_id):
    s = get_settings(chat_id)
    text = ("💭 <b>چت ربات</b>\n• اگر روشن باشد، ربات به سلام و احوال‌پرسی کاربران "
            "(مثل «سلام»، «خوبی»، «ممنون») جواب می‌دهد.")
    return text, InlineKeyboardMarkup([[btn(f"چت ربات : {_yn(s['chat_bot'])}", "mn:ct_toggle")], BACK_ADV])


# ── قفل لیمیت ──
def page_limit(chat_id):
    s = get_settings(chat_id)
    on = bool(s["limit_enabled"])
    cnt, win, mode = int(s["limit_count"]), int(s["limit_window"]), s["limit_mode"]
    text = ("🚦 <b>قفل لیمیت</b>\n• در این بخش شما قادر هستید\nبرای کابران محدودیت ارسال پیام تعیین کنید!")
    rows = [[btn(f"قفل لیمیت : {_yn(on)}", "mn:lm:toggle")]]
    if on:
        rows += [[btn(f"تعداد پیام : {fa(cnt)}", "mn:lm:info")],
                 [btn("➕", "mn:lm:inc"), btn("➖", "mn:lm:dec")],
                 [btn(f"⏳ بازه زمانی : {fa(fmt_seconds(win))}", "mn:lm:info")],
                 [btn("➕ بازه", "mn:lm:w+"), btn("➖ بازه", "mn:lm:w-")]]
        for k, label in LIMIT_MODES.items():
            rows.append([btn(f"{label} ✓" if mode == k else label, f"mn:lm:mode:{k}")])
        if mode == "tmute":
            m = int(s.get("limit_tmute_min", 10))
            rows.append([btn(f"⏱ مدت سکوت موقت : {fa(fmt_minutes(m))}", "mn:lm:info")])
            rows.append([btn("➕ مدت", "mn:lm:t+"), btn("➖ مدت", "mn:lm:t-")])
        text += f"\n\n📌 هر کاربر عادی بیشتر از {fa(cnt)} پیام در {fa(fmt_seconds(win))} نمی‌تواند بفرستد."
    rows.append(BACK_ADV)
    return text, InlineKeyboardMarkup(rows)


# ── عضویت اجباری ──
def page_force(chat_id):
    s = get_settings(chat_id)
    on = bool(s["force_join"])
    text = ("📮 <b>عضویت اجباری</b>\n• کاربران عادی تا وقتی عضو کانال زیر نشده‌اند، پیامشان پاک می‌شود "
            "و دکمه‌ی عضویت می‌بینند.\n\n"
            f"📢 کانال: {html.escape(s['force_channel']) if s['force_channel'] else 'تنظیم نشده'}\n"
            "⚠️ ربات باید در کانال ادمین باشد.")
    if on and not s["force_channel"]:
        text += "\n\n⚠️ تا کانال تنظیم نشود، عضویت اجباری اجرا نمی‌شود."
    rows = [[btn(f"عضویت اجباری : {_yn(on)}", "mn:fj_toggle")]]
    if on:                                             # دکمه‌ی تنظیم فقط وقتی فعال است، زیر دکمه‌ی وضعیت
        rows.append([btn("📝 تنظیم کانال ✓" if s["force_channel"] else "📝 تنظیم کانال", "mn:fj_set")])
    rows.append(BACK_ADV)
    return text, InlineKeyboardMarkup(rows)


_mem_cache = {}
_fj_notice = {}


async def is_channel_member(bot, channel, uid):
    """True / False / None(نامشخص؛ مثلاً ربات در کانال ادمین نیست)"""
    c = _mem_cache.get((channel, uid))
    if c and time.time() - c[0] < (120 if c[1] else 8):
        return c[1]
    try:
        m = await bot.get_chat_member(channel, uid)
    except TelegramError as e:
        log.info("force-join check failed: %s", e)
        return None
    ok = (m.status in (ChatMemberStatus.OWNER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.MEMBER)
          or (m.status == ChatMemberStatus.RESTRICTED and getattr(m, "is_member", False)))
    _mem_cache[(channel, uid)] = (time.time(), ok)
    return ok


async def enforce_force_join(context, msg):
    s = get_settings(msg.chat.id)
    if not (s.get("force_join") and s.get("force_channel")):
        return False
    u = msg.from_user
    if not u or u.is_bot or msg.sender_chat:
        return False
    ok = await is_channel_member(context.bot, s.get("force_channel_id") or s["force_channel"], u.id)
    if ok is not False:
        return False                       # عضو است، یا بررسی ممکن نبود (به نفع کاربر)
    try:
        await msg.delete()
    except TelegramError:
        pass
    key = (msg.chat.id, u.id)
    if time.time() - _fj_notice.get(key, 0) > 20:
        _fj_notice[key] = time.time()
        ch = s["force_channel"]
        try:
            n = await context.bot.send_message(
                msg.chat.id, f"📮 {mention(u.id, u.full_name)}، برای ارسال پیام در گروه ابتدا باید در کانال "
                             f"{html.escape(ch)} عضو شوید.", parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(
                    "📢 عضویت در کانال", url=f"https://t.me/{ch.lstrip('@')}")]]))
            auto_delete(n, 20)
        except TelegramError:
            pass
    return True


# ── پاکسازی خودکار ──
def page_clean(chat_id):
    s = get_settings(chat_id)
    text = ("🧹 <b>پاکسازی خودکار</b>\n• پیام‌های سرویس تلگرام مثل «... وارد گروه شد» و "
            "«... گروه را ترک کرد» خودکار پاک می‌شوند.")
    return text, InlineKeyboardMarkup([[btn(f"حذف پیام ورود و خروج : {_yn(s['clean_service'])}", "mn:cl_svc")],
                                       BACK_ADV])


async def on_service(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if msg and get_settings(msg.chat.id).get("clean_service"):
        try:
            await msg.delete()
        except TelegramError:
            pass


PAGES = {"main": page_main, "locks": page_locks, "adv": page_adv, "wl": page_welcome, "al": page_autolock,
         "wr": page_warn, "lm": page_limit, "ct": page_chat, "fj": page_force, "cl": page_clean}


async def cmd_menu(c: Cmd):
    text, markup = page_main(c.chat_id)
    try:
        await c.msg.reply_html(text, reply_markup=markup)
    except TelegramError as e:
        log.warning("menu failed: %s", e)


async def _is_admin_id(context, chat_id, uid):
    if uid in await get_admins(context, chat_id):
        return True
    _admin_cache.pop(chat_id, None)                   # شاید تازه ادمین شده
    return uid in await get_admins(context, chat_id)


async def on_menu_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not q or not q.message:
        return
    chat_id, uid, mid = q.message.chat.id, q.from_user.id, q.message.message_id
    if not await _is_admin_id(context, chat_id, uid):
        return await q.answer("⛔️ فقط مدیران گروه می‌توانند این بخش را تغییر دهند.", show_alert=True)
    parts = q.data.split(":")
    act, args = parts[1], parts[2:]
    _await.pop((chat_id, uid), None)
    if act != "locks" and (_panels.get(chat_id) or (None,))[0] == mid:
        _panels.pop(chat_id, None)

    async def edit(text, markup):
        try:
            await q.edit_message_text(text, parse_mode="HTML", reply_markup=markup)
        except TelegramError as e:
            if "not modified" not in str(e).lower():
                log.info("menu edit failed: %s", e)

    toast, page, alert = None, act, False
    s = get_settings(chat_id)

    if act == "close":
        _panels.pop(chat_id, None)
        await q.answer()
        try:
            await q.message.delete()
        except TelegramError:
            pass
        return
    if act == "locks":
        _panels[chat_id] = (mid, True)
    elif act == "wl_toggle":
        set_setting(chat_id, "welcome", not s["welcome"])
        page = "wl"
    elif act in ("wl_set", "fj_set"):
        kind = "welcome" if act == "wl_set" else "channel"
        _await[(chat_id, uid)] = {"kind": kind, "mid": mid, "exp": time.time() + 300}
        await edit(*page_prompt(kind))
        return await q.answer()
    elif act == "al_toggle":
        set_setting(chat_id, "autolock_enabled", not s["autolock_enabled"])
        err = await autolock_reconcile(context.bot, chat_id, quiet=True)
        page = "al"
        if err:
            toast, alert = "❌ " + err, True
    elif act == "al_info":
        return await q.answer("برای حذف این زمان‌بندی دکمه‌ی 🗑 را بزنید.")
    elif act == "al_del":
        lst = list(s["autolock_list"])
        if args and args[0].isdigit() and int(args[0]) < len(lst):
            lst.pop(int(args[0]))
            set_setting(chat_id, "autolock_list", lst)
            if not lst:
                set_setting(chat_id, "autolock_enabled", False)
            err = await autolock_reconcile(context.bot, chat_id, quiet=True)
            toast = "🗑 حذف شد" if not err else "❌ " + err
            alert = bool(err)
        page = "al"
    elif act == "alp":
        try:
            picks = [int(x) for x in (args[0] if args else "").split(",") if x != ""]
        except ValueError:
            return await q.answer()
        limits = [24, 60, 24, 60]
        if len(picks) > 4 or any(v < 0 or v >= limits[i] for i, v in enumerate(picks)):
            return await q.answer()
        if len(picks) < 4:
            await edit(*page_al_pick(picks))
            return await q.answer()
        st, en = f"{picks[0]:02d}:{picks[1]:02d}", f"{picks[2]:02d}:{picks[3]:02d}"
        lst = list(s["autolock_list"])
        if st == en:
            return await q.answer("ساعت شروع و پایان نباید یکی باشد؛ دقیقه‌ی پایان را دوباره انتخاب کنید.", show_alert=True)
        if len(lst) >= 5:
            await edit(*page_autolock(chat_id))
            return await q.answer("حداکثر ۵ زمان‌بندی ممکن است.", show_alert=True)
        if not any(x["s"] == st and x["e"] == en for x in lst):
            lst.append({"s": st, "e": en})
            set_setting(chat_id, "autolock_list", lst)
        err = await autolock_reconcile(context.bot, chat_id, quiet=True)     # اگر الان داخل بازه است، فوراً اعمال شود
        toast, page = f"✅ قفل خودکار {st} تا {en} اضافه شد", "al"
        if not s["autolock_enabled"]:
            toast += " (برای اجرا، آن را فعال کنید)"
        if err:
            toast, alert = "❌ " + err, True
    elif act == "wr":
        sub = args[0] if args else ""
        lim = warn_limit(chat_id)
        if sub == "info":
            return await q.answer("برای تغییر از دکمه‌های ➕ و ➖ استفاده کنید.")
        if sub == "inc":
            if lim >= 20:
                return await q.answer("حداکثر ۲۰ اخطار.", show_alert=True)
            set_setting(chat_id, "max_warns", lim + 1)
        elif sub == "dec":
            if lim <= 1:
                return await q.answer("حداقل ۱ اخطار.", show_alert=True)
            set_setting(chat_id, "max_warns", lim - 1)
        elif sub == "mode" and len(args) > 1 and args[1] in WARN_MODES:
            set_setting(chat_id, "warn_mode", args[1])
        elif sub in ("t+", "t-"):
            cur = int(s.get("warn_tmute_min", 60))
            i = min(range(len(TMUTE_PRESETS)), key=lambda k: abs(TMUTE_PRESETS[k] - cur))
            i = min(len(TMUTE_PRESETS) - 1, i + 1) if sub == "t+" else max(0, i - 1)
            set_setting(chat_id, "warn_tmute_min", TMUTE_PRESETS[i])
    elif act == "lm":
        sub = args[0] if args else ""
        cnt, win = int(s["limit_count"]), int(s["limit_window"])
        if sub == "info":
            return await q.answer("برای تغییر از دکمه‌های ➕ و ➖ استفاده کنید.")
        if sub == "toggle":
            set_setting(chat_id, "limit_enabled", not s["limit_enabled"])
        elif sub == "inc":
            if cnt >= 50:
                return await q.answer("حداکثر ۵۰ پیام.", show_alert=True)
            set_setting(chat_id, "limit_count", cnt + 1)
        elif sub == "dec":
            if cnt <= 1:
                return await q.answer("حداقل ۱ پیام.", show_alert=True)
            set_setting(chat_id, "limit_count", cnt - 1)
        elif sub in ("w+", "w-"):
            i = min(range(len(LIMIT_WINDOWS)), key=lambda k: abs(LIMIT_WINDOWS[k] - win))
            i = min(len(LIMIT_WINDOWS) - 1, i + 1) if sub == "w+" else max(0, i - 1)
            set_setting(chat_id, "limit_window", LIMIT_WINDOWS[i])
        elif sub == "mode" and len(args) > 1 and args[1] in LIMIT_MODES:
            set_setting(chat_id, "limit_mode", args[1])
        elif sub in ("t+", "t-"):
            cur = int(s.get("limit_tmute_min", 10))
            i = min(range(len(TMUTE_PRESETS)), key=lambda k: abs(TMUTE_PRESETS[k] - cur))
            i = min(len(TMUTE_PRESETS) - 1, i + 1) if sub == "t+" else max(0, i - 1)
            set_setting(chat_id, "limit_tmute_min", TMUTE_PRESETS[i])
    elif act == "ct_toggle":
        set_setting(chat_id, "chat_bot", not s["chat_bot"])
        page = "ct"
    elif act == "fj_toggle":
        set_setting(chat_id, "force_join", not s["force_join"])
        page = "fj"
    elif act == "cl_svc":
        set_setting(chat_id, "clean_service", not s["clean_service"])
        page = "cl"
    elif act not in PAGES:
        return await q.answer()

    await edit(*PAGES[page](chat_id))
    await q.answer(toast, show_alert=alert or len(toast or '') > 40) if toast else await q.answer()


async def handle_pending_input(context, msg, pend, text):
    """پیام بعدی مدیر بعد از «تنظیم متن خوش آمد» یا «تنظیم کانال»"""
    chat_id, bot = msg.chat.id, context.bot
    key = (chat_id, msg.from_user.id)
    for k in list(_await):
        if _await[k] is pend:
            key = k

    async def back_to(page):
        try:
            t, m = PAGES[page](chat_id)
            await bot.edit_message_text(t, chat_id=chat_id, message_id=pend["mid"], parse_mode="HTML", reply_markup=m)
        except TelegramError:
            pass

    page = "wl" if pend["kind"] == "welcome" else "fj"
    if text.strip() in ("لغو", "انصراف", "cancel"):
        _await.pop(key, None)
        await back_to(page)
        await msg.reply_html("❎ لغو شد.")
        return True
    if pend["kind"] == "welcome":
        new = text.strip()
        if len(new) > 800:
            await msg.reply_html("❗️ متن خیلی طولانی است (حداکثر ۸۰۰ حرف). کوتاه‌تر بفرستید یا بنویسید <code>لغو</code>.")
            return True
        set_setting(chat_id, "welcome_text", new)
        _await.pop(key, None)
        await back_to("wl")
        await msg.reply_html("✅ متن خوش آمد ذخیره شد.")
        return True
    m = re.match(r"^(?:https?://)?(?:t\.me/)?@?([A-Za-z][A-Za-z0-9_]{4,31})/?$", text.strip())
    if not m:
        await msg.reply_html("❗️ یوزرنیم معتبر نیست. مثل <code>@mychannel</code> بفرستید یا بنویسید <code>لغو</code>.")
        return True
    name = m.group(1)
    try:
        chat = await bot.get_chat("@" + name)
        if chat.type != "channel":
            await msg.reply_html("❗️ این یک کانال نیست. یوزرنیم یک <b>کانال</b> بفرستید.")
            return True
        me = await bot.get_chat_member(chat.id, bot.id)
        if me.status != ChatMemberStatus.ADMINISTRATOR:
            await msg.reply_html("❗️ ربات در این کانال ادمین نیست. اول ربات را ادمین کانال کنید و دوباره یوزرنیم را بفرستید.")
            return True
    except TelegramError:
        await msg.reply_html("❗️ کانال پیدا نشد یا ربات به آن دسترسی ندارد. یوزرنیم را بررسی کنید.")
        return True
    set_setting(chat_id, "force_channel", "@" + name)
    set_setting(chat_id, "force_channel_id", chat.id)
    _await.pop(key, None)
    await back_to("fj")
    if get_settings(chat_id)["force_join"]:
        await msg.reply_html(f"✅ کانال @{name} ذخیره شد و عضویت اجباری برای آن فعال است.")
    else:
        await msg.reply_html(f"✅ کانال @{name} ذخیره شد. برای اجرا، «عضویت اجباری» را فعال کنید.")
    return True


# (نام‌ها, تابع, فقط مدیر؟)
COMMANDS = [
    (["بن", "سیک", "اخراج", "ban"], cmd_ban, True),
    (["رهایی", "آن بن", "unban"], cmd_unban, True),
    (["کیک", "kick"], cmd_kick, True),
    (["سکوت", "mute"], cmd_mute, True),
    (["رفع سکوت", "unmute"], cmd_unmute, True),
    (["اخطار", "warn"], cmd_warn, True),
    (["حذف اخطار", "unwarn"], cmd_unwarn, True),
    (["لیست بن"], cmd_banlist, True),
    (["لیست سکوت"], cmd_mutelist, True),
    (["حذف", "del"], cmd_delete, True),
    (["پاکسازی", "purge"], cmd_wipe, True),
    (["تایید پاکسازی", "تأیید پاکسازی"], cmd_wipe_confirm, True),
    (["توقف پاکسازی"], cmd_wipe_stop, True),
    (["تنظیم لقب", "لقب بده"], cmd_set_title, True),
    (["حذف لقب"], cmd_del_title, True),
    (["ضد پورن", "ضد مستهجن"], cmd_antiporn, True),
    (["پین", "سنجاق", "pin"], cmd_pin, True),
    (["حذف پین", "حذف سنجاق", "برداشتن سنجاق", "unpin"], cmd_unpin, True),
    (["حذف همه پین ها", "حذف همه پینها", "حذف همه سنجاق ها", "حذف همه سنجاقها"], cmd_unpin_all, True),
    (["قفل"], cmd_lock, True),
    (["باز کردن گروه", "بازکردن گروه", "رفع قفل گروه", "آزاد کردن گروه"], cmd_open_group, True, True),
    (["باز کردن", "بازکردن"], cmd_unlock, True),
    (["فیلتر"], cmd_filter, True),
    (["حذف فیلتر"], cmd_unfilter, True),
    (["لیست فیلتر"], cmd_filterlist, True),
    (["خوش آمد", "خوشامد"], cmd_welcome, True),
    (["تنظیم خوش آمد", "تنظیم خوشامد"], cmd_set_welcome, True),
    (["ضد اسپم"], cmd_antiflood, True),
    (["تنظیمات"], cmd_settings, True),
    (["اطلاعات", "info"], cmd_info, True),
    (["آمار", "آمار امروز", "آمار گروه", "stats"], cmd_stats, True, True),
    (["آیدی", "ایدی", "id"], cmd_id, False),
    (["راهنما", "help"], cmd_help, False),
    (["ارتقا ادمین", "ارتقاء ادمین", "افزودن ادمین", "ادمین کن", "promote"], cmd_promote, True),
    (["عزل ادمین", "حذف ادمین", "demote"], cmd_demote, True),
    # آخرین ستون True یعنی دستور فقط وقتی تنها نوشته شود اجرا شود
    # (تا جمله‌ای مثل «ساعت ۵ میام» دستور حساب نشود)
    (["تاریخ", "تاریخ امروز"], cmd_date, False, True),
    (["ساعت", "ساعت چنده", "زمان"], cmd_time, False, True),
    (["چالش", "challenge"], cmd_challenge, False, True),
    (["امتیازات", "جدول چالش", "امتیاز"], cmd_scores, False, True),
    (["معما"], cmd_moama, False, True),
    (["چیستان"], cmd_chistan, False, True),
    (["جوک", "جک", "لطیفه"], cmd_joke, False, True),
    (["لینک", "دریافت لینک", "لینک گروه", "لینک بده", "link"], cmd_link, False, True),
    (["لینک جدید", "تعویض لینک", "باطل کردن لینک"], cmd_new_link, True),
    (["منو", "پنل", "menu", "panel"], cmd_menu, True, True),
    (["ربات", "bot", "robot"], cmd_robot, False, True),
    (["تاس", "تاس بنداز", "تاس بنداز ببینم", "dice"], cmd_dice, False, True),
]

# ساخت الگوها؛ طولانی‌ترها اول تا «حذف فیلتر» با «فیلتر» قاطی نشود
_PATTERNS = sorted(
    ((re.compile(r"^[/!]?" + r"\s+".join(map(re.escape, alias.split())) + r"(?=[\s؟?!.]|$|@)", re.I),
      fn, adm, (exact[0] if exact else False))
     for names, fn, adm, *exact in COMMANDS for alias in names),
    key=lambda t: -len(t[0].pattern),
)


def match_command(text: str):
    """خروجی: (تابع, فقط‌مدیر, ایندکس پایان دستور) یا None"""
    n = norm(text)
    for pat, fn, adm, exact in _PATTERNS:
        m = pat.match(n)
        if m:
            end = m.end()
            if n[end:end + 1] == "@":   # مثل /ban@MyBot
                end = len(n.split()[0])
            if exact and n[end:].strip(" ؟?!.\n"):
                continue
            return fn, adm, end
    return None


# ───────────────────────── هندلرها ─────────────────────────
_flood = defaultdict(lambda: deque(maxlen=FLOOD_LIMIT + 1))


_chat_last = {}
_limit_log = defaultdict(deque)
_limit_notice = {}


async def enforce_limit(context, msg, s):
    """قفل لیمیت: بیش از N پیام در بازه‌ی زمانی. True = پیام حذف/رسیدگی شد"""
    key = (msg.chat.id, msg.from_user.id)
    now, win, cnt = time.time(), int(s["limit_window"]), int(s["limit_count"])
    q = _limit_log[key]
    while q and now - q[0] > win:
        q.popleft()
    q.append(now)
    if len(q) <= cnt:
        return False
    mode, u = s.get("limit_mode", "delete"), msg.from_user
    who = mention(u.id, u.full_name)
    try:
        await msg.delete()
    except TelegramError as e:
        log.info("limit delete failed: %s", e)
    text = None
    if mode == "tmute":
        m = int(s.get("limit_tmute_min", 10))
        try:
            await mute_user(context, msg.chat.id, u.id, m)
            text = f"🚦 {who} به دلیل ارسال بیش از حد پیام {fa(fmt_minutes(m))} سکوت شد."
        except TelegramError as e:
            log.info("limit mute failed: %s", e)
        q.clear()
    elif mode == "kick":
        try:
            await context.bot.ban_chat_member(msg.chat.id, u.id)
            db_exec("INSERT OR IGNORE INTO bans VALUES(?,?)", (msg.chat.id, u.id))
            text = f"🚦 {who} به دلیل ارسال بیش از حد پیام اخراج شد."
        except TelegramError as e:
            log.info("limit kick failed: %s", e)
        q.clear()
    elif now - _limit_notice.get(key, 0) > 30:
        _limit_notice[key] = now
        text = f"🚦 {who} شما مجاز به ارسال {fa(cnt)} پیام در {fa(fmt_seconds(win))} هستید؛ لطفاً صبر کنید."
    if text:
        try:
            n = await context.bot.send_message(msg.chat.id, text, parse_mode="HTML")
            asyncio.get_event_loop().call_later(30, lambda: asyncio.ensure_future(_safe_delete(n)))
        except TelegramError:
            pass
    return True


_log_counter = 0


def log_message(msg):
    """شماره‌ی پیام‌ها را نگه می‌داریم تا «حذف 50» دقیقاً ۵۰ پیام را پاک کند"""
    global _log_counter
    now = int(time.time())
    db.execute("INSERT OR IGNORE INTO chats VALUES(?,?)", (msg.chat.id, now))
    db.execute("INSERT OR IGNORE INTO msg_log VALUES(?,?,?)", (msg.chat.id, msg.message_id, now))
    _log_counter += 1
    if _log_counter % 500 == 0:
        db.execute("DELETE FROM msg_log WHERE ts<?", (now - 72 * 3600,))
    db.commit()


async def track_users(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ensure_autolock(context)
    msg = update.effective_message
    if not msg:
        return
    save_user(msg.from_user)
    if update.message and msg.chat.type in ("group", "supergroup"):
        if msg.from_user and msg.from_user.id != ANON_ADMIN_BOT_ID:
            db.execute("INSERT INTO user_stats(chat_id,user_id,msgs,joined,exact) VALUES(?,?,1,?,0) "
                       "ON CONFLICT(chat_id,user_id) DO UPDATE SET msgs=msgs+1, "
                       "joined=COALESCE(joined, excluded.joined)",
                       (msg.chat.id, msg.from_user.id, int(time.time())))
        count_daily(msg)
        for u in msg.new_chat_members or []:
            db.execute("INSERT INTO user_stats(chat_id,user_id,msgs,joined,exact) VALUES(?,?,0,?,1) "
                       "ON CONFLICT(chat_id,user_id) DO UPDATE SET joined=excluded.joined, exact=1",
                       (msg.chat.id, u.id, int(time.time())))
        log_message(msg)   # این تابع commit هم می‌کند
    if msg.reply_to_message:
        save_user(msg.reply_to_message.from_user)
    for u in msg.new_chat_members or []:
        save_user(u)


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if not msg or not msg.chat or msg.chat.type not in ("group", "supergroup"):
        return
    text = msg.text or ""
    admin = await is_admin(context, msg)
    edited = update.edited_message is not None   # پیام ویرایش‌شده: فقط بررسی محتوا

    # ورودی منتظر: مدیر در حال تنظیم متن خوش آمد / کانال عضویت اجباری است
    if admin and text and not edited and msg.from_user:
        uid_ = msg.from_user.id
        pend = _await.get((msg.chat.id, uid_))
        if pend is None and uid_ == ANON_ADMIN_BOT_ID:      # مدیر ناشناس
            pend = next((v for (cid, _), v in _await.items() if cid == msg.chat.id), None)
        if pend and time.time() > pend["exp"]:
            for k in [k for k, v in _await.items() if v is pend]:
                _await.pop(k, None)
            pend = None
        if pend and await handle_pending_input(context, msg, pend, text):
            return

    # عضویت اجباری (قبل از هر چیز، حتی دستورات)
    if not admin and await enforce_force_join(context, msg):
        return

    # قفل دستورات: پیام‌هایی که با / شروع می‌شوند (قبل از اجرای هر دستوری)
    if (not admin and text.startswith("/") and get_settings(msg.chat.id)["lock_command"]):
        try:
            await msg.delete()
        except TelegramError:
            pass
        return

    # 0) جواب چالش
    if not edited and await check_challenge_answer(msg):
        return

    # 1) دستورات
    if text and not edited:
        found = match_command(text)
        if found:
            fn, admin_only, end = found
            public_locked = (not admin_only and not admin and fn not in (cmd_help, cmd_robot)
                             and get_settings(msg.chat.id).get("lock_public_cmds"))
            if (not admin_only or admin) and not public_locked:
                args = text[end:].strip()
                tokens = norm(args).split()
                await fn(Cmd(update, context, msg, args, tokens))
                return
            # کاربر عادی دستور مدیریتی زد: نادیده گرفته می‌شود و پیامش مثل بقیه بررسی می‌شود

    if text and not edited and not msg.via_bot and get_settings(msg.chat.id).get("chat_bot"):
        r = chat_data.chat_reply(text)
        now_t = time.time()
        if r and now_t - _chat_last.get(msg.chat.id, 0) > 3:      # جلوی پرحرفی در گروه
            _chat_last[msg.chat.id] = now_t
            try:
                await msg.reply_text(r)
            except TelegramError as e:
                log.info("chat reply failed: %s", e)

    if admin:
        return

    # پیام «نجوا» که خود ربات (اینلاین) فرستاده؛ قفل‌ها (یوزرنیم و ...) روی آن اثر نکنند
    if msg.via_bot and msg.via_bot.id == context.bot.id:
        return

    # 2) کنترل پیام کاربران عادی
    s = get_settings(msg.chat.id)
    uid = msg.from_user.id if msg.from_user else None

    if s["antiflood"] and uid and not edited:
        q = _flood[(msg.chat.id, uid)]
        now = time.time()
        q.append(now)
        if len(q) > FLOOD_LIMIT and now - q[0] <= FLOOD_WINDOW:
            q.clear()
            try:
                await mute_user(context, msg.chat.id, uid, FLOOD_MUTE_MINUTES)
                await msg.reply_html(f"🚨 {mention(uid, msg.from_user.full_name)} به دلیل اسپم "
                                     f"{FLOOD_MUTE_MINUTES} دقیقه سکوت شد.")
            except TelegramError as e:
                log.info("flood mute failed: %s", e)
            return

    if s.get("limit_enabled") and uid and not edited and await enforce_limit(context, msg, s):
        return

    raw = msg.text or msg.caption or ""
    content = norm(raw).lower()

    # ۱) قفل‌ها اول از همه (فوری و بدون دانلود)
    ents = tuple(msg.entities or ()) + tuple(msg.caption_entities or ())   # tuple + list خطا می‌دهد
    et = {e.type for e in ents}
    checks = [
        ("lock_link", MessageEntity.URL in et or bool(LINK_RE.search(content))),
        ("lock_hyperlink", MessageEntity.TEXT_LINK in et),
        ("lock_hashtag", MessageEntity.HASHTAG in et or bool(re.search(r"(?:^|\s)#\S", content))),
        ("lock_username", MessageEntity.MENTION in et or bool(re.search(r"@\w{4,}", content))),
        ("lock_command", MessageEntity.BOT_COMMAND in et),
        ("lock_forward", bool(msg.forward_origin)),
        ("lock_sticker", bool(msg.sticker)),
        ("lock_gif", bool(msg.animation)),
        ("lock_photo", bool(msg.photo)),
        ("lock_voice", bool(msg.voice)),
        ("lock_audio", bool(msg.audio)),
        ("lock_video", bool(msg.video)),
        ("lock_videonote", bool(msg.video_note)),
        ("lock_story", bool(getattr(msg, "story", None))),
        ("lock_poll", bool(msg.poll)),
        ("lock_contact", bool(msg.contact)),
        ("lock_location", bool(msg.location or msg.venue)),
        ("lock_file", bool(msg.document and not msg.animation)),
        ("lock_tabchi", is_tabchi(msg, ents, content)),
    ]
    if any(hit and s.get(key) for key, hit in checks):
        try:
            await msg.delete()
        except TelegramError as e:
            log.info("delete failed: %s", e)
        return

    # ۲) فیلتر کلمات مدیران: حذف + اخطار
    if raw:
        words = [w for (w,) in db.execute("SELECT word FROM filters WHERE chat_id=?", (msg.chat.id,))]
        if ap.find_filtered(raw, words):
            return await punish(context, msg, "استفاده از کلمه‌ی فیلترشده")

    # ۳) ضد پورن: اول متن (سریع)، آخر از همه عکس/ویدیو با هوش مصنوعی (کند)
    if s["antiporn"]:
        if ap.text_is_porn(raw):
            return await punish_porn(context, msg, media=False)
        porn_hits = await ap.media_is_porn(context.bot, msg)
        if porn_hits:
            log.info("antiporn hit chat=%s user=%s: %s", msg.chat.id, uid, porn_hits)
            return await punish_porn(context, msg, media=True, detail=porn_hits)


async def on_new_members(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    s = get_settings(msg.chat.id)
    adder_is_admin = await is_admin(context, msg)
    for member in msg.new_chat_members:
        if member.id == context.bot.id:
            await msg.reply_html("سلام! 👋 برای کار کردن، من را <b>ادمین</b> کنید "
                                 "(دسترسی بن، محدودسازی، حذف پیام و سنجاق).\nبرای راهنما بنویسید: <code>راهنما</code>")
            continue
        if member.is_bot:
            if s["lock_bots"] and not adder_is_admin:
                try:
                    await context.bot.ban_chat_member(msg.chat.id, member.id)
                    await msg.reply_html(f"🤖 ربات {html.escape(member.full_name)} حذف شد (افزودن ربات قفل است).")
                except TelegramError:
                    pass
            if s.get("lock_botadder") and not adder_is_admin and msg.from_user and not msg.from_user.is_bot:
                await warn_user(context, msg.chat.id, msg.from_user.id, msg.from_user.full_name,
                                "اضافه کردن ربات به گروه")
            continue
        if s["antiporn"] and ap.IMAGE_ENABLED and not adder_is_admin:
            if await ap.user_photo_is_porn(context.bot, member.id):
                try:
                    await context.bot.ban_chat_member(msg.chat.id, member.id)
                    await msg.delete()
                    notice = await context.bot.send_message(
                        msg.chat.id, f"🔞⛔️ {html.escape(member.full_name)} به دلیل عکس پروفایل مستهجن مسدود شد.")
                    auto_delete(notice, 20)
                except TelegramError:
                    pass
                continue
        if s["welcome"]:
            text = html.escape(s["welcome_text"]).replace("{name}", mention(member.id, member.full_name)) \
                                                 .replace("{group}", html.escape(msg.chat.title or ""))
            try:
                await msg.reply_html(text)
            except TelegramError:
                pass


async def on_error(update, context: ContextTypes.DEFAULT_TYPE):
    log.error("Unhandled error", exc_info=context.error)


def main():
    if not BOT_TOKEN or BOT_TOKEN == "PUT-YOUR-TOKEN-HERE":
        raise SystemExit("توکن ربات را در متغیر محیطی BOT_TOKEN قرار دهید.")
    async def post_init(application):
        application.bot_data["autolock_task"] = asyncio.create_task(autolock_loop(application.bot))

    app = Application.builder().token(BOT_TOKEN).post_init(post_init).concurrent_updates(True).build()
    groups = filters.ChatType.GROUPS
    app.add_handler(MessageHandler(filters.ALL, track_users), group=-1)
    app.add_handler(MessageHandler(groups & filters.StatusUpdate.NEW_CHAT_MEMBERS, on_new_members), group=0)
    app.add_handler(MessageHandler(groups & ~filters.StatusUpdate.ALL, on_message), group=0)
    app.add_handler(MessageHandler(
        groups & (filters.StatusUpdate.NEW_CHAT_MEMBERS | filters.StatusUpdate.LEFT_CHAT_MEMBER), on_service), group=1)
    app.add_handler(ChatMemberHandler(on_chat_member, ChatMemberHandler.CHAT_MEMBER))
    app.add_handler(ChatMemberHandler(on_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(InlineQueryHandler(on_inline_query))
    app.add_handler(CallbackQueryHandler(on_whisper_button, pattern=r"^wh:"))
    app.add_handler(CallbackQueryHandler(on_panel_button, pattern=r"^tg:"))
    app.add_handler(CallbackQueryHandler(on_menu_button, pattern=r"^mn:"))
    app.add_error_handler(on_error)
    log.info("Bot started")
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()
