import os
import sqlite3
import logging
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    ReplyKeyboardMarkup, ReplyKeyboardRemove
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


def setup_db():
    with sqlite3.connect(DB) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS videos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT, kind TEXT, season INTEGER,
                episode INTEGER, file_id TEXT
            )
        """)


async def is_member(bot, user_id):
    try:
        member = await bot.get_chat_member(CHANNEL, user_id)
        return member.status in ("member", "administrator", "creator")
    except Exception:
        return False


async def ask_join(message):
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            "عضویت در کانال", url="https://t.me/QeshaaX"
        )
    ]])
    await message.reply_text(
        "برای استفاده از بات اول عضو کانال شو و دوباره /start رو بزن.",
        reply_markup=keyboard
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not await is_member(context.bot, user.id):
        await ask_join(update.effective_message)
        return

    if user.id == ADMIN_ID:
        await update.message.reply_text(
            "سلام ادمین! ویدیو رو بفرست تا به آرشیو اضافه کنیم."
        )
    else:
        await update.message.reply_text(
            "به آرشیو خوش اومدی! اسم فیلم یا سریال رو بفرست تا جست‌وجو کنم."
        )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    states.pop(update.effective_user.id, None)
    await update.message.reply_text(
        "عملیات لغو شد.", reply_markup=ReplyKeyboardRemove()
    )


async def receive_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user.id != ADMIN_ID:
        return

    video = update.message.video
    if not video:
        return

    states[user.id] = {"step": "title", "file_id": video.file_id}
    await update.message.reply_text("اسم فیلم یا سریال رو بفرست:")


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    msg = update.message
    text = msg.text.strip()

    if user.id == ADMIN_ID and user.id in states:
        data = states[user.id]
        step = data["step"]

        if step == "title":
            data["title"] = text
            data["step"] = "kind"
            keyboard = ReplyKeyboardMarkup(
                [["فیلم", "سریال"]], resize_keyboard=True,
                one_time_keyboard=True
            )
            await msg.reply_text("نوع محتوا چیه؟", reply_markup=keyboard)
            return

        if step == "kind":
            if text not in ("فیلم", "سریال"):
                await msg.reply_text("فقط «فیلم» یا «سریال» رو انتخاب کن.")
                return
            data["kind"] = text
            if text == "فیلم":
                save_video(data, None, None)
                states.pop(user.id, None)
                await msg.reply_text(
                    "فیلم با موفقیت به آرشیو اضافه شد ✅",
                    reply_markup=ReplyKeyboardRemove()
                )
            else:
                data["step"] = "season"
                await msg.reply_text(
                    "شماره فصل رو بفرست:",
                    reply_markup=ReplyKeyboardRemove()
                )
            return

        if step == "season":
            if not text.isdigit():
                await msg.reply_text("شماره فصل رو به صورت عدد بفرست.")
                return
            data["season"] = int(text)
            data["step"] = "episode"
            await msg.reply_text("شماره قسمت رو بفرست:")
            return

        if step == "episode":
            if not text.isdigit():
                await msg.reply_text("شماره قسمت رو به صورت عدد بفرست.")
                return
            save_video(data, data["season"], int(text))
            states.pop(user.id, None)
            await msg.reply_text("قسمت با موفقیت به آرشیو اضافه شد ✅")
            return

    if not await is_member(context.bot, user.id):
        await ask_join(msg)
        return

    with sqlite3.connect(DB) as con:
        rows = con.execute(
            "SELECT id, title, kind, season, episode FROM videos "
            "WHERE title LIKE ? ORDER BY title",
            (f"%{text}%",)
        ).fetchall()

    if not rows:
        await msg.reply_text("چیزی پیدا نکردم؛ اسم دیگه‌ای امتحان کن.")
        return

    buttons = []
    for item_id, title, kind, season, episode in rows[:30]:
        label = title
        if kind == "سریال":
            label += f" | فصل {season} قسمت {episode}"
        buttons.append([InlineKeyboardButton(
            label, callback_data=f"get:{item_id}"
        )])

    await msg.reply_text(
        "نتایج جست‌وجو:",
        reply_markup=InlineKeyboardMarkup(buttons)
    )


def save_video(data, season, episode):
    with sqlite3.connect(DB) as con:
        con.execute(
            "INSERT INTO videos (title, kind, season, episode, file_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (data["title"], data["kind"], season, episode, data["file_id"])
        )


async def get_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if not await is_member(context.bot, query.from_user.id):
        await query.message.reply_text(
            "اول باید عضو کانال بشی: https://t.me/QeshaaX"
        )
        return

    if not query.data.startswith("get:"):
        return

    item_id = int(query.data.split(":")[1])
    with sqlite3.connect(DB) as con:
        row = con.execute(
            "SELECT title, kind, season, episode, file_id "
            "FROM videos WHERE id = ?", (item_id,)
        ).fetchone()

    if not row:
        await query.message.reply_text("این ویدیو پیدا نشد.")
        return

    title, kind, season, episode, file_id = row
    caption = title
    if kind == "سریال":
        caption += f" | فصل {season} قسمت {episode}"

    await context.bot.send_video(
        chat_id=query.message.chat_id,
        video=file_id,
        caption=caption
    )


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN تنظیم نشده است.")

    setup_db()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(MessageHandler(filters.VIDEO, receive_video))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_handler(CallbackQueryHandler(get_video))
    app.run_polling()


if __name__ == "__main__":
    main()
