import os
import html
import math
import time
import random
import sqlite3
import logging
import telebot
from telebot import types

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
PAYMENT_DETAILS = os.getenv(
    "PAYMENT_DETAILS",
    "Реквизиты не заданы. Добавьте PAYMENT_DETAILS в Railway."
).strip()
ENV_ADMIN_ID = os.getenv("ADMIN_ID", "").strip()
GIVEAWAY_END_DATE = os.getenv("GIVEAWAY_END_DATE", "31 декабря в 20:00 МСК").strip()
SUPPORT_USERNAME = os.getenv("SUPPORT_USERNAME", "@Gass_Bat").strip()
CHANNEL_URL = os.getenv("CHANNEL_URL", "").strip()

SUPPORT_HANDLE = SUPPORT_USERNAME.lstrip("@")
SUPPORT_DISPLAY = f"@{SUPPORT_HANDLE}" if SUPPORT_HANDLE else ""
SUPPORT_URL = f"https://t.me/{SUPPORT_HANDLE}" if SUPPORT_HANDLE else ""

if not BOT_TOKEN:
    raise RuntimeError("Не задана переменная окружения BOT_TOKEN!")

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
BOT_USERNAME = bot.get_me().username

# === ПРАЙС-ЛИСТ ===
# Звёзды: гарантированный плюс на каждом пакете + бонусные звёзды от 500 ⭐
STARS_PACKAGES = [
    {"id": "s50", "stars": 50, "bonus": 0, "price": 85, "label": "⭐ 50 звёзд — 85 ₽ (пробный)"},
    {"id": "s100", "stars": 100, "bonus": 0, "price": 165, "label": "⭐ 100 звёзд — 165 ₽"},
    {"id": "s250", "stars": 250, "bonus": 0, "price": 410, "label": "⭐ 250 звёзд — 410 ₽"},
    {"id": "s500", "stars": 500, "bonus": 10, "price": 815, "label": "⭐ 500 + 10 🎁 звёзд — 815 ₽"},
    {"id": "s1000", "stars": 1000, "bonus": 20, "price": 1620, "label": "⭐ 1 000 + 20 🎁 звёзд — 1 620 ₽ 🔥"},
    {"id": "s2500", "stars": 2500, "bonus": 50, "price": 4025, "label": "⭐ 2 500 + 50 🎁 звёзд — 4 025 ₽ 💎"},
]

# Premium: минимальный плюс (~3%), без работы в убыток
PREMIUM_PACKAGES = [
    {"id": "p3", "months": 3, "price": 1240, "label": "💎 ТГ Премиум 3 мес. — 1 240 ₽ (413 ₽/мес)"},
    {"id": "p6", "months": 6, "price": 1650, "label": "💎 ТГ Премиум 6 мес. — 1 650 ₽ 🔥 (275 ₽/мес)"},
    {"id": "p12", "months": 12, "price": 2990, "label": "💎 ТГ Премиум 12 мес. — 2 990 ₽ (249 ₽/мес)"},
]

EXACT_STARS_PRICES = {p["stars"]: p["price"] for p in STARS_PACKAGES}

ALL_ITEMS = {}
for p in STARS_PACKAGES:
    if p["bonus"] > 0:
        title = f"{p['stars']} ⭐ (+{p['bonus']} ⭐ бонус = {p['stars'] + p['bonus']} ⭐)"
    else:
        title = f"{p['stars']} ⭐"
    ALL_ITEMS[p["id"]] = {"type": "stars", "title": title, "price": p["price"]}

for p in PREMIUM_PACKAGES:
    ALL_ITEMS[p["id"]] = {
        "type": "premium",
        "title": f"Telegram Premium ({p['months']} мес.)",
        "price": p["price"],
    }

# === ГЕНЕРАТОР 136 ЖИВЫХ ОТЗЫВОВ ===
STARS_REVIEW_TEXTS = [
    "четко",
    "топ все быстро",
    "супер",
    "четко работает все",
    "дешевле не видел",
    "круто",
    "все очень быстро и не дорого спасибоо",
    "звезды приходят быстро покупайте смело без скама",
    "братик ток у тебя покупаю",
    "пришли за минуту спс",
    "имба бот",
    "норм все пришло",
    "оплатил по сбп и сразу закинули",
    "думал кинут но все честно пришло",
    "быстро без лишней возни",
    "рекомендую",
    "все гуд",
    "спасибо большое пришли моментально",
    "лучший бот по звездам",
    "брал на подарок другу все четко",
    "удобно что без регистрации",
    "не первый раз беру все супер",
    "очень быстро выдали",
    "кайф",
    "топчик",
    "спс все на месте",
    "моментально пришли",
    "дешево и быстро",
    "все работает как надо",
    "советую",
    "за 2 минуты пришли звезды",
    "отличный бот быстро выдал звезды",
    "без обмана все пришло",
    "четкий сервис",
    "огонь",
    "все ровно",
    "взял на пробу не обманули буду брать еще",
    "быстрее чем на других сайтах",
    "просто пушка",
    "норм цена и быстро",
]

PREMIUM_REVIEW_TEXTS = [
    "прем пришел за 2 минуты топ",
    "четко подключили прем без пароля",
    "дешевле чем в эпл стор спс",
    "брал на 3 месяца все супер",
    "подарил другу прем пришло сразу",
    "имба подписка активировалась моментально",
    "все честно без скама прем на акке",
    "быстро оформили спасибо большое",
    "топ бот для према",
    "взял на полгода выгодно вышло",
    "четко работает советую",
    "премиум пришел сразу без проблем",
    "супер не надо зарубежную карту искать",
    "оплатил по сбп и сразу прем прилетел",
    "лучшая цена на тг прем",
]

REVIEW_STARS_ITEMS = [
    "Telegram Stars — 50 ⭐",
    "Telegram Stars — 75 ⭐",
    "Telegram Stars — 100 ⭐",
    "Telegram Stars — 150 ⭐",
    "Telegram Stars — 200 ⭐",
    "Telegram Stars — 250 ⭐",
    "Telegram Stars — 500 ⭐",
    "Telegram Stars — 700 ⭐",
    "Telegram Stars — 1 000 ⭐",
    "Telegram Stars — 2 500 ⭐",
]

REVIEW_PREMIUM_ITEMS = [
    "Telegram Premium — 3 мес.",
    "Telegram Premium — 6 мес.",
    "Telegram Premium — 12 мес.",
]

TARGET_STARTER_REVIEWS = 136
REVIEWS_PER_PAGE = 5

MIN_CUSTOM_STARS = 50
MAX_CUSTOM_STARS = 10000
TICKETS_PER_ORDER = 1
TICKETS_FOR_REFERRAL_ORDER = 2

pending_recipient = {}
pending_custom_stars = set()
pending_review = set()
pending_receipt = {}


def build_starter_reviews(count: int = TARGET_STARTER_REVIEWS):
    rng = random.Random(202612)
    rows = []
    for _ in range(count):
        if rng.random() < 0.25:
            item = rng.choice(REVIEW_PREMIUM_ITEMS)
            text = rng.choice(PREMIUM_REVIEW_TEXTS)
        else:
            item = rng.choice(REVIEW_STARS_ITEMS)
            text = rng.choice(STARS_REVIEW_TEXTS)
        rows.append((item, text, ""))
    rows.reverse()
    return rows


def calc_stars_price(stars: int) -> int:
    if stars in EXACT_STARS_PRICES:
        return EXACT_STARS_PRICES[stars]
    if stars < 100:
        return min(165, max(85, math.ceil(stars * 1.68)))
    if stars < 250:
        return min(410, math.ceil(stars * 1.65))
    if stars < 500:
        return min(815, math.ceil(stars * 1.64))
    if stars < 1000:
        return min(1620, math.ceil(stars * 1.63))
    if stars < 2500:
        return min(4025, math.ceil(stars * 1.62))
    return math.ceil(stars * 1.61)


def get_item_info(item_id: str):
    if item_id in ALL_ITEMS:
        return ALL_ITEMS[item_id]
    if item_id.startswith("custom_"):
        raw = item_id.replace("custom_", "", 1)
        if raw.isdigit():
            stars = int(raw)
            if MIN_CUSTOM_STARS <= stars <= MAX_CUSTOM_STARS:
                return {"type": "stars", "title": f"{stars} ⭐", "price": calc_stars_price(stars)}
    return None


def clear_states(user_id: int):
    pending_recipient.pop(user_id, None)
    pending_custom_stars.discard(user_id)
    pending_review.discard(user_id)
    pending_receipt.pop(user_id, None)


# === БАЗА ДАННЫХ (SQLite) ===
def init_db():
    conn = sqlite3.connect("shop.db")
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            referrer_id INTEGER,
            joined_giveaway INTEGER DEFAULT 0,
            tickets INTEGER DEFAULT 0
        )
    """)
    cols = [row[1] for row in c.execute("PRAGMA table_info(users)").fetchall()]
    if "referrer_id" not in cols:
        c.execute("ALTER TABLE users ADD COLUMN referrer_id INTEGER")

    c.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            order_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            buyer_username TEXT,
            item_title TEXT,
            price INTEGER,
            recipient TEXT,
            status TEXT DEFAULT 'pending'
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS reviews (
            review_id INTEGER PRIMARY KEY AUTOINCREMENT,
            amount TEXT,
            text TEXT,
            created_at TEXT
        )
    """)
    rev_cols = [row[1] for row in c.execute("PRAGMA table_info(reviews)").fetchall()]
    if "created_at" not in rev_cols:
        c.execute("ALTER TABLE reviews ADD COLUMN created_at TEXT")

    count = c.execute("SELECT COUNT(*) FROM reviews").fetchone()[0]
    if count < TARGET_STARTER_REVIEWS:
        c.execute("DELETE FROM reviews")
        c.executemany(
            "INSERT INTO reviews (amount, text, created_at) VALUES (?, ?, ?)",
            build_starter_reviews(TARGET_STARTER_REVIEWS),
        )
    conn.commit()
    conn.close()


def db_execute(query, params=(), fetchone=False, fetchall=False):
    conn = sqlite3.connect("shop.db")
    c = conn.cursor()
    c.execute(query, params)
    res = None
    if fetchone:
        res = c.fetchone()
    elif fetchall:
        res = c.fetchall()
    conn.commit()
    last_id = c.lastrowid
    conn.close()
    return res if (fetchone or fetchall) else last_id


def get_admin_id():
    if ENV_ADMIN_ID.isdigit():
        return int(ENV_ADMIN_ID)
    row = db_execute("SELECT value FROM settings WHERE key = 'admin_id'", fetchone=True)
    return int(row[0]) if row else None


def register_user(user, referrer_id=None):
    existing = db_execute("SELECT user_id FROM users WHERE user_id = ?", (user.id,), fetchone=True)
    uname = f"@{user.username}" if user.username else f"id{user.id}"
    valid_ref = referrer_id if (referrer_id and referrer_id != user.id) else None

    if not existing:
        db_execute(
            "INSERT INTO users (user_id, username, referrer_id, joined_giveaway, tickets) VALUES (?, ?, ?, 0, 0)",
            (user.id, uname, valid_ref),
        )
    else:
        db_execute("UPDATE users SET username = ? WHERE user_id = ?", (uname, user.id))


# === КЛАВИАТУРЫ И ЭКРАНЫ ===
def main_menu_kb():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("⭐ Купить звёзды", "💎 ТГ Премиум")
    kb.row("🎉 Розыгрыш 250 ⭐", "💬 Отзывы")
    kb.row("🆘 Поддержка и гарантии", "ℹ️ Как это работает")
    return kb


def support_kb():
    kb = types.InlineKeyboardMarkup(row_width=1)
    if SUPPORT_URL:
        kb.add(types.InlineKeyboardButton("💬 Написать в поддержку", url=SUPPORT_URL))
    if CHANNEL_URL:
        kb.add(types.InlineKeyboardButton("📢 Наш канал", url=CHANNEL_URL))
    kb.add(types.InlineKeyboardButton("⭐ Проверить на 50 звёздах (85 ₽)", callback_data="buy:s50"))
    return kb


def send_stars_menu(chat_id):
    kb = types.InlineKeyboardMarkup(row_width=1)
    for p in STARS_PACKAGES:
        kb.add(types.InlineKeyboardButton(p["label"], callback_data=f"buy:{p['id']}"))
    kb.add(types.InlineKeyboardButton("✏️ Ввести своё количество (от 50 ⭐)", callback_data="custom_stars"))
    if SUPPORT_URL:
        kb.add(types.InlineKeyboardButton("🆘 Есть вопрос? Написать админу", url=SUPPORT_URL))
    bot.send_message(
        chat_id,
        "⭐ <b>Выберите пакет Telegram Stars или введите своё число:</b>\n\n"
        "• Официальная отправка через <b>Fragment</b> — пароль не нужен.\n"
        "• Покупаете впервые? Проверьте скорость с пакета <b>50 ⭐ за 85 ₽</b>.\n"
        "• От <b>500 ⭐</b> дарим <b>+10 / +20 / +50 ⭐ бонусом</b> к заказу 🎁\n"
        f"• За каждый оплаченный заказ начисляем <b>+{TICKETS_PER_ORDER} билет</b> в розыгрыш 250 ⭐!",
        reply_markup=kb,
    )


def send_premium_menu(chat_id):
    kb = types.InlineKeyboardMarkup(row_width=1)
    for p in PREMIUM_PACKAGES:
        kb.add(types.InlineKeyboardButton(p["label"], callback_data=f"buy:{p['id']}"))
    if SUPPORT_URL:
        kb.add(types.InlineKeyboardButton("🆘 Задать вопрос перед покупкой", url=SUPPORT_URL))
    bot.send_message(
        chat_id,
        "💎 <b>Подарочный Telegram Premium по @username:</b>\n\n"
        "• Отлично подходит для <b>подарка другу</b> и сроков на <b>3 и 6 месяцев</b> (их нет в обычной подписке).\n"
        "• Работает на iPhone и любых номерах без зарубежных карт.\n"
        "• Пароль не требуется — официальная активация через Fragment за 1–5 минут.\n"
        f"• За покупку автоматически начисляем <b>+{TICKETS_PER_ORDER} билет</b> в розыгрыш 250 ⭐!\n\n"
        "Выберите срок подписки ниже 👇",
        reply_markup=kb,
    )


def build_reviews_page(page: int = 1):
    total = db_execute("SELECT COUNT(*) FROM reviews", fetchone=True)[0]
    total_pages = max(1, math.ceil(total / REVIEWS_PER_PAGE))
    page = max(1, min(page, total_pages))
    offset = (page - 1) * REVIEWS_PER_PAGE

    rows = db_execute(
        "SELECT amount, text FROM reviews ORDER BY review_id DESC LIMIT ? OFFSET ?",
        (REVIEWS_PER_PAGE, offset),
        fetchall=True,
    )

    lines = [
        "⭐ <b>Отзывы Bars Stars Shop</b>",
        f"Всего: <b>{total}</b> | ✅ Позитивных: <b>{total}</b> | ❌ Негативных: <b>0</b>",
        "━━━━━━━━━━━━━━━━━━━━",
    ]
    for amount, text in rows:
        icon = "💎" if "Premium" in amount else "⭐"
        lines.append(
            f"{icon} <b>{amount}</b> • ✅ Позитивный\n"
            f"{text}\n"
        )

    kb = types.InlineKeyboardMarkup()
    nav = []
    if page > 1:
        nav.append(types.InlineKeyboardButton("⬅️ Назад", callback_data=f"rev_page:{page - 1}"))
    nav.append(types.InlineKeyboardButton(f"{page} / {total_pages}", callback_data="rev_noop"))
    if page < total_pages:
        nav.append(types.InlineKeyboardButton("Вперёд ➡️", callback_data=f"rev_page:{page + 1}"))
    kb.row(*nav)
    kb.add(types.InlineKeyboardButton("✍️ Добавить отзыв", callback_data="add_review"))
    if CHANNEL_URL:
        kb.add(types.InlineKeyboardButton("📢 Наш канал", url=CHANNEL_URL))

    return "\n".join(lines), kb


def create_order_invoice(chat_id, user, item_id, recipient):
    item = get_item_info(item_id)
    if not item:
        return
    buyer_uname = f"@{user.username}" if user.username else f"id{user.id}"
    safe_recipient = html.escape(recipient)
    safe_payment = html.escape(PAYMENT_DETAILS)
    order_id = db_execute(
        "INSERT INTO orders (user_id, buyer_username, item_title, price, recipient, status) VALUES (?, ?, ?, ?, ?, 'pending')",
        (user.id, buyer_uname, item["title"], item["price"], safe_recipient),
    )

    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(types.InlineKeyboardButton("✅ Я оплатил", callback_data=f"paid:{order_id}"))
    if SUPPORT_URL:
        kb.add(types.InlineKeyboardButton("💬 Вопрос по оплате / Поддержка", url=SUPPORT_URL))

    text = (
        f"🧾 <b>Заказ №{order_id}</b>\n\n"
        f"📦 Товар: <b>{item['title']}</b>\n"
        f"👤 Получатель: <code>{safe_recipient}</code>\n"
        f"💰 Сумма к переводу: <b>{item['price']} ₽</b>\n\n"
        f"💳 <b>Реквизиты для оплаты (СБП):</b>\n<code>{safe_payment}</code>\n\n"
        "⏱ Среднее время выдачи после оплаты — <b>1–5 минут</b>.\n"
        "После перевода нажмите кнопку <b>«✅ Я оплатил»</b> ниже 👇"
    )
    bot.send_message(chat_id, text, reply_markup=kb)

    admin_id = get_admin_id()
    if admin_id and user.id != admin_id:
        try:
            bot.send_message(
                admin_id,
                f"👀 <b>Создана заявка №{order_id} (ждём оплату)</b>\n"
                f"👤 Клиент: {buyer_uname} | 🎯 Получатель: <code>{safe_recipient}</code>\n"
                f"📦 Товар: <b>{item['title']}</b> — <b>{item['price']} ₽</b>",
                disable_notification=True,
            )
        except Exception:
            pass


# === 1. КОМАНДЫ (ВСЕГДА ПРИОРИТЕТНЕЕ ВВОДА ТЕКСТА) ===
@bot.message_handler(commands=["start"])
def cmd_start(message):
    clear_states(message.from_user.id)
    args = (message.text or "").split()
    ref_id = None
    if len(args) > 1 and args[1].startswith("ref_"):
        raw = args[1].replace("ref_", "", 1)
        if raw.isdigit():
            ref_id = int(raw)

    register_user(message.from_user, ref_id)
    safe_support = html.escape(SUPPORT_DISPLAY)

    text = (
        "🐆 <b>Добро пожаловать в Bars Stars Shop!</b>\n\n"
        "Официальная покупка <b>Telegram Stars</b> (от 85 ₽) и подарочного <b>Telegram Premium</b> по СБП — "
        "заметно дешевле App Store и без зарубежных карт.\n\n"
        "🛡 <b>Почему нам доверяют:</b>\n"
        "• Без входа в аккаунт — нужен только ваш <code>@username</code>\n"
        "• Среднее время выдачи — <b>1–5 минут</b>\n"
        "• Можно проверить работу с пробного пакета <b>50 ⭐ за 85 ₽</b>\n"
        "• От 500 ⭐ начисляем <b>бонусные звёзды в подарок</b> 🎁\n"
        f"• Живая поддержка всегда на связи: {safe_support}\n\n"
        "🎉 <b>Розыгрыш 250 ⭐ среди покупателей!</b>\n"
        f"• За ваш заказ — <b>+{TICKETS_PER_ORDER} билет</b> | За заказ друга — <b>+{TICKETS_FOR_REFERRAL_ORDER} билета</b> 🔥\n\n"
        "Выберите нужный раздел в меню ниже 👇"
    )
    bot.send_message(message.chat.id, text, reply_markup=main_menu_kb())


@bot.message_handler(commands=["setadmin"])
def cmd_setadmin(message):
    clear_states(message.from_user.id)
    current = get_admin_id()
    if current and current != message.from_user.id:
        bot.reply_to(message, "⛔ Администратор уже назначен.")
        return
    db_execute(
        "INSERT OR REPLACE INTO settings (key, value) VALUES ('admin_id', ?)",
        (str(message.from_user.id),),
    )
    bot.reply_to(
        message,
        f"✅ Вы назначены администратором!\nВаш ID: <code>{message.from_user.id}</code>\n\n"
        "Совет: добавьте переменную <code>ADMIN_ID</code> с этим числом в Railway, "
        "чтобы права админа сохранялись после каждого обновления кода.",
    )


@bot.message_handler(commands=["stats"])
def cmd_stats(message):
    clear_states(message.from_user.id)
    if message.from_user.id != get_admin_id():
        return
    total_users = db_execute("SELECT COUNT(*) FROM users", fetchone=True)[0]
    total_orders = db_execute("SELECT COUNT(*) FROM orders", fetchone=True)[0]
    pending_orders = db_execute("SELECT COUNT(*) FROM orders WHERE status = 'pending'", fetchone=True)[0]
    checking_orders = db_execute("SELECT COUNT(*) FROM orders WHERE status = 'checking'", fetchone=True)[0]
    gw_users = db_execute("SELECT COUNT(*) FROM users WHERE tickets > 0", fetchone=True)[0]
    total_tickets = db_execute("SELECT COALESCE(SUM(tickets), 0) FROM users", fetchone=True)[0]
    paid_orders = db_execute(
        "SELECT COUNT(*), COALESCE(SUM(price), 0) FROM orders WHERE status IN ('paid', 'done')",
        fetchone=True,
    )
    bot.send_message(
        message.chat.id,
        f"📊 <b>Статистика магазина</b>\n\n"
        f"👥 Всего пользователей: <b>{total_users}</b>\n"
        f"🧾 Создано заявок: <b>{total_orders}</b> (не оплатили: <b>{pending_orders}</b>, ждут проверки: <b>{checking_orders}</b>)\n"
        f"✅ Оплаченных заказов: <b>{paid_orders[0]}</b> на сумму <b>{paid_orders[1]} ₽</b>\n"
        f"🎉 Участников розыгрыша: <b>{gw_users}</b> (билетов: <b>{total_tickets}</b>)\n\n"
        f"<b>Команды админа:</b>\n"
        f"/broadcast Текст — рассылка всем пользователям бота\n"
        f"/draw — выбрать 3 победителей розыгрыша\n"
        f"/reset_giveaway — обнулить билеты для нового розыгрыша",
    )


@bot.message_handler(commands=["broadcast"])
def cmd_broadcast(message):
    clear_states(message.from_user.id)
    if message.from_user.id != get_admin_id():
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        bot.send_message(
            message.chat.id,
            "✍️ Использование: <code>/broadcast Ваш текст рассылки</code>\n"
            "Пример: <code>/broadcast Пробный пакет 50 ⭐ всего за 85 ₽, а от 500 ⭐ дарим бонусные звёзды! Заходите в меню 👇</code>",
        )
        return

    text_to_send = html.escape(parts[1].strip())
    rows = db_execute("SELECT user_id FROM users", fetchall=True)
    sent = 0
    failed = 0
    bot.send_message(message.chat.id, f"📣 Начинаю рассылку по <b>{len(rows)}</b> пользователям...")
    for (uid,) in rows:
        try:
            bot.send_message(uid, text_to_send, reply_markup=main_menu_kb())
            sent += 1
        except Exception:
            failed += 1
        time.sleep(0.05)

    bot.send_message(
        message.chat.id,
        f"✅ <b>Рассылка завершена!</b>\nДоставлено: <b>{sent}</b>\nНе доставлено (заблокировали бота): <b>{failed}</b>",
    )


@bot.message_handler(commands=["draw"])
def cmd_draw(message):
    clear_states(message.from_user.id)
    if message.from_user.id != get_admin_id():
        return
    rows = db_execute("SELECT user_id, username, tickets FROM users WHERE tickets > 0", fetchall=True)
    if not rows:
        bot.send_message(message.chat.id, "Пока нет участников розыгрыша (ни один заказ ещё не подтверждён).")
        return

    pool = []
    for uid, uname, t in rows:
        pool.extend([(uid, uname, t)] * t)

    winners = []
    used_ids = set()
    prizes = ["🥇 1 место — 150 ⭐", "🥈 2 место — 50 ⭐", "🥉 3 место — 50 ⭐"]

    while len(winners) < min(3, len(rows)) and pool:
        pick = random.choice(pool)
        if pick[0] not in used_ids:
            used_ids.add(pick[0])
            winners.append(pick)

    lines = ["🎉 <b>Итоги розыгрыша 250 ⭐:</b>\n"]
    for idx, (uid, uname, t) in enumerate(winners):
        lines.append(f"{prizes[idx]} — {uname} (ID: <code>{uid}</code>, билетов: {t})")
    lines.append(
        "\nОтправьте звёзды победителям через Fragment, "
        "а затем при желании сбросьте билеты командой /reset_giveaway."
    )
    bot.send_message(message.chat.id, "\n".join(lines))


@bot.message_handler(commands=["reset_giveaway"])
def cmd_reset_giveaway(message):
    clear_states(message.from_user.id)
    if message.from_user.id != get_admin_id():
        return
    db_execute("UPDATE users SET tickets = 0, joined_giveaway = 0")
    bot.send_message(message.chat.id, "♻️ Все билеты розыгрыша обнулены. Можно запускать новый этап!")


# === 2. КНОПКИ ГЛАВНОГО МЕНЮ (ПРИОРИТЕТНЕЕ СОСТОЯНИЙ ВВОДА) ===
@bot.message_handler(func=lambda m: m.text == "⭐ Купить звёзды")
def show_stars(message):
    clear_states(message.from_user.id)
    register_user(message.from_user)
    send_stars_menu(message.chat.id)


@bot.message_handler(func=lambda m: m.text == "💎 ТГ Премиум")
def show_premium(message):
    clear_states(message.from_user.id)
    register_user(message.from_user)
    send_premium_menu(message.chat.id)


@bot.message_handler(func=lambda m: m.text == "🆘 Поддержка и гарантии")
def show_support(message):
    clear_states(message.from_user.id)
    register_user(message.from_user)
    safe_support = html.escape(SUPPORT_DISPLAY)
    bot.send_message(
        message.chat.id,
        "🛡 <b>Поддержка и гарантии Bars Stars Shop</b>\n\n"
        "• <b>Официальный способ:</b> отправка идёт через официальную платформу Telegram <b>Fragment</b> — баны и откаты исключены.\n"
        "• <b>Без доступа к аккаунту:</b> пароль или код не нужны — только ваш <code>@username</code>.\n"
        "• <b>Подтверждение чеком:</b> после оплаты по СБП можно прикрепить скриншот чека прямо в бота.\n"
        "• <b>Проверка без риска:</b> если покупаете впервые, начните с минимального пакета <b>50 ⭐ за 85 ₽</b>.\n\n"
        f"💬 Есть вопрос перед оплатой? Напишите напрямую администратору: <b>{safe_support}</b>",
        reply_markup=support_kb(),
    )


@bot.message_handler(func=lambda m: m.text == "💬 Отзывы")
def show_reviews_menu(message):
    clear_states(message.from_user.id)
    register_user(message.from_user)
    text, kb = build_reviews_page(1)
    bot.send_message(message.chat.id, text, reply_markup=kb)


@bot.message_handler(func=lambda m: m.text == "ℹ️ Как это работает")
def show_help(message):
    clear_states(message.from_user.id)
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(types.InlineKeyboardButton("⭐ Выбрать звёзды", callback_data="open_stars"))
    if SUPPORT_URL:
        kb.add(types.InlineKeyboardButton("💬 Задать вопрос поддержке", url=SUPPORT_URL))
    bot.send_message(
        message.chat.id,
        "ℹ️ <b>Как проходит покупка:</b>\n\n"
        "1️⃣ Выбираете пакет звёзд (или вводите своё число от 50 ⭐) либо ТГ Премиум.\n"
        "2️⃣ Указываете, кому отправить — себе или другу по <code>@username</code>.\n"
        "3️⃣ Переводите сумму по СБП, нажимаете <b>«✅ Я оплатил»</b> (можно прикрепить скриншот чека).\n"
        "4️⃣ В течение <b>1–5 минут</b> заказ официально зачисляется на аккаунт через Fragment.\n\n"
        f"🎟 За каждый оплаченный заказ вы получаете <b>+{TICKETS_PER_ORDER} билет</b>, "
        f"а за покупку приглашённого друга — <b>+{TICKETS_FOR_REFERRAL_ORDER} билета</b> в розыгрыш 250 ⭐!\n"
        "🔒 Пароль и доступ к вашему аккаунту не требуются — нужен только ваш <code>@username</code>.",
        reply_markup=kb,
    )


@bot.message_handler(func=lambda m: m.text == "🎉 Розыгрыш 250 ⭐")
def show_giveaway(message):
    clear_states(message.from_user.id)
    register_user(message.from_user)
    row = db_execute(
        "SELECT tickets FROM users WHERE user_id = ?",
        (message.from_user.id,),
        fetchone=True,
    )
    tickets = row[0] if row else 0
    ref_link = f"https://t.me/{BOT_USERNAME}?start=ref_{message.from_user.id}"
    safe_end_date = html.escape(GIVEAWAY_END_DATE)

    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        types.InlineKeyboardButton("⭐ Купить звёзды и получить билет", callback_data="open_stars"),
        types.InlineKeyboardButton("💎 Купить ТГ Премиум и получить билет", callback_data="open_premium"),
    )

    text = (
        "🎉 <b>РОЗЫГРЫШ 250 TELEGRAM STARS от Bars Stars Shop 🐆</b>\n\n"
        "Разыгрываем 250 звёзд среди 3 победителей:\n"
        "🥇 1 место — <b>150 ⭐</b>\n"
        "🥈 2 место — <b>50 ⭐</b>\n"
        "🥉 3 место — <b>50 ⭐</b>\n\n"
        "🎟 <b>Как получить билеты (только за покупки):</b>\n"
        f"• За каждый ваш оплаченный заказ — <b>+{TICKETS_PER_ORDER} билет</b>.\n"
        f"• Если по вашей ссылке придёт друг и сделает покупку — вам автоматически начислится <b>+{TICKETS_FOR_REFERRAL_ORDER} билета</b>! 🔥\n\n"
        "🏆 <b>Как определим победителей:</b>\n"
        "• Чем больше у вас билетов, тем выше шанс выиграть.\n"
        f"• Итоги подведём <b>{safe_end_date}</b> случайным образом через систему бота.\n"
        "• Призы отправим сразу на ваш <code>@username</code> в Telegram.\n\n"
        f"📊 Ваши билеты: <b>{tickets}</b>\n\n"
        f"🔗 <b>Ваша ссылка для друзей:</b>\n<code>{ref_link}</code>"
    )
    bot.send_message(message.chat.id, text, reply_markup=kb)


# === 3. INLINE-КНОПКИ (ОТЗЫВЫ, КАТАЛОГ, ОФОРМЛЕНИЕ, АДМИНКА) ===
@bot.callback_query_handler(func=lambda c: c.data == "rev_noop")
def cb_rev_noop(call):
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda c: c.data.startswith("rev_page:"))
def cb_rev_page(call):
    clear_states(call.from_user.id)
    page = int(call.data.split(":")[1])
    text, kb = build_reviews_page(page)
    try:
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb)
    except Exception:
        pass
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda c: c.data == "show_reviews")
def cb_show_reviews(call):
    clear_states(call.from_user.id)
    bot.answer_callback_query(call.id)
    text, kb = build_reviews_page(1)
    bot.send_message(call.message.chat.id, text, reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data == "add_review")
def cb_add_review(call):
    clear_states(call.from_user.id)
    pending_review.add(call.from_user.id)
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("❌ Отмена", callback_data="cancel_review"))
    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        "✍️ Напишите ваш отзыв одним сообщением:",
        reply_markup=kb,
    )


@bot.callback_query_handler(func=lambda c: c.data == "cancel_review")
def cb_cancel_review(call):
    clear_states(call.from_user.id)
    bot.answer_callback_query(call.id, "Отменено")
    try:
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
    except Exception:
        pass


@bot.callback_query_handler(func=lambda c: c.data == "open_stars")
def cb_open_stars(call):
    clear_states(call.from_user.id)
    bot.answer_callback_query(call.id)
    send_stars_menu(call.message.chat.id)


@bot.callback_query_handler(func=lambda c: c.data == "open_premium")
def cb_open_premium(call):
    clear_states(call.from_user.id)
    bot.answer_callback_query(call.id)
    send_premium_menu(call.message.chat.id)


@bot.callback_query_handler(func=lambda c: c.data == "custom_stars")
def cb_custom_stars(call):
    clear_states(call.from_user.id)
    pending_custom_stars.add(call.from_user.id)
    max_str = f"{MAX_CUSTOM_STARS:,}".replace(",", " ")
    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        f"✍️ Напишите число звёзд, которое хотите купить (от <b>{MIN_CUSTOM_STARS}</b> до <b>{max_str}</b>):\n"
        "Например: <code>75</code>, <code>150</code> или <code>350</code>",
    )


@bot.callback_query_handler(func=lambda c: c.data.startswith("buy:"))
def cb_buy_item(call):
    clear_states(call.from_user.id)
    item_id = call.data.split(":")[1]
    item = get_item_info(item_id)
    if not item:
        return
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        types.InlineKeyboardButton("👤 Купить себе", callback_data=f"for_self:{item_id}"),
        types.InlineKeyboardButton("🎁 Купить другу (по @username)", callback_data=f"for_friend:{item_id}"),
    )
    msg_text = (
        f"🛒 <b>Товар:</b> {item['title']}\n"
        f"💰 <b>К оплате:</b> {item['price']} ₽\n\n"
        "Кому отправить заказ?"
    )
    try:
        bot.edit_message_text(msg_text, call.message.chat.id, call.message.message_id, reply_markup=kb)
    except Exception:
        bot.send_message(call.message.chat.id, msg_text, reply_markup=kb)
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda c: c.data.startswith("for_self:"))
def cb_for_self(call):
    clear_states(call.from_user.id)
    item_id = call.data.split(":")[1]
    if not get_item_info(item_id):
        return
    if not call.from_user.username:
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(
            types.InlineKeyboardButton("🔄 Я указал @username, продолжить", callback_data=f"for_self:{item_id}"),
            types.InlineKeyboardButton("✍️ Ввести @username вручную", callback_data=f"for_friend:{item_id}"),
        )
        if SUPPORT_URL:
            kb.add(types.InlineKeyboardButton("🆘 Помощь поддержки", url=SUPPORT_URL))
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "⚙️ <b>У вас в Telegram пока не задан @username</b>\n\n"
            "Он нужен официальному шлюзу Fragment, чтобы доставить заказ на ваш аккаунт без пароля.\n\n"
            "<b>Как задать за 10 секунд:</b>\n"
            "1. Откройте <b>Настройки Telegram</b> → <b>Изменить профиль</b>.\n"
            "2. Нажмите <b>Имя пользователя</b> и придумайте любое свободное слово на латинице.\n"
            "3. Вернитесь сюда и нажмите кнопку <b>«🔄 Я указал @username, продолжить»</b> ниже 👇",
            reply_markup=kb,
        )
        return
    create_order_invoice(call.message.chat.id, call.from_user, item_id, f"@{call.from_user.username}")
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda c: c.data.startswith("for_friend:"))
def cb_for_friend(call):
    clear_states(call.from_user.id)
    item_id = call.data.split(":")[1]
    if not get_item_info(item_id):
        return
    pending_recipient[call.from_user.id] = item_id
    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        "✍️ Отправьте в чат <b>@username</b> получателя (например, <code>@durov</code>):",
    )


@bot.callback_query_handler(func=lambda c: c.data.startswith("paid:"))
def cb_user_paid(call):
    order_id = int(call.data.split(":")[1])
    order = db_execute(
        "SELECT user_id, buyer_username, item_title, price, recipient, status FROM orders WHERE order_id = ?",
        (order_id,),
        fetchone=True,
    )
    if not order or order[5] != "pending":
        bot.answer_callback_query(call.id, "Заявка уже отправлена на проверку.")
        return

    db_execute("UPDATE orders SET status = 'checking' WHERE order_id = ?", (order_id,))
    pending_receipt[call.from_user.id] = order_id
    try:
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
    except Exception:
        pass

    wait_kb = types.InlineKeyboardMarkup(row_width=1)
    if SUPPORT_URL:
        wait_kb.add(types.InlineKeyboardButton("💬 Написать в поддержку", url=SUPPORT_URL))

    bot.send_message(
        call.message.chat.id,
        f"⏳ <b>Заказ №{order_id} передан на проверку оплаты.</b>\n\n"
        "📎 По желанию можете отправить <b>скриншот или PDF-чек</b> прямо сюда в чат — так проверка пройдёт ещё быстрее.\n"
        "Обычно выдача занимает <b>1–5 минут</b>!",
        reply_markup=wait_kb if SUPPORT_URL else None,
    )

    admin_id = get_admin_id()
    if admin_id:
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(
            types.InlineKeyboardButton("✅ Оплата пришла, выдать", callback_data=f"adm_approve:{order_id}"),
            types.InlineKeyboardButton("❌ Оплата не пришла", callback_data=f"adm_reject:{order_id}"),
        )
        bot.send_message(
            admin_id,
            f"🔔 <b>Новая оплата! Заказ №{order_id}</b>\n\n"
            f"👤 Покупатель: {order[1]}\n"
            f"📦 Товар: <b>{order[2]}</b>\n"
            f"🎯 Получатель: <code>{order[4]}</code>\n"
            f"💰 Сумма: <b>{order[3]} ₽</b>\n\n"
            "Проверьте поступление в Сбере и нажмите кнопку ниже:",
            reply_markup=kb,
        )
    bot.answer_callback_query(call.id, "Заявка отправлена администратору!")


@bot.callback_query_handler(func=lambda c: c.data.startswith("adm_approve:"))
def cb_adm_approve(call):
    if call.from_user.id != get_admin_id():
        return
    order_id = int(call.data.split(":")[1])
    order = db_execute(
        "SELECT user_id, item_title, recipient FROM orders WHERE order_id = ?",
        (order_id,),
        fetchone=True,
    )
    if not order:
        return

    buyer_id, item_title, recipient = order
    pending_receipt.pop(buyer_id, None)
    db_execute("UPDATE orders SET status = 'paid' WHERE order_id = ?", (order_id,))
    db_execute(
        "UPDATE users SET tickets = tickets + ?, joined_giveaway = 1 WHERE user_id = ?",
        (TICKETS_PER_ORDER, buyer_id),
    )

    ref_row = db_execute("SELECT referrer_id FROM users WHERE user_id = ?", (buyer_id,), fetchone=True)
    if ref_row and ref_row[0]:
        referrer_id = ref_row[0]
        db_execute(
            "UPDATE users SET tickets = tickets + ?, joined_giveaway = 1 WHERE user_id = ?",
            (TICKETS_FOR_REFERRAL_ORDER, referrer_id),
        )
        try:
            bot.send_message(
                referrer_id,
                f"🔥 <b>+{TICKETS_FOR_REFERRAL_ORDER} билета в розыгрыше 250 ⭐!</b>\n"
                "Приглашённый вами друг только что оплатил заказ.",
            )
        except Exception:
            pass

    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("🚀 Заказ отправлен через Fragment", callback_data=f"adm_done:{order_id}"))
    try:
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=kb)
    except Exception:
        pass

    try:
        bot.send_message(
            buyer_id,
            f"✅ <b>Оплата по заказу №{order_id} подтверждена!</b>\n"
            f"Отправляем <b>{item_title}</b> на <code>{recipient}</code>.\n\n"
            f"🎟 Вам начислен <b>+{TICKETS_PER_ORDER} билет</b> в розыгрыше 250 ⭐!",
        )
    except Exception:
        pass
    bot.answer_callback_query(call.id, "Оплата подтверждена, билеты начислены!")


@bot.callback_query_handler(func=lambda c: c.data.startswith("adm_done:"))
def cb_adm_done(call):
    if call.from_user.id != get_admin_id():
        return
    order_id = int(call.data.split(":")[1])
    order = db_execute(
        "SELECT user_id, item_title, recipient FROM orders WHERE order_id = ?",
        (order_id,),
        fetchone=True,
    )
    if not order:
        return

    buyer_id, item_title, recipient = order
    db_execute("UPDATE orders SET status = 'done' WHERE order_id = ?", (order_id,))
    try:
        bot.edit_message_text(
            call.message.text + "\n\n🎉 <b>Статус: успешно выдано</b>",
            call.message.chat.id,
            call.message.message_id,
        )
    except Exception:
        pass

    clear_states(buyer_id)
    pending_review.add(buyer_id)
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("❌ Не сейчас", callback_data="cancel_review"))

    try:
        bot.send_message(
            buyer_id,
            f"🎉 <b>Заказ №{order_id} выполнен!</b>\n"
            f"<b>{item_title}</b> уже отправлены на аккаунт <code>{recipient}</code>.\n\n"
            "Спасибо за покупку в <b>Bars Stars Shop</b>! 🐆\n\n"
            "✍️ <b>Оставьте, пожалуйста, отзыв прямо сейчас</b> — просто напишите пару слов в ответ на это сообщение:",
            reply_markup=kb,
        )
    except Exception:
        pass
    bot.answer_callback_query(call.id, "Заказ закрыт, покупателю отправлен запрос на отзыв!")


@bot.callback_query_handler(func=lambda c: c.data.startswith("adm_reject:"))
def cb_adm_reject(call):
    if call.from_user.id != get_admin_id():
        return
    order_id = int(call.data.split(":")[1])
    order = db_execute("SELECT user_id FROM orders WHERE order_id = ?", (order_id,), fetchone=True)
    if not order:
        return

    pending_receipt.pop(order[0], None)
    db_execute("UPDATE orders SET status = 'rejected' WHERE order_id = ?", (order_id,))
    try:
        bot.edit_message_text(
            call.message.text + "\n\n❌ <b>Статус: отклонён (оплата не найдена)</b>",
            call.message.chat.id,
            call.message.message_id,
        )
    except Exception:
        pass
    rej_kb = types.InlineKeyboardMarkup()
    if SUPPORT_URL:
        rej_kb.add(types.InlineKeyboardButton("💬 Связаться с поддержкой", url=SUPPORT_URL))
    try:
        bot.send_message(
            order[0],
            f"❌ <b>Оплата по заказу №{order_id} не найдена.</b>\n"
            "Если вы перевели деньги, напишите в поддержку и прикрепите чек — сразу разберёмся.",
            reply_markup=rej_kb if SUPPORT_URL else None,
        )
    except Exception:
        pass
    bot.answer_callback_query(call.id, "Заказ отклонён.")


# === 4. ОБРАБОТЧИКИ ВВОДА (ПОСЛЕ КОМАНД И КНОПОК МЕНЮ) ===
@bot.message_handler(func=lambda m: m.from_user.id in pending_custom_stars)
def handle_custom_stars_amount(message):
    raw = (message.text or "").replace(" ", "").strip()
    max_str = f"{MAX_CUSTOM_STARS:,}".replace(",", " ")
    if not raw.isdigit():
        bot.send_message(
            message.chat.id,
            f"⚠️ Введите только целое число от <b>{MIN_CUSTOM_STARS}</b> до <b>{max_str}</b> (например, <code>150</code>):",
        )
        return

    stars = int(raw)
    if stars < MIN_CUSTOM_STARS or stars > MAX_CUSTOM_STARS:
        bot.send_message(
            message.chat.id,
            f"⚠️ Можно купить от <b>{MIN_CUSTOM_STARS}</b> до <b>{max_str}</b> звёзд. Введите другое число:",
        )
        return

    pending_custom_stars.discard(message.from_user.id)
    item_id = f"custom_{stars}"
    item = get_item_info(item_id)

    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        types.InlineKeyboardButton("👤 Купить себе", callback_data=f"for_self:{item_id}"),
        types.InlineKeyboardButton("🎁 Купить другу (по @username)", callback_data=f"for_friend:{item_id}"),
    )
    bot.send_message(
        message.chat.id,
        f"🛒 <b>Товар:</b> {item['title']}\n"
        f"💰 <b>К оплате:</b> {item['price']} ₽\n\n"
        "Кому отправить заказ?",
        reply_markup=kb,
    )


@bot.message_handler(func=lambda m: m.from_user.id in pending_recipient)
def handle_friend_username(message):
    parts = (message.text or "").strip().split()
    if not parts:
        bot.send_message(message.chat.id, "⚠️ Отправьте текстовый <b>@username</b> получателя:")
        return
    item_id = pending_recipient.pop(message.from_user.id)
    raw = parts[0]
    if not raw.startswith("@"):
        raw = "@" + raw
    create_order_invoice(message.chat.id, message.from_user, item_id, raw)


@bot.message_handler(func=lambda m: m.from_user.id in pending_review)
def handle_new_review(message):
    review_text = (message.text or "").strip()
    if not review_text:
        bot.send_message(message.chat.id, "⚠️ Напишите отзыв текстом:")
        return

    pending_review.discard(message.from_user.id)
    last_order = db_execute(
        "SELECT item_title FROM orders WHERE user_id = ? AND status IN ('paid', 'done') ORDER BY order_id DESC LIMIT 1",
        (message.from_user.id,),
        fetchone=True,
    )
    if last_order:
        title = last_order[0]
        amount_label = title if "Premium" in title else f"Telegram Stars — {title}"
    else:
        amount_label = "Telegram Stars — 50 ⭐"

    safe_text = html.escape(review_text)
    db_execute(
        "INSERT INTO reviews (amount, text, created_at) VALUES (?, ?, ?)",
        (amount_label, safe_text, ""),
    )

    admin_id = get_admin_id()
    if admin_id:
        buyer_uname = f"@{message.from_user.username}" if message.from_user.username else f"id{message.from_user.id}"
        try:
            bot.send_message(
                admin_id,
                "💬 <b>Новый отзыв в боте!</b>\n\n"
                f"👤 От: {buyer_uname}\n"
                f"📦 Товар: <b>{amount_label}</b>\n"
                f"📝 Текст: {safe_text}",
            )
        except Exception:
            pass

    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("⭐ Посмотреть отзывы", callback_data="show_reviews"))
    bot.send_message(message.chat.id, "✅ Спасибо! Ваш отзыв опубликован.", reply_markup=kb)


@bot.message_handler(
    content_types=["photo", "document"],
    func=lambda m: m.from_user.id in pending_receipt,
)
def handle_payment_receipt(message):
    order_id = pending_receipt.pop(message.from_user.id, None)
    if not order_id:
        return
    admin_id = get_admin_id()
    buyer_uname = f"@{message.from_user.username}" if message.from_user.username else f"id{message.from_user.id}"
    if admin_id:
        try:
            caption = f"📎 <b>Чек по заказу №{order_id}</b> от {buyer_uname}"
            if message.photo:
                bot.send_photo(admin_id, message.photo[-1].file_id, caption=caption)
            elif message.document:
                bot.send_document(admin_id, message.document.file_id, caption=caption)
        except Exception:
            pass
    bot.send_message(
        message.chat.id,
        f"✅ Чек по заказу <b>№{order_id}</b> получен и передан администратору. Ожидайте выдачи!",
    )


if __name__ == "__main__":
    init_db()
    logging.info("Bars Stars Shop запущен!")
    bot.infinity_polling(skip_pending=True)
