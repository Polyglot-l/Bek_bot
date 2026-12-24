import asyncio
import json
import os
import re
from pathlib import Path

import aiohttp
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)

# PostgreSQL (db.py) funksiyalari
from db import (
    init_db,
    close_db,
    has_used_free,
    mark_free_used,
    get_balance,
    change_balance,
    get_lang,
    set_lang,
)

load_dotenv(Path(__file__).resolve().with_name(".env"))

# ==============================================================================
# 1. ASOSIY SOZLAMALAR (Environment / Railway Variables dan olinadi)
# ==============================================================================
def required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f".env / Railway Variables ichida {name} sozlanmagan")
    return value


BOT_TOKEN = required_env("BOT_TOKEN")
try:
    ADMIN_ID = int(required_env("ADMIN_ID"))
except ValueError as exc:
    raise RuntimeError("ADMIN_ID butun son bo'lishi kerak") from exc
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "@AdminUsername").strip()
CARD_NUMBER = os.getenv("CARD_NUMBER", "").strip()
CARD_HOLDER = os.getenv("CARD_HOLDER", "").strip()

API_URL = required_env("API_URL").rstrip("/")
API_KEY = required_env("API_KEY")

USD_TO_UZS = int(os.getenv("USD_TO_UZS", "13000"))
RUB_TO_UZS = int(os.getenv("RUB_TO_UZS", "135"))
MIN_ORDER_PRICE = int(os.getenv("MIN_ORDER_PRICE", "500"))

VOLUME_TIERS = [
    (5000, 1.15),   # 5 000+ ta: +15% foyda
    (1000, 1.25),   # 1 000+ ta: +25% foyda
    (0,    1.40),   # 1 - 999 ta: +40% foyda
]

# ==============================================================================
# 2. PLATFORMALAR VA XIZMATLAR (Service ID ni panelingizdan olib yozing)
# ==============================================================================
PLATFORMS = {
    "tg": {
        "title": "📢 Telegram",
        "services": {
            "tg_ref": {"name": {"uz": "Bot Start (Referal)", "ru": "Старт Бота (Реферал)", "en": "Bot Start (Referral)"}, "id": 123, "max_free": 10},
            "tg_sub": {"name": {"uz": "Kanal Obunachi", "ru": "Подписчики канала", "en": "Channel Subscribers"}, "id": 456, "max_free": 10},
            "tg_view": {"name": {"uz": "Post Ko'rish (Prosmotr)", "ru": "Просмотры постов", "en": "Post Views"}, "id": 789, "max_free": 50},
        },
    },
    "ig": {
        "title": "📸 Instagram",
        "services": {
            "ig_sub": {"name": {"uz": "Obunachi (Followers)", "ru": "Подписчики", "en": "Followers"}, "id": 201, "max_free": 10},
            "ig_like": {"name": {"uz": "Layk (Likes)", "ru": "Лайки", "en": "Likes"}, "id": 202, "max_free": 20},
            "ig_view": {"name": {"uz": "Reels / Video ko'rish", "ru": "Просмотры Reels", "en": "Reels Views"}, "id": 203, "max_free": 100},
        },
    },
    "yt": {
        "title": "▶️ YouTube",
        "services": {
            "yt_sub": {"name": {"uz": "Kanal Obunachi", "ru": "Подписчики", "en": "Subscribers"}, "id": 301, "max_free": 10},
            "yt_view": {"name": {"uz": "Video ko'rish", "ru": "Просмотры видео", "en": "Video Views"}, "id": 302, "max_free": 50},
            "yt_like": {"name": {"uz": "Layk", "ru": "Лайки", "en": "Likes"}, "id": 303, "max_free": 20},
        },
    },
    "tt": {
        "title": "🎵 TikTok",
        "services": {
            "tt_sub": {"name": {"uz": "Obunachi", "ru": "Подписчики", "en": "Followers"}, "id": 401, "max_free": 10},
            "tt_view": {"name": {"uz": "Video ko'rish", "ru": "Просмотры", "en": "Views"}, "id": 402, "max_free": 100},
            "tt_like": {"name": {"uz": "Layk", "ru": "Лайки", "en": "Likes"}, "id": 403, "max_free": 20},
        },
    },
    "other": {
        "title": "🌐 Boshqa / Sayt",
        "services": {
            "web_visit": {"name": {"uz": "Saytga tashrif (Traffic)", "ru": "Трафик на сайт", "en": "Website Traffic"}, "id": 501, "max_free": 20},
        },
    },
}

# ==============================================================================
# 3. 3 TA TILDAGI MATNLAR
# ==============================================================================
TEXTS = {
    "uz": {
        "main_free": "👋 <b>POLARIS</b> botiga xush kelibsiz!\n\n🎁 Sizda <b>1 martalik bepul sinov limiti</b> bor.\n💰 Balans: <b>{balance}</b>\n\nPlatformani tanlang:",
        "main_paid": "👋 <b>POLARIS</b> — Asosiy menyu\n\n💰 Joriy balansingiz: <b>{balance}</b>\n\nBuyurtma berish uchun platformani tanlang:",
        "main_admin": "👑 <b>Admin rejimi</b> (barcha xizmatlar cheklovsiz va bepul)\n\nPlatformani tanlang:",
        "choose_srv": "{title}\n\nXizmatni tanlang:",
        "free_tag": "ta tekin",
        "paid_tag": "pullik",
        "btn_balance": "💰 Balans / To'ldirish",
        "btn_lang": "🌐 Tilni o'zgartirish",
        "btn_back": "⬅️ Orqaga",
        "btn_topup": "💳 Karta / Click orqali to'ldirish",
        "ask_link": "✅ Tanlandi: <b>{name}</b>\n\nEndi <b>@username</b>, <b>havola</b> yoki <b>link</b>ni yuboring:",
        "invalid_link": "Iltimos, to'g'ri <b>@username</b> yoki <b>havola (link)</b> yuboring!\nMasalan: <code>@kanal_yoki_bot</code> yoki <code>https://t.me/bot?start=123</code>",
        "ask_qty": "🔗 Havola qabul qilindi:\n<code>{link}</code>\n\nQancha buyurtma berasiz? (Faqat raqam yozing, masalan: <code>100</code>):",
        "invalid_qty": "Iltimos, faqat musbat raqam kiriting! Masalan: <code>100</code>",
        "low_balance": "❌ Balansingizda mablag' yetarli emas!\n\n💰 Kerakli summa: <b>{price}</b>\n💳 Sizning balansingiz: <b>{balance}</b>\n\nBalansni to'ldirish: /topup",
        "confirm_order": (
            "📋 <b>Buyurtmani tasdiqlang:</b>\n\n"
            "📌 Xizmat: {name}\n"
            "🔗 Havola: <code>{link}</code>\n"
            "📦 Soni: <b>{qty} ta</b>\n"
            "💰 Yakuniy narx: <b>{price}</b>\n\n"
            "Tasdiqlaysizmi?"
        ),
        "btn_confirm": "✅ Tasdiqlash",
        "btn_cancel": "❌ Bekor qilish",
        "order_cancelled": "❌ Buyurtma bekor qilindi.",
        "order_ok_free": "🎉 <b>Bepul sinov buyurtmangiz yuborildi!</b>\n📌 Xizmat: {name}\n📦 Soni: {qty} ta\n🔗 Havola: {link}\n🆔 Buyurtma ID: <code>{order_id}</code>\n\n<i>1 martalik bepul limitingiz tugadi. Keyingi buyurtmalar pullik bo'ladi.</i>",
        "order_ok_paid": "✅ <b>Buyurtmangiz qabul qilindi!</b>\n📌 Xizmat: {name}\n📦 Soni: {qty} ta\n🔗 Havola: {link}\n💸 Yechilgan summa: <b>{price}</b>\n💰 Qolgan balans: <b>{balance}</b>\n🆔 Buyurtma ID: <code>{order_id}</code>",
        "order_ok_admin": "👑 <b>Admin buyurtmasi yuborildi (Bepul)!</b>\n📌 Xizmat: {name}\n📦 Soni: {qty} ta\n🔗 Havola: {link}\n🆔 Buyurtma ID: <code>{order_id}</code>",
        "order_err": "❌ Buyurtmada xatolik yuz berdi: {err}",
        "rate_err": "❌ Provayderdan narx olinmadi: {err}",
        "balance_info": "💰 <b>Sizning balansingiz:</b> {balance}\n\nTo'ldirish uchun tugmani bosing:",
        "topup_ask_amt": "💳 <b>Balansni to'ldirish (Click / Payme / Karta)</b>\n\nKarta: <code>{card}</code>\nEgasi: <b>{holder}</b>\n\nTo'lov summasini so'mda yozing (masalan: <code>10000</code>):",
        "invalid_amt": "Faqat raqam kiriting! Masalan: <code>10000</code>",
        "min_amt": "Minimal to'lov: 1 000 so'm.",
        "ask_receipt": "✅ Summa: <b>{amount}</b>\n\nEndi to'lov <b>chek rasmini (skrinshot)</b> shu yerga yuboring:",
        "invalid_receipt": "Iltimos, chekni oddiy <b>rasm (photo)</b> sifatida yuboring!",
        "receipt_ok": "✅ Chekingiz adminga yuborildi. Tasdiqlangach balansingizga tushadi!",
        "pay_ok": "🎉 To'lovingiz tasdiqlandi!\n➕ Qo'shildi: <b>{amount}</b>\n💰 Joriy balans: <b>{balance}</b>",
        "pay_no": "❌ <b>{amount}</b> lik chekingiz rad etildi.",
        "lang_saved": "✅ Til saqlandi: O'zbekcha",
        "ask_status_id": "🔍 Buyurtma holatini tekshirish uchun <b>Buyurtma ID</b> raqamini yuboring (masalan: <code>123456</code>):",
        "invalid_status_id": "Faqat raqamdan iborat Buyurtma ID yuboring!",
        "status_res": "📊 <b>Buyurtma #{order_id} holati:</b>\n\n🔄 Status: <b>{status}</b>\n⏳ Qolgan soni: <b>{remains}</b>\n🔢 Boshlanish: <b>{start_count}</b>",
        "status_err": "❌ Buyurtma topilmadi yoki xatolik: {err}",
        "prices_info": (
            "💎 <b>Narxlar va chegirmalar tizimi:</b>\n\n"
            "• <b>1 – 999 ta</b> buyurtma: asosiy narx\n"
            "• <b>1 000 – 4 999 ta</b> buyurtma: arzonlashtirilgan ulgurji narx\n"
            "• <b>5 000+ ta</b> buyurtma: eng maksimal chegirma!\n\n"
            "<i>Aniq narxni bilish uchun /order orqali xizmat va sonini kiriting — bot pul yechishdan oldin sizga narxni ko'rsatib tasdiqlashni so'raydi.</i>"
        ),
        "help_info": (
            "📖 <b>POLARIS bot qo'llanmasi:</b>\n\n"
            "1. /start — Asosiy menyu va platformalar\n"
            "2. /order — Yangi buyurtma berish\n"
            "3. /balance — Balansni ko'rish\n"
            "4. /topup — Karta/Click orqali hisob to'ldirish\n"
            "5. /status — Buyurtma holatini ID orqali tekshirish\n"
            "6. /prices — Chegirmalar haqida ma’lumot\n"
            "7. /lang — Til va valyutani almashtirish\n"
            "8. /support — Admin bilan bog'lanish"
        ),
        "support_info": "👨‍💻 <b>Qo'llab-quvvatlash xizmati:</b>\n\nSavol yoki muammo bo'lsa, adminga yozing: {admin}",
    },
    "ru": {
        "main_free": "👋 Добро пожаловать в <b>POLARIS</b>!\n\n🎁 У вас есть <b>1 бесплатный тест</b>.\n💰 Баланс: <b>{balance}</b>\n\nВыберите платформу:",
        "main_paid": "👋 <b>POLARIS</b> — Главное меню\n\n💰 Ваш баланс: <b>{balance}</b>\n\nВыберите платформу для заказа:",
        "main_admin": "👑 <b>Режим администратора</b> (все услуги бесплатно и без лимитов)\n\nВыберите платформу:",
        "choose_srv": "{title}\n\nВыберите услугу:",
        "free_tag": "шт бесплатно",
        "paid_tag": "платно",
        "btn_balance": "💰 Баланс / Пополнить",
        "btn_lang": "🌐 Сменить язык",
        "btn_back": "⬅️ Назад",
        "btn_topup": "💳 Пополнить через Карту / Click",
        "ask_link": "✅ Выбрано: <b>{name}</b>\n\nТеперь отправьте <b>@username</b> или <b>ссылку</b>:",
        "invalid_link": "Отправьте корректный <b>@username</b> или <b>ссылку</b>!\nНапример: <code>@channel_or_bot</code> или <code>https://t.me/bot?start=123</code>",
        "ask_qty": "🔗 Ссылка принята:\n<code>{link}</code>\n\nВведите количество (только число, например: <code>100</code>):",
        "invalid_qty": "Введите положительное число! Например: <code>100</code>",
        "low_balance": "❌ Недостаточно средств на балансе!\n\n💰 Нужно: <b>{price}</b>\n💳 Ваш баланс: <b>{balance}</b>\n\nПополнить: /topup",
        "confirm_order": (
            "📋 <b>Подтвердите заказ:</b>\n\n"
            "📌 Услуга: {name}\n"
            "🔗 Ссылка: <code>{link}</code>\n"
            "📦 Кол-во: <b>{qty} шт</b>\n"
            "💰 Итоговая цена: <b>{price}</b>\n\n"
            "Подтверждаете?"
        ),
        "btn_confirm": "✅ Подтвердить",
        "btn_cancel": "❌ Отменить",
        "order_cancelled": "❌ Заказ отменен.",
        "order_ok_free": "🎉 <b>Бесплатный тестовый заказ отправлен!</b>\n📌 Услуга: {name}\n📦 Кол-во: {qty} шт\n🔗 Ссылка: {link}\n🆔 ID заказа: <code>{order_id}</code>\n\n<i>Ваш бесплатный лимит исчерпан. Следующие заказы платные.</i>",
        "order_ok_paid": "✅ <b>Заказ принят!</b>\n📌 Услуга: {name}\n📦 Кол-во: {qty} шт\n🔗 Ссылка: {link}\n💸 Списано: <b>{price}</b>\n💰 Остаток: <b>{balance}</b>\n🆔 ID заказа: <code>{order_id}</code>",
        "order_ok_admin": "👑 <b>Заказ админа отправлен (Бесплатно)!</b>\n📌 Услуга: {name}\n📦 Кол-во: {qty} шт\n🔗 Ссылка: {link}\n🆔 ID заказа: <code>{order_id}</code>",
        "order_err": "❌ Ошибка заказа: {err}",
        "rate_err": "❌ Не удалось получить цену от провайдера: {err}",
        "balance_info": "💰 <b>Ваш баланс:</b> {balance}\n\nНажмите кнопку для пополнения:",
        "topup_ask_amt": "💳 <b>Пополнение баланса (Click / Payme / Карта)</b>\n\nКарта: <code>{card}</code>\nВладелец: <b>{holder}</b>\n\nВведите сумму в сумах (например: <code>10000</code>):",
        "invalid_amt": "Введите только число! Например: <code>10000</code>",
        "min_amt": "Минимальный платеж: 1 000 сум.",
        "ask_receipt": "✅ Сумма: <b>{amount}</b>\n\nТеперь отправьте <b>фото (скриншот) чека</b> сюда:",
        "invalid_receipt": "Пожалуйста, отправьте чек как <b>обычное фото</b>!",
        "receipt_ok": "✅ Чек отправлен администратору. После проверки средства зачислятся!",
        "pay_ok": "🎉 Платеж подтвержден!\n➕ Зачислено: <b>{amount}</b>\n💰 Баланс: <b>{balance}</b>",
        "pay_no": "❌ Ваш чек на <b>{amount}</b> отклонен.",
        "lang_saved": "✅ Язык сохранен: Русский",
        "ask_status_id": "🔍 Отправьте <b>ID заказа</b> для проверки статуса (например: <code>123456</code>):",
        "invalid_status_id": "Введите только цифровой ID заказа!",
        "status_res": "📊 <b>Статус заказа #{order_id}:</b>\n\n🔄 Статус: <b>{status}</b>\n⏳ Осталось: <b>{remains}</b>\n🔢 Начало: <b>{start_count}</b>",
        "status_err": "❌ Заказ не найден или ошибка: {err}",
        "prices_info": (
            "💎 <b>Система цен и скидок:</b>\n\n"
            "• <b>1 – 999 шт</b>: базовая цена\n"
            "• <b>1 000 – 4 999 шт</b>: оптовая скидка\n"
            "• <b>5 000+ шт</b>: максимальная скидка!\n\n"
            "<i>Для точной цены используйте /order — бот покажет сумму до списания.</i>"
        ),
        "help_info": (
            "📖 <b>Инструкция по боту POLARIS:</b>\n\n"
            "1. /start — Главное меню\n"
            "2. /order — Новый заказ\n"
            "3. /balance — Баланс\n"
            "4. /topup — Пополнить баланс\n"
            "5. /status — Проверить статус заказа\n"
            "6. /prices — Цены и скидки\n"
            "7. /lang — Сменить язык и валюту\n"
            "8. /support — Поддержка"
        ),
        "support_info": "👨‍💻 <b>Служба поддержки:</b>\n\nПо всем вопросам пишите админу: {admin}",
    },
    "en": {
        "main_free": "👋 Welcome to <b>POLARIS</b>!\n\n🎁 You have <b>1 free trial order</b>.\n💰 Balance: <b>{balance}</b>\n\nChoose a platform:",
        "main_paid": "👋 <b>POLARIS</b> — Main Menu\n\n💰 Current balance: <b>{balance}</b>\n\nChoose a platform to order:",
        "main_admin": "👑 <b>Admin mode</b> (all services unlimited and free)\n\nChoose a platform:",
        "choose_srv": "{title}\n\nChoose a service:",
        "free_tag": "free",
        "paid_tag": "paid",
        "btn_balance": "💰 Balance / Top up",
        "btn_lang": "🌐 Change Language",
        "btn_back": "⬅️ Back",
        "btn_topup": "💳 Top up via Card / Click",
        "ask_link": "✅ Selected: <b>{name}</b>\n\nNow send the target <b>@username</b> or <b>link</b>:",
        "invalid_link": "Please send a valid <b>@username</b> or <b>link</b>!\nExample: <code>@channel_or_bot</code> or <code>https://t.me/bot?start=123</code>",
        "ask_qty": "🔗 Target accepted:\n<code>{link}</code>\n\nEnter quantity (numbers only, e.g. <code>100</code>):",
        "invalid_qty": "Enter a positive number! E.g. <code>100</code>",
        "low_balance": "❌ Insufficient balance!\n\n💰 Required: <b>{price}</b>\n💳 Your balance: <b>{balance}</b>\n\nTop up: /topup",
        "confirm_order": (
            "📋 <b>Confirm your order:</b>\n\n"
            "📌 Service: {name}\n"
            "🔗 Link: <code>{link}</code>\n"
            "📦 Qty: <b>{qty}</b>\n"
            "💰 Total price: <b>{price}</b>\n\n"
            "Do you confirm?"
        ),
        "btn_confirm": "✅ Confirm",
        "btn_cancel": "❌ Cancel",
        "order_cancelled": "❌ Order cancelled.",
        "order_ok_free": "🎉 <b>Free trial order placed!</b>\n📌 Service: {name}\n📦 Qty: {qty}\n🔗 Link: {link}\n🆔 Order ID: <code>{order_id}</code>\n\n<i>Your free limit is now used. Next orders are paid.</i>",
        "order_ok_paid": "✅ <b>Order accepted!</b>\n📌 Service: {name}\n📦 Qty: {qty}\n🔗 Link: {link}\n💸 Charged: <b>{price}</b>\n💰 Remaining: <b>{balance}</b>\n🆔 Order ID: <code>{order_id}</code>",
        "order_ok_admin": "👑 <b>Admin order placed (Free)!</b>\n📌 Service: {name}\n📦 Qty: {qty}\n🔗 Link: {link}\n🆔 Order ID: <code>{order_id}</code>",
        "order_err": "❌ Order error: {err}",
        "rate_err": "❌ Could not fetch provider rate: {err}",
        "balance_info": "💰 <b>Your balance:</b> {balance}\n\nClick the button to top up:",
        "topup_ask_amt": "💳 <b>Top up Balance (Click / Payme / Card)</b>\n\nCard: <code>{card}</code>\nHolder: <b>{holder}</b>\n\nEnter amount in UZS (e.g. <code>10000</code>):",
        "invalid_amt": "Numbers only! E.g. <code>10000</code>",
        "min_amt": "Minimum payment: 1,000 UZS.",
        "ask_receipt": "✅ Amount: <b>{amount}</b>\n\nNow send the <b>receipt photo (screenshot)</b> here:",
        "invalid_receipt": "Please send the receipt as a standard <b>photo</b>!",
        "receipt_ok": "✅ Receipt sent to admin. Balance will be updated after review!",
        "pay_ok": "🎉 Payment approved!\n➕ Added: <b>{amount}</b>\n💰 Balance: <b>{balance}</b>",
        "pay_no": "❌ Your receipt for <b>{amount}</b> was rejected.",
        "lang_saved": "✅ Language saved: English",
        "ask_status_id": "🔍 Send the <b>Order ID</b> to check its status (e.g. <code>123456</code>):",
        "invalid_status_id": "Please send a numeric Order ID!",
        "status_res": "📊 <b>Order #{order_id} status:</b>\n\n🔄 Status: <b>{status}</b>\n⏳ Remains: <b>{remains}</b>\n🔢 Start count: <b>{start_count}</b>",
        "status_err": "❌ Order not found or error: {err}",
        "prices_info": (
            "💎 <b>Pricing & Volume Discounts:</b>\n\n"
            "• <b>1 – 999</b>: standard price\n"
            "• <b>1,000 – 4,999</b>: wholesale discount\n"
            "• <b>5,000+</b>: maximum discount!\n\n"
            "<i>Use /order to see the exact price before confirmation.</i>"
        ),
        "help_info": (
            "📖 <b>POLARIS Bot Guide:</b>\n\n"
            "1. /start — Main menu\n"
            "2. /order — New order\n"
            "3. /balance — Check balance\n"
            "4. /topup — Top up balance\n"
            "5. /status — Check order status\n"
            "6. /prices — Pricing & discounts\n"
            "7. /lang — Change language & currency\n"
            "8. /support — Contact support"
        ),
        "support_info": "👨‍💻 <b>Support Service:</b>\n\nFor any questions, contact admin: {admin}",
    },
}

# ==============================================================================
# 4. YORDAMCHI FUNKSIYALAR
# ==============================================================================
def is_admin(user_id: int) -> bool:
    return user_id == ADMIN_ID

def format_money(amount_uzs: int, lang: str) -> str:
    if lang == "ru":
        return f"{round(amount_uzs / RUB_TO_UZS, 2):,.2f} ₽"
    elif lang == "en":
        return f"${round(amount_uzs / USD_TO_UZS, 2):,.2f}"
    return f"{amount_uzs:,} so'm"

async def t(user_id: int, key: str, **kwargs) -> str:
    lang = await get_lang(user_id) or "uz"
    text = TEXTS[lang][key]
    return text.format(**kwargs) if kwargs else text

def normalize_target(raw_text: str, platform: str = "tg") -> str | None:
    text = raw_text.strip()
    if not text or " " in text:
        return None
    if text.startswith("https://") or text.startswith("http://"):
        return text
    if text.startswith("t.me/") or text.startswith("telegram.me/"):
        return f"https://{text}"

    username = text[1:] if text.startswith("@") else text
    if re.fullmatch(r"[A-Za-z0-9._-]{2,64}", username):
        if platform == "tg":
            return f"https://t.me/{username}"
        if platform == "ig":
            return f"https://instagram.com/{username}"
        if platform == "tt":
            return f"https://tiktok.com/@{username}"
        if platform == "yt":
            return f"https://youtube.com/@{username}"

    if "." in text:
        return f"https://{text}"
    return None

def get_margin_by_quantity(quantity: int) -> float:
    for min_qty, margin in VOLUME_TIERS:
        if quantity >= min_qty:
            return margin
    return 1.40

class PanelAPIError(RuntimeError):
    pass


async def _post_panel_api(payload: dict, timeout: int):
    try:
        client_timeout = aiohttp.ClientTimeout(total=timeout)
        async with aiohttp.ClientSession(timeout=client_timeout) as session:
            async with session.post(API_URL, data=payload) as response:
                if response.status >= 400:
                    raise PanelAPIError(f"Panel HTTP xatosi: {response.status}")
                try:
                    return await response.json(content_type=None)
                except (aiohttp.ContentTypeError, json.JSONDecodeError, UnicodeDecodeError) as exc:
                    raise PanelAPIError("Panel yaroqsiz JSON javob qaytardi") from exc
    except asyncio.TimeoutError as exc:
        raise PanelAPIError(f"Panel so'roviga {timeout} soniyada javob bermadi") from exc
    except aiohttp.ClientError as exc:
        raise PanelAPIError(f"Panel bilan tarmoq/ulanish xatosi: {exc}") from exc


async def get_provider_rate_usd(service_id: int) -> float:
    data = await _post_panel_api({"key": API_KEY, "action": "services"}, timeout=15)
    if not isinstance(data, list):
        raise PanelAPIError(f"Panel xizmatlar ro'yxati o'rniga noto'g'ri javob qaytardi: {data}")

    for service in data:
        if not isinstance(service, dict):
            continue
        try:
            matches = int(service.get("service", 0)) == service_id
        except (TypeError, ValueError):
            continue
        if matches:
            try:
                return float(service["rate"])
            except (KeyError, TypeError, ValueError) as exc:
                raise PanelAPIError(f"{service_id} xizmatining narxi javobda noto'g'ri") from exc
    raise PanelAPIError(f"Panelda {service_id} xizmat ID topilmadi")

async def get_order_status_api(order_id: int) -> dict:
    data = await _post_panel_api(
        {"key": API_KEY, "action": "status", "order": order_id},
        timeout=15,
    )
    if not isinstance(data, dict):
        raise PanelAPIError("Panel buyurtma holati uchun noto'g'ri formatdagi javob qaytardi")
    return data

async def send_order_api(service_id: int, link: str, quantity: int) -> dict:
    payload = {
        "key": API_KEY,
        "action": "add",
        "service": service_id,
        "link": link,
        "quantity": quantity,
    }
    data = await _post_panel_api(payload, timeout=20)
    if not isinstance(data, dict):
        raise PanelAPIError("Panel buyurtma uchun noto'g'ri formatdagi javob qaytardi")
    return data

def calculate_sell_price(rate_per_1000_usd: float, quantity: int) -> dict:
    cost_uzs = (rate_per_1000_usd * USD_TO_UZS / 1000) * quantity
    margin = get_margin_by_quantity(quantity)
    sell_uzs = max(MIN_ORDER_PRICE, round(cost_uzs * margin))
    return {
        "cost": round(cost_uzs),
        "price": sell_uzs,
        "profit": sell_uzs - round(cost_uzs),
        "margin_percent": round((margin - 1) * 100),
    }

# ==============================================================================
# 5. INLINE TUGMALAR
# ==============================================================================
def kb_languages():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🇺🇿 O'zbekcha", callback_data="set_lang:uz"),
            InlineKeyboardButton(text="🇷🇺 Русский", callback_data="set_lang:ru"),
            InlineKeyboardButton(text="🇬🇧 English", callback_data="set_lang:en"),
        ]
    ])

def kb_platforms(lang: str):
    rows, row = [], []
    for key, p in PLATFORMS.items():
        row.append(InlineKeyboardButton(text=p["title"], callback_data=f"platform:{key}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([
        InlineKeyboardButton(text=TEXTS[lang]["btn_balance"], callback_data="open_balance"),
        InlineKeyboardButton(text=TEXTS[lang]["btn_lang"], callback_data="choose_lang"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)

async def kb_services(platform_key: str, user_id: int, lang: str):
    rows = []
    is_free_mode = is_admin(user_id) or not await has_used_free(user_id)
    for srv_key, s in PLATFORMS[platform_key]["services"].items():
        if is_admin(user_id):
            label = f"{s['name'][lang]} (ADMIN FREE)"
        elif is_free_mode:
            label = f"{s['name'][lang]} ({s['max_free']} {TEXTS[lang]['free_tag']})"
        else:
            label = f"{s['name'][lang]} ({TEXTS[lang]['paid_tag']})"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"srv:{platform_key}:{srv_key}")])
    rows.append([InlineKeyboardButton(text=TEXTS[lang]["btn_back"], callback_data="back_main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def kb_balance(lang: str):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=TEXTS[lang]["btn_topup"], callback_data="topup_card")],
        [InlineKeyboardButton(text=TEXTS[lang]["btn_back"], callback_data="back_main")],
    ])

# ==============================================================================
# 6. BOT VA HANDLERLAR
# ==============================================================================
class OrderState(StatesGroup):
    waiting_for_link = State()
    waiting_for_quantity = State()
    waiting_for_confirm = State()

class TopUpState(StatesGroup):
    waiting_for_amount = State()
    waiting_for_receipt = State()

class StatusState(StatesGroup):
    waiting_for_order_id = State()

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

async def show_main_menu(message: Message, user_id: int, state: FSMContext, edit: bool = False):
    await state.clear()
    lang = await get_lang(user_id) or "uz"
    bal_text = format_money(await get_balance(user_id), lang)

    if is_admin(user_id):
        text = await t(user_id, "main_admin")
    elif not await has_used_free(user_id):
        text = await t(user_id, "main_free", balance=bal_text)
    else:
        text = await t(user_id, "main_paid", balance=bal_text)

    kb = kb_platforms(lang)
    if edit:
        await message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    else:
        await message.answer(text, reply_markup=kb, parse_mode="HTML")

# --- ASOSIY BUYRUQLAR ---
@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    user_id = message.from_user.id
    if not await get_lang(user_id):
        await message.answer("🌐 Tilni tanlang / Выберите язык / Choose language:", reply_markup=kb_languages())
        return
    await show_main_menu(message, user_id, state)

@dp.message(Command("services"))
@dp.message(Command("order"))
async def cmd_services_order(message: Message, state: FSMContext):
    await show_main_menu(message, message.from_user.id, state)

@dp.message(Command("lang"))
async def cmd_lang(message: Message):
    await message.answer("🌐 Tilni tanlang / Выберите язык / Choose language:", reply_markup=kb_languages())

@dp.message(Command("balance"))
async def cmd_balance(message: Message):
    user_id = message.from_user.id
    lang = await get_lang(user_id) or "uz"
    bal = await get_balance(user_id)
    await message.answer(
        await t(user_id, "balance_info", balance=format_money(bal, lang)),
        reply_markup=kb_balance(lang),
        parse_mode="HTML"
    )

@dp.message(Command("topup"))
async def cmd_topup(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        await t(message.from_user.id, "topup_ask_amt", card=CARD_NUMBER, holder=CARD_HOLDER),
        parse_mode="HTML"
    )
    await state.set_state(TopUpState.waiting_for_amount)

@dp.message(Command("status"))
async def cmd_status(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(await t(message.from_user.id, "ask_status_id"), parse_mode="HTML")
    await state.set_state(StatusState.waiting_for_order_id)

@dp.message(StatusState.waiting_for_order_id)
async def msg_status_id(message: Message, state: FSMContext):
    user_id = message.from_user.id
    if not message.text or not message.text.isdigit():
        await message.answer(await t(user_id, "invalid_status_id"))
        return
    order_id = int(message.text)
    try:
        res = await get_order_status_api(order_id)
        if "status" in res:
            await message.answer(
                await t(
                    user_id,
                    "status_res",
                    order_id=order_id,
                    status=res.get("status", "-"),
                    remains=res.get("remains", "-"),
                    start_count=res.get("start_count", "-"),
                ),
                parse_mode="HTML"
            )
        else:
            await message.answer(await t(user_id, "status_err", err=res))
    except PanelAPIError as e:
        await message.answer(await t(user_id, "status_err", err=e))
    await state.clear()

@dp.message(Command("prices"))
async def cmd_prices(message: Message):
    await message.answer(await t(message.from_user.id, "prices_info"), parse_mode="HTML")

@dp.message(Command("help"))
async def cmd_help(message: Message):
    await message.answer(await t(message.from_user.id, "help_info"), parse_mode="HTML")

@dp.message(Command("support"))
async def cmd_support(message: Message):
    await message.answer(await t(message.from_user.id, "support_info", admin=ADMIN_USERNAME), parse_mode="HTML")

# --- TIL VA MENYU CALLBACKLAR ---
@dp.callback_query(F.data == "choose_lang")
async def cb_choose_lang(callback: CallbackQuery):
    await callback.message.edit_text("🌐 Tilni tanlang / Выберите язык / Choose language:", reply_markup=kb_languages())
    await callback.answer()

@dp.callback_query(F.data.startswith("set_lang:"))
async def cb_set_lang(callback: CallbackQuery, state: FSMContext):
    lang = callback.data.split(":")[1]
    await set_lang(callback.from_user.id, lang)
    await callback.answer(TEXTS[lang]["lang_saved"])
    await show_main_menu(callback.message, callback.from_user.id, state, edit=True)

@dp.callback_query(F.data == "back_main")
async def cb_back_main(callback: CallbackQuery, state: FSMContext):
    await show_main_menu(callback.message, callback.from_user.id, state, edit=True)
    await callback.answer()

@dp.callback_query(F.data == "open_balance")
async def cb_open_balance(callback: CallbackQuery):
    user_id = callback.from_user.id
    lang = await get_lang(user_id) or "uz"
    bal = await get_balance(user_id)
    await callback.message.edit_text(
        await t(user_id, "balance_info", balance=format_money(bal, lang)),
        reply_markup=kb_balance(lang),
        parse_mode="HTML"
    )
    await callback.answer()

# --- TO'LOV ---
@dp.callback_query(F.data == "topup_card")
async def cb_topup(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text(
        await t(callback.from_user.id, "topup_ask_amt", card=CARD_NUMBER, holder=CARD_HOLDER),
        parse_mode="HTML"
    )
    await state.set_state(TopUpState.waiting_for_amount)
    await callback.answer()

@dp.message(TopUpState.waiting_for_amount)
async def msg_topup_amount(message: Message, state: FSMContext):
    user_id = message.from_user.id
    lang = await get_lang(user_id) or "uz"
    if not message.text or not message.text.isdigit():
        await message.answer(await t(user_id, "invalid_amt"), parse_mode="HTML")
        return
    amount = int(message.text)
    if amount < 1000:
        await message.answer(await t(user_id, "min_amt"))
        return
    await state.update_data(amount=amount)
    await message.answer(await t(user_id, "ask_receipt", amount=format_money(amount, lang)), parse_mode="HTML")
    await state.set_state(TopUpState.waiting_for_receipt)

@dp.message(TopUpState.waiting_for_receipt, F.photo)
async def msg_topup_receipt(message: Message, state: FSMContext):
    data = await state.get_data()
    amount = data["amount"]
    user_id = message.from_user.id
    username = f"@{message.from_user.username}" if message.from_user.username else "yo'q"

    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"pay_yes:{user_id}:{amount}"),
        InlineKeyboardButton(text="❌ Rad etish", callback_data=f"pay_no:{user_id}:{amount}"),
    ]])

    await bot.send_photo(
        chat_id=ADMIN_ID,
        photo=message.photo[-1].file_id,
        caption=(
            f"📥 <b>Yangi to'lov cheki!</b>\n"
            f"👤 {message.from_user.full_name} ({username})\n"
            f"🆔 ID: <code>{user_id}</code>\n"
            f"💰 Summa: <b>{amount:,} so'm</b>"
        ),
        reply_markup=kb,
        parse_mode="HTML"
    )
    await message.answer(await t(user_id, "receipt_ok"))
    await state.clear()

@dp.message(TopUpState.waiting_for_receipt)
async def msg_invalid_receipt(message: Message):
    await message.answer(await t(message.from_user.id, "invalid_receipt"), parse_mode="HTML")

@dp.callback_query(F.data.startswith("pay_yes:"))
async def cb_pay_yes(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Faqat admin!", show_alert=True)
        return
    _, uid_str, amt_str = callback.data.split(":")
    uid, amt = int(uid_str), int(amt_str)
    uid_lang = await get_lang(uid) or "uz"
    new_bal = await change_balance(uid, amt)
    await callback.message.edit_caption(caption=callback.message.caption + f"\n\n✅ <b>TASDIQLANDI (+{amt:,} so'm)</b>", parse_mode="HTML")
    await bot.send_message(
        uid,
        await t(uid, "pay_ok", amount=format_money(amt, uid_lang), balance=format_money(new_bal, uid_lang)),
        parse_mode="HTML"
    )
    await callback.answer("Tasdiqlandi!")

@dp.callback_query(F.data.startswith("pay_no:"))
async def cb_pay_no(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Faqat admin!", show_alert=True)
        return
    _, uid_str, amt_str = callback.data.split(":")
    uid, amt = int(uid_str), int(amt_str)
    uid_lang = await get_lang(uid) or "uz"
    await callback.message.edit_caption(caption=callback.message.caption + "\n\n❌ <b>RAD ETILDI</b>", parse_mode="HTML")
    await bot.send_message(
        uid,
        await t(uid, "pay_no", amount=format_money(amt, uid_lang)),
        parse_mode="HTML"
    )
    await callback.answer("Rad etildi!")

# --- BUYURTMA BERISH ---
@dp.callback_query(F.data.startswith("platform:"))
async def cb_platform(callback: CallbackQuery):
    user_id = callback.from_user.id
    lang = await get_lang(user_id) or "uz"
    pkey = callback.data.split(":")[1]
    await callback.message.edit_text(
        await t(user_id, "choose_srv", title=PLATFORMS[pkey]["title"]),
        reply_markup=await kb_services(pkey, user_id, lang),
        parse_mode="HTML"
    )
    await callback.answer()

@dp.callback_query(F.data.startswith("srv:"))
async def cb_service(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    lang = await get_lang(user_id) or "uz"
    _, pkey, skey = callback.data.split(":")
    service = PLATFORMS[pkey]["services"][skey]

    await state.update_data(pkey=pkey, skey=skey)
    await callback.message.edit_text(await t(user_id, "ask_link", name=service["name"][lang]), parse_mode="HTML")
    await state.set_state(OrderState.waiting_for_link)
    await callback.answer()

@dp.message(OrderState.waiting_for_link)
async def msg_link(message: Message, state: FSMContext):
    user_id = message.from_user.id
    lang = await get_lang(user_id) or "uz"
    data = await state.get_data()
    link = normalize_target(message.text or "", data["pkey"])

    if not link:
        await message.answer(await t(user_id, "invalid_link"), parse_mode="HTML")
        return

    service = PLATFORMS[data["pkey"]]["services"][data["skey"]]

    if not is_admin(user_id) and not await has_used_free(user_id):
        try:
            result = await send_order_api(service["id"], link, service["max_free"])
        except PanelAPIError as exc:
            await message.answer(await t(user_id, "order_err", err=exc))
            await state.clear()
            return
        if "order" in result:
            await mark_free_used(user_id)
            await message.answer(
                await t(user_id, "order_ok_free", name=service["name"][lang], qty=service["max_free"], link=link, order_id=result["order"]),
                parse_mode="HTML"
            )
        else:
            await message.answer(await t(user_id, "order_err", err=result))
        await state.clear()
        return

    await state.update_data(link=link)
    await message.answer(await t(user_id, "ask_qty", link=link), parse_mode="HTML")
    await state.set_state(OrderState.waiting_for_quantity)

@dp.message(OrderState.waiting_for_quantity)
async def msg_quantity(message: Message, state: FSMContext):
    user_id = message.from_user.id
    lang = await get_lang(user_id) or "uz"

    if not message.text or not message.text.isdigit() or int(message.text) <= 0:
        await message.answer(await t(user_id, "invalid_qty"), parse_mode="HTML")
        return

    qty = int(message.text)
    data = await state.get_data()
    link = data["link"]
    service = PLATFORMS[data["pkey"]]["services"][data["skey"]]

    if is_admin(user_id):
        try:
            result = await send_order_api(service["id"], link, qty)
        except PanelAPIError as exc:
            await message.answer(await t(user_id, "order_err", err=exc))
            await state.clear()
            return
        if "order" in result:
            await message.answer(
                await t(user_id, "order_ok_admin", name=service["name"][lang], qty=qty, link=link, order_id=result["order"]),
                parse_mode="HTML"
            )
        else:
            await message.answer(await t(user_id, "order_err", err=result))
        await state.clear()
        return

    try:
        rate_usd = await get_provider_rate_usd(service["id"])
    except PanelAPIError as exc:
        await message.answer(await t(user_id, "rate_err", err=exc))
        await state.clear()
        return

    calc = calculate_sell_price(rate_usd, qty)
    balance = await get_balance(user_id)

    if balance < calc["price"]:
        await message.answer(
            await t(user_id, "low_balance", price=format_money(calc["price"], lang), balance=format_money(balance, lang)),
            parse_mode="HTML"
        )
        await state.clear()
        return

    await state.update_data(qty=qty, calc=calc)

    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=TEXTS[lang]["btn_confirm"], callback_data="order_confirm_yes"),
        InlineKeyboardButton(text=TEXTS[lang]["btn_cancel"], callback_data="order_confirm_no"),
    ]])

    await message.answer(
        await t(
            user_id,
            "confirm_order",
            name=service["name"][lang],
            link=link,
            qty=qty,
            price=format_money(calc["price"], lang),
        ),
        reply_markup=kb,
        parse_mode="HTML"
    )
    await state.set_state(OrderState.waiting_for_confirm)

@dp.callback_query(OrderState.waiting_for_confirm, F.data == "order_confirm_no")
async def cb_order_cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(await t(callback.from_user.id, "order_cancelled"))
    await callback.answer()

@dp.callback_query(OrderState.waiting_for_confirm, F.data == "order_confirm_yes")
async def cb_order_confirm(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    lang = await get_lang(user_id) or "uz"
    data = await state.get_data()

    qty = data["qty"]
    link = data["link"]
    calc = data["calc"]
    service = PLATFORMS[data["pkey"]]["services"][data["skey"]]

    balance = await get_balance(user_id)
    if balance < calc["price"]:
        await callback.message.edit_text(
            await t(user_id, "low_balance", price=format_money(calc["price"], lang), balance=format_money(balance, lang)),
            parse_mode="HTML"
        )
        await state.clear()
        await callback.answer()
        return

    try:
        result = await send_order_api(service["id"], link, qty)
    except PanelAPIError as exc:
        await callback.message.edit_text(await t(user_id, "order_err", err=exc))
        await state.clear()
        await callback.answer()
        return
    if "order" in result:
        new_balance = await change_balance(user_id, -calc["price"])
        await callback.message.edit_text(
            await t(
                user_id,
                "order_ok_paid",
                name=service["name"][lang],
                qty=qty,
                link=link,
                price=format_money(calc["price"], lang),
                balance=format_money(new_balance, lang),
                order_id=result["order"]
            ),
            parse_mode="HTML"
        )
        await bot.send_message(
            ADMIN_ID,
            f"💸 <b>Yangi pullik buyurtma!</b>\n"
            f"👤 ID: <code>{user_id}</code>\n"
            f"📌 {service['name']['uz']} ({qty} ta)\n"
            f"📊 Ustama: <b>+{calc['margin_percent']}%</b>\n"
            f"📉 Tannarx: {calc['cost']:,} so'm\n"
            f"💰 Sotuv: {calc['price']:,} so'm\n"
            f"📈 Sof foyda: <b>+{calc['profit']:,} so'm</b>",
            parse_mode="HTML"
        )
    else:
        await callback.message.edit_text(await t(user_id, "order_err", err=result))

    await state.clear()
    await callback.answer()

# ==============================================================================
# 7. ISHGA TUSHIRISH
# ==============================================================================
async def main():
    await init_db()
    print("PostgreSQL ulandi. POLARIS bot ishga tushdi...")
    try:
        await dp.start_polling(bot)
    finally:
        await close_db()

if __name__ == "__main__":
    asyncio.run(main())