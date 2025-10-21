import os
BOT_TOKEN = os.getenv("BOT_TOKEN")

# Здесь вставляется весь код бота, который мы писали ранее
# Не забудьте вставить полный код с функциями добавления таблеток, напоминаний и т.д.
import asyncio
import random
from datetime import datetime, timedelta
import aiosqlite
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)

# ──────────────── НАСТРОЙКИ ────────────────
BOT_TOKEN = "7960599889:AAGlwGJwE6Pn6gePE1QvoYf3tHlhudl-kuo"
DB_FILE = "meds.db"
scheduler = AsyncIOScheduler()

HEART_COLORS = ["❤️", "🧡", "💛", "💚", "💙", "💜", "🤍", "🩵", "🩷"]
PET_NAMES = ["Малышка", "Любимкина", "Принцесса", "Хубабуба", "Зайкин"]

# Состояния диалога
ADD_NAME, ADD_TIME, CHOOSE_COLOR = range(3)
WAITING_EDIT = "WAITING_EDIT"

# ──────────────── ФРАЗЫ ────────────────
MORNING_PHRASES = [
    "🌞 Доброе утро, {pet}! Пора принять {heart} *{name}* 💊",
    "☀️ Просыпайся, {pet}! Не забудь про {heart} *{name}* 💕",
    "💖 Доброе утро, {pet}! Твоя таблеточка {heart} ждёт тебя!",
    "🌸 Привет, {pet}! Самое время принять {heart} *{name}* 💊",
]
DAY_PHRASES = [
    "💊 {pet}, пора принять {heart} *{name}*!",
    "💕 Не забудь про {heart} *{name}*, {pet}!",
    "🌷 Эй, {pet}! Время заботы о себе — прими {heart} *{name}* 💖",
    "💫 Напоминаю, {pet} — {heart} *{name}* ждёт тебя!",
    "💋 Пора выпить {heart} *{name}*, {pet} 💊",
]
REMINDER_PHRASES = [
    "⏰ {pet}, ты ещё не приняла {heart} *{name}* 💊",
    "💌 Напоминаю, {pet}! Не забудь про {heart} *{name}* 💕",
    "✨ Ещё раз напоминаю, {pet}: {heart} *{name}* ждёт тебя 💖",
    "💭 {pet}, помни: забота о себе — это важно 💊 {heart} *{name}*",
]

# ──────────────── ИНИЦИАЛИЗАЦИЯ БД ────────────────
async def init_db():
    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("""
        CREATE TABLE IF NOT EXISTS meds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            name TEXT,
            time TEXT,
            color TEXT,
            taken INTEGER DEFAULT 0
        )
        """)
        await db.execute("""
        CREATE TABLE IF NOT EXISTS stats (
            user_id INTEGER,
            name TEXT,
            taken_count INTEGER DEFAULT 0,
            missed_count INTEGER DEFAULT 0,
            PRIMARY KEY (user_id, name)
        )
        """)
        await db.execute("""
        CREATE TABLE IF NOT EXISTS reminders (
            user_id INTEGER,
            name TEXT,
            attempt INTEGER DEFAULT 1,
            last_sent TIMESTAMP,
            PRIMARY KEY (user_id, name)
        )
        """)
        await db.commit()

# ──────────────── ГЛАВНОЕ МЕНЮ ────────────────
def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ Добавить таблетку", callback_data="add_med")],
        [InlineKeyboardButton("📋 Мой список", callback_data="list_meds")],
        [InlineKeyboardButton("⚙️ Редактировать таблетку", callback_data="edit_med")],
        [InlineKeyboardButton("📊 Статистика", callback_data="stats")],
    ])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pet = random.choice(PET_NAMES)
    await update.message.reply_text(
        f"👋 Привет, {pet}! Что хочешь сделать?",
        reply_markup=main_menu(),
    )

# ──────────────── ДОБАВЛЕНИЕ ТАБЛЕТОК ────────────────
async def add_med_init(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("💊 Как называется таблетка?")
    return ADD_NAME

async def add_med_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["med_name"] = update.message.text
    context.user_data["med_times"] = []
    await update.message.reply_text("⏰ Во сколько тебе напомнить таблетку? (формат HH:MM)")
    return ADD_TIME

async def add_med_time(update: Update, context: ContextTypes.DEFAULT_TYPE):
    time_str = update.message.text.strip()
    try:
        datetime.strptime(time_str, "%H:%M")
    except ValueError:
        await update.message.reply_text("⚠️ Укажи время в формате HH:MM, например 09:30")
        return ADD_TIME

    context.user_data["med_times"].append(time_str)

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ Ещё время", callback_data="add_more")],
        [InlineKeyboardButton("✅ Готово", callback_data="done")],
    ])
    await update.message.reply_text(f"✅ Время {time_str} добавлено.", reply_markup=keyboard)
    return ADD_TIME

async def add_more_time(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("⏰ Введи ещё одно время:")
    return ADD_TIME

async def choose_color_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    buttons = [
        [InlineKeyboardButton(h, callback_data=f"color|{h}") for h in HEART_COLORS[i:i+3]]
        for i in range(0, len(HEART_COLORS), 3)
    ]
    await query.edit_message_text("💞 Выбери цвет сердечка для этой таблетки:", reply_markup=InlineKeyboardMarkup(buttons))
    return CHOOSE_COLOR

async def save_med(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    color = query.data.split("|")[1]
    context.user_data["color"] = color

    user_id = query.from_user.id
    name = context.user_data["med_name"]
    times = context.user_data["med_times"]

    async with aiosqlite.connect(DB_FILE) as db:
        for t in times:
            await db.execute(
                "INSERT INTO meds (user_id, name, time, color) VALUES (?, ?, ?, ?)",
                (user_id, name, t, color),
            )
            h, m = map(int, t.split(":"))
            schedule_reminder(user_id, name, h, m)
        await db.execute(
            "INSERT OR IGNORE INTO stats (user_id, name) VALUES (?, ?)",
            (user_id, name),
        )
        await db.commit()

    await query.edit_message_text(
        f"💖 Отлично! {color} *{name}* добавлена на {', '.join(times)}",
        parse_mode="Markdown",
        reply_markup=main_menu(),
    )
    return ConversationHandler.END

# ──────────────── СПИСОК ТАБЛЕТОК ────────────────
async def list_meds(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id

    async with aiosqlite.connect(DB_FILE) as db:
        async with db.execute(
            "SELECT id, name, time, color, taken FROM meds WHERE user_id=? ORDER BY time",
            (user_id,),
        ) as cur:
            meds = await cur.fetchall()

    if not meds:
        await query.edit_message_text("😴 У тебя пока нет добавленных таблеток.", reply_markup=main_menu())
        return

    msg = "📋 *Твои таблетки:*\n\n"
    buttons = []

    for med_id, name, t, color, taken in meds:
        status = "✅ Принята" if taken else "⏰ Ожидает"
        msg += f"{color} *{name}* — {t} ({status})\n"
        if not taken:
            buttons.append([InlineKeyboardButton(f"✅ Принял {color} {name}", callback_data=f"taken_manual|{med_id}")])

    buttons.append([InlineKeyboardButton("🏠 В меню", callback_data="back_to_menu")])
    await query.edit_message_text(msg, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(buttons))

# ──────────────── СТАТИСТИКА ────────────────
async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id

    async with aiosqlite.connect(DB_FILE) as db:
        async with db.execute(
            "SELECT name, taken_count, missed_count FROM stats WHERE user_id=?",
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()

    if not rows:
        await query.edit_message_text("📊 Пока нет статистики.", reply_markup=main_menu())
        return

    msg = "📈 *Твоя статистика:*\n\n"
    for name, t, m in rows:
        msg += f"💊 *{name}*: принято {t}, пропущено {m}\n"

    await query.edit_message_text(msg, parse_mode="Markdown", reply_markup=main_menu())

# ──────────────── РЕДАКТИРОВАНИЕ ────────────────
async def edit_med(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id

    async with aiosqlite.connect(DB_FILE) as db:
        async with db.execute("SELECT id, name, color FROM meds WHERE user_id=?", (user_id,)) as c:
            meds = await c.fetchall()

    if not meds:
        await query.edit_message_text("😅 У тебя пока нет таблеток.", reply_markup=main_menu())
        return

    buttons = [[InlineKeyboardButton(f"{color} {name}", callback_data=f"choose_edit|{med_id}")] for med_id, name, color in meds]
    buttons.append([InlineKeyboardButton("🏠 Назад", callback_data="back_to_menu")])
    await query.edit_message_text("⚙️ Выбери таблетку для редактирования:", reply_markup=InlineKeyboardMarkup(buttons))

async def choose_edit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    _, med_id = query.data.split("|")
    context.user_data["edit_med_id"] = med_id

    buttons = [
        [InlineKeyboardButton("✏️ Изменить название", callback_data="edit_name")],
        [InlineKeyboardButton("🕒 Изменить время", callback_data="edit_time")],
        [InlineKeyboardButton("💗 Изменить цвет сердечка", callback_data="edit_color")],
        [InlineKeyboardButton("❌ Удалить", callback_data="delete_med")],
        [InlineKeyboardButton("↩️ Назад", callback_data="edit_med")],
    ]
    await query.edit_message_text("Что хочешь изменить? 💊", reply_markup=InlineKeyboardMarkup(buttons))

async def edit_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("✏️ Введи новое название таблетки:")
    context.user_data["edit_field"] = "name"
    return WAITING_EDIT

async def edit_time(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("🕒 Введи новое время в формате ЧЧ:ММ (например, 09:30):")
    context.user_data["edit_field"] = "time"
    return WAITING_EDIT

async def edit_color(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    buttons = [[InlineKeyboardButton(h, callback_data=f"color|{h}") for h in HEART_COLORS[i:i+3]] for i in range(0, len(HEART_COLORS), 3)]
    await query.edit_message_text("Выбери новый цвет сердечка:", reply_markup=InlineKeyboardMarkup(buttons))

async def set_color(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    _, color = query.data.split("|")
    med_id = context.user_data.get("edit_med_id")

    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("UPDATE meds SET color=? WHERE id=?", (color, med_id))
        await db.commit()

    await query.edit_message_text(f"💗 Цвет обновлён на {color}!", reply_markup=main_menu())

async def delete_med(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    med_id = context.user_data.get("edit_med_id")

    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("DELETE FROM meds WHERE id=?", (med_id,))
        await db.commit()

    await query.edit_message_text("❌ Таблетка удалена.", reply_markup=main_menu())

async def process_edit_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_input = update.message.text.strip()
    field = context.user_data.get("edit_field")
    med_id = context.user_data.get("edit_med_id")

    if not med_id or not field:
        await update.message.reply_text("⚠️ Ошибка редактирования.", reply_markup=main_menu())
        return

    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute(f"UPDATE meds SET {field}=? WHERE id=?", (user_input, med_id))
        await db.commit()

    await update.message.reply_text(f"✅ Поле *{field}* обновлено!", parse_mode="Markdown", reply_markup=main_menu())
    context.user_data.pop("edit_field", None)
    context.user_data.pop("edit_med_id", None)

# ──────────────── НАПОМИНАНИЯ ────────────────
def schedule_reminder(user_id, name, hour, minute):
    scheduler.add_job(
        send_reminder,
        "cron",
        hour=hour,
        minute=minute,
        args=[user_id, name],
        id=f"{user_id}_{name}_{hour}_{minute}",
        replace_existing=True,
    )

async def send_reminder(user_id, name):
    app = Application.builder().token(BOT_TOKEN).build()
    async with aiosqlite.connect(DB_FILE) as db:
        async with db.execute("SELECT color FROM meds WHERE user_id=? AND name=? LIMIT 1", (user_id, name)) as c:
            row = await c.fetchone()
            if not row:
                return
            color = row[0]

    now = datetime.now().time()
    pet = random.choice(PET_NAMES)
    phrase = random.choice(MORNING_PHRASES if 6 <= now.hour < 12 else DAY_PHRASES)
    text = phrase.format(pet=pet, heart=color, name=name)

    keyboard = InlineKeyboardMarkup.from_button(
        InlineKeyboardButton("✅ Приняла", callback_data=f"taken|{name}")
    )

    await app.bot.send_message(chat_id=user_id, text=text, parse_mode="Markdown", reply_markup=keyboard)

    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("INSERT OR REPLACE INTO reminders (user_id, name, attempt, last_sent) VALUES (?, ?, 2, datetime('now'))", (user_id, name))
        await db.commit()

    scheduler.add_job(repeat_reminder, "date", run_date=datetime.now() + timedelta(minutes=15), args=[user_id, name], id=f"repeat_{user_id}_{name}", replace_existing=True)

async def repeat_reminder(user_id, name):
    async with aiosqlite.connect(DB_FILE) as db:
        async with db.execute("SELECT color FROM meds WHERE user_id=? AND name=?", (user_id, name)) as c:
            row = await c.fetchone()
            if not row:
                return
            color = row[0]

        async with db.execute("SELECT attempt FROM reminders WHERE user_id=? AND name=?", (user_id, name)) as c:
            row = await c.fetchone()
            attempt = row[0] if row else 1

        async with db.execute("SELECT taken FROM meds WHERE user_id=? AND name=?", (user_id, name)) as c:
            status = await c.fetchone()
            if status and status[0] == 1:
                await db.execute("DELETE FROM reminders WHERE user_id=? AND name=?", (user_id, name))
                await db.commit()
                return

        if attempt > 4:
            await db.execute("UPDATE stats SET missed_count=missed_count+1 WHERE user_id=? AND name=?", (user_id, name))
            await db.execute("DELETE FROM reminders WHERE user_id=? AND name=?", (user_id, name))
            await db.commit()
            app = Application.builder().token(BOT_TOKEN).build()
            await app.bot.send_message(chat_id=user_id, text=f"😔 {random.choice(PET_NAMES)}, ты так и не приняла {color} *{name}*.", parse_mode="Markdown")
            return

        pet = random.choice(PET_NAMES)
        phrase = random.choice(REMINDER_PHRASES)
        text = phrase.format(pet=pet, heart=color, name=name)

        app = Application.builder().token(BOT_TOKEN).build()
        keyboard = InlineKeyboardMarkup.from_button(
            InlineKeyboardButton("✅ Приняла", callback_data=f"taken|{name}")
        )
        await app.bot.send_message(chat_id=user_id, text=text, parse_mode="Markdown", reply_markup=keyboard)

        await db.execute("INSERT OR REPLACE INTO reminders (user_id, name, attempt, last_sent) VALUES (?, ?, ?, datetime('now'))", (user_id, name, attempt + 1))
        await db.commit()

# ──────────────── МАРКИРОВКА ПРИНЯТИЯ ────────────────
async def mark_taken(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id

    if query.data.startswith("taken|"):
        _, name = query.data.split("|")
        where_clause = "name=?"
        param = (user_id, name)
    else:
        _, med_id = query.data.split("|")
        where_clause = "id=?"
        param = (int(med_id),)

    async with aiosqlite.connect(DB_FILE) as db:
        async with db.execute(f"SELECT name FROM meds WHERE {where_clause}", param) as c:
            row = await c.fetchone()
            if not row:
                await query.edit_message_text("⚠️ Не удалось найти таблетку.")
                return
            name = row[0]

        await db.execute(f"UPDATE meds SET taken=1 WHERE {where_clause}", param)
        await db.execute("UPDATE stats SET taken_count=taken_count+1 WHERE user_id=? AND name=?", (user_id, name))
        await db.execute("DELETE FROM reminders WHERE user_id=? AND name=?", (user_id, name))
        await db.commit()

    await query.edit_message_text(f"✅ Отлично! *{name}* принята 💖", parse_mode="Markdown")

async def back_to_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("🏠 Главное меню:", reply_markup=main_menu())

# ──────────────── MAIN ────────────────
async def main():
    await init_db()
    scheduler.start()
    app = Application.builder().token(BOT_TOKEN).build()

    # Команды
    app.add_handler(CommandHandler("start", start))

    # Добавление таблеток
    add_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(add_med_init, pattern="^add_med$")],
        states={
            ADD_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_med_name)],
            ADD_TIME: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, add_med_time),
                CallbackQueryHandler(add_more_time, pattern="^add_more$"),
                CallbackQueryHandler(choose_color_prompt, pattern="^done$"),
            ],
            CHOOSE_COLOR: [CallbackQueryHandler(save_med, pattern="^color\\|")],
        },
        fallbacks=[CommandHandler("start", start)],
    )
    app.add_handler(add_conv)

    # Меню и кнопки
    app.add_handler(CallbackQueryHandler(list_meds, pattern="^list_meds$"))
    app.add_handler(CallbackQueryHandler(stats, pattern="^stats$"))
    app.add_handler(CallbackQueryHandler(back_to_menu, pattern="^back_to_menu$"))
    app.add_handler(CallbackQueryHandler(edit_med, pattern="^edit_med$"))
    app.add_handler(CallbackQueryHandler(choose_edit, pattern="^choose_edit\\|"))
    app.add_handler(CallbackQueryHandler(edit_name, pattern="^edit_name$"))
    app.add_handler(CallbackQueryHandler(edit_time, pattern="^edit_time$"))
    app.add_handler(CallbackQueryHandler(edit_color, pattern="^edit_color$"))
    app.add_handler(CallbackQueryHandler(set_color, pattern="^color\\|"))
    app.add_handler(CallbackQueryHandler(delete_med, pattern="^delete_med$"))
    app.add_handler(CallbackQueryHandler(mark_taken, pattern="^(taken\\||taken_manual\\|)"))

    # Ввод нового названия или времени
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, process_edit_input))

    print("🚀 Бот запущен!")
    await app.run_polling()

if __name__ == "__main__":
    asyncio.run(main())
