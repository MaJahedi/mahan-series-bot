import os
import sqlite3
import asyncio
import logging

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = 8843708900
CHANNEL = "@QeshaaX"
DB = "videos.db"
DELETE_AFTER = 120

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

states = {}


def connect():
    return sqlite3.connect(DB)


def setup_db():
    with connect() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS videos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                kind TEXT NOT NULL,
                season INTEGER,
                episode INTEGER,
                file_id TEXT NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS downloads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                video_id INTEGER
            )
        """)


def admin_menu():
    return ReplyKeyboardMarkup(
        [
            ["🎬 افزودن محتوا", "📚 آرشیو"],
            ["📊 آمار", "❌ لغو عملیات"],
        ],
        resize_keyboard=True,
    )


def user_menu():
    return ReplyKeyboardMarkup(
        [["🔎 جست‌وجوی فیلم و سریال"]],
        resize_keyboard=True,
    )


def inline_back(callback_data="archive:root"):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ بازگشت", callback_data=callback_data)]
    ])


async def is_member(bot, user_id):
    try:
        member = await bot.get_chat_member(CHANNEL, user_id)
        return member.status in ("member", "administrator", "creator")
    except Exception:
        logging.exception("خطا در بررسی عضویت کانال")
        return False


async def ask_join(message):
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("عضویت در کانال", url="https://t.me/QeshaaX")],
        [InlineKeyboardButton("بررسی عضویت", callback_data="check_join")],
    ])
    await message.reply_text(
        "برای استفاده از بات ابتدا عضو کانال شو ❤️",
        reply_markup=keyboard,
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    with connect() as con:
        con.execute("INSERT OR IGNORE INTO users (id) VALUES (?)", (user.id,))

    if user.id != ADMIN_ID and not await is_member(context.bot, user.id):
        await ask_join(update.effective_message)
        return

    if user.id == ADMIN_ID:
        await update.effective_message.reply_text(
            "سلام ادمین! به پنل مدیریت QeshaaX خوش اومدی 🎬",
            reply_markup=admin_menu(),
        )
    else:
        await update.effective_message.reply_text(
            "به آرشیو QeshaaX خوش اومدی!",
            reply_markup=user_menu(),
        )


async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    await update.effective_message.reply_text(
        "🛠 پنل مدیریت QeshaaX",
        reply_markup=admin_menu(),
    )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id == ADMIN_ID:
        states.pop(ADMIN_ID, None)
        await update.effective_message.reply_text(
            "عملیات لغو شد.",
            reply_markup=admin_menu(),
        )


async def receive_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or user.id != ADMIN_ID:
        return

    video = update.effective_message.video or update.effective_message.document
    if not video:
        return

    if update.effective_message.video is None:
        await update.effective_message.reply_text(
            "لطفاً ویدیو رو به صورت Video ارسال کن، نه فایل Document."
        )
        return

    states[user.id] = {"step": "title", "file_id": video.file_id}
    await update.effective_message.reply_text("🎬 اسم فیلم یا سریال رو بفرست:")


def save_video(data, season=None, episode=None):
    with connect() as con:
        con.execute(
            """
            INSERT INTO videos (title, kind, season, episode, file_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (data["title"], data["kind"], season, episode, data["file_id"]),
        )


async def show_admin_archive(message, edit=False):
    with connect() as con:
        rows = con.execute(
            """
            SELECT MIN(id), title, kind, COUNT(*)
            FROM videos
            GROUP BY title, kind
            ORDER BY title COLLATE NOCASE
            """
        ).fetchall()

    if not rows:
        text = "آرشیو هنوز خالیه."
        if edit:
            await message.edit_text(text)
        else:
            await message.reply_text(text)
        return

    buttons = []
    for first_id, title, kind, count in rows:
        if kind == "سریال":
            label = f"📺 {title}"
            callback = f"admin:series:{first_id}"
        else:
            label = f"🎬 {title} ({count})"
            callback = f"admin:movie:{first_id}"
        buttons.append([InlineKeyboardButton(label, callback_data=callback)])

    markup = InlineKeyboardMarkup(buttons)
    if edit:
        await message.edit_text("📚 آرشیو\n\nبرای مدیریت، نام محتوا رو انتخاب کن:", reply_markup=markup)
    else:
        await message.reply_text("📚 آرشیو\n\nبرای مدیریت، نام محتوا رو انتخاب کن:", reply_markup=markup)


async def show_admin_seasons(query, series_id):
    with connect() as con:
        row = con.execute("SELECT title FROM videos WHERE id = ?", (series_id,)).fetchone()
        if not row:
            await query.edit_message_text("این سریال پیدا نشد.")
            return
        title = row[0]
        seasons = con.execute(
            "SELECT DISTINCT season FROM videos WHERE title = ? AND kind = 'سریال' ORDER BY season",
            (title,),
        ).fetchall()

    buttons = [
        [InlineKeyboardButton(f"📁 فصل {season[0]}", callback_data=f"admin:season:{series_id}:{season[0]}")]
        for season in seasons
    ]
    buttons.append([InlineKeyboardButton("⬅️ بازگشت به آرشیو", callback_data="admin:root")])
    await query.edit_message_text(
        f"📺 {title}\n\nفصل موردنظر رو انتخاب کن:",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def show_admin_episodes(query, series_id, season):
    with connect() as con:
        row = con.execute("SELECT title FROM videos WHERE id = ?", (series_id,)).fetchone()
        if not row:
            await query.edit_message_text("این سریال پیدا نشد.")
            return
        title = row[0]
        episodes = con.execute(
            """
            SELECT id, episode FROM videos
            WHERE title = ? AND kind = 'سریال' AND season = ?
            ORDER BY episode
            """,
            (title, season),
        ).fetchall()

    buttons = [
        [InlineKeyboardButton(f"🗑 حذف قسمت {episode}", callback_data=f"admin:delete:{video_id}")]
        for video_id, episode in episodes
    ]
    buttons.append([InlineKeyboardButton("⬅️ بازگشت به فصل‌ها", callback_data=f"admin:series:{series_id}")])
    await query.edit_message_text(
        f"📺 {title} | فصل {season}\n\nبرای حذف هر قسمت روی آن بزن:",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def show_user_search_results(message, search_text):
    with connect() as con:
        rows = con.execute(
            """
            SELECT MIN(id), title, kind, COUNT(*)
            FROM videos
            WHERE title LIKE ?
            GROUP BY title, kind
            ORDER BY title COLLATE NOCASE
            LIMIT 30
            """,
            (f"%{search_text}%",),
        ).fetchall()

    if not rows:
        await message.reply_text("متأسفانه چیزی پیدا نکردم.")
        return

    buttons = []
    for first_id, title, kind, count in rows:
        if kind == "سریال":
            buttons.append([InlineKeyboardButton(f"📺 {title}", callback_data=f"user:series:{first_id}")])
        else:
            buttons.append([InlineKeyboardButton(f"🎬 {title}", callback_data=f"get:{first_id}")])

    await message.reply_text(
        "🎬 نتایج جست‌وجو:\n\nاول نام فیلم یا سریال رو انتخاب کن:",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def show_user_seasons(query, series_id):
    with connect() as con:
        row = con.execute("SELECT title FROM videos WHERE id = ?", (series_id,)).fetchone()
        if not row:
            await query.edit_message_text("این سریال پیدا نشد.")
            return
        title = row[0]
        seasons = con.execute(
            "SELECT DISTINCT season FROM videos WHERE title = ? AND kind = 'سریال' ORDER BY season",
            (title,),
        ).fetchall()

    buttons = [
        [InlineKeyboardButton(f"📁 فصل {season[0]}", callback_data=f"user:season:{series_id}:{season[0]}")]
        for season in seasons
    ]
    await query.edit_message_text(
        f"📺 {title}\n\nفصل موردنظر رو انتخاب کن:",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def show_user_episodes(query, series_id, season):
    with connect() as con:
        row = con.execute("SELECT title FROM videos WHERE id = ?", (series_id,)).fetchone()
        if not row:
            await query.edit_message_text("این سریال پیدا نشد.")
            return
        title = row[0]
        episodes = con.execute(
            """
            SELECT id, episode FROM videos
            WHERE title = ? AND kind = 'سریال' AND season = ?
            ORDER BY episode
            """,
            (title, season),
        ).fetchall()

    buttons = [
        [InlineKeyboardButton(f"🎞 قسمت {episode}", callback_data=f"get:{video_id}")]
        for video_id, episode in episodes
    ]
    buttons.append([InlineKeyboardButton("⬅️ بازگشت به فصل‌ها", callback_data=f"user:series:{series_id}")])
    await query.edit_message_text(
        f"📺 {title} | فصل {season}\n\nقسمت موردنظر رو انتخاب کن:",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.effective_message
    text = (message.text or "").strip()

    if user.id == ADMIN_ID:
        if text in ("❌ لغو عملیات", "/cancel"):
            states.pop(user.id, None)
            await message.reply_text("عملیات لغو شد.", reply_markup=admin_menu())
            return

        if text == "🎬 افزودن محتوا":
            states[user.id] = {"step": "waiting_video"}
            await message.reply_text("ویدیوی فیلم یا قسمت سریال رو ارسال کن:")
            return

        if text == "📚 آرشیو":
            states.pop(user.id, None)
            await show_admin_archive(message)
            return

        if text == "📊 آمار":
            with connect() as con:
                videos = con.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
                users = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                downloads = con.execute("SELECT COUNT(*) FROM downloads").fetchone()[0]
            await message.reply_text(
                f"📊 آمار QeshaaX\n\n👥 کاربران: {users}\n🎬 محتواها: {videos}\n⬇️ دانلودها: {downloads}",
                reply_markup=admin_menu(),
            )
            return

        if user.id in states:
            data = states[user.id]
            step = data["step"]

            if step == "waiting_video":
                await message.reply_text("اول ویدیو رو ارسال کن.")
                return

            if step == "title":
                data["title"] = text
                data["step"] = "kind"
                await message.reply_text(
                    "نوع محتوا رو انتخاب کن:",
                    reply_markup=ReplyKeyboardMarkup([["فیلم", "سریال"]], resize_keyboard=True, one_time_keyboard=True),
                )
                return

            if step == "kind":
                if text not in ("فیلم", "سریال"):
                    await message.reply_text("فقط فیلم یا سریال رو انتخاب کن.")
                    return
                data["kind"] = text
                if text == "فیلم":
                    save_video(data)
                    states.pop(user.id, None)
                    await message.reply_text("✅ فیلم با موفقیت به آرشیو اضافه شد.", reply_markup=admin_menu())
                else:
                    data["step"] = "season"
                    await message.reply_text("شماره فصل رو بفرست:", reply_markup=ReplyKeyboardRemove())
                return

            if step == "season":
                if not text.isdigit() or int(text) < 1:
                    await message.reply_text("شماره فصل باید عدد مثبت باشه.")
                    return
                data["season"] = int(text)
                data["step"] = "episode"
                await message.reply_text("شماره قسمت رو بفرست:")
                return

            if step == "episode":
                if not text.isdigit() or int(text) < 1:
                    await message.reply_text("شماره قسمت باید عدد مثبت باشه.")
                    return
                save_video(data, data["season"], int(text))
                states.pop(user.id, None)
                await message.reply_text("✅ قسمت با موفقیت ذخیره شد.", reply_markup=admin_menu())
                return

    if text == "🔎 جست‌وجوی فیلم و سریال":
        await message.reply_text("اسم فیلم یا سریال رو بفرست:")
        return

    if not await is_member(context.bot, user.id):
        await ask_join(message)
        return

    await show_user_search_results(message, text)


async def delete_later(bot, chat_id, message_id):
    await asyncio.sleep(DELETE_AFTER)
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
        await bot.send_message(
            chat_id=chat_id,
            text="⏳ زمان نمایش ویدیو به پایان رسید؛ ویدیو حذف شد.",
        )
    except Exception:
        logging.exception("خطا در حذف خودکار ویدیو")


async def callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    data = query.data

    if data == "check_join":
        if await is_member(context.bot, user_id):
            await query.message.reply_text("عضویت تأیید شد! حالا /start رو بزن.")
        else:
            await query.message.reply_text("هنوز عضو کانال نشدی.")
        return

    if data.startswith("admin:"):
        if user_id != ADMIN_ID:
            return

        parts = data.split(":")
        action = parts[1]

        if action == "root":
            await show_admin_archive(query.message, edit=True)
            return

        if action == "series":
            await show_admin_seasons(query, int(parts[2]))
            return

        if action == "season":
            await show_admin_episodes(query, int(parts[2]), int(parts[3]))
            return

        if action == "movie":
            video_id = int(parts[2])
            with connect() as con:
                row = con.execute("SELECT title FROM videos WHERE id = ?", (video_id,)).fetchone()
                if not row:
                    await query.edit_message_text("این فیلم پیدا نشد.")
                    return
                title = row[0]
                ids = con.execute(
                    "SELECT id FROM videos WHERE title = ? AND kind = 'فیلم' ORDER BY id",
                    (title,),
                ).fetchall()
            buttons = [
                [InlineKeyboardButton(f"🗑 حذف نسخه {i + 1}", callback_data=f"admin:delete:{item[0]}")]
                for i, item in enumerate(ids)
            ]
            buttons.append([InlineKeyboardButton("⬅️ بازگشت به آرشیو", callback_data="admin:root")])
            await query.edit_message_text(f"🎬 {title}\n\nبرای حذف محتوا انتخاب کن:", reply_markup=InlineKeyboardMarkup(buttons))
            return

        if action == "delete":
            video_id = int(parts[2])
            with connect() as con:
                con.execute("DELETE FROM videos WHERE id = ?", (video_id,))
            await query.edit_message_text(
                "🗑 محتوا حذف شد.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("📚 بازگشت به آرشیو", callback_data="admin:root")]
                ]),
            )
            return

    if data.startswith("user:"):
        if not await is_member(context.bot, user_id):
            await query.message.reply_text("برای استفاده از بات ابتدا عضو کانال شو ❤️", reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("عضویت در کانال", url="https://t.me/QeshaaX")],
                [InlineKeyboardButton("بررسی عضویت", callback_data="check_join")],
            ]))
            return

        parts = data.split(":")
        if parts[1] == "series":
            await show_user_seasons(query, int(parts[2]))
            return
        if parts[1] == "season":
            await show_user_episodes(query, int(parts[2]), int(parts[3]))
            return

    if data.startswith("get:"):
        if not await is_member(context.bot, user_id):
            await ask_join(query.message)
            return

        video_id = int(data.split(":")[1])
        with connect() as con:
            row = con.execute(
                "SELECT title, kind, season, episode, file_id FROM videos WHERE id = ?",
                (video_id,),
            ).fetchone()
            if row:
                con.execute(
                    "INSERT INTO downloads (user_id, video_id) VALUES (?, ?)",
                    (user_id, video_id),
                )

        if not row:
            await query.message.reply_text("این محتوا پیدا نشد.")
            return

        title, kind, season, episode, file_id = row
        caption = title
        if kind == "سریال":
            caption += f" | فصل {season} قسمت {episode}"

        try:
            sent = await context.bot.send_video(
                chat_id=user_id,
                video=file_id,
                caption=caption,
            )
            asyncio.create_task(delete_later(context.bot, user_id, sent.message_id))
        except Exception:
            logging.exception("خطا در ارسال ویدیو")
            await query.message.reply_text("ارسال ویدیو ناموفق بود. دوباره تلاش کن.")


def main():
    if not TOKEN:
        raise RuntimeError("متغیر BOT_TOKEN تنظیم نشده است.")

    setup_db()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(MessageHandler(filters.VIDEO | filters.Document.VIDEO, receive_video))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    app.add_handler(CallbackQueryHandler(callbacks))
    app.run_polling()


if __name__ == "__main__":
    main()
lback_data=f"get:{video_id}")]
        for video_id, episode in episodes
    ]
    buttons.append([InlineKeyboardButton("⬅️ بازگشت به فصل‌ها", callback_data=f"user:series:{series_id}")])
    await query.edit_message_text(
        f"📺 {title} | فصل {season}\n\nقسمت موردنظر رو انتخاب کن:",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.effective_message
    text = (message.text or "").strip()

    if user.id == ADMIN_ID:
        if text in ("❌ لغو عملیات", "/cancel"):
            states.pop(user.id, None)
            await message.reply_text("عملیات لغو شد.", reply_markup=admin_menu())
            return

        if text == "🎬 افزودن محتوا":
            states[user.id] = {"step": "waiting_video"}
            await message.reply_text("ویدیوی فیلم یا قسمت سریال رو ارسال کن:")
            return

        if text == "📚 آرشیو":
            states.pop(user.id, None)
            await show_admin_archive(message)
            return

        if text == "📊 آمار":
            with connect() as con:
                videos = con.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
                users = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                downloads = con.execute("SELECT COUNT(*) FROM downloads").fetchone()[0]
            await message.reply_text(
                f"📊 آمار QeshaaX\n\n👥 کاربران: {users}\n🎬 محتواها: {videos}\n⬇️ دانلودها: {downloads}",
                reply_markup=admin_menu(),
            )
            return

        if user.id in states:
            data = states[user.id]
            step = data["step"]

            if step == "waiting_video":
                await message.reply_text("اول ویدیو رو ارسال کن.")
                return

            if step == "title":
                data["title"] = text
                data["step"] = "kind"
                await message.reply_text(
                    "نوع محتوا رو انتخاب کن:",
                    reply_markup=ReplyKeyboardMarkup([["فیلم", "سریال"]], resize_keyboard=True, one_time_keyboard=True),
                )
                return

            if step == "kind":
                if text not in ("فیلم", "سریال"):
                    await message.reply_text("فقط فیلم یا سریال رو انتخاب کن.")
                    return
                data["kind"] = text
                if text == "فیلم":
                    save_video(data)
                    states.pop(user.id, None)
                    await message.reply_text("✅ فیلم با موفقیت به آرشیو اضافه شد.", reply_markup=admin_menu())
                else:
                    data["step"] = "season"
                    await message.reply_text("شماره فصل رو بفرست:", reply_markup=ReplyKeyboardRemove())
                return

            if step == "season":
                if not text.isdigit() or int(text) < 1:
                    await message.reply_text("شماره فصل باید عدد مثبت باشه.")
                    return
                data["season"] = int(text)
                data["step"] = "episode"
                await message.reply_text("شماره قسمت رو بفرست:")
                return

            if step == "episode":
                if not text.isdigit() or int(text) < 1:
                    await message.reply_text("شماره قسمت باید عدد مثبت باشه.")
                    return
                save_video(data, data["season"], int(text))
                states.pop(user.id, None)
                await message.reply_text("✅ قسمت با موفقیت ذخیره شد.", reply_markup=admin_menu())
                return

    if text == "🔎 جست‌وجوی فیلم و سریال":
        await message.reply_text("اسم فیلم یا سریال رو بفرست:")
        return

    if not await is_member(context.bot, user.id):
        await ask_join(message)
        return

    await show_user_search_results(message, text)


async def delete_later(bot, chat_id, message_id):
    await asyncio.sleep(DELETE_AFTER)
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
        await bot.send_message(
            chat_id=chat_id,
            text="⏳ زمان نمایش ویدیو به پایان رسید؛ ویدیو حذف شد.",
        )
    except Exception:
        logging.exception("خطا در حذف خودکار ویدیو")


async def callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    data = query.data

    if data == "check_join":
        if await is_member(context.bot, user_id):
            await query.message.reply_text("عضویت تأیید شد! حالا /start رو بزن.")
        else:
            await query.message.reply_text("هنوز عضو کانال نشدی.")
        return

    if data.startswith("admin:"):
        if user_id != ADMIN_ID:
            return

        parts = data.split(":")
        action = parts[1]

        if action == "root":
            await show_admin_archive(query.message, edit=True)
            return

        if action == "series":
            await show_admin_seasons(query, int(parts[2]))
            return

        if action == "season":
            await show_admin_episodes(query, int(parts[2]), int(parts[3]))
            return

        if action == "movie":
            video_id = int(parts[2])
            with connect() as con:
                row = con.execute("SELECT title FROM videos WHERE id = ?", (video_id,)).fetchone()
                if not row:
                    await query.edit_message_text("این فیلم پیدا نشد.")
                    return
                title = row[0]
                ids = con.execute(
                    "SELECT id FROM videos WHERE title = ? AND kind = 'فیلم' ORDER BY id",
                    (title,),
                ).fetchall()
            buttons = [
                [InlineKeyboardButton(f"🗑 حذف نسخه {i + 1}", callback_data=f"admin:delete:{item[0]}")]
                for i, item in enumerate(ids)
            ]
            buttons.append([InlineKeyboardButton("⬅️ بازگشت به آرشیو", callback_data="admin:root")])
            await query.edit_message_text(f"🎬 {title}\n\nبرای حذف محتوا انتخاب کن:", reply_markup=InlineKeyboardMarkup(buttons))
            return

        if action == "delete":
            video_id = int(parts[2])
            with connect() as con:
                con.execute("DELETE FROM videos WHERE id = ?", (video_id,))
            await query.edit_message_text(
                "🗑 محتوا حذف شد.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("📚 بازگشت به آرشیو", callback_data="admin:root")]
                ]),
            )
            return

    if data.startswith("user:"):
        if not await is_member(context.bot, user_id):
            await query.message.reply_text("برای استفاده از بات ابتدا عضو کانال شو ❤️", reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("عضویت در کانال", url="https://t.me/QeshaaX")],
                [InlineKeyboardButton("بررسی عضویت", callback_data="check_join")],
            ]))
            return

        parts = data.split(":")
        if parts[1] == "series":
            await show_user_seasons(query, int(parts[2]))
            return
        if parts[1] == "season":
            await show_user_episodes(query, int(parts[2]), int(parts[3]))
            return

    if data.startswith("get:"):
        if not await is_member(context.bot, user_id):
            await ask_join(query.message)
            return

        video_id = int(data.split(":")[1])
        with connect() as con:
            row = con.execute(
                "SELECT title, kind, season, episode, file_id FROM videos WHERE id = ?",
                (video_id,),
            ).fetchone()
            if row:
                con.execute(
                    "INSERT INTO downloads (user_id, video_id) VALUES (?, ?)",
                    (user_id, video_id),
                )

        if not row:
            await query.message.reply_text("این محتوا پیدا نشد.")
            return

        title, kind, season, episode, file_id = row
        caption = title
        if kind == "سریال":
            caption += f" | فصل {season} قسمت {episode}"

        try:
            sent = await context.bot.send_video(
                chat_id=user_id,
                video=file_id,
                caption=caption,
            )
            asyncio.create_task(delete_later(context.bot, user_id, sent.message_id))
        except Exception:
            logging.exception("خطا در ارسال ویدیو")
            await query.message.reply_text("ارسال ویدیو ناموفق بود. دوباره تلاش کن.")


def main():
    if not TOKEN:
        raise RuntimeError("متغیر BOT_TOKEN تنظیم نشده است.")

    setup_db()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(MessageHandler(filters.VIDEO | filters.Document.VIDEO, receive_video))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    app.add_handler(CallbackQueryHandler(callbacks))
    app.run_polling()


if __name__ == "__main__":
    main()
lback_data=f"get:{video_id}")]
        for video_id, episode in episodes
    ]
    buttons.append([InlineKeyboardButton("⬅️ بازگشت به فصل‌ها", callback_data=f"user:series:{series_id}")])
    await query.edit_message_text(
        f"📺 {title} | فصل {season}\n\nقسمت موردنظر رو انتخاب کن:",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.effective_message
    text = (message.text or "").strip()

    if user.id == ADMIN_ID:
        if text in ("❌ لغو عملیات", "/cancel"):
            states.pop(user.id, None)
            await message.reply_text("عملیات لغو شد.", reply_markup=admin_menu())
            return

        if text == "🎬 افزودن محتوا":
            states[user.id] = {"step": "waiting_video"}
            await message.reply_text("ویدیوی فیلم یا قسمت سریال رو ارسال کن:")
            return

        if text == "📚 آرشیو":
            states.pop(user.id, None)
            await show_admin_archive(message)
            return

        if text == "📊 آمار":
            with connect() as con:
                videos = con.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
                users = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                downloads = con.execute("SELECT COUNT(*) FROM downloads").fetchone()[0]
            await message.reply_text(
                f"📊 آمار QeshaaX\n\n👥 کاربران: {users}\n🎬 محتواها: {videos}\n⬇️ دانلودها: {downloads}",
                reply_markup=admin_menu(),
            )
            return

        if user.id in states:
            data = states[user.id]
            step = data["step"]

            if step == "waiting_video":
                await message.reply_text("اول ویدیو رو ارسال کن.")
                return

            if step == "title":
                data["title"] = text
                data["step"] = "kind"
                await message.reply_text(
                    "نوع محتوا رو انتخاب کن:",
                    reply_markup=ReplyKeyboardMarkup([["فیلم", "سریال"]], resize_keyboard=True, one_time_keyboard=True),
                )
                return

            if step == "kind":
                if text not in ("فیلم", "سریال"):
                    await message.reply_text("فقط فیلم یا سریال رو انتخاب کن.")
                    return
                data["kind"] = text
                if text == "فیلم":
                    save_video(data)
                    states.pop(user.id, None)
                    await message.reply_text("✅ فیلم با موفقیت به آرشیو اضافه شد.", reply_markup=admin_menu())
                else:
                    data["step"] = "season"
                    await message.reply_text("شماره فصل رو بفرست:", reply_markup=ReplyKeyboardRemove())
                return

            if step == "season":
                if not text.isdigit() or int(text) < 1:
                    await message.reply_text("شماره فصل باید عدد مثبت باشه.")
                    return
                data["season"] = int(text)
                data["step"] = "episode"
                await message.reply_text("شماره قسمت رو بفرست:")
                return

            if step == "episode":
                if not text.isdigit() or int(text) < 1:
                    await message.reply_text("شماره قسمت باید عدد مثبت باشه.")
                    return
                save_video(data, data["season"], int(text))
                states.pop(user.id, None)
                await message.reply_text("✅ قسمت با موفقیت ذخیره شد.", reply_markup=admin_menu())
                return

    if text == "🔎 جست‌وجوی فیلم و سریال":
        await message.reply_text("اسم فیلم یا سریال رو بفرست:")
        return

    if not await is_member(context.bot, user.id):
        await ask_join(message)
        return

    await show_user_search_results(message, text)


async def delete_later(bot, chat_id, message_id):
    await asyncio.sleep(DELETE_AFTER)
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
        await bot.send_message(
            chat_id=chat_id,
            text="⏳ زمان نمایش ویدیو به پایان رسید؛ ویدیو حذف شد.",
        )
    except Exception:
        logging.exception("خطا در حذف خودکار ویدیو")


async def callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    data = query.data

    if data == "check_join":
        if await is_member(context.bot, user_id):
            await query.message.reply_text("عضویت تأیید شد! حالا /start رو بزن.")
        else:
            await query.message.reply_text("هنوز عضو کانال نشدی.")
        return

    if data.startswith("admin:"):
        if user_id != ADMIN_ID:
            return

        parts = data.split(":")
        action = parts[1]

        if action == "root":
            await show_admin_archive(query.message, edit=True)
            return

        if action == "series":
            await show_admin_seasons(query, int(parts[2]))
            return

        if action == "season":
            await show_admin_episodes(query, int(parts[2]), int(parts[3]))
            return

        if action == "movie":
            video_id = int(parts[2])
            with connect() as con:
                row = con.execute("SELECT title FROM videos WHERE id = ?", (video_id,)).fetchone()
                if not row:
                    await query.edit_message_text("این فیلم پیدا نشد.")
                    return
                title = row[0]
                ids = con.execute(
                    "SELECT id FROM videos WHERE title = ? AND kind = 'فیلم' ORDER BY id",
                    (title,),
                ).fetchall()
            buttons = [
                [InlineKeyboardButton(f"🗑 حذف نسخه {i + 1}", callback_data=f"admin:delete:{item[0]}")]
                for i, item in enumerate(ids)
            ]
            buttons.append([InlineKeyboardButton("⬅️ بازگشت به آرشیو", callback_data="admin:root")])
            await query.edit_message_text(f"🎬 {title}\n\nبرای حذف محتوا انتخاب کن:", reply_markup=InlineKeyboardMarkup(buttons))
            return

        if action == "delete":
            video_id = int(parts[2])
            with connect() as con:
                con.execute("DELETE FROM videos WHERE id = ?", (video_id,))
            await query.edit_message_text(
                "🗑 محتوا حذف شد.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("📚 بازگشت به آرشیو", callback_data="admin:root")]
                ]),
            )
            return

    if data.startswith("user:"):
        if not await is_member(context.bot, user_id):
            await query.message.reply_text("برای استفاده از بات ابتدا عضو کانال شو ❤️", reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("عضویت در کانال", url="https://t.me/QeshaaX")],
                [InlineKeyboardButton("بررسی عضویت", callback_data="check_join")],
            ]))
            return

        parts = data.split(":")
        if parts[1] == "series":
            await show_user_seasons(query, int(parts[2]))
            return
        if parts[1] == "season":
            await show_user_episodes(query, int(parts[2]), int(parts[3]))
            return

    if data.startswith("get:"):
        if not await is_member(context.bot, user_id):
            await ask_join(query.message)
            return

        video_id = int(data.split(":")[1])
        with connect() as con:
            row = con.execute(
                "SELECT title, kind, season, episode, file_id FROM videos WHERE id = ?",
                (video_id,),
            ).fetchone()
            if row:
                con.execute(
                    "INSERT INTO downloads (user_id, video_id) VALUES (?, ?)",
                    (user_id, video_id),
                )

        if not row:
            await query.message.reply_text("این محتوا پیدا نشد.")
            return

        title, kind, season, episode, file_id = row
        caption = title
        if kind == "سریال":
            caption += f" | فصل {season} قسمت {episode}"

        try:
            sent = await context.bot.send_video(
                chat_id=user_id,
                video=file_id,
                caption=caption,
            )
            asyncio.create_task(delete_later(context.bot, user_id, sent.message_id))
        except Exception:
            logging.exception("خطا در ارسال ویدیو")
            await query.message.reply_text("ارسال ویدیو ناموفق بود. دوباره تلاش کن.")


def main():
    if not TOKEN:
        raise RuntimeError("متغیر BOT_TOKEN تنظیم نشده است.")

    setup_db()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(MessageHandler(filters.VIDEO | filters.Document.VIDEO, receive_video))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    app.add_handler(CallbackQueryHandler(callbacks))
    app.run_polling()


if __name__ == "__main__":
    main()
     (f"%{text}%",),
        ).fetchall()

    if not rows:
        await message.reply_text(
            "متأسفانه چیزی پیدا نکردم."
        )
        return

    buttons = []

    for item_id, title, kind, season, episode in rows:
        label = title

        if kind == "سریال":
            label += f" | فصل {season} قسمت {episode}"

        buttons.append([
            InlineKeyboardButton(
                label,
                callback_data=f"get:{item_id}",
            )
        ])

    await message.reply_text(
        "🎬 نتایج جست‌وجو:",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def delete_later(bot, chat_id, message_id):
    await asyncio.sleep(DELETE_AFTER)

    try:
        await bot.delete_message(
            chat_id=chat_id,
            message_id=message_id,
        )

        await bot.send_message(
            chat_id=chat_id,
            text="⏳ زمان نمایش ویدیو به پایان رسید؛ ویدیو حذف شد.",
        )

    except Exception:
        logging.exception("خطا در حذف خودکار ویدیو")


async def callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id

    if query.data == "check_join":
        if await is_member(context.bot, user_id):
            await query.message.reply_text(
                "عضویت تأیید شد! حالا /start رو بزن."
            )
        else:
            await query.message.reply_text(
                "هنوز عضو کانال نشدی."
            )
        return

    if query.data.startswith("del:"):
        if user_id != ADMIN_ID:
            return

        video_id = int(query.data.split(":")[1])

        with connect() as con:
            con.execute(
                "DELETE FROM videos WHERE id = ?",
                (video_id,),
            )

        await query.edit_message_text(
            "🗑 محتوا از آرشیو حذف شد."
        )
        return

    if query.data.startswith("get:"):
        if not await is_member(context.bot, user_id):
            await query.message.reply_text(
                "ابتدا عضو کانال شو: https://t.me/QeshaaX"
            )
            return

        video_id = int(query.data.split(":")[1])

        with connect() as con:
            row = con.execute(
                """
                SELECT title, kind, season, episode, file_id
                FROM videos WHERE id = ?
                """,
                (video_id,),
            ).fetchone()

            if row:
                con.execute(
                    """
                    INSERT INTO downloads (user_id, video_id)
                    VALUES (?, ?)
                    """,
                    (user_id, video_id),
                )

        if not row:
            await query.message.reply_text(
                "این محتوا پیدا نشد."
            )
            return

        title, kind, season, episode, file_id = row

        caption = title

        if kind == "سریال":
            caption += f" | فصل {season} قسمت {episode}"

        try:
            sent = await context.bot.send_video(
                chat_id=user_id,
                video=file_id,
                caption=caption,
            )

            asyncio.create_task(
                delete_later(
                    context.bot,
                    user_id,
                    sent.message_id,
                )
            )

        except Exception:
            logging.exception("خطا در ارسال ویدیو")
            await query.message.reply_text(
                "ارسال ویدیو ناموفق بود. دوباره تلاش کن."
            )


def main():
    if not TOKEN:
        raise RuntimeError(
            "متغیر BOT_TOKEN تنظیم نشده است."
        )

    setup_db()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(CommandHandler("cancel", cancel))

    app.add_handler(
        MessageHandler(filters.VIDEO, receive_video)
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            text_handler,
        )
    )

    app.add_handler(CallbackQueryHandler(callbacks))

    app.run_polling()


if __name__ == "__main__":
    main()
