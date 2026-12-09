import asyncio
import logging
import os
import re
import uuid

import aiohttp
import aiosqlite
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

# ====== НАСТРОЙКИ МАГАЗИНА (РФ / РУБЛИ) ======
ADMIN_ID = int(os.getenv("ADMIN_ID") or "1464355976")
PRICE_PER_STAR = float(os.getenv("PRICE_PER_STAR_RUB") or "1.75")  # Цена 1 звезды в рублях

# Реквизиты для перевода по СБП / на карту (задаются в Railway -> Variables -> PAYMENT_DETAILS)
PAYMENT_DETAILS = os.getenv("PAYMENT_DETAILS", "").strip()

# Необязательно: ключи ЮKassa для полностью автоматической оплаты (СБП и карты РФ)
YOOKASSA_SHOP_ID = os.getenv("YOOKASSA_SHOP_ID", "").strip()
YOOKASSA_SECRET_KEY = os.getenv("YOOKASSA_SECRET_KEY", "").strip()
BOT_USERNAME = os.getenv("BOT_USERNAME", "Bars_stars_shop_bot").strip().lstrip("@")
# ==============================================

BOT_TOKEN = (os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
DB_PATH = "shop_rub.db"
MIN_STARS = 50
MAX_STARS = 1_000_000
PACKAGES = [50, 100, 250, 500, 1000, 2500]
USERNAME_RE = re.compile(r"^[a-zA-Z0-9_]{5,32}$")

router = Router()


class BuyStarsState(StatesGroup):
    waiting_custom_amount = State()
    waiting_recipient = State()


def format_rub(amount: float) -> str:
    rounded = round(amount, 2)
    if rounded.is_integer():
        return f"{int(rounded):,}".replace(",", " ") + " ₽"
    return f"{rounded:,.2f}".replace(",", " ") + " ₽"


# --- База данных ---

async def init_db() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                recipient_username TEXT NOT NULL,
                stars_amount INTEGER NOT NULL,
                price_rub REAL NOT NULL,
                payment_id TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        await db.commit()


async def create_order(
    user_id: int,
    recipient_username: str,
    stars_amount: int,
    price_rub: float,
    payment_id: str,
) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            INSERT INTO orders (user_id, recipient_username, stars_amount, price_rub, payment_id, status)
            VALUES (?, ?, ?, ?, ?, 'pending')
            """,
            (user_id, recipient_username, stars_amount, price_rub, payment_id),
        )
        await db.commit()
        return cursor.lastrowid


async def get_order(order_id: int) -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def update_order_status(order_id: int, status: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
        await db.commit()


async def get_user_orders(user_id: int, limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]


# --- Платёжный модуль (ЮKassa или перевод по СБП / на карту РФ) ---

class RubPaymentGateway:
    @property
    def is_yookassa(self) -> bool:
        return bool(YOOKASSA_SHOP_ID and YOOKASSA_SECRET_KEY)

    async def create_payment(self, amount_rub: float, description: str) -> dict:
        if not self.is_yookassa:
            return {
                "payment_id": f"sbp_{uuid.uuid4().hex[:8]}",
                "pay_url": None,
            }

        auth = aiohttp.BasicAuth(YOOKASSA_SHOP_ID, YOOKASSA_SECRET_KEY)
        headers = {
            "Idempotence-Key": str(uuid.uuid4()),
            "Content-Type": "application/json",
        }
        payload = {
            "amount": {"value": f"{amount_rub:.2f}", "currency": "RUB"},
            "capture": True,
            "confirmation": {
                "type": "redirect",
                "return_url": f"https://t.me/{BOT_USERNAME}",
            },
            "description": description[:128],
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(
                "https://api.yookassa.ru/v3/payments",
                auth=auth,
                headers=headers,
                json=payload,
            ) as resp:
                data = await resp.json()
                if resp.status not in (200, 201):
                    raise RuntimeError(f"YooKassa error: {data}")
                return {
                    "payment_id": str(data["id"]),
                    "pay_url": data["confirmation"]["confirmation_url"],
                }

    async def check_yookassa_paid(self, payment_id: str) -> bool:
        if not self.is_yookassa:
            return False

        auth = aiohttp.BasicAuth(YOOKASSA_SHOP_ID, YOOKASSA_SECRET_KEY)
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"https://api.yookassa.ru/v3/payments/{payment_id}",
                auth=auth,
            ) as resp:
                if resp.status != 200:
                    return False
                data = await resp.json()
                return data.get("status") == "succeeded"


gateway = RubPaymentGateway()


# --- Клавиатуры ---

def main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⭐ Купить звёзды", callback_data="buy_stars")],
            [InlineKeyboardButton(text="📦 Мои заказы", callback_data="my_orders")],
            [InlineKeyboardButton(text="ℹ️ Как это работает", callback_data="info")],
        ]
    )


def packages_kb() -> InlineKeyboardMarkup:
    rows = []
    for i in range(0, len(PACKAGES), 2):
        row = []
        for amount in PACKAGES[i : i + 2]:
            price = round(amount * PRICE_PER_STAR, 2)
            row.append(
                InlineKeyboardButton(
                    text=f"⭐ {amount} — {format_rub(price)}",
                    callback_data=f"pkg:{amount}",
                )
            )
        rows.append(row)
    rows.append([InlineKeyboardButton(text="✏️ Ввести своё количество", callback_data="pkg:custom")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="back_home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def recipient_kb(user_username: str | None) -> InlineKeyboardMarkup:
    rows = []
    if user_username:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"👤 Купить себе (@{user_username})",
                    callback_data=f"recipient_self:{user_username}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="⬅️ Отмена", callback_data="back_home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# --- Логика бота ---

@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "<b>Магазин Telegram Stars ⭐</b>\n\n"
        f"Актуальный курс: <b>1 ⭐ = {format_rub(PRICE_PER_STAR)}</b>\n"
        "Оплата в рублях по СБП или банковской картой РФ — без зарубежных карт и лишних комиссий.",
        reply_markup=main_menu_kb(),
    )


@router.callback_query(F.data == "back_home")
async def cb_back_home(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.edit_text(
        "<b>Главное меню</b>\nВыберите действие:",
        reply_markup=main_menu_kb(),
    )
    await callback.answer()


@router.callback_query(F.data == "info")
async def cb_info(callback: CallbackQuery) -> None:
    pay_method = (
        "через ЮKassa (СБП и банковские карты РФ)"
        if gateway.is_yookassa
        else "переводом в рублях по СБП или на карту РФ"
    )
    await callback.message.edit_text(
        "<b>Как купить звёзды:</b>\n"
        "1. Выберите готовый пакет или укажите своё количество (от 50 ⭐).\n"
        "2. Укажите <code>@username</code> получателя (себя или друга).\n"
        f"3. Оплатите заказ {pay_method}.\n"
        "4. После подтверждения оплаты звёзды придут на указанный аккаунт.",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="⬅️ Назад", callback_data="back_home")]]
        ),
    )
    await callback.answer()


@router.callback_query(F.data == "buy_stars")
async def cb_buy_stars(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.edit_text(
        f"Курс: <b>1 ⭐ = {format_rub(PRICE_PER_STAR)}</b>\n"
        "Выберите пакет звёзд или укажите нужное количество вручную:",
        reply_markup=packages_kb(),
    )
    await callback.answer()


@router.callback_query(F.data == "pkg:custom")
async def cb_custom_amount(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(BuyStarsState.waiting_custom_amount)
    await callback.message.edit_text(
        f"Введите количество звёзд числом (от <b>{MIN_STARS}</b> до <b>{MAX_STARS:,}</b>):".replace(",", " "),
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="⬅️ Отмена", callback_data="back_home")]]
        ),
    )
    await callback.answer()


@router.message(BuyStarsState.waiting_custom_amount)
async def process_custom_amount(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip().replace(" ", "")
    if not text.isdigit():
        await message.answer("Введите целое число, например: <code>150</code>")
        return

    amount = int(text)
    if not (MIN_STARS <= amount <= MAX_STARS):
        await message.answer(f"Количество должно быть от {MIN_STARS} до {MAX_STARS:,}.".replace(",", " "))
        return

    price_rub = round(amount * PRICE_PER_STAR, 2)
    await state.update_data(stars_amount=amount)
    await state.set_state(BuyStarsState.waiting_recipient)
    await message.answer(
        f"Выбрано: <b>{amount} ⭐</b> на сумму <b>{format_rub(price_rub)}</b>\n\n"
        "Отправьте <code>@username</code> получателя или нажмите кнопку ниже:",
        reply_markup=recipient_kb(message.from_user.username),
    )


@router.callback_query(F.data.startswith("pkg:"))
async def cb_select_package(callback: CallbackQuery, state: FSMContext) -> None:
    amount = int(callback.data.split(":")[1])
    price_rub = round(amount * PRICE_PER_STAR, 2)
    await state.update_data(stars_amount=amount)
    await state.set_state(BuyStarsState.waiting_recipient)
    await callback.message.edit_text(
        f"Выбрано: <b>{amount} ⭐</b> на сумму <b>{format_rub(price_rub)}</b>\n\n"
        "Отправьте <code>@username</code> получателя или нажмите кнопку ниже:",
        reply_markup=recipient_kb(callback.from_user.username),
    )
    await callback.answer()


async def create_and_send_invoice(
    target: Message | CallbackQuery, state: FSMContext, recipient: str
) -> None:
    data = await state.get_data()
    stars_amount = data["stars_amount"]
    price_rub = round(stars_amount * PRICE_PER_STAR, 2)

    payment = await gateway.create_payment(
        amount_rub=price_rub,
        description=f"Покупка {stars_amount} Telegram Stars для @{recipient}",
    )
    order_id = await create_order(
        user_id=target.from_user.id,
        recipient_username=recipient,
        stars_amount=stars_amount,
        price_rub=price_rub,
        payment_id=payment["payment_id"],
    )
    await state.clear()

    if gateway.is_yookassa and payment["pay_url"]:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=f"💳 Оплатить {format_rub(price_rub)}", url=payment["pay_url"])],
                [InlineKeyboardButton(text="🔄 Проверить оплату", callback_data=f"check_yk:{order_id}")],
                [InlineKeyboardButton(text="⬅️ В меню", callback_data="back_home")],
            ]
        )
        text = (
            f"<b>Заказ #{order_id} создан</b>\n\n"
            f"⭐ Количество: <b>{stars_amount}</b>\n"
            f"👤 Получатель: <b>@{recipient}</b>\n"
            f"💵 К оплате: <b>{format_rub(price_rub)}</b>\n\n"
            "Нажмите кнопку ниже для оплаты по СБП или картой РФ, затем проверьте платёж."
        )
    else:
        requisites_block = (
            f"💳 <b>Реквизиты для перевода:</b>\n<code>{PAYMENT_DETAILS}</code>\n"
            f"💬 Комментарий к переводу: <code>Заказ {order_id}</code>"
            if PAYMENT_DETAILS
            else "<i>(Тестовый режим: реквизиты ещё не добавлены — просто нажмите «✅ Я оплатил» для проверки)</i>"
        )
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="✅ Я оплатил", callback_data=f"sbp_paid:{order_id}")],
                [InlineKeyboardButton(text="⬅️ В меню", callback_data="back_home")],
            ]
        )
        text = (
            f"<b>Заказ #{order_id} создан</b>\n\n"
            f"⭐ Количество: <b>{stars_amount}</b>\n"
            f"👤 Получатель: <b>@{recipient}</b>\n"
            f"💵 К оплате: <b>{format_rub(price_rub)}</b>\n\n"
            f"{requisites_block}\n\n"
            "Переведите точную сумму и нажмите <b>«✅ Я оплатил»</b>."
        )

    if isinstance(target, CallbackQuery):
        await target.message.edit_text(text, reply_markup=kb)
        await target.answer()
    else:
        await target.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("recipient_self:"), BuyStarsState.waiting_recipient)
async def cb_recipient_self(callback: CallbackQuery, state: FSMContext) -> None:
    username = callback.data.split(":", 1)[1]
    await create_and_send_invoice(callback, state, username)


@router.message(BuyStarsState.waiting_recipient)
async def process_recipient_text(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip().lstrip("@")
    if not USERNAME_RE.match(raw):
        await message.answer(
            "Некорректный username. Используйте латиницу, цифры и «_» (от 5 символов), например: <code>@durov</code>"
        )
        return
    await create_and_send_invoice(message, state, raw)


# --- Подтверждение оплаты по СБП / карте РФ ---

@router.callback_query(F.data.startswith("sbp_paid:"))
async def cb_sbp_paid(callback: CallbackQuery, bot: Bot) -> None:
    order_id = int(callback.data.split(":")[1])
    order = await get_order(order_id)

    if not order:
        await callback.answer("Заказ не найден.", show_alert=True)
        return
    if order["status"] != "pending":
        await callback.answer("Заявка по этому заказу уже отправлена.", show_alert=True)
        return

    await update_order_status(order_id, "waiting_admin")
    await callback.message.edit_text(
        f"⏳ <b>Заявка по заказу #{order_id} принята!</b>\n\n"
        f"Проверяем поступление <b>{format_rub(order['price_rub'])}</b>.\n"
        f"Как только оплата подтвердится, мы отправим <b>{order['stars_amount']} ⭐</b> "
        f"на аккаунт <b>@{order['recipient_username']}</b> и пришлём уведомление сюда.",
        reply_markup=main_menu_kb(),
    )
    await callback.answer("Заявка отправлена администратору!")

    if ADMIN_ID:
        buyer_tag = f"@{callback.from_user.username}" if callback.from_user.username else f"ID {order['user_id']}"
        admin_kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="✅ Оплата пришла, выдать", callback_data=f"admin_approve:{order_id}")],
                [InlineKeyboardButton(text="❌ Оплата не поступила", callback_data=f"admin_reject:{order_id}")],
            ]
        )
        await bot.send_message(
            chat_id=ADMIN_ID,
            text=(
                f"💸 <b>Проверка оплаты по заказу #{order_id}</b>\n\n"
                f"Покупатель: {buyer_tag} (<code>{order['user_id']}</code>)\n"
                f"Получатель звёзд: <b>@{order['recipient_username']}</b>\n"
                f"Количество: <b>{order['stars_amount']} ⭐</b>\n"
                f"Ожидаемая сумма: <b>{format_rub(order['price_rub'])}</b>\n\n"
                "Проверьте поступление денег в банке и нажмите кнопку ниже:"
            ),
            reply_markup=admin_kb,
        )


# --- Проверка автооплаты ЮKassa ---

@router.callback_query(F.data.startswith("check_yk:"))
async def cb_check_yookassa(callback: CallbackQuery, bot: Bot) -> None:
    order_id = int(callback.data.split(":")[1])
    order = await get_order(order_id)

    if not order:
        await callback.answer("Заказ не найден.", show_alert=True)
        return
    if order["status"] in ("paid", "completed"):
        await callback.answer("Этот заказ уже оплачен.", show_alert=True)
        return

    is_paid = await gateway.check_yookassa_paid(order["payment_id"])
    if not is_paid:
        await callback.answer("Оплата ещё не поступила. Завершите платёж и попробуйте снова.", show_alert=True)
        return

    await update_order_status(order_id, "paid")
    await callback.message.edit_text(
        f"✅ <b>Оплата {format_rub(order['price_rub'])} по заказу #{order_id} подтверждена!</b>\n\n"
        f"⭐ Звёзды ({order['stars_amount']} шт.) отправлены в обработку для <b>@{order['recipient_username']}</b>.",
        reply_markup=main_menu_kb(),
    )
    await callback.answer("Оплата подтверждена!")

    if ADMIN_ID:
        admin_kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="✅ Звёзды отправлены", callback_data=f"admin_done:{order_id}")]
            ]
        )
        await bot.send_message(
            chat_id=ADMIN_ID,
            text=(
                f"🔔 <b>Новый оплаченный заказ #{order_id} (ЮKassa)</b>\n\n"
                f"Получатель: <b>@{order['recipient_username']}</b>\n"
                f"Количество: <b>{order['stars_amount']} ⭐</b>\n"
                f"Оплачено: <b>{format_rub(order['price_rub'])}</b>\n\n"
                "Отправьте звёзды через fragment.com/stars и нажмите кнопку ниже:"
            ),
            reply_markup=admin_kb,
        )


@router.callback_query(F.data == "my_orders")
async def cb_my_orders(callback: CallbackQuery) -> None:
    orders = await get_user_orders(callback.from_user.id)
    if not orders:
        text = "У вас пока нет заказов."
    else:
        status_map = {
            "pending": "⏳ Ожидает оплаты",
            "waiting_admin": "🔎 Проверка оплаты",
            "paid": "🔄 Оплачен, выдаём",
            "completed": "✅ Выполнен",
            "cancelled": "❌ Отменён",
        }
        lines = ["<b>Ваши последние заказы:</b>\n"]
        for o in orders:
            st = status_map.get(o["status"], o["status"])
            lines.append(
                f"#{o['id']} — <b>{o['stars_amount']} ⭐</b> → @{o['recipient_username']} "
                f"({format_rub(o['price_rub'])}) | {st}"
            )
        text = "\n".join(lines)

    await callback.message.edit_text(
        text,
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="⬅️ Назад", callback_data="back_home")]]
        ),
    )
    await callback.answer()


# --- Кнопки администратора ---

@router.callback_query(F.data.startswith("admin_approve:"))
async def cb_admin_approve(callback: CallbackQuery, bot: Bot) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    order_id = int(callback.data.split(":")[1])
    order = await get_order(order_id)
    if not order or order["status"] in ("paid", "completed", "cancelled"):
        await callback.answer("Статус заказа уже обновлён.", show_alert=True)
        return

    await update_order_status(order_id, "paid")
    admin_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Звёзды отправлены", callback_data=f"admin_done:{order_id}")]
        ]
    )
    base_text = callback.message.html_text or callback.message.text or ""
    await callback.message.edit_text(
        base_text + "\n\n<b>Статус: 💵 Оплата подтверждена. Отправьте звёзды на fragment.com/stars</b>",
        reply_markup=admin_kb,
    )
    await callback.answer("Оплата подтверждена!")

    await bot.send_message(
        chat_id=order["user_id"],
        text=(
            f"✅ <b>Оплата по заказу #{order_id} подтверждена!</b>\n"
            f"Отправляем <b>{order['stars_amount']} ⭐</b> на аккаунт <b>@{order['recipient_username']}</b>..."
        ),
    )


@router.callback_query(F.data.startswith("admin_reject:"))
async def cb_admin_reject(callback: CallbackQuery, bot: Bot) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    order_id = int(callback.data.split(":")[1])
    order = await get_order(order_id)
    if not order or order["status"] in ("completed", "cancelled"):
        await callback.answer("Заказ уже закрыт.", show_alert=True)
        return

    await update_order_status(order_id, "cancelled")
    base_text = callback.message.html_text or callback.message.text or ""
    await callback.message.edit_text(base_text + "\n\n<b>Статус: ❌ Отклонено (оплата не найдена)</b>")
    await callback.answer("Заказ отклонён.")

    await bot.send_message(
        chat_id=order["user_id"],
        text=(
            f"❌ <b>Заказ #{order_id} отклонён</b> — перевод на сумму "
            f"<b>{format_rub(order['price_rub'])}</b> не поступил.\n"
            "Если вы оплатили заказ, проверьте чек и оформите заявку заново."
        ),
    )


@router.callback_query(F.data.startswith("admin_done:"))
async def cb_admin_done(callback: CallbackQuery, bot: Bot) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    order_id = int(callback.data.split(":")[1])
    order = await get_order(order_id)
    if not order or order["status"] == "completed":
        await callback.answer("Заказ уже закрыт.", show_alert=True)
        return

    await update_order_status(order_id, "completed")
    base_text = callback.message.html_text or callback.message.text or ""
    await callback.message.edit_text(base_text + "\n\n<b>Статус: 🎉 Звёзды успешно выданы</b>")
    await callback.answer("Заказ закрыт!")

    await bot.send_message(
        chat_id=order["user_id"],
        text=(
            f"🎉 <b>Заказ #{order_id} выполнен!</b>\n"
            f"<b>{order['stars_amount']} ⭐</b> отправлены на аккаунт <b>@{order['recipient_username']}</b>."
        ),
    )


async def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN не задан в Variables на Railway!")
    logging.basicConfig(level=logging.INFO)
    await init_db()

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
