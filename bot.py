
import os
import sqlite3
import logging
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    ReplyKeyboardMarkup
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = 8843708900
CHANNEL = "@QeshaaX"
DB = "videos.db"

logging.basicConfig(level=logging.INFO)
states = {}

def db():
    return sqlite3.connect(DB)

def setup():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS videos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT, kind TEXT, season INTEGER,
            episode INTEGER, file_id TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY)""")
        c.execute("""CREATE TABLE IF NOT EXISTS downloads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER, video_id INTEGER)""")

def menu(admin=False):
    rows = [["🔎 جست‌وجوی فیلم و سریال"]]
    if admin:
        rows += [
            ["🎬 افزودن محتوا", "📚 آرشیو"],
            ["📊 آمار", "❌ لغو عملیات"]
        ]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)

async def member(bot, uid):
    try:
        m = await bot.get_chat_member(CHANNEL, uid)
        return m.status in ("member", "administrator", "creator")
    except Exception:
        return False

async def join(message):
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("عضویت در کانال", url="https://t.me/QeshaaX")
    ]])
    await message.reply_text("برای استفاده ابتدا عضو کانال شو.",
                             reply_markup=kb)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    with db() as c:
        c.execute("INSERT OR IGNORE INTO users VALUES (?)", (u.id,))
    if not await member(context.bot, u.id):
        await join(update.message)
        return
    await update.message.reply_text(
        "سلام! به آرشیو QeshaaX خوش اومدی 🎬",
        reply_markup=menu(u.id == ADMIN_ID)
    )

async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    await update.message.reply_text(
        "🛠 پنل مدیریت QeshaaX",
        reply_markup=menu(True)
    )

async def receive_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if u.id != ADMIN_ID:
        return
    states[u.id] = {
        "step": "title",
        "file_id": update.message.video.file_id
    }
    await update.message.reply_text("نام فیلم یا سریال را بفرست:")

async def save(data, season=None, episode=None):
    with db() as c:
        c.execute(
            "INSERT INTO videos (title,kind,season,episode,file_id) VALUES (?,?,?,?,?)",
            (data["title"], data["kind"], season, episode, data["file_id"])
        )

async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    msg = update.message
    t = msg.text.strip()

    if u.id == ADMIN_ID:
        if t == "❌ لغو عملیات":
            states.pop(u.id, None)
            await msg.reply_text("عملیات لغو شد.", reply_markup=menu(True))
            return

        if t == "🎬 افزودن محتوا":
            states[u.id] = {"step": "waiting_video"}
            await msg.reply_text("حالا خود ویدیو را ارسال کن:")
            return

        if t == "📚 آرشیو":
            with db() as c:
                rows = c.execute(
                    "SELECT id,title,kind,season,episode FROM videos ORDER BY id DESC LIMIT 30"
                ).fetchall()
            if not rows:
                await msg.reply_text("آرشیو خالی است.")
                return
            buttons = []
            for i, title, kind, season, episode in rows:
                label = title
                if kind == "سریال":
                    label += f" | فصل {season} قسمت {episode}"
                buttons.append([InlineKeyboardButton(
                    "🗑 " + label, callback_data=f"del:{i}"
                )])
            await msg.reply_text(
                "برای حذف روی محتوا بزن:",
                reply_markup=InlineKeyboardMarkup(buttons)
            )
            return

        if t == "📊 آمار":
            with db() as c:
                videos = c.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
                users = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                downloads = c.execute("SELECT COUNT(*) FROM downloads").fetchone()[0]
            await msg.reply_text(
                f"📊 آمار بات\n\n👥 کاربران: {users}\n"
                f"🎬 محتواها: {videos}\n⬇️ دانلودها: {downloads}",
                reply_markup=menu(True)
            )
            return

    if u.id == ADMIN_ID and u.id in states:
        data = states[u.id]
        step = data["step"]

        if step == "waiting_video":
            await msg.reply_text("اول ویدیو را به صورت Video بفرست، نه متن.")
            return

        if step == "title":
            data["title"] = t
            data["step"] = "kind"
            await msg.reply_text(
                "نوع محتوا را انتخاب کن:",
                reply_markup=ReplyKeyboardMarkup(
                    [["فیلم", "سریال"]], resize_keyboard=True
                )
            )
            return

        if step == "kind":
            if t not in ("فیلم", "سریال"):
                await msg.reply_text("فقط فیلم یا سریال را انتخاب کن.")
                return
            data["kind"] = t
            if t == "فیلم":
                await save(data)
                states.pop(u.id, None)
                await msg.reply_text("✅ فیلم ذخیره شد.", reply_markup=menu(True))
            else:
                data["step"] = "season"
                await msg.reply_text("شماره فصل را بفرست:")
            return

        if step == "season":
            if not t.isdigit():
                await msg.reply_text("شماره فصل باید عدد باشد.")
                return
            data["season"] = int(t)
            data["step"] = "episode"
            await msg.reply_text("شماره قسمت را بفرست:")
            return

        if step == "episode":
            if not t.isdigit():
                await msg.reply_text("شماره قسمت باید عدد باشد.")
                return
            await save(data, data["season"], int(t))
            states.pop(u.id, None)
            await msg.reply_text("✅ قسمت ذخیره شد.", reply_markup=menu(True))
            return

    if not await member(context.bot, u.id):
        await join(msg)
        return

    with db() as c:
        rows = c.execute(
            "SELECT id,title,kind,season,episode FROM videos WHERE title LIKE ?",
            (f"%{t}%",)
        ).fetchall()

    if not rows:
        await msg.reply_text("چیزی پیدا نشد.")
        return

    buttons = []
    for i, title, kind, season, episode in rows[:30]:
        label = title
        if kind == "سریال":
            label += f" | فصل {season} قسمت {episode}"
        buttons.append([InlineKeyboardButton(label, callback_data=f"get:{i}")])

    await msg.reply_text("نتایج:", reply_markup=InlineKeyboardMarkup(buttons))

async def callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id

    if q.data.startswith("del:"):
        if uid != ADMIN_ID:
            return
        vid = int(q.data.split(":")[1])
        with db() as c:
            c.execute("DELETE FROM videos WHERE id=?", (vid,))
        await q.edit_message_text("🗑 محتوا حذف شد.")
        return

    if q.data.startswith("get:"):
        if not await member(context.bot, uid):
            await q.message.reply_text("ابتدا عضو کانال شو: https://t.me/QeshaaX")
            return
        vid = int(q.data.split(":")[1])
        with db() as c:
            row = c.execute(
                "SELECT title,kind,season,episode,file_id FROM videos WHERE id=?",
                (vid,)
            ).fetchone()
            if row:
                c.execute(
                    "INSERT INTO downloads(user_id,video_id) VALUES (?,?)",
                    (uid, vid)
                )
        if not row:
            await q.message.reply_text("محتوا پیدا نشد.")
            return
        title, kind, season, episode, file_id = row
        caption = title
        if kind == "سریال":
            caption += f" | فصل {season} قسمت {episode}"
        await context.bot.send_video(
            chat_id=uid, video=file_id, caption=caption
        )

async def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN تنظیم نشده است.")
    setup()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(MessageHandler(filters.VIDEO, receive_video))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    app.add_handler(CallbackQueryHandler(callbacks))
    app.run_polling()

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
