# -*- coding: utf-8 -*-
"""
ربات مدیریت گروه تلگرام (فارسی)
کتابخانه: python-telegram-bot نسخه 21 به بالا
اجرا:  BOT_TOKEN=xxxx python bot.py
"""

import asyncio
import html
import json
import logging
import os
import random
import re
import sqlite3
import time

import antiporn as ap
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from telegram import ChatPermissions, LinkPreviewOptions, Message, MessageEntity, Update
from telegram.constants import ChatMemberStatus
from telegram.error import RetryAfter, TelegramError
from telegram.ext import Application, ContextTypes, MessageHandler, filters

# ───────────────────────── تنظیمات ─────────────────────────
BOT_TOKEN = os.environ.get("BOT_TOKEN", "5240952139:AAFpoJUhDY00lPJCqn95T-7VShNxbm2leKw")
DB_PATH = os.environ.get("DB_PATH", "group_manager.db")

MAX_WARNS = 3                # تعداد اخطار تا بن خودکار
FLOOD_LIMIT = 6              # حداکثر پیام ...
FLOOD_WINDOW = 7             # ... در این چند ثانیه
FLOOD_MUTE_MINUTES = 10      # مدت سکوت خودکار برای اسپمر
ADMIN_CACHE_SECONDS = 300
ANON_ADMIN_BOT_ID = 1087968824   # GroupAnonymousBot

DEFAULT_SETTINGS = {
    "lock_link": False,
    "lock_forward": False,
    "lock_sticker": False,
    "lock_gif": False,
    "lock_photo": False,
    "lock_bots": False,
    "welcome": True,
    "welcome_text": "سلام {name} 🌹\nبه گروه {group} خوش اومدی!",
    "antiflood": True,
    "antiporn": True,
}

LOCK_NAMES = {
    "لینک": "lock_link",
    "فوروارد": "lock_forward",
    "استیکر": "lock_sticker",
    "گیف": "lock_gif",
    "عکس": "lock_photo",
    "ربات": "lock_bots",
}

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
    if count >= MAX_WARNS:
        db_exec("DELETE FROM warns WHERE chat_id=? AND user_id=?", (c.chat_id, target.user_id))
        try:
            await c.context.bot.ban_chat_member(c.chat_id, target.user_id)
            db_exec("INSERT OR IGNORE INTO bans VALUES(?,?)", (c.chat_id, target.user_id))
        except TelegramError as e:
            return await c.reply(f"❌ خطا در بن: {html.escape(e.message)}")
        return await c.reply(f"⛔️ {mention(target.user_id, target.name)} به {MAX_WARNS} اخطار رسید و مسدود شد.")
    db_exec("INSERT OR REPLACE INTO warns VALUES(?,?,?)", (c.chat_id, target.user_id, count))
    text = f"⚠️ {mention(target.user_id, target.name)} اخطار گرفت ({count}/{MAX_WARNS})."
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


async def _lock(c: Cmd, value: bool):
    name = c.tokens[0] if c.tokens else ""
    key = LOCK_NAMES.get(name)
    if not key:
        return await c.reply("قفل‌های موجود: " + "، ".join(LOCK_NAMES) + "\nمثال: <code>قفل لینک</code>")
    set_setting(c.chat_id, key, value)
    await c.reply(f"{'🔒' if value else '🔓'} {name} {'قفل شد' if value else 'باز شد'}.")


async def cmd_lock(c: Cmd):
    await _lock(c, True)


async def cmd_unlock(c: Cmd):
    await _lock(c, False)


def _split_words(text):
    """«فیلتر کلمه۱، کلمه۲» ← چند کلمه با یک دستور"""
    return [w.strip().lower() for w in re.split(r"[،,\n]+", text) if w.strip()]


async def cmd_filter(c: Cmd):
    words = _split_words(c.args)
    if not words:
        return await c.reply("مثال:\n<code>فیلتر سکسی</code>\n<code>فیلتر کلمه۱، کلمه۲، کلمه۳</code>\n"
                             f"پیام‌های دارای این کلمات پاک می‌شود و فرستنده اخطار می‌گیرد؛ "
                             f"با {fa(MAX_WARNS)} اخطار بن می‌شود.")
    for w in words:
        db_exec("INSERT OR IGNORE INTO filters VALUES(?,?)", (c.chat_id, w))
    shown = "، ".join(f"«{html.escape(w)}»" for w in words)
    await c.reply(f"🚫 {shown} فیلتر شد.\nهر کس بنویسد: پیامش پاک می‌شود + اخطار؛ "
                  f"با {fa(MAX_WARNS)} اخطار بن می‌شود.")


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
    if tokens and tokens[0] in ("روشن", "فعال", "on"):
        return True
    if tokens and tokens[0] in ("خاموش", "غیرفعال", "off"):
        return False
    return None


async def cmd_welcome(c: Cmd):
    v = _on_off(c.tokens)
    if v is None:
        return await c.reply("مثال: <code>خوش آمد روشن</code> یا <code>خوش آمد خاموش</code>")
    set_setting(c.chat_id, "welcome", v)
    await c.reply(f"👋 پیام خوش‌آمد {'روشن' if v else 'خاموش'} شد.")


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
    await c.reply(f"🛡 ضد اسپم {'روشن' if v else 'خاموش'} شد.")


async def cmd_settings(c: Cmd):
    s = get_settings(c.chat_id)
    yn = lambda b: "✅" if b else "❌"
    locks = "\n".join(f"قفل {n}: {yn(s[k])}" for n, k in LOCK_NAMES.items())
    await c.reply(f"⚙️ <b>تنظیمات گروه</b>\n{locks}\nخوش‌آمد: {yn(s['welcome'])}\n"
                  f"ضد اسپم: {yn(s['antiflood'])}\nضد پورن: {yn(s['antiporn'])}"
                  f" (تشخیص تصویر: {yn(ap.IMAGE_ENABLED)})\nحداکثر اخطار: {MAX_WARNS}")


async def cmd_id(c: Cmd):
    reply = real_reply(c.msg)
    u = reply.from_user if reply else c.msg.from_user
    await c.reply(f"👤 {mention(u.id, u.full_name)}\n🆔 آیدی: <code>{u.id}</code>"
                  + (f"\n🔗 @{u.username}" if u.username else "")
                  + f"\n💬 آیدی گروه: <code>{c.chat_id}</code>")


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
                  f"📊 وضعیت: {status}\n⚠️ اخطار: {warns[0] if warns else 0}/{MAX_WARNS}")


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
def add_warn(chat_id, user_id):
    row = db.execute("SELECT count FROM warns WHERE chat_id=? AND user_id=?", (chat_id, user_id)).fetchone()
    count = (row[0] if row else 0) + 1
    db_exec("INSERT OR REPLACE INTO warns VALUES(?,?,?)", (chat_id, user_id, count))
    return count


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
    if count >= MAX_WARNS:
        db_exec("DELETE FROM warns WHERE chat_id=? AND user_id=?", (chat_id, u.id))
        try:
            await context.bot.ban_chat_member(chat_id, u.id)
            db_exec("INSERT OR IGNORE INTO bans VALUES(?,?)", (chat_id, u.id))
            text = f"{icon}⛔️ پیام {who} به دلیل {why} حذف شد.\nبه {fa(MAX_WARNS)} اخطار رسید و <b>مسدود شد</b>."
        except TelegramError:
            text = f"{icon} پیام {who} به دلیل {why} حذف شد. (بن ممکن نشد؛ ربات دسترسی ندارد)"
    else:
        text = (f"{icon} پیام {who} به دلیل {why} حذف شد.\n"
                f"⚠️ اخطار {fa(count)} از {fa(MAX_WARNS)} — با {fa(MAX_WARNS)} اخطار مسدود می‌شوید.")
    try:
        notice = await context.bot.send_message(chat_id, text, parse_mode="HTML")
        auto_delete(notice, 30)
    except TelegramError:
        pass


async def punish_porn(context, msg, media: bool):
    await punish(context, msg, "محتوای مستهجن" if media else "کلمات نامناسب", icon="🔞")


async def cmd_antiporn(c: Cmd):
    v = _on_off(c.tokens)
    if v is None:
        state = "✅ فعال" if ap.IMAGE_ENABLED else "❌ غیرفعال (پکیج nudenet نصب نیست)"
        return await c.reply("مثال: <code>ضد پورن روشن</code> یا <code>ضد پورن خاموش</code>\n"
                             f"تشخیص تصویر با هوش مصنوعی: {state}")
    set_setting(c.chat_id, "antiporn", v)
    extra = "" if ap.IMAGE_ENABLED or not v else \
        "\n⚠️ پکیج nudenet نصب نیست؛ فعلاً فقط متن و لینک بررسی می‌شود."
    await c.reply(f"🔞 ضد پورن {'روشن' if v else 'خاموش'} شد.{extra}")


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
<code>اخطار</code> — با {MAX_WARNS} اخطار، بن خودکار
<code>حذف اخطار</code>

📋 <b>لیست‌ها</b>
<code>لیست بن</code> ، <code>لیست سکوت</code> ، <code>لیست فیلتر</code>

🔒 <b>قفل‌ها</b>
<code>قفل لینک</code> / <code>باز کردن لینک</code>
قفل‌ها: {"، ".join(LOCK_NAMES)}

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
    (["باز کردن", "بازکردن"], cmd_unlock, True),
    (["فیلتر"], cmd_filter, True),
    (["حذف فیلتر"], cmd_unfilter, True),
    (["لیست فیلتر"], cmd_filterlist, True),
    (["خوش آمد", "خوشامد"], cmd_welcome, True),
    (["تنظیم خوش آمد", "تنظیم خوشامد"], cmd_set_welcome, True),
    (["ضد اسپم"], cmd_antiflood, True),
    (["تنظیمات"], cmd_settings, True),
    (["اطلاعات", "info"], cmd_info, True),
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
    msg = update.effective_message
    if not msg:
        return
    save_user(msg.from_user)
    if update.message and msg.chat.type in ("group", "supergroup"):
        log_message(msg)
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

    # 0) جواب چالش
    if not edited and await check_challenge_answer(msg):
        return

    # 1) دستورات
    if text and not edited:
        found = match_command(text)
        if found:
            fn, admin_only, end = found
            if not admin_only or admin:
                args = text[end:].strip()
                tokens = norm(args).split()
                await fn(Cmd(update, context, msg, args, tokens))
                return
            # کاربر عادی دستور مدیریتی زد: نادیده گرفته می‌شود و پیامش مثل بقیه بررسی می‌شود

    if admin:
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

    # ضد پورن: اول متن (سریع)، بعد عکس/ویدیو با هوش مصنوعی
    if s["antiporn"]:
        if ap.text_is_porn(msg.text or msg.caption or ""):
            return await punish_porn(context, msg, media=False)
        if await ap.media_is_porn(context.bot, msg):
            return await punish_porn(context, msg, media=True)

    # فیلتر کلمات مدیران: حذف + اخطار (۳ اخطار = بن)
    raw = msg.text or msg.caption or ""
    if raw:
        words = [w for (w,) in db.execute("SELECT word FROM filters WHERE chat_id=?", (msg.chat.id,))]
        if ap.find_filtered(raw, words):
            return await punish(context, msg, "استفاده از کلمه‌ی فیلترشده")

    content = norm(raw).lower()
    reason = None

    if not reason and s["lock_link"]:
        ents = (msg.entities or []) + (msg.caption_entities or [])
        if any(e.type in (MessageEntity.URL, MessageEntity.TEXT_LINK) for e in ents) or LINK_RE.search(content):
            reason = "link"
    if not reason and s["lock_forward"] and msg.forward_origin:
        reason = "forward"
    if not reason and s["lock_sticker"] and msg.sticker:
        reason = "sticker"
    if not reason and s["lock_gif"] and msg.animation:
        reason = "gif"
    if not reason and s["lock_photo"] and msg.photo:
        reason = "photo"

    if reason:
        try:
            await msg.delete()
        except TelegramError as e:
            log.info("delete failed: %s", e)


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
            text = s["welcome_text"].replace("{name}", mention(member.id, member.full_name)) \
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
    app = Application.builder().token(BOT_TOKEN).build()
    groups = filters.ChatType.GROUPS
    app.add_handler(MessageHandler(filters.ALL, track_users), group=-1)
    app.add_handler(MessageHandler(groups & filters.StatusUpdate.NEW_CHAT_MEMBERS, on_new_members), group=0)
    app.add_handler(MessageHandler(groups & ~filters.StatusUpdate.ALL, on_message), group=0)
    app.add_error_handler(on_error)
    log.info("Bot started")
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()
