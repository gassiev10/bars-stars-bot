import asyncio
import logging
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

# ================= НАСТРОЙКИ =================
BOT_TOKEN = "ВСТАВЬ_СЮДА_ТОКЕН_БОТА"
ADMIN_ID = 123456789  # Вставь свой Telegram ID (можно узнать в @userinfobot)
SUPPORT_USERNAME = "@TAM_1264"
PAYMENT_INFO = (
    "💳 <b>Реквизиты для оплаты (СБП):</b>\n"
    "Банк: Сбербанк\n"
    "Номер: <code>+7 900 000-00-00</code>\n"
    "Получатель: Имя Ф.\n\n"
    "⚠️ <i>Комментарий к переводу оставляйте пустым!</i>"
)
# =============================================

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# База пользователей и рефералов (в памяти)
users_tickets = {}  # {user_id: кол-во билетов}
referred_by = {}    # {user_id: referrer_id}

# Стартовые отзывы (без имён — только сумма звёзд и живой текст)
REVIEWS = [
    {
        "amount": "50 ⭐",
        "text": "брал первый раз на пробу, пришли минуты за 2, все норм"
    },
    {
        "amount": "150 ⭐",
        "text": "норм бот, оплатил по сбп и сразу закинули на акк, спс"
    },
    {
        "amount": "100 ⭐",
        "text": "переживал сначала, но не кинули, звезды уже на месте"
    },
    {
        "amount": "500 ⭐",
        "text": "закупался на подарки, пришло быстро без лишней возни, рекомендую"
    },
    {
        "amount": "250 ⭐",
        "text": "удобно что не надо на сайтах регаться, 2 минуты и все готово"
    }
]

# Цены
STARS_PRICES = {
    "50": ("50 ⭐", "95 ₽"),
    "100": ("100 ⭐", "190 ₽"),
    "250": ("250 ⭐", "470 ₽"),
    "500": ("500 ⭐", "920 ₽"),
    "1000": ("1 000 ⭐", "1 800 ₽"),
}

PREMIUM_PRICES = {
    "3m": ("Premium 3 мес.", "1 190 ₽"),
    "6m": ("Premium 6 мес.", "1 690 ₽"),
    "12m": ("Premium 12 мес.", "2 990 ₽"),
}


class OrderState(StatesGroup):
    waiting_for_username = State()


class ReviewState(StatesGroup):
    waiting_for_text = State()


# ================= КЛАВИАТУРЫ =================
def main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⭐ Купить Звёзды", callback_data="buy_stars")],
        [InlineKeyboardButton(text="👑 Купить Premium", callback_data="buy_premium")],
        [
            InlineKeyboardButton(text="🎟 Розыгрыш", callback_data="raffle"),
            InlineKeyboardButton(text="⭐ Отзывы", callback_data="show_reviews")
        ],
        [InlineKeyboardButton(text="🆘 Поддержка", url=f"https://t.me/{SUPPORT_USERNAME.lstrip('@')}")]
    ])


def back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ В главное меню", callback_data="back_to_menu")]
    ])


def reviews_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✍️ Добавить отзыв", callback_data="add_review")],
        [InlineKeyboardButton(text="⬅️ В главное меню", callback_data="back_to_menu")]
    ])


# ================= СТАРТ И ГЛАВНОЕ МЕНЮ =================
@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id

    if user_id not in users_tickets:
        users_tickets[user_id] = 1  # 1 стартовый билет

    # Проверка реферальной ссылки (/start ref_123456)
    args = message.text.split()
    if len(args) > 1 and args[1].startswith("ref_"):
        try:
            ref_id = int(args[1].replace("ref_", ""))
            if ref_id != user_id and user_id not in referred_by:
                referred_by[user_id] = ref_id
                users_tickets[ref_id] = users_tickets.get(ref_id, 1) + 1
                try:
                    await bot.send_message(
                        ref_id,
                        "🎟 По вашей ссылке перешёл друг! Вам начислен <b>+1 билет</b> на розыгрыш.",
                        parse_mode="HTML"
                    )
                except Exception:
                    pass
        except ValueError:
            pass

    text = (
        "🐆 <b>Добро пожаловать в Барс Shop!</b>\n\n"
        "• Telegram Stars и Premium без регистрации и паспорта\n"
        "• Оплата по СБП — зачисление за 1–2 минуты\n"
        "• Розыгрыш среди участников <b>20 декабря</b>\n\n"
        "Выберите нужный раздел ниже:"
    )
    await message.answer(text, reply_markup=main_menu_kb(), parse_mode="HTML")


@dp.callback_query(F.data == "back_to_menu")
async def back_to_menu(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    text = (
        "🐆 <b>Главное меню — Барс Shop</b>\n\n"
        "Выберите нужный раздел:"
    )
    await callback.message.edit_text(text, reply_markup=main_menu_kb(), parse_mode="HTML")
    await callback.answer()


# ================= ПОКУПКА ЗВЁЗД И PREMIUM =================
@dp.callback_query(F.data == "buy_stars")
async def show_stars(callback: CallbackQuery):
    buttons = [
        [InlineKeyboardButton(text=f"{name} — {price}", callback_data=f"order_stars_{key}")]
        for key, (name, price) in STARS_PRICES.items()
    ]
    buttons.append([InlineKeyboardButton(text="⬅️ В главное меню", callback_data="back_to_menu")])
    await callback.message.edit_text(
        "⭐ <b>Выберите количество звёзд:</b>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        parse_mode="HTML"
    )
    await callback.answer()


@dp.callback_query(F.data == "buy_premium")
async def show_premium(callback: CallbackQuery):
    buttons = [
        [InlineKeyboardButton(text=f"👑 {name} — {price}", callback_data=f"order_prem_{key}")]
        for key, (name, price) in PREMIUM_PRICES.items()
    ]
    buttons.append([InlineKeyboardButton(text="⬅️ В главное меню", callback_data="back_to_menu")])
    await callback.message.edit_text(
        "👑 <b>Выберите срок Telegram Premium:</b>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        parse_mode="HTML"
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("order_"))
async def start_order(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.split("_")
    category, key = parts[1], parts[2]

    if category == "stars":
        item_name, item_price = STARS_PRICES[key]
    else:
        item_name, item_price = PREMIUM_PRICES[key]

    await state.update_data(item_name=item_name, item_price=item_price)
    await state.set_state(OrderState.waiting_for_username)

    await callback.message.edit_text(
        f"🛒 Вы выбрали: <b>{item_name}</b> за <b>{item_price}</b>\n\n"
        "Введите <b>@username</b> получателя (например, <code>@durov</code>):",
        reply_markup=back_kb(),
        parse_mode="HTML"
    )
    await callback.answer()


@dp.message(OrderState.waiting_for_username)
async def process_username(message: Message, state: FSMContext):
    target_username = message.text.strip()
    if not target_username.startswith("@"):
        target_username = "@" + target_username

    data = await state.get_data()
    item_name = data["item_name"]
    item_price = data["item_price"]
    await state.update_data(target_username=target_username)

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Я оплатил", callback_data="confirm_paid")],
        [InlineKeyboardButton(text="❌ Отменить", callback_data="back_to_menu")]
    ])

    await message.answer(
        f"📦 <b>Ваш заказ:</b> {item_name}\n"
        f"👤 <b>Получатель:</b> {target_username}\n"
        f"💰 <b>К оплате:</b> {item_price}\n\n"
        f"{PAYMENT_INFO}\n\n"
        "После перевода нажмите кнопку <b>«✅ Я оплатил»</b>.",
        reply_markup=kb,
        parse_mode="HTML"
    )


@dp.callback_query(F.data == "confirm_paid")
async def confirm_paid(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if not data:
        await callback.answer("Заказ устарел, начните заново.", show_alert=True)
        return

    user = callback.from_user
    admin_text = (
        "🔔 <b>НОВЫЙ ЗАКАЗ (нажато «Я оплатил»)!</b>\n\n"
        f"👤 Покупатель: {user.full_name} (@{user.username or 'без ника'}, ID: <code>{user.id}</code>)\n"
        f"📦 Товар: <b>{data['item_name']}</b>\n"
        f"💰 Сумма: <b>{data['item_price']}</b>\n"
        f"🎯 Куда отправить: <b>{data['target_username']}</b>"
    )
    try:
        await bot.send_message(ADMIN_ID, admin_text, parse_mode="HTML")
    except Exception:
        pass

    await state.clear()
    await callback.message.edit_text(
        "✅ <b>Заявка принята!</b>\n\n"
        "Проверяем оплату. Обычно зачисление занимает 1–5 минут.\n"
        f"Если есть вопросы — пишите в поддержку: {SUPPORT_USERNAME}",
        reply_markup=back_kb(),
        parse_mode="HTML"
    )
    await callback.answer()


# ================= РОЗЫГРЫШ =================
@dp.callback_query(F.data == "raffle")
async def show_raffle(callback: CallbackQuery):
    user_id = callback.from_user.id
    tickets = users_tickets.get(user_id, 1)
    bot_info = await bot.get_me()
    ref_link = f"https://t.me/{bot_info.username}?start=ref_{user_id}"

    text = (
        "🎟 <b>Розыгрыш билетов — 20 декабря!</b>\n\n"
        f"Ваших билетов: <b>{tickets}</b>\n\n"
        "Приглашайте друзей по своей ссылке — за каждого друга вы получите <b>+1 билет</b>.\n\n"
        f"🔗 Ваша ссылка:\n<code>{ref_link}</code>"
    )
    await callback.message.edit_text(text, reply_markup=back_kb(), parse_mode="HTML")
    await callback.answer()


# ================= ОТЗЫВЫ =================
@dp.callback_query(F.data == "show_reviews")
async def show_reviews(callback: CallbackQuery):
    text = "⭐ <b>Отзывы:</b>\n\n"
    for r in REVIEWS[-10:]:
        text += f"🛒 <b>{r['amount']}</b>\n💬 {r['text']}\n\n"
    await callback.message.edit_text(text, reply_markup=reviews_kb(), parse_mode="HTML")
    await callback.answer()


@dp.callback_query(F.data == "add_review")
async def start_add_review(callback: CallbackQuery, state: FSMContext):
    await state.set_state(ReviewState.waiting_for_text)
    await callback.message.edit_text(
        "✍️ Напишите ваш отзыв одним сообщением (можно указать, сколько звёзд брали):",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_review")]
        ])
    )
    await callback.answer()


@dp.callback_query(F.data == "cancel_review")
async def cancel_review(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_reviews(callback)


@dp.message(ReviewState.waiting_for_text)
async def save_review(message: Message, state: FSMContext):
    REVIEWS.append({
        "amount": "Покупка звёзд",
        "text": message.text.strip()
    })
    await state.clear()
    await message.answer(
        "✅ Спасибо! Ваш отзыв опубликован.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⭐ Посмотреть отзывы", callback_data="show_reviews")],
            [InlineKeyboardButton(text="⬅️ В главное меню", callback_data="back_to_menu")]
        ])
    )


async def main():
    logging.basicConfig(level=logging.INFO)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
