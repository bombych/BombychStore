import asyncio
import glob
import hashlib
import html
import logging
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any, Awaitable, Callable, Dict

try:
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
except ImportError:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "pillow"])
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

import aiosqlite
from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BotCommand,
    BotCommandScopeDefault,
    CallbackQuery,
    ErrorEvent,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaDocument,
    InputMediaPhoto,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    TelegramObject,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

# ================= НАСТРОЙКИ =================
BOT_TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TOKEN") or "6829445274:AAFFjpX1AS6ZaO7I5WgBucHMpzyKsLt6tDQ"
ADMIN_ID = 5157852376

SUPPORT_USERNAME = "@bombych"
SUPPORT_LINK = f"https://t.me/{SUPPORT_USERNAME.lstrip('@')}"
DONATIONALERTS_URL = "https://www.donationalerts.com/r/bombychyt"
TON_WALLET = "UQAmhiehcvEaSqZZ-aTZK0RPDw2CDEzjSkiZymwYiyrMWbPw"

REF_PERCENT = 25
BOT_USERNAME = ""

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.getenv("DATA_DIR") or BASE_DIR
os.makedirs(DATA_DIR, exist_ok=True)

CURRENT_DB_NAME = "bombystore_v10.db"
DB_PATH = os.path.join(DATA_DIR, CURRENT_DB_NAME)
IMG_DIR = os.path.join(BASE_DIR, "assets_v20")
CATALOG_SCHEMA_VERSION = "v20_studio_redesign"

FORTNITE_CAT_IDS = (1, 2, 3)
HUB_PC_CAT_IDS = (4, 15, 12, 13)
HUB_MOBILE_CAT_IDS = (5, 6, 7, 8, 9, 10, 11)
HUB_SERVICES_CAT_IDS = (14, 16, 17, 18, 19)

USERS_PER_PAGE = 8
REQ_TIMEOUT = 15

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
router = Router()

# ================= СОСТОЯНИЕ И КЭШ =================
DB_CONN: aiosqlite.Connection | None = None
DB_LOCK = asyncio.Lock()
LAST_SCREEN_TAG: dict[tuple[int, int], str] = {}
LAST_CLICK: dict[tuple[int, str], float] = {}

PHOTO_CACHE: dict[str, str] = {}
DOC_CACHE: dict[str, str] = {}
DOC_META: dict[str, dict[str, str]] = {}
FILE_HASHES: dict[str, str] = {}
KNOWN_USERS: set[int] = set()
ACCEPTED_USERS: set[int] = set()

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}
_RESOLVED_HEAVY_FONT: str | None = None
_RESOLVED_COND_FONT: str | None = None
_FONTS_INITIALIZED = False

RAM_CATS: dict[int, dict] = {}
RAM_CAT_ORDER: list[int] = []
RAM_PRODS: dict[int, dict] = {}
RAM_CAT_KBS: dict[int, InlineKeyboardMarkup] = {}
RAM_CAT_CAPTIONS: dict[int, str] = {}

RAM_CATALOG_KB: InlineKeyboardMarkup | None = None
RAM_ALL_CATS_KB: InlineKeyboardMarkup | None = None
RAM_HUB_PC_KB: InlineKeyboardMarkup | None = None
RAM_HUB_MOBILE_KB: InlineKeyboardMarkup | None = None
RAM_HUB_SERVICES_KB: InlineKeyboardMarkup | None = None
RAM_FORTNITE_KB: InlineKeyboardMarkup | None = None


class OrderFlow(StatesGroup):
    waiting_receipt = State()


class AdminFlow(StatesGroup):
    waiting_broadcast = State()
    add_full_name = State()
    add_short_btn = State()
    add_price = State()


# ================= КАТАЛОГ ТОВАРОВ И БАННЕРОВ =================
# Формат категории:
# (id, short_btn, full_title, image_name, banner_spec, description, items)
# banner_spec: (theme, scene, emblem, line1, line2, subtitle, top_badge, chips)
CATEGORIES_DATA = [
    (
        1,
        "💎 В-Баксы",
        "💎 В-Баксы Fortnite",
        "vbucks.jpg",
        ("cyber_purple", "mythic", "vbucks", "В-БАКСЫ", "FORTNITE", "ОФИЦИАЛЬНОЕ ПОПОЛНЕНИЕ НА АККАУНТ", "BOMBYCH STORE  •  FORTNITE SERIES", ["XBOX ОФИЦИАЛЬНО", "БЕЗ РИСКА БАНА", "БЫСТРАЯ ВЫДАЧА"]),
        "Официальное пополнение В-Баксов на ваш аккаунт Epic Games.\nПеред покупкой убедитесь, что к профилю привязан аккаунт Xbox.",
        [
            ("800 В-Баксов", "💎 800 ВБ", 499, 399),
            ("2 400 В-Баксов", "💎 2 400 ВБ", 1279, 1023),
            ("4 500 В-Баксов", "💎 4 500 ВБ", 1949, 1559),
            ("12 500 В-Баксов", "💎 12 500 ВБ", 4599, 3679),
        ],
    ),
    (
        2,
        "🎁 Подарки FN",
        "🎁 Подарки из магазина Fortnite",
        "gift_vbucks.jpg",
        ("indigo_nitro", "mythic", "gift_box", "ПОДАРКИ", "FORTNITE", "СКИНЫ, КИРКИ И ЭМОЦИИ ПОДАРКОМ", "BOMBYCH STORE  •  FORTNITE GIFTS", ["БЕЗ ВХОДА В АККАУНТ", "ЛЮБОЙ ПРЕДМЕТ", "100% ГАРАНТИЯ"]),
        "Отправка скинов, кирок, танцев и бандлов из магазина предметов подарком.\nДобавьте наши аккаунты в друзья минимум за 48 часов до покупки.",
        [
            ("Подарок на 200 В-Баксов", "🎁 200 ВБ", 170, 136),
            ("Подарок на 500 В-Баксов", "🎁 500 ВБ", 290, 232),
            ("Подарок на 800 В-Баксов", "🎁 800 ВБ", 390, 312),
            ("Подарок на 1 200 В-Баксов", "🎁 1 200 ВБ", 550, 440),
            ("Подарок на 1 500 В-Баксов", "🎁 1 500 ВБ", 720, 576),
            ("Подарок на 1 800 В-Баксов", "🎁 1 800 ВБ", 970, 776),
            ("Подарок на 2 000 В-Баксов", "🎁 2 000 ВБ", 1150, 920),
            ("Подарок на 2 500 В-Баксов", "🎁 2 500 ВБ", 1250, 1000),
        ],
    ),
    (
        3,
        "📦 Наборы и Отряд",
        "📦 Отряд Fortnite и Наборы",
        "packs.jpg",
        ("royal_azure", "mythic", "crown_shield", "НАБОРЫ", "И ОТРЯД FN", "FORTNITE CREW, БОЕВОЙ ПРОПУСК И ПАКИ", "BOMBYCH STORE  •  FORTNITE PACKS", ["FORTNITE CREW", "БОЕВОЙ ПРОПУСК", "СТАРТЕР-ПАКИ"]),
        "Подписка «Отряд Fortnite» (Fortnite Crew), боевой пропуск, стартер-паки и активация ключей Xbox.",
        [
            ("Отряд Fortnite (Fortnite Crew)", "👑 Отряд FN", 444, 355),
            ("Стартер-пак Fortnite (600 ВБ)", "📦 Стартер", 349, 279),
            ("Боевой Пропуск сезона", "🎫 БП Сезона", 599, 479),
            ("Набор «Искусный взлом» / ПВЕ", "🛡 Набор ПВЕ", 1199, 959),
            ("Покупка игр / DLC Epic Games", "🎮 Игры Epic", 215, 172),
            ("Активация вашего кода Xbox", "🔑 Код Xbox", 100, 80),
        ],
    ),
    (
        4,
        "🌴 GTA VI",
        "🌴 Grand Theft Auto VI (PS5 / Xbox)",
        "gta6.jpg",
        ("vice_sunset", "vice", "vice_vi", "GRAND THEFT", "AUTO VI", "ОФИЦИАЛЬНАЯ ПОКУПКА ДЛЯ PS5 И XBOX", "BOMBYCH STORE  •  CONSOLE EDITION", ["PLAYSTATION 5", "XBOX SERIES X|S", "ЛИЦЕНЗИЯ 100%"]),
        "Официальное издание Grand Theft Auto VI на ваш аккаунт PlayStation или Xbox с полной гарантией.",
        [
            ("GTA VI для PlayStation 5", "🎮 PS5", 7199, 6479),
            ("GTA VI для Xbox Series X|S", "🎮 Xbox", 6899, 6209),
        ],
    ),
    (
        5,
        "⭐ Brawl Stars",
        "⭐ Гемы и Brawl Pass — Brawl Stars",
        "brawl.jpg",
        ("cyber_purple", "mythic", "brawl_star", "BRAWL", "STARS", "ГЕМЫ И BRAWL PASS ПО SUPERCELL ID", "BOMBYCH STORE  •  SUPERCELL", ["SUPERCELL ID", "BRAWL PASS PLUS", "БЫСТРОЕ ЗАЧИСЛЕНИЕ"]),
        "Официальное пополнение гемов и пропусков Brawl Pass напрямую через Supercell ID.",
        [
            ("30 Гемов Brawl Stars", "⭐ 30 Гемов", 199, 159),
            ("80 Гемов Brawl Stars", "⭐ 80 Гемов", 489, 391),
            ("170 Гемов Brawl Stars", "⭐ 170 Гемов", 979, 783),
            ("180 Гемов (Акция)", "🔥 180 Акция", 999, 799),
            ("360 Гемов Brawl Stars", "⭐ 360 Гемов", 1949, 1559),
            ("950 Гемов Brawl Stars", "⭐ 950 Гемов", 4199, 3359),
            ("2000 Гемов Brawl Stars", "⭐ 2 000 Гемов", 8199, 6559),
            ("Brawl Pass", "🎫 Pass", 949, 759),
            ("Brawl Pass Plus", "👑 Pass+", 969, 775),
        ],
    ),
    (
        6,
        "👑 Clash Royale",
        "👑 Гемы и Pass — Clash Royale",
        "clash.jpg",
        ("royal_azure", "mythic", "crown_shield", "CLASH", "ROYALE", "ГЕМЫ, GOLD И DIAMOND PASS", "BOMBYCH STORE  •  SUPERCELL", ["SUPERCELL ID", "DIAMOND PASS", "ОФИЦИАЛЬНО"]),
        "Пополнение гемов и сезонных пропусков Clash Royale на ваш аккаунт через Supercell ID.",
        [
            ("80 + 8 Гемов CR", "💎 88 Гемов", 169, 135),
            ("500 + 50 Гемов CR", "💎 550 Гемов", 479, 383),
            ("1200 + 120 Гемов CR", "💎 1 320 Гемов", 919, 735),
            ("2500 + 250 Гемов CR", "💎 2 750 Гемов", 1679, 1343),
            ("6500 + 650 Гемов CR", "💎 7 150 Гемов", 3979, 3183),
            ("14000 + 1400 Гемов CR", "💎 15 400 Гем", 7499, 5999),
            ("Gold Pass", "🎫 Gold", 549, 439),
            ("Diamond Pass", "👑 Diamond", 999, 799),
        ],
    ),
    (
        7,
        "⚔️ Clash of Clans",
        "⚔️ Гемы и Пропуски — Clash of Clans",
        "coc.jpg",
        ("solar_gold", "mythic", "swords", "CLASH OF", "CLANS", "ГЕМЫ И ПРОПУСКИ ПО SUPERCELL ID", "BOMBYCH STORE  •  SUPERCELL", ["SUPERCELL ID", "ПРОПУСКИ СОБЫТИЙ", "СКИДКА ДО 20%"]),
        "Пополнение кристаллов и пропусков событий Clash of Clans через официальный Supercell ID.",
        [
            ("80 Гемов Clash of Clans", "💎 80 Гемов", 119, 95),
            ("500 Гемов Clash of Clans", "💎 500 Гемов", 499, 399),
            ("1200 Гемов Clash of Clans", "💎 1 200 Гемов", 999, 799),
            ("2500 Гемов Clash of Clans", "💎 2 500 Гемов", 1899, 1519),
            ("6500 Гемов Clash of Clans", "💎 6 500 Гемов", 4499, 3599),
            ("Мини-пропуск события", "🎫 Мини-Пасс", 339, 271),
        ],
    ),
    (
        8,
        "🎲 Roblox",
        "🎲 Коды пополнения Robux — Roblox",
        "roblox.jpg",
        ("crimson_strike", "mythic", "robux_hex", "ROBLOX", "ROBUX КОДЫ", "ЦИФРОВЫЕ КЛЮЧИ ДЛЯ РФ И ЛЮБОГО РЕГИОНА", "BOMBYCH STORE  •  ROBLOX GIFT CARDS", ["ДЛЯ АККАУНТОВ РФ", "БЕЗ ПЕРЕДАЧИ ДАННЫХ", "МОМЕНТАЛЬНЫЙ КОД"]),
        "Лицензионные коды пополнения Robux — активируются напрямую на вашем аккаунте РФ и любого региона.",
        [
            ("199 Robux (Код РФ)", "🎲 199 R$", 279, 223),
            ("255 Robux (Код РФ)", "🎲 255 R$", 364, 291),
            ("395 Robux (Код РФ)", "🎲 395 R$", 559, 447),
            ("715 Robux (Код РФ)", "🎲 715 R$", 1009, 807),
            ("1500 Robux (Код РФ)", "🎲 1 500 R$", 2099, 1679),
            ("4500 Robux (Код РФ)", "🎲 4 500 R$", 5999, 4799),
        ],
    ),
    (
        9,
        "🌙 Genshin Impact",
        "🌙 Кристаллы и Луна — Genshin Impact",
        "genshin.jpg",
        ("arctic_cyan", "mythic", "primogem", "GENSHIN", "IMPACT", "КРИСТАЛЛЫ И ПОЛАЯ ЛУНА ПО UID", "BOMBYCH STORE  •  HOYOVERSE", ["ПО UID И СЕРВЕРУ", "БЕЗ ВХОДА В ИГРУ", "100% БЕЗОПАСНО"]),
        "Моментальное зачисление Кристаллов Сотворения и Благословения полой луны по вашему UID и серверу.",
        [
            ("Гранулы времени", "⏳ Гранулы", 105, 84),
            ("Благословение полой луны", "🌙 Полая Луна", 491, 393),
            ("Кристаллы Сотворения (Пакет)", "💎 Пакет 500", 500, 400),
            ("980 + 110 Кристаллов", "💎 1 090 Крист", 1399, 1119),
            ("1980 + 260 Кристаллов", "💎 2 240 Крист", 2799, 2239),
            ("6480 + 1600 Кристаллов", "💎 8 080 Крист", 8499, 6799),
        ],
    ),
    (
        10,
        "🎯 Standoff 2",
        "🎯 Голда по ID — Standoff 2",
        "standoff.jpg",
        ("crimson_strike", "cyber", "crosshair", "STANDOFF 2", "GOLD ПО ID", "МОМЕНТАЛЬНОЕ ПОПОЛНЕНИЕ ИГРОВОЙ ГОЛДЫ", "BOMBYCH STORE  •  MOBILE ESPORTS", ["ПО ИГРОВОМУ ID", "БЕЗ ВХОДА В АККАУНТ", "ВЫГОДНЫЙ КУРС"]),
        "Быстрое и безопасное пополнение голды (Gold) в Standoff 2 только по вашему игровому ID.",
        [
            ("100 Gold (По ID)", "🎯 100 G", 109, 87),
            ("200 Gold (По ID)", "🎯 200 G", 219, 175),
            ("500 Gold (По ID)", "🎯 500 G", 600, 480),
            ("1000 Gold (По ID)", "🎯 1 000 G", 1100, 880),
            ("3000 Gold (По ID)", "🎯 3 000 G", 2600, 2080),
        ],
    ),
    (
        11,
        "🔥 Free Fire",
        "🔥 Алмазы — Free Fire",
        "freefire.jpg",
        ("solar_gold", "cyber", "flame_gem", "FREE FIRE", "АЛМАЗЫ", "БЫСТРОЕ ЗАЧИСЛЕНИЕ DIAMONDS НА АККАУНТ", "BOMBYCH STORE  •  BATTLE ROYALE", ["ПО ID ИГРОКА", "ОФИЦИАЛЬНО", "ВЫГОДНЫЕ ПАКЕТЫ"]),
        "Быстрое пополнение алмазов (Diamonds) на ваш игровой профиль Free Fire.",
        [
            ("100 Diamonds", "💎 100 Алм.", 179, 143),
            ("210 Diamonds", "💎 210 Алм.", 269, 215),
            ("530 Diamonds", "💎 530 Алм.", 579, 463),
            ("645 Diamonds", "💎 645 Алм.", 749, 599),
            ("1080 Diamonds", "💎 1 080 Алм.", 1049, 839),
            ("2200 Diamonds", "💎 2 200 Алм.", 2049, 1639),
            ("4450 Diamonds", "💎 4 450 Алм.", 4499, 3599),
            ("6900 Diamonds", "💎 6 900 Алм.", 6749, 5399),
        ],
    ),
    (
        12,
        "🪂 PUBG / Breakout",
        "🪂 PUBG G-Coin и Arena Breakout",
        "pubg.jpg",
        ("solar_gold", "cyber", "crosshair", "PUBG G-COIN", "& BREAKOUT", "КОДЫ G-COIN STEAM И ОБЛИГАЦИИ ARENA", "BOMBYCH STORE  •  TACTICAL SHOOTERS", ["STEAM ВЕРСИЯ", "ARENA BREAKOUT", "ЛИЦЕНЗИОННЫЕ КОДЫ"]),
        "Цифровые коды G-Coin для Steam-версии PUBG и облигации для Arena Breakout.",
        [
            ("100 G-Coin PUBG", "🪂 100 GC", 85, 68),
            ("500 + 10 G-Coin PUBG", "🪂 510 GC", 419, 335),
            ("1000 + 50 G-Coin PUBG", "🪂 1 050 GC", 839, 671),
            ("2500 + 200 G-Coin PUBG", "🪂 2 700 GC", 2099, 1679),
            ("5000 + 500 G-Coin PUBG", "🪂 5 500 GC", 4189, 3351),
            ("Облигации Arena Breakout", "🎖 Arena 60", 119, 95),
        ],
    ),
    (
        13,
        "💰 Вирты GTA / BR",
        "💰 Вирты GTA 5 RP и Black Russia",
        "virts.jpg",
        ("vice_sunset", "vice", "cash_stack", "ВИРТЫ GTA 5", "& BLACK RUSSIA", "БЫСТРАЯ ДОСТАВКА ВАЛЮТЫ НА ВАШ СЕРВЕР", "BOMBYCH STORE  •  RP CURRENCY", ["ЛЮБОЙ СЕРВЕР", "БЕЗОПАСНАЯ ПЕРЕДАЧА", "ЛУЧШИЙ КУРС"]),
        "Надёжная и быстрая доставка игровой валюты на ваш сервер GTA 5 RP или Black Russia.",
        [
            ("1kk Виртов", "💰 1kk", 149, 119),
            ("5kk Виртов", "💰 5kk", 689, 551),
            ("10kk Виртов", "💰 10kk", 999, 799),
            ("15kk Виртов", "💰 15kk", 1299, 1039),
            ("30kk Виртов", "💰 30kk", 1899, 1519),
        ],
    ),
    (
        14,
        "✈️ Telegram",
        "✈️ Telegram Premium и Звёзды (Stars)",
        "tg_prem.jpg",
        ("royal_azure", "fintech", "telegram", "TELEGRAM", "PREMIUM & STARS", "МОМЕНТАЛЬНО ПО @USERNAME БЕЗ ВХОДА", "BOMBYCH STORE  •  TELEGRAM SERVICES", ["ПО @USERNAME", "STARS И ПОДПИСКИ", "БЕЗ ВХОДА В АККАУНТ"]),
        "Официальная отправка Telegram Premium и Звёзд (Stars) прямо по вашему @username без входа в аккаунт.",
        [
            ("Telegram Premium 30 дней", "⭐ Prem 30д", 249, 199),
            ("Telegram Premium 90 дней", "⭐ Prem 90д", 749, 599),
            ("Telegram Premium 365 дней", "👑 Prem 1 Год", 1999, 1599),
            ("100 Звёзд Telegram (Stars)", "✨ 100 Stars", 199, 159),
            ("250 Звёзд Telegram (Stars)", "✨ 250 Stars", 489, 391),
            ("500 Звёзд Telegram (Stars)", "✨ 500 Stars", 949, 759),
            ("1000 Звёзд Telegram (Stars)", "✨ 1 000 Stars", 1849, 1479),
            ("2500 Звёзд Telegram (Stars)", "✨ 2 500 Stars", 4499, 3599),
        ],
    ),
    (
        15,
        "💠 Steam",
        "💠 Пополнение кошелька и Игры Steam",
        "steam.jpg",
        ("arctic_cyan", "fintech", "steam_wheel", "STEAM", "БАЛАНС И ИГРЫ", "ПОПОЛНЕНИЕ ПО ЛОГИНУ ДЛЯ РФ, СНГ И КЗ", "BOMBYCH STORE  •  VALVE STEAM", ["ПО ЛОГИНУ STEAM", "РФ / КЗ / СНГ", "ИГРЫ ПОДАРКОМ"]),
        "Моментальное пополнение баланса Steam (РФ, Казахстан, СНГ) по логину и отправка игр подарком.",
        [
            ("Пополнение Steam на 250 ₽", "💠 250 ₽", 290, 232),
            ("Пополнение Steam на 500 ₽", "💠 500 ₽", 560, 448),
            ("Пополнение Steam на 1000 ₽", "💠 1 000 ₽", 1120, 896),
            ("Пополнение Steam на 2000 ₽", "💠 2 000 ₽", 2200, 1760),
            ("Пополнение Steam на 5000 ₽", "💠 5 000 ₽", 5450, 4360),
            ("Игра подарком (Steam Gift)", "🎁 Steam Gift", 499, 399),
        ],
    ),
    (
        16,
        "🔮 Discord Nitro",
        "🔮 Подписка Discord Nitro",
        "nitro.jpg",
        ("indigo_nitro", "fintech", "nitro_boost", "DISCORD", "NITRO", "ОФИЦИАЛЬНАЯ ПОДПИСКА НА ЛЮБОЙ АККАУНТ", "BOMBYCH STORE  •  DISCORD BOOST", ["ЛЮБОЙ АККАУНТ", "BASIC И FULL", "ГАРАНТИЯ СРОКА"]),
        "Официальная подписка Discord Nitro Classic и Full — подходит для любых российских и зарубежных аккаунтов.",
        [
            ("Discord Nitro Classic 30 дн.", "🔮 Classic 30д", 250, 200),
            ("Discord Nitro Classic 365 дн.", "🔮 Classic Год", 1500, 1200),
            ("Discord Nitro Full 30 дн.", "🚀 Full 30д", 400, 320),
            ("Discord Nitro Full 365 дн.", "🚀 Full Год", 3050, 2440),
        ],
    ),
    (
        17,
        "🧠 ChatGPT и Spotify",
        "🧠 Подписки ChatGPT и Spotify Premium",
        "ai_spotify.jpg",
        ("emerald_matrix", "fintech", "ai_wave", "CHATGPT", "& SPOTIFY", "ЗАРУБЕЖНЫЕ ПОДПИСКИ НА ВАШ АККАУНТ", "BOMBYCH STORE  •  AI & MUSIC", ["CHATGPT PLUS", "SPOTIFY PREMIUM", "ГАРАНТИЯ СРОКА"]),
        "Быстрое подключение зарубежных подписок ChatGPT Plus / GO и индивидуального Spotify Premium.",
        [
            ("ChatGPT GO (1 месяц)", "🤖 GPT GO", 499, 399),
            ("ChatGPT Plus (1 месяц)", "🧠 GPT Plus", 1999, 1599),
            ("Spotify Premium 1 мес.", "🎧 Spotify 1м", 349, 279),
            ("Spotify Premium 3 мес.", "🎧 Spotify 3м", 899, 719),
            ("Spotify Premium 12 мес.", "🎧 Spotify 1г", 2499, 1999),
        ],
    ),
    (
        18,
        "⚡ ExitLag",
        "⚡ Ключи активации ExitLag",
        "exitlag.jpg",
        ("crimson_strike", "cyber", "ping_bolt", "EXITLAG", "КЛЮЧИ АКТИВАЦИИ", "МАКСИМАЛЬНОЕ СНИЖЕНИЕ ПИНГА В ИГРАХ", "BOMBYCH STORE  •  GAMING NETWORK", ["ЛИЦЕНЗИОННЫЙ КОД", "ОТ 3 ДО 300 ДНЕЙ", "МОМЕНТАЛЬНО"]),
        "Официальные коды активации ExitLag для стабилизации соединения и минимального пинга на любых серверах.",
        [
            ("ExitLag 3 дня", "⚡ 3 дня", 20, 16),
            ("ExitLag 15 дней", "⚡ 15 дней", 120, 96),
            ("ExitLag 30 дней", "⚡ 30 дней", 200, 160),
            ("ExitLag 60 дней", "⚡ 60 дней", 400, 320),
            ("ExitLag 100 дней", "⚡ 100 дней", 500, 400),
            ("ExitLag 150 дней", "⚡ 150 дней", 550, 440),
            ("ExitLag 200 дней", "⚡ 200 дней", 600, 480),
            ("ExitLag 300 дней", "⚡ 300 дней", 700, 560),
        ],
    ),
    (
        19,
        "💳 Банки и Биржи",
        "💳 Зарубежные Банки и Верификация",
        "banks.jpg",
        ("arctic_cyan", "fintech", "bank_card", "ЗАРУБЕЖНЫЕ", "БАНКИ И БИРЖИ", "ГОТОВЫЕ КАБИНЕТЫ И ВЕРИФИКАЦИЯ KYC", "BOMBYCH STORE  •  FINTECH & CRYPTO", ["ТУРЦИЯ И АРГЕНТИНА", "BYBIT И BINANCE", "ПОЛНЫЙ ДОСТУП"]),
        "Готовые личные кабинеты зарубежных банков для оплаты сервисов и верификация криптобирж.",
        [
            ("Ozan (Банк Турции)", "💳 Ozan", 999, 799),
            ("Belo (Банк Аргентины)", "💳 Belo", 1499, 1199),
            ("Bybit (Верификация)", "📈 Bybit", 1499, 1199),
            ("Binance (Верификация)", "📈 Binance", 1599, 1279),
            ("Huobi (Верификация)", "📈 Huobi", 1299, 1039),
            ("Ozon Банк (Верификация)", "💳 Ozon", 999, 799),
            ("ЮMoney (Верификация)", "💳 ЮMoney", 249, 199),
        ],
    ),
]

SERVICE_BANNERS = [
    ("main.jpg", ("cyber_purple", "fintech", "gamepad", "BOMBYCH STORE", "", "МАГАЗИН ИГРОВОГО ДОНАТА И ПОДПИСОК", "BOMBYCH STORE  •  OFFICIAL SHOP", ["100% ГАРАНТИЯ", "СКИДКИ ДО 25%", "ВЫДАЧА 05:00–22:00"])),
    ("catalog.jpg", ("cyber_purple", "fintech", "catalog_grid", "КАТАЛОГ", "ТОВАРОВ", "19 КАТЕГОРИЙ ИГР, ВАЛЮТЫ И СЕРВИСОВ", "BOMBYCH STORE  •  MARKETPLACE", ["ИГРЫ ПК И КОНСОЛИ", "МОБИЛЬНЫЕ ХИТЫ", "ПОДПИСКИ И БАНКИ"])),
    ("hub_pc.jpg", ("indigo_nitro", "cyber", "gamepad", "ПК И КОНСОЛИ", "", "FORTNITE  •  GTA VI  •  STEAM  •  PUBG", "BOMBYCH STORE  •  PC & CONSOLE", ["ЛИЦЕНЗИОННЫЕ ИГРЫ", "ОФИЦИАЛЬНО", "БЫСТРАЯ ВЫДАЧА"])),
    ("hub_mobile.jpg", ("vice_sunset", "mythic", "mobile_pro", "МОБИЛЬНЫЕ", "ИГРЫ", "SUPERCELL  •  ROBLOX  •  GENSHIN  •  SO2", "BOMBYCH STORE  •  MOBILE GAMING", ["ПО UID И ТЕГУ", "БЕЗ ВХОДА В АККАУНТ", "ЛУЧШИЕ ЦЕНЫ"])),
    ("hub_services.jpg", ("arctic_cyan", "fintech", "ai_wave", "ПОДПИСКИ", "И СЕРВИСЫ", "TELEGRAM  •  NITRO  •  AI  •  EXITLAG  •  БАНКИ", "BOMBYCH STORE  •  DIGITAL SERVICES", ["ДЛЯ АККАУНТОВ РФ", "МОМЕНТАЛЬНО", "ГАРАНТИЯ СРОКА"])),
    ("fortnite.jpg", ("cyber_purple", "mythic", "vbucks", "FORTNITE", "МАГАЗИН", "В-БАКСЫ  •  ПОДАРКИ  •  ОТРЯД И НАБОРЫ", "BOMBYCH STORE  •  FORTNITE HUB", ["ОФИЦИАЛЬНО XBOX", "СКИНЫ ПОДАРКОМ", "FORTNITE CREW"])),
    ("profile.jpg", ("indigo_nitro", "fintech", "shield_user", "ЛИЧНЫЙ", "КАБИНЕТ", "СТАТИСТИКА ПОКУПОК, БАЛАНС И СТАТУС", "BOMBYCH STORE  •  USER PROFILE", ["ИСТОРИЯ ЗАКАЗОВ", "БОНУСНЫЙ БАЛАНС", "VIP ПРИВИЛЕГИИ"])),
    ("referral.jpg", ("emerald_matrix", "fintech", "trophy_25", "РЕФЕРАЛЬНАЯ", f"ПРОГРАММА {REF_PERCENT}%", "ПРИГЛАШАЙ ДРУЗЕЙ И ЗАРАБАТЫВАЙ С ПОКУПОК", "BOMBYCH STORE  •  PARTNER PROGRAM", [f"{REF_PERCENT}% С КАЖДОГО ЗАКАЗА", "НАЧИСЛЕНИЕ СРАЗУ", "БЕЗ ОГРАНИЧЕНИЙ"])),
    ("info.jpg", ("cyber_purple", "fintech", "info_shield", "О МАГАЗИНЕ", "И ГАРАНТИЯХ", "БЕЗОПАСНОСТЬ, ГРАФИК РАБОТЫ И ДОКУМЕНТЫ", "BOMBYCH STORE  •  INFORMATION", ["РАБОТАЕМ 05:00–22:00", "КОНФИДЕНЦИАЛЬНОСТЬ", "100% ГАРАНТИЯ"])),
    ("rules.jpg", ("indigo_nitro", "fintech", "legal_scales", "ПРАВИЛА", "МАГАЗИНА", "УСЛОВИЯ ОФОРМЛЕНИЯ И ВЫДАЧИ ЗАКАЗОВ", "BOMBYCH STORE  •  STORE RULES", ["ЧЕСТНЫЕ СДЕЛКИ", "ПРОВЕРКА ЧЕКОВ", "ЗАЩИТА КЛИЕНТА"])),
    ("xbox.jpg", ("emerald_matrix", "cyber", "gamepad", "ПРИВЯЗКА", "XBOX К EPIC", "ПОШАГОВАЯ ИНСТРУКЦИЯ ЗА 2 МИНУТЫ", "BOMBYCH STORE  •  XBOX GUIDE", ["РЕГИОН РОССИЯ 18+", "EPIC CONNECTIONS", "ПРОСТАЯ НАСТРОЙКА"])),
    ("support.jpg", ("royal_azure", "fintech", "headset", "СЛУЖБА", "ПОДДЕРЖКИ", "ПОМОЩЬ ПО ЗАКАЗАМ И КОНСУЛЬТАЦИИ", "BOMBYCH STORE  •  SUPPORT DESK", ["ОТВЕТ 05:00–22:00 МСК", "ПОМОЩЬ С ОПЛАТОЙ", "ЖИВОЙ ОПЕРАТОР"])),
    ("terms.jpg", ("indigo_nitro", "fintech", "doc_seal", "ПОЛЬЗОВАТЕЛЬСКОЕ", "СОГЛАШЕНИЕ", "ОФИЦИАЛЬНАЯ ПУБЛИЧНАЯ ОФЕРТА СЕРВИСА", "BOMBYCH STORE  •  LEGAL TERMS", ["АКТУАЛЬНАЯ РЕДАКЦИЯ", "ПРОЗРАЧНЫЕ УСЛОВИЯ", "ЗАЩИТА ПОКУПОК"])),
    ("privacy.jpg", ("arctic_cyan", "fintech", "doc_seal", "ПОЛИТИКА", "КОНФИДЕНЦИАЛЬНОСТИ", "ЗАЩИТА И БЕЗОПАСНОСТЬ ПЕРСОНАЛЬНЫХ ДАННЫХ", "BOMBYCH STORE  •  PRIVACY POLICY", ["БЕЗ ТРЕТЬИХ ЛИЦ", "ЗАЩИТА ДАННЫХ", "УДАЛЕНИЕ ДОСТУПОВ"])),
]

TERMS_SECTIONS = [
    ("1. Общие положения", [
        "1.1. Настоящее Пользовательское соглашение регулирует отношения между администрацией Telegram-бота Bombych Store (Сервис) и Пользователем.",
        "1.2. Нажимая «Принимаю условия» и используя Сервис, Пользователь подтверждает полное согласие со всеми условиями Соглашения.",
        "1.3. Пользователь подтверждает достижение 18 лет либо наличие согласия законных представителей на покупки в Сервисе.",
    ]),
    ("2. Предмет соглашения", [
        "2.1. Сервис оказывает услуги по приобретению и зачислению цифровых товаров: игровой валюты, наборов, ключей активации и подписок.",
        "2.2. Сервис является независимой площадкой и не аффилирован с Epic Games, Supercell, Valve, Telegram, Discord, Roblox, HoYoverse и иными правообладателями.",
    ]),
    ("3. Оформление и оплата заказов", [
        "3.1. Актуальные цены указаны в каталоге. Для оплаченных заказов цена фиксируется на момент оплаты.",
        "3.2. Оплата производится по реквизитам из счёта. После перевода Пользователь прикрепляет скриншот или файл чека в бот.",
        "3.3. Заказ принимается в работу после проверки администратором фактического поступления оплаты.",
    ]),
    ("4. Сроки выдачи и возврат", [
        "4.1. Приём заявок ведётся 24/7. Выдача цифровых товаров выполняется ежедневно с 05:00 до 22:00 (МСК).",
        "4.2. Цифровые товары, ключи, подписки и внутриигровые зачисления надлежащего качества после передачи или активации возврату не подлежат.",
        "4.3. При невозможности выполнить оплаченный заказ по вине Сервиса осуществляется полный возврат средств.",
    ]),
    ("5. Ответственность и ограничения", [
        "5.1. Пользователь отвечает за точность переданных данных (ID, UID, @username, регион, привязка Xbox / Supercell ID).",
        "5.2. При указании ошибочных реквизитов, повлекших зачисление на иной аккаунт, услуга считается оказанной и возврату не подлежит.",
        "5.3. Запрещены поддельные чеки, спам, попытки взлома и оскорбления поддержки. При нарушении доступ блокируется.",
    ]),
    ("6. Заключительные положения", [
        "6.1. Администрация вправе обновлять Соглашение. Актуальная версия всегда доступна в боте.",
        f"6.2. По всем вопросам обращайтесь к нам в поддержку Telegram: {SUPPORT_USERNAME}.",
    ]),
]

PRIVACY_SECTIONS = [
    ("1. Общие положения", [
        "1.1. Политика конфиденциальности определяет порядок сбора, хранения, обработки и защиты данных пользователей Bombych Store.",
        "1.2. Обработка данных ведётся с соблюдением базовых принципов ФЗ № 152-ФЗ «О персональных данных».",
        "1.3. Нажимая кнопку согласия при первом запуске, Пользователь принимает условия Политики.",
    ]),
    ("2. Состав собираемых данных", [
        "• Данные Telegram: Telegram ID, @username, отображаемое имя и дата первого обращения.",
        "• Данные заказов: выбранные товары, суммы, способ оплаты, статусы, чеки и комментарии.",
        "• Данные для зачисления: игровой ID, UID, тег, почта или временные данные доступа, переданные для выполнения заказа.",
    ]),
    ("3. Цели обработки", [
        "• Идентификация Пользователя, работа личного кабинета, реферальной программы и истории покупок.",
        "• Проверка оплаты, выполнение заказов и оказание технической поддержки.",
        "• Уведомления о статусах заказов, бонусах и важных новостях Сервиса.",
    ]),
    ("4. Хранение и защита данных", [
        "4.1. Технические данные и история заказов хранятся в защищённой базе данных с ограниченным доступом.",
        "4.2. Данные доступа к игровым аккаунтам используются однократно для зачисления товара и удаляются сразу после выдачи.",
        "4.3. Администрация принимает необходимые меры для защиты данных от утечки и несанкционированного доступа.",
    ]),
    ("5. Нераспространение и передача третьим лицам", [
        "5.1. Личные данные строго конфиденциальны: они не продаются, не публикуются и не распространяются среди третьих лиц.",
        "5.2. Передача допускается только если это необходимо для проведения платежа/зачисления либо по законному запросу госорганов.",
    ]),
    ("6. Права пользователя и удаление данных", [
        "6.1. Пользователь вправе запросить свои данные, их исправление, отказ от рассылок или полное удаление профиля.",
        f"6.2. Для удаления данных и по вопросам конфиденциальности напишите нам в поддержку: {SUPPORT_USERNAME}.",
    ]),
]


# ================= ДВИЖОК ДЕТАЛИЗИРОВАННЫХ 16:9 БАННЕРОВ (2x SUPERSAMPLING) =================
PALETTES = {
    "cyber_purple": {
        "bg_top": (7, 5, 20), "bg_bot": (17, 8, 40),
        "primary": (168, 65, 255), "secondary": (0, 218, 255), "accent": (235, 130, 255),
        "text_top": (255, 252, 255), "text_mid": (222, 162, 255), "text_bot": (132, 48, 245),
        "extrude": (34, 10, 74), "rim": (205, 240, 255),
    },
    "vice_sunset": {
        "bg_top": (14, 5, 28), "bg_bot": (40, 10, 38),
        "primary": (255, 58, 155), "secondary": (255, 172, 42), "accent": (255, 222, 118),
        "text_top": (255, 253, 240), "text_mid": (255, 186, 108), "text_bot": (255, 52, 145),
        "extrude": (58, 10, 48), "rim": (255, 238, 185),
    },
    "royal_azure": {
        "bg_top": (4, 10, 26), "bg_bot": (8, 25, 54),
        "primary": (38, 150, 255), "secondary": (0, 240, 255), "accent": (145, 218, 255),
        "text_top": (250, 254, 255), "text_mid": (156, 226, 255), "text_bot": (35, 125, 250),
        "extrude": (10, 32, 78), "rim": (205, 248, 255),
    },
    "crimson_strike": {
        "bg_top": (18, 5, 10), "bg_bot": (40, 8, 16),
        "primary": (255, 42, 75), "secondary": (255, 140, 32), "accent": (255, 182, 120),
        "text_top": (255, 250, 248), "text_mid": (255, 152, 155), "text_bot": (225, 28, 65),
        "extrude": (64, 8, 22), "rim": (255, 220, 195),
    },
    "solar_gold": {
        "bg_top": (16, 11, 5), "bg_bot": (38, 23, 8),
        "primary": (255, 182, 28), "secondary": (255, 98, 28), "accent": (255, 235, 130),
        "text_top": (255, 254, 242), "text_mid": (255, 220, 115), "text_bot": (228, 125, 18),
        "extrude": (62, 30, 6), "rim": (255, 246, 200),
    },
    "emerald_matrix": {
        "bg_top": (4, 16, 14), "bg_bot": (8, 36, 29),
        "primary": (22, 232, 142), "secondary": (0, 215, 238), "accent": (145, 255, 202),
        "text_top": (248, 255, 252), "text_mid": (150, 255, 204), "text_bot": (16, 185, 108),
        "extrude": (8, 54, 34), "rim": (205, 255, 232),
    },
    "arctic_cyan": {
        "bg_top": (4, 13, 24), "bg_bot": (8, 30, 48),
        "primary": (0, 218, 245), "secondary": (118, 98, 255), "accent": (162, 250, 255),
        "text_top": (250, 255, 255), "text_mid": (160, 245, 255), "text_bot": (18, 158, 228),
        "extrude": (8, 42, 68), "rim": (215, 255, 255),
    },
    "indigo_nitro": {
        "bg_top": (9, 7, 26), "bg_bot": (24, 12, 52),
        "primary": (132, 90, 255), "secondary": (255, 75, 208), "accent": (202, 172, 255),
        "text_top": (252, 250, 255), "text_mid": (210, 176, 255), "text_bot": (112, 68, 248),
        "extrude": (28, 14, 72), "rim": (246, 202, 255),
    },
}


def cleanup_old_files():
    cur_f = os.path.basename(IMG_DIR)
    for pat in ("img_v*", "assets_v*"):
        for fp in glob.glob(os.path.join(BASE_DIR, pat)):
            if os.path.isdir(fp) and os.path.basename(fp) != cur_f:
                shutil.rmtree(fp, ignore_errors=True)
    for sdir in {BASE_DIR, DATA_DIR}:
        for pat in ("bombystore.db*", "bombystore_v*.db*", "shop.db*", "bot.db*"):
            for dbf in glob.glob(os.path.join(sdir, pat)):
                if not os.path.basename(dbf).startswith(CURRENT_DB_NAME):
                    try:
                        os.remove(dbf)
                    except OSError:
                        pass


def _file_md5(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _download_font(urls: list[str], dest: str) -> str | None:
    if os.path.exists(dest) and os.path.getsize(dest) > 10000:
        try:
            ImageFont.truetype(dest, 24)
            return dest
        except Exception:
            pass
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=6) as r:
                data = r.read()
            if len(data) > 10000:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with open(dest, "wb") as f:
                    f.write(data)
                ImageFont.truetype(dest, 24)
                return dest
        except Exception:
            continue
    return None


def _init_banner_fonts():
    global _RESOLVED_HEAVY_FONT, _RESOLVED_COND_FONT, _FONTS_INITIALIZED
    if _FONTS_INITIALIZED:
        return
    _FONTS_INITIALIZED = True

    heavy_cands = [
        "C:\\Windows\\Fonts\\segoeuib.ttf",
        "C:\\Windows\\Fonts\\arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        os.path.join(IMG_DIR, "_banner_heavy.ttf"),
    ]
    for p in heavy_cands:
        if os.path.exists(p):
            try:
                ImageFont.truetype(p, 48)
                _RESOLVED_HEAVY_FONT = p
                break
            except Exception:
                pass
    if not _RESOLVED_HEAVY_FONT:
        _RESOLVED_HEAVY_FONT = _download_font(
            [
                "https://raw.githubusercontent.com/google/fonts/main/ofl/montserrat/static/Montserrat-ExtraBold.ttf",
                "https://raw.githubusercontent.com/google/fonts/main/ofl/ptsans/PTSans-Bold.ttf",
            ],
            os.path.join(IMG_DIR, "_banner_heavy.ttf"),
        )

    cond_cands = [
        "C:\\Windows\\Fonts\\bahnschrift.ttf",
        _RESOLVED_HEAVY_FONT,
    ]
    for p in cond_cands:
        if p and os.path.exists(p):
            try:
                ImageFont.truetype(p, 36)
                _RESOLVED_COND_FONT = p
                break
            except Exception:
                pass


def _load_banner_font(size: int, style: str = "heavy"):
    _init_banner_fonts()
    key = (style, size)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]

    fp = _RESOLVED_COND_FONT if style == "cond" else _RESOLVED_HEAVY_FONT
    if fp and os.path.exists(fp):
        try:
            f = ImageFont.truetype(fp, size)
            if "bahnschrift" in fp.lower():
                try:
                    f.set_variation_by_axes([700, 88 if style == "cond" else 100])
                except Exception:
                    pass
            _FONT_CACHE[key] = f
            return f
        except Exception:
            pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _resolve_doc_fonts() -> tuple[str | None, str | None]:
    reg = next(
        (p for p in (os.path.join(IMG_DIR, "_doc_regular.ttf"), "C:\\Windows\\Fonts\\segoeui.ttf", "C:\\Windows\\Fonts\\arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf") if os.path.exists(p)),
        None,
    )
    bold = next(
        (p for p in (os.path.join(IMG_DIR, "_doc_bold.ttf"), "C:\\Windows\\Fonts\\segoeuib.ttf", "C:\\Windows\\Fonts\\arialbd.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf") if os.path.exists(p)),
        None,
    )
    if not reg:
        reg = _download_font(
            ["https://raw.githubusercontent.com/google/fonts/main/ofl/ptsans/PTSans-Regular.ttf", "https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/ptsans/PTSans-Regular.ttf"],
            os.path.join(IMG_DIR, "_doc_regular.ttf"),
        )
    if not bold:
        bold = _download_font(
            ["https://raw.githubusercontent.com/google/fonts/main/ofl/ptsans/PTSans-Bold.ttf", "https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/ptsans/PTSans-Bold.ttf"],
            os.path.join(IMG_DIR, "_doc_bold.ttf"),
        ) or reg
    if not reg:
        _init_banner_fonts()
        reg = bold = _RESOLVED_HEAVY_FONT
    return reg, bold


def _wrap_text(draw, text: str, font, max_w: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split(" "):
        cand = f"{cur} {w}".strip() if cur else w
        if draw.textlength(cand, font=font) <= max_w:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _add_radial_glow(canvas: Image.Image, cx: int, cy: int, rx: int, ry: int, color: tuple, opacity: float):
    if rx <= 0 or ry <= 0 or opacity <= 0:
        return
    grad = Image.radial_gradient("L").point(lambda p: int(max(0.0, 1.0 - (p / 255.0)) ** 1.75 * 255 * opacity))
    grad = grad.resize((rx * 2, ry * 2), Image.Resampling.BILINEAR)
    glow = Image.new("RGBA", (rx * 2, ry * 2), (*color, 0))
    glow.putalpha(grad)
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    layer.paste(glow, (cx - rx, cy - ry), glow)
    canvas.alpha_composite(layer)


def _draw_god_rays(canvas: Image.Image, pal: dict, rng: random.Random):
    w, h = canvas.size
    rays = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rays)
    for side in (-1, 1):
        ox, oy = w // 2 + side * int(w * 0.44), -120
        col = pal["secondary"] if side == -1 else pal["primary"]
        for i in range(5):
            ang = math.radians(90 + side * (18 + i * 8.5 + rng.uniform(-1.5, 1.5)))
            spread = math.radians(3.4 + (i % 2) * 1.8)
            dist = int(h * 1.5)
            x1, y1 = ox + int(math.cos(ang - spread) * dist), oy + int(math.sin(ang - spread) * dist)
            x2, y2 = ox + int(math.cos(ang + spread) * dist), oy + int(math.sin(ang + spread) * dist)
            rd.polygon([(ox, oy), (x1, y1), (x2, y2)], fill=(*col, 28 - i * 4))
    canvas.alpha_composite(rays.filter(ImageFilter.GaussianBlur(34)))


def _draw_crystal_spire(d: ImageDraw.ImageDraw, bx: int, by: int, w_sp: int, h_sp: int, tilt: int, c_light: tuple, c_dark: tuple, c_rim: tuple):
    tip_x, tip_y = bx + tilt, by - h_sp
    mid_x = bx + tilt // 3
    d.polygon([(bx - w_sp, by), (tip_x, tip_y), (mid_x, by)], fill=(*c_light, 225))
    d.polygon([(mid_x, by), (tip_x, tip_y), (bx + w_sp, by)], fill=(*c_dark, 238))
    d.line([(bx - w_sp, by), (tip_x, tip_y), (bx + w_sp, by)], fill=(*c_rim, 190), width=3)
    d.line([(mid_x, by), (tip_x, tip_y)], fill=(255, 255, 255, 170), width=2)


def _draw_scene_mythic(canvas: Image.Image, pal: dict, rng: random.Random):
    w, h = canvas.size
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    stars = []
    for _ in range(145):
        sx, sy = rng.randint(40, w - 40), rng.randint(40, int(h * 0.76))
        sr = rng.choice([2, 2, 3, 3, 4, 6])
        d.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(255, 255, 255, rng.randint(85, 225)))
        if sr >= 5:
            d.line([(sx - 18, sy), (sx + 18, sy)], fill=(*pal["accent"], 165), width=2)
            d.line([(sx, sy - 18), (sx, sy + 18)], fill=(*pal["accent"], 165), width=2)
            stars.append((sx, sy))
    for i in range(min(10, len(stars) - 1)):
        x1, y1 = stars[i]
        x2, y2 = stars[i + 1]
        if math.hypot(x2 - x1, y2 - y1) < 580:
            d.line([(x1, y1), (x2, y2)], fill=(*pal["secondary"], 45), width=2)

    cx, cy = w // 2, 395
    for r, w_line, al, col in [(345, 2, 55, pal["secondary"]), (305, 3, 85, pal["primary"]), (262, 4, 110, pal["accent"])]:
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(*col, al), width=w_line)
    for deg in range(0, 360, 10):
        rad = math.radians(deg)
        r_in = 294 if deg % 30 == 0 else 300
        r_out = 318 if deg % 30 == 0 else 310
        d.line(
            [(cx + int(math.cos(rad) * r_in), cy + int(math.sin(rad) * r_in)),
             (cx + int(math.cos(rad) * r_out), cy + int(math.sin(rad) * r_out))],
            fill=(*pal["accent"], 120 if deg % 30 == 0 else 50),
            width=3 if deg % 30 == 0 else 2,
        )

    for plane in range(3):
        pts = [(0, h)]
        base_y = int(h * (0.71 + plane * 0.075))
        steps = 20
        for s in range(steps + 1):
            px = int(w * s / steps)
            center_dip = math.exp(-(((px - w / 2) / (w * 0.32)) ** 2))
            ridge = rng.randint(-105, 70) * (1.0 - 0.72 * center_dip)
            py = int(base_y + center_dip * (180 - plane * 35) + ridge)
            pts.append((px, py))
        pts.append((w, h))

        rim_col = pal["secondary"] if plane == 0 else (pal["primary"] if plane == 1 else pal["accent"])
        fill_col = (
            max(4, int(pal["bg_bot"][0] * (1.15 - plane * 0.25))),
            max(4, int(pal["bg_bot"][1] * (1.15 - plane * 0.25))),
            max(10, int(pal["bg_bot"][2] * (1.20 - plane * 0.26))),
            232 + plane * 8,
        )
        mist = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(mist).line(pts[1:-1], fill=(*rim_col, 145 - plane * 28), width=18 - plane * 3)
        canvas.alpha_composite(mist.filter(ImageFilter.GaussianBlur(16)))

        poly_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        pd = ImageDraw.Draw(poly_layer)
        pd.polygon(pts, fill=fill_col)
        pd.line(pts[1:-1], fill=(*rim_col, 150 - plane * 30), width=4 - plane)
        canvas.alpha_composite(poly_layer)

    crys = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(crys)
    c_dark = tuple(max(8, v // 2) for v in pal["primary"])
    for bx, by, ws, hs, tilt in [
        (215, h + 12, 54, 345, 36), (305, h + 12, 42, 240, 48), (145, h + 12, 40, 215, 16),
        (w - 215, h + 12, 54, 345, -36), (w - 305, h + 12, 42, 240, -48), (w - 145, h + 12, 40, 215, -16),
    ]:
        _add_radial_glow(canvas, bx + tilt // 2, by - hs // 2, 160, 190, pal["secondary"] if bx < w // 2 else pal["primary"], 0.24)
        _draw_crystal_spire(cd, bx, by, ws, hs, tilt, pal["secondary"] if bx < w // 2 else pal["primary"], c_dark, pal["accent"])

    for fx, fy, fs in [(285, 455, 24), (205, 645, 17), (w - 285, 475, 24), (w - 215, 665, 17)]:
        pts = [(fx, fy - fs * 2), (fx + fs, fy), (fx, fy + fs * 2), (fx - fs, fy)]
        cd.polygon(pts, fill=(*pal["accent"], 185), outline=(255, 255, 255, 210), width=2)

    canvas.alpha_composite(layer)
    canvas.alpha_composite(crys)


def _draw_scene_cyber_arena(canvas: Image.Image, pal: dict, rng: random.Random):
    w, h = canvas.size
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    horizon_y, vp_x = int(h * 0.68), w // 2
    grid = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    for i in range(-15, 16):
        bx = vp_x + i * 235
        gd.line([(vp_x + i * 26, horizon_y), (bx, h)], fill=(*pal["primary"], max(20, 105 - abs(i) * 5)), width=2)
    for step in range(1, 13):
        t = (step / 12) ** 2.05
        gy = horizon_y + int((h - horizon_y) * t)
        gd.line([(0, gy), (w, gy)], fill=(*pal["secondary"], int(28 + 92 * t)), width=2 if step < 9 else 3)

    _add_radial_glow(canvas, vp_x, horizon_y, int(w * 0.58), 95, pal["primary"], 0.45)
    gd.line([(120, horizon_y), (w - 120, horizon_y)], fill=(*pal["accent"], 195), width=4)
    canvas.alpha_composite(grid)

    cx, cy = w // 2, 395
    for r, start_a, end_a, col in [
        (350, -50, 50, pal["secondary"]), (350, 130, 230, pal["secondary"]),
        (305, -75, 75, pal["primary"]), (305, 105, 255, pal["primary"]),
        (260, 0, 360, pal["accent"]),
    ]:
        d.arc([cx - r, cy - r, cx + r, cy + r], start=start_a, end=end_a, fill=(*col, 95), width=4)

    for side in (-1, 1):
        px, py = (135 if side == -1 else w - 415), 255
        d.rounded_rectangle([px, py, px + 280, py + 250], radius=22, fill=(10, 10, 24, 145), outline=(*pal["secondary"], 105), width=2)
        for b_i in range(6):
            bw_bar = rng.randint(90, 220)
            by_bar = py + 34 + b_i * 34
            bx0 = px + 28 if side == -1 else px + 252 - bw_bar
            b_col = pal["accent"] if b_i % 3 == 0 else pal["primary"]
            d.rounded_rectangle([bx0, by_bar, bx0 + bw_bar, by_bar + 14], radius=7, fill=(*b_col, 135))
        ch_x = 265 if side == -1 else w - 265
        for k in range(3):
            ox = ch_x - side * k * 44
            d.line([(ox, 565), (ox - side * 34, 610), (ox, 655)], fill=(*pal["accent"], 135 - k * 35), width=5)

    for _ in range(32):
        sx, sy = rng.randint(80, w - 80), rng.randint(80, h - 180)
        if abs(sx - w // 2) < 540 and 180 < sy < 1120:
            continue
        ln = rng.randint(55, 150)
        col = pal["accent"] if rng.random() > 0.5 else pal["secondary"]
        d.line([(sx, sy), (sx + ln, sy - ln // 3)], fill=(*col, rng.randint(60, 150)), width=3)

    canvas.alpha_composite(layer)


def _draw_scene_vice(canvas: Image.Image, pal: dict, rng: random.Random):
    w, h = canvas.size
    horizon_y, cx = int(h * 0.67), w // 2

    sun_r, sun_cy = 345, 420
    sun = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sun)
    for dy in range(-sun_r, sun_r):
        t = (dy + sun_r) / (2 * sun_r)
        if t > 0.50 and int((t - 0.50) * 36) % 2 == 1:
            continue
        half_w = int(math.sqrt(max(0, sun_r * sun_r - dy * dy)))
        g = int(235 * (1 - t) + 42 * t)
        b = int(95 * (1 - t) + 168 * t)
        sd.line([(cx - half_w, sun_cy + dy), (cx + half_w, sun_cy + dy)], fill=(255, g, b, int(205 * (1 - 0.32 * t))))
    canvas.alpha_composite(sun.filter(ImageFilter.GaussianBlur(1.5)))

    sky = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    skd = ImageDraw.Draw(sky)
    bx = 36
    while bx < w - 50:
        bw = rng.randint(62, 130)
        bh = rng.randint(45, 105) if abs((bx + bw // 2) - cx) < 540 else rng.randint(170, 450)
        top_y = horizon_y - bh
        skd.rectangle([bx, top_y, bx + bw, horizon_y], fill=(14, 6, 26, 240), outline=(*pal["primary"], 105), width=2)
        for wy in range(top_y + 18, horizon_y - 16, 22):
            for wx in range(bx + 12, bx + bw - 14, 18):
                if rng.random() < 0.46:
                    wcol = pal["accent"] if rng.random() < 0.6 else pal["secondary"]
                    skd.rectangle([wx, wy, wx + 8, wy + 10], fill=(*wcol, 165))
        bx += bw + rng.randint(6, 18)

    for i in range(-13, 14):
        skd.line([(cx + i * 30, horizon_y), (cx + i * 245, h)], fill=(*pal["primary"], 88), width=2)
    for step in range(1, 11):
        t = (step / 10) ** 2.0
        gy = horizon_y + int((h - horizon_y) * t)
        skd.line([(0, gy), (w, gy)], fill=(*pal["secondary"], int(32 + 90 * t)), width=2)
    skd.line([(0, horizon_y), (w, horizon_y)], fill=(*pal["accent"], 215), width=4)

    for side in (-1, 1):
        px, py = (185 if side == -1 else w - 185), h
        top_x, top_y = px - side * 85, int(h * 0.28)
        pts_trunk = [
            (int(px + (top_x - px) * (s / 15) - side * math.sin((s / 15) * math.pi) * 42), int(py + (top_y - py) * (s / 15)))
            for s in range(16)
        ]
        skd.line([(x - side * 5, y) for x, y in pts_trunk], fill=(*pal["secondary"], 135), width=20)
        skd.line(pts_trunk, fill=(10, 4, 20, 248), width=22)
        for f_ang in (-158, -128, -96, -58, -26, 8, 40):
            rad = math.radians(f_ang if side == -1 else (180 - f_ang))
            flen = rng.randint(165, 250)
            fx, fy = top_x + int(math.cos(rad) * flen), top_y + int(math.sin(rad) * flen) + 42
            mx, my = (top_x + fx) // 2, (top_y + fy) // 2 - 44
            skd.line([(top_x, top_y - 2), (mx, my - 2), (fx, fy - 2)], fill=(*pal["primary"], 95), width=9)
            skd.line([(top_x, top_y), (mx, my), (fx, fy)], fill=(10, 4, 20, 248), width=9)
            for lf in range(1, 10):
                lt = lf / 10
                lx = int(top_x * (1 - lt) ** 2 + 2 * mx * (1 - lt) * lt + fx * lt ** 2)
                ly = int(top_y * (1 - lt) ** 2 + 2 * my * (1 - lt) * lt + fy * lt ** 2)
                skd.line([(lx, ly), (lx + rng.randint(-12, 12), ly + 38)], fill=(12, 5, 22, 235), width=4)

    canvas.alpha_composite(sky)


def _draw_scene_fintech(canvas: Image.Image, pal: dict, rng: random.Random):
    w, h = canvas.size
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    for gx in range(90, w - 60, 64):
        for gy in range(80, h - 60, 64):
            dist = math.hypot(gx - w / 2, gy - h / 2)
            if dist > 400:
                d.ellipse([gx - 2, gy - 2, gx + 2, gy + 2], fill=(*pal["accent"], min(80, int((dist - 400) / 9))))

    hex_r = 46
    dx_h, dy_h = int(hex_r * 1.5), int(hex_r * math.sqrt(3))
    for col_i in range(w // dx_h + 2):
        hx = col_i * dx_h
        if 540 < hx < w - 540:
            continue
        edge_fade = min(1.0, (540 - hx) / 440 if hx <= 540 else (hx - (w - 540)) / 440)
        al = int(52 * max(0.0, edge_fade))
        if al < 8:
            continue
        for row_i in range(h // dy_h + 2):
            hy = row_i * dy_h + (dy_h // 2 if col_i % 2 else 0)
            pts = [(hx + int(hex_r * math.cos(math.radians(60 * k))), hy + int(hex_r * math.sin(math.radians(60 * k)))) for k in range(6)]
            d.polygon(pts, outline=(*pal["secondary"], al), width=2)

    cards = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for side, ang in [(-1, -12), (1, 12)]:
        card = Image.new("RGBA", (360, 230), (0, 0, 0, 0))
        cd = ImageDraw.Draw(card)
        cd.rounded_rectangle([4, 4, 356, 226], radius=28, fill=(18, 20, 44, 145), outline=(*pal["accent"], 120), width=3)
        cd.rounded_rectangle([28, 32, 92, 78], radius=10, fill=(*pal["secondary"], 145))
        cd.rounded_rectangle([28, 112, 280, 132], radius=8, fill=(255, 255, 255, 85))
        cd.rounded_rectangle([28, 152, 200, 170], radius=8, fill=(*pal["primary"], 125))
        cd.ellipse([285, 140, 325, 180], fill=(*pal["secondary"], 135))
        rot = card.rotate(ang, resample=Image.Resampling.BICUBIC, expand=True)
        px = 115 if side == -1 else w - 115 - rot.width
        cards.paste(rot, (px, 290), rot)
    canvas.alpha_composite(cards.filter(ImageFilter.GaussianBlur(1.2)))

    cx, cy = w // 2, 395
    for side in (-1, 1):
        for idx, y_off in enumerate((-125, -42, 42, 125)):
            sx, sy = cx + side * 315, cy + y_off
            mx1 = sx + side * (145 + idx * 42)
            my1 = sy + (y_off // 2)
            ex = mx1 + side * 210
            col = pal["primary"] if idx % 2 == 0 else pal["secondary"]
            d.line([(sx, sy), (mx1, sy), (mx1 + side * 50, my1), (ex, my1)], fill=(*col, 110), width=3)
            d.ellipse([sx - 6, sy - 6, sx + 6, sy + 6], fill=(*pal["accent"], 190))
            d.ellipse([ex - 8, my1 - 8, ex + 8, my1 + 8], outline=(*col, 195), width=3)
            d.ellipse([ex - 3, my1 - 3, ex + 3, my1 + 3], fill=(255, 255, 255, 225))

    for r, w_l, al, col in [(345, 2, 65, pal["secondary"]), (298, 3, 95, pal["primary"]), (250, 4, 125, pal["accent"])]:
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(*col, al), width=w_l)
    for ang_d in (35, 145, 215, 325):
        rad = math.radians(ang_d)
        ox, oy = cx + int(math.cos(rad) * 298), cy + int(math.sin(rad) * 298)
        d.ellipse([ox - 9, oy - 9, ox + 9, oy + 9], fill=(*pal["accent"], 235))

    canvas.alpha_composite(layer)


def _draw_emblem(canvas: Image.Image, kind: str, pal: dict):
    w, h = canvas.size
    cx, cy = w // 2, 395
    mr = 188

    _add_radial_glow(canvas, cx, cy, 250, 250, pal["primary"], 0.45)
    med = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    md = ImageDraw.Draw(med)
    md.ellipse([cx - mr, cy - mr, cx + mr, cy + mr], fill=(10, 9, 26, 225), outline=(*pal["accent"], 225), width=6)
    canvas.alpha_composite(med)
    _add_radial_glow(canvas, cx, cy + 28, mr - 18, mr - 18, pal["secondary"], 0.28)

    glass = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glass)
    gd.pieslice([cx - mr + 16, cy - mr + 16, cx + mr - 16, cy + mr - 16], start=200, end=340, fill=(255, 255, 255, 22))
    gd.ellipse([cx - mr + 16, cy - mr + 16, cx + mr - 16, cy + mr - 16], outline=(*pal["primary"], 135), width=3)
    for dx, dy in [(0, -mr), (0, mr), (-mr, 0), (mr, 0)]:
        px, py = cx + dx, cy + dy
        gd.polygon([(px, py - 12), (px + 12, py), (px, py + 12), (px - 12, py)], fill=(*pal["accent"], 255), outline=(255, 255, 255, 220), width=2)
    canvas.alpha_composite(glass)

    icon = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(icon)
    c1, c2, ca = pal["primary"], pal["secondary"], pal["accent"]
    white = (250, 253, 255, 252)
    dark = (14, 12, 34, 255)

    if kind == "gamepad":
        d.rounded_rectangle([cx - 114, cy - 58, cx + 114, cy + 44], radius=48, fill=(*c1, 240), outline=white, width=6)
        d.polygon([(cx - 110, cy + 4), (cx - 134, cy + 80), (cx - 72, cy + 86), (cx - 50, cy + 40)], fill=(*c1, 240), outline=white, width=5)
        d.polygon([(cx + 110, cy + 4), (cx + 134, cy + 80), (cx + 72, cy + 86), (cx + 50, cy + 40)], fill=(*c1, 240), outline=white, width=5)
        d.rectangle([cx - 78, cy - 16, cx - 34, cy], fill=white)
        d.rectangle([cx - 64, cy - 30, cx - 48, cy + 14], fill=white)
        for bx, by, bc in [(cx + 56, cy - 28, (*ca, 255)), (cx + 76, cy - 8, (*c2, 255)), (cx + 56, cy + 12, white), (cx + 36, cy - 8, (*ca, 255))]:
            d.ellipse([bx - 10, by - 10, bx + 10, by + 10], fill=bc)
        for sx in (cx - 26, cx + 26):
            d.ellipse([sx - 19, cy + 10, sx + 19, cy + 48], fill=dark, outline=white, width=4)
        d.line([(cx - 34, cy - 52), (cx + 34, cy - 52)], fill=(*c2, 255), width=7)

    elif kind == "catalog_grid":
        for gx, gy, col in [(-56, -56, c1), (56, -56, c2), (-56, 56, c2), (56, 56, ca)]:
            if gx > 0 and gy < 0:
                pts = [(cx + gx, cy + gy - 44), (cx + gx + 44, cy + gy), (cx + gx, cy + gy + 44), (cx + gx - 44, cy + gy)]
                d.polygon(pts, fill=(*col, 240), outline=white, width=5)
            else:
                d.rounded_rectangle([cx + gx - 40, cy + gy - 40, cx + gx + 40, cy + gy + 40], radius=18, fill=(*col, 235), outline=white, width=5)

    elif kind == "mobile_pro":
        d.rounded_rectangle([cx - 64, cy - 112, cx + 64, cy + 112], radius=24, fill=dark, outline=white, width=6)
        d.rounded_rectangle([cx - 50, cy - 88, cx + 50, cy + 80], radius=12, fill=(*c1, 215))
        pts = [(cx + int(math.cos(math.radians(-90 + i * 36)) * (38 if i % 2 == 0 else 16)), cy - 4 + int(math.sin(math.radians(-90 + i * 36)) * (38 if i % 2 == 0 else 16))) for i in range(10)]
        d.polygon(pts, fill=(*ca, 255), outline=white, width=3)
        d.line([(cx - 20, cy + 96), (cx + 20, cy + 96)], fill=white, width=5)

    elif kind == "vbucks":
        d.ellipse([cx - 108, cy - 96, cx + 122, cy + 124], fill=(*c1, 160), outline=(*ca, 180), width=4)
        d.ellipse([cx - 114, cy - 114, cx + 114, cy + 114], fill=(*c2, 235), outline=white, width=7)
        d.ellipse([cx - 90, cy - 90, cx + 90, cy + 90], fill=dark, outline=(*ca, 230), width=4)
        d.polygon([(cx - 50, cy - 50), (cx - 20, cy - 50), (cx, cy + 18), (cx + 20, cy - 50), (cx + 50, cy - 50), (cx + 16, cy + 56), (cx - 16, cy + 56)], fill=white)

    elif kind == "gift_box":
        d.rounded_rectangle([cx - 88, cy - 30, cx + 88, cy + 96], radius=16, fill=(*c1, 240), outline=white, width=6)
        d.rounded_rectangle([cx - 100, cy - 66, cx + 100, cy - 22], radius=12, fill=(*c2, 245), outline=white, width=6)
        d.rectangle([cx - 18, cy - 66, cx + 18, cy + 96], fill=(*ca, 255), outline=white, width=4)
        d.ellipse([cx - 64, cy - 112, cx - 4, cy - 58], outline=white, width=7)
        d.ellipse([cx + 4, cy - 112, cx + 64, cy - 58], outline=white, width=7)

    elif kind == "crown_shield":
        d.polygon([(cx - 92, cy - 78), (cx + 92, cy - 78), (cx + 82, cy + 28), (cx, cy + 108), (cx - 82, cy + 28)], fill=(*c1, 225), outline=white, width=6)
        d.polygon([(cx - 58, cy + 22), (cx - 68, cy - 42), (cx - 28, cy - 10), (cx, cy - 54), (cx + 28, cy - 10), (cx + 68, cy - 42), (cx + 58, cy + 22)], fill=(*ca, 255), outline=white, width=4)
        d.rectangle([cx - 56, cy + 30, cx + 56, cy + 46], fill=white)

    elif kind == "vice_vi":
        d.polygon([(cx - 106, cy - 76), (cx - 68, cy - 76), (cx - 30, cy + 42), (cx + 8, cy - 76), (cx + 44, cy - 76), (cx - 12, cy + 84), (cx - 48, cy + 84)], fill=white, outline=(*c1, 255), width=5)
        d.rectangle([cx + 58, cy - 76, cx + 96, cy + 84], fill=(*ca, 255), outline=white, width=5)
        d.line([(cx - 114, cy - 92), (cx + 104, cy - 92)], fill=(*c1, 255), width=6)
        d.line([(cx - 62, cy + 100), (cx + 104, cy + 100)], fill=(*c2, 255), width=6)

    elif kind == "brawl_star":
        pts = [(cx + int(math.cos(math.radians(-98 + i * 36)) * (116 if i % 2 == 0 else 54)), cy + int(math.sin(math.radians(-98 + i * 36)) * (116 if i % 2 == 0 else 54))) for i in range(10)]
        d.polygon(pts, fill=(*ca, 250), outline=white, width=6)
        d.ellipse([cx - 28, cy - 18, cx - 10, cy + 6], fill=dark)
        d.ellipse([cx + 10, cy - 18, cx + 28, cy + 6], fill=dark)

    elif kind == "swords":
        for s in (-1, 1):
            d.polygon([(cx + s * 96, cy - 96), (cx + s * 68, cy - 90), (cx - s * 42, cy + 20), (cx - s * 20, cy + 42), (cx + s * 90, cy - 68)], fill=white)
            d.line([(cx - s * 86, cy + 86), (cx - s * 44, cy + 44)], fill=(*ca, 255), width=20)
            d.line([(cx - s * 74, cy + 32), (cx - s * 32, cy + 74)], fill=(*c2, 255), width=12)
        d.polygon([(cx, cy - 40), (cx + 34, cy), (cx, cy + 40), (cx - 34, cy)], fill=(*c1, 255), outline=white, width=5)

    elif kind == "robux_hex":
        pts = [(cx + int(108 * math.cos(math.radians(30 + 60 * k))), cy + int(108 * math.sin(math.radians(30 + 60 * k)))) for k in range(6)]
        d.polygon(pts, fill=(*c1, 240), outline=white, width=7)
        pts_in = [(cx + int(52 * math.cos(math.radians(30 + 60 * k))), cy + int(52 * math.sin(math.radians(30 + 60 * k)))) for k in range(6)]
        d.polygon(pts_in, fill=dark, outline=(*ca, 255), width=5)

    elif kind == "primogem":
        pts = [(cx, cy - 118), (cx + 34, cy - 34), (cx + 118, cy), (cx + 34, cy + 34), (cx, cy + 118), (cx - 34, cy + 34), (cx - 118, cy), (cx - 34, cy - 34)]
        d.polygon(pts, fill=(*ca, 250), outline=white, width=6)
        pts2 = [(cx, cy - 62), (cx + 18, cy - 18), (cx + 62, cy), (cx + 18, cy + 18), (cx, cy + 62), (cx - 18, cy + 18), (cx - 62, cy), (cx - 18, cy - 18)]
        d.polygon(pts2, fill=white)

    elif kind == "crosshair":
        for r, w_l in [(106, 6), (64, 4)]:
            d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=white, width=w_l)
        d.ellipse([cx - 15, cy - 15, cx + 15, cy + 15], fill=(*c1, 255), outline=white, width=3)
        for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            d.line([(cx + dx * 32, cy + dy * 32), (cx + dx * 130, cy + dy * 130)], fill=(*ca, 255), width=6)

    elif kind == "flame_gem":
        d.polygon([(cx, cy - 118), (cx + 76, cy - 18), (cx + 92, cy + 48), (cx, cy + 112), (cx - 92, cy + 48), (cx - 76, cy - 18)], fill=(*c2, 235), outline=white, width=6)
        d.polygon([(cx, cy - 58), (cx + 52, cy + 16), (cx, cy + 84), (cx - 52, cy + 16)], fill=(*ca, 255), outline=white, width=4)

    elif kind == "cash_stack":
        for off in (18, 0, -18):
            d.rounded_rectangle([cx - 102, cy - 46 + off, cx + 102, cy + 54 + off], radius=16, fill=dark if off != -18 else (*c1, 240), outline=white, width=5)
        d.ellipse([cx - 32, cy - 46, cx + 32, cy + 18], fill=(*ca, 255), outline=white, width=4)

    elif kind == "telegram":
        d.polygon([(cx - 110, cy + 6), (cx + 96, cy - 78), (cx + 52, cy + 86), (cx - 12, cy + 34)], fill=(*c1, 245), outline=white, width=6)
        d.line([(cx + 92, cy - 74), (cx - 12, cy + 34)], fill=white, width=5)
        sx, sy = cx + 82, cy - 82
        d.polygon([(sx, sy - 38), (sx + 10, sy - 10), (sx + 38, sy), (sx + 10, sy + 10), (sx, sy + 38), (sx - 10, sy + 10), (sx - 38, sy), (sx - 10, sy - 10)], fill=(255, 232, 120, 255), outline=white, width=3)

    elif kind == "steam_wheel":
        d.ellipse([cx + 12, cy - 78, cx + 96, cy + 6], fill=dark, outline=white, width=10)
        d.ellipse([cx + 36, cy - 54, cx + 72, cy - 18], fill=(*ca, 255))
        d.line([(cx - 72, cy + 48), (cx + 54, cy - 36)], fill=white, width=24)
        d.ellipse([cx - 106, cy + 12, cx - 34, cy + 84], fill=(*c1, 255), outline=white, width=8)

    elif kind == "nitro_boost":
        d.rounded_rectangle([cx - 98, cy - 68, cx + 98, cy + 58], radius=46, fill=(*c1, 245), outline=white, width=6)
        d.ellipse([cx - 56, cy - 22, cx - 22, cy + 14], fill=white)
        d.ellipse([cx + 22, cy - 22, cx + 56, cy + 14], fill=white)
        sx, sy = cx + 84, cy - 76
        d.polygon([(sx, sy - 34), (sx + 9, sy - 9), (sx + 34, sy), (sx + 9, sy + 9), (sx, sy + 34), (sx - 9, sy + 9), (sx - 34, sy), (sx - 9, sy - 9)], fill=(*c2, 255), outline=white, width=3)

    elif kind == "ai_wave":
        for bx_off, bh in [(-88, 42), (-52, 84), (-16, 112), (20, 72), (56, 98), (92, 48)]:
            d.rounded_rectangle([cx + bx_off - 11, cy - bh, cx + bx_off + 11, cy + bh], radius=10, fill=white if abs(bx_off) < 30 else (*c1, 245))
        sx, sy = cx + 78, cy - 88
        d.polygon([(sx, sy - 30), (sx + 8, sy - 8), (sx + 30, sy), (sx + 8, sy + 8), (sx, sy + 30), (sx - 8, sy + 8), (sx - 30, sy), (sx - 8, sy - 8)], fill=(*ca, 255))

    elif kind == "ping_bolt":
        d.arc([cx - 116, cy - 116, cx + 116, cy + 116], start=150, end=390, fill=(*c2, 225), width=10)
        pts = [(cx + 22, cy - 108), (cx - 64, cy + 6), (cx - 4, cy + 6), (cx - 28, cy + 112), (cx + 68, cy - 10), (cx + 6, cy - 10)]
        d.polygon(pts, fill=(*ca, 255), outline=white, width=5)

    elif kind == "bank_card":
        d.rounded_rectangle([cx - 112, cy - 72, cx + 112, cy + 72], radius=22, fill=(*c1, 235), outline=white, width=6)
        d.rectangle([cx - 112, cy - 36, cx + 112, cy - 8], fill=dark)
        d.rounded_rectangle([cx - 84, cy + 12, cx - 38, cy + 46], radius=8, fill=(*ca, 255), outline=white, width=3)
        d.ellipse([cx + 42, cy + 12, cx + 74, cy + 44], fill=(*c2, 240))
        d.ellipse([cx + 62, cy + 12, cx + 94, cy + 44], fill=white)

    elif kind == "shield_user":
        d.ellipse([cx - 38, cy - 84, cx + 38, cy - 8], fill=white)
        d.pieslice([cx - 84, cy + 4, cx + 84, cy + 164], start=180, end=360, fill=(*c1, 245), outline=white, width=6)

    elif kind == "trophy_25":
        d.polygon([(cx - 78, cy - 82), (cx + 78, cy - 82), (cx + 52, cy + 16), (cx - 52, cy + 16)], fill=(*ca, 250), outline=white, width=6)
        d.arc([cx - 110, cy - 68, cx - 54, cy - 4], start=90, end=270, fill=white, width=7)
        d.arc([cx + 54, cy - 68, cx + 110, cy - 4], start=-90, end=90, fill=white, width=7)
        d.polygon([(cx, cy - 58), (cx + 8, cy - 38), (cx + 28, cy - 38), (cx + 12, cy - 24), (cx + 18, cy - 4), (cx, cy - 16), (cx - 18, cy - 4), (cx - 12, cy - 24), (cx - 28, cy - 38), (cx - 8, cy - 38)], fill=white)
        d.rectangle([cx - 16, cy + 16, cx + 16, cy + 68], fill=white)
        d.rounded_rectangle([cx - 58, cy + 68, cx + 58, cy + 92], radius=8, fill=(*c1, 255), outline=white, width=4)

    elif kind == "headset":
        d.arc([cx - 94, cy - 98, cx + 94, cy + 80], start=180, end=360, fill=white, width=14)
        d.rounded_rectangle([cx - 108, cy - 18, cx - 72, cy + 56], radius=16, fill=(*c1, 255), outline=white, width=5)
        d.rounded_rectangle([cx + 72, cy - 18, cx + 108, cy + 56], radius=16, fill=(*c1, 255), outline=white, width=5)
        d.line([(cx + 90, cy + 56), (cx + 42, cy + 92), (cx, cy + 92)], fill=(*ca, 255), width=8)
        d.ellipse([cx - 14, cy + 80, cx + 10, cy + 104], fill=white)

    else:
        d.rounded_rectangle([cx - 74, cy - 96, cx + 74, cy + 96], radius=18, fill=(*c1, 230), outline=white, width=6)
        for ly in (-46, -10, 26):
            d.line([(cx - 42, cy + ly), (cx + 42, cy + ly)], fill=white, width=7)
        d.ellipse([cx + 26, cy + 34, cx + 88, cy + 96], fill=(*ca, 255), outline=white, width=4)

    sh = Image.new("RGBA", (w, h), (4, 3, 12, 0))
    sh.putalpha(icon.split()[3].filter(ImageFilter.GaussianBlur(10)).point(lambda p: int(p * 0.75)))
    canvas.alpha_composite(sh, dest=(0, 10))
    canvas.alpha_composite(icon.filter(ImageFilter.GaussianBlur(18)))
    canvas.alpha_composite(icon)


def _render_3d_title(canvas: Image.Image, line1: str, line2: str, subtitle: str, pal: dict):
    w, h = canvas.size

    def fit_font_line(text: str, max_w: int, start_sz: int):
        sz = start_sz
        dr = ImageDraw.Draw(canvas)
        while sz >= 64:
            f = _load_banner_font(sz, "heavy")
            bb = dr.textbbox((0, 0), text, font=f)
            if (bb[2] - bb[0]) <= max_w:
                return f, bb
            sz -= 6
        f = _load_banner_font(64, "heavy")
        return f, dr.textbbox((0, 0), text, font=f)

    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)

    if line2:
        f1, b1 = fit_font_line(line1, w - 340, 166 if len(line1) <= 10 else 136)
        f2, b2 = fit_font_line(line2, w - 340, 134 if len(line2) <= 12 else 112)
        w1, h1 = b1[2] - b1[0], b1[3] - b1[1]
        w2, h2 = b2[2] - b2[0], b2[3] - b2[1]
        total_h = h1 + h2 + 26
        top_y = 848 - total_h // 2
        md.text(((w - w1) // 2 - b1[0], top_y - b1[1]), line1, font=f1, fill=255)
        md.text(((w - w2) // 2 - b2[0], top_y + h1 + 26 - b2[1]), line2, font=f2, fill=255)
        sub_y = top_y + total_h + 44
    else:
        f1, b1 = fit_font_line(line1, w - 300, 206 if len(line1) <= 9 else (170 if len(line1) <= 13 else 138))
        w1, h1 = b1[2] - b1[0], b1[3] - b1[1]
        top_y = 830 - h1 // 2
        md.text(((w - w1) // 2 - b1[0], top_y - b1[1]), line1, font=f1, fill=255)
        sub_y = top_y + h1 + 52

    wide_bloom = Image.new("RGBA", (w, h), (*pal["primary"], 0))
    wide_bloom.putalpha(mask.filter(ImageFilter.GaussianBlur(42)).point(lambda p: min(255, int(p * 0.95))))
    canvas.alpha_composite(wide_bloom)

    drop_sh = Image.new("RGBA", (w, h), (3, 2, 10, 0))
    drop_sh.putalpha(mask.filter(ImageFilter.GaussianBlur(18)).point(lambda p: min(255, int(p * 0.95))))
    canvas.alpha_composite(drop_sh, dest=(0, 24))

    # Fast C-level 8-way dark separation contour
    contour_mask = Image.new("L", (w, h), 0)
    for ox, oy in [(-3, 0), (3, 0), (0, -3), (0, 3), (-2, -2), (2, -2), (-2, 2), (2, 2)]:
        tmp = Image.new("L", (w, h), 0)
        tmp.paste(mask, (ox, oy))
        contour_mask = ImageChops.lighter(contour_mask, tmp)
    contour = Image.new("RGBA", (w, h), (8, 5, 22, 255))
    contour.putalpha(contour_mask)
    canvas.alpha_composite(contour)

    ext_depth = 15
    for depth in range(ext_depth, 0, -1):
        t = depth / ext_depth
        ec = tuple(int(pal["extrude"][i] * (1.28 - 0.55 * t)) for i in range(3))
        ext_layer = Image.new("RGBA", (w, h), (*ec, 255))
        ext_layer.putalpha(mask)
        canvas.alpha_composite(ext_layer, dest=(depth // 3, depth))

    face = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fd = ImageDraw.Draw(face)
    y_min, y_max = max(0, top_y - 20), min(h - 1, sub_y)
    span = max(1, y_max - y_min)
    for y in range(y_min, y_max + 1):
        t = (y - y_min) / span
        if t < 0.48:
            k = t / 0.48
            c = tuple(int(pal["text_top"][i] + (pal["text_mid"][i] - pal["text_top"][i]) * k) for i in range(3))
        else:
            k = (t - 0.48) / 0.52
            c = tuple(int(pal["text_mid"][i] + (pal["text_bot"][i] - pal["text_mid"][i]) * k) for i in range(3))
        glint = math.exp(-(((t - 0.46) / 0.052) ** 2)) * 52
        c = tuple(min(255, int(v + glint)) for v in c)
        fd.line([(0, y), (w, y)], fill=(*c, 255))
    face.putalpha(mask)
    canvas.alpha_composite(face)

    shifted = Image.new("L", (w, h), 0)
    shifted.paste(mask, (3, 4))
    rim_mask = ImageChops.subtract(mask, shifted).filter(ImageFilter.GaussianBlur(0.8))
    rim_layer = Image.new("RGBA", (w, h), (*pal["rim"], 0))
    rim_layer.putalpha(rim_mask.point(lambda p: min(255, int(p * 1.4))))
    canvas.alpha_composite(rim_layer)

    if subtitle:
        f_sub = _load_banner_font(38, "cond")
        spaced = "  ".join(list(subtitle.upper())) if len(subtitle) <= 22 else subtitle.upper()
        sd = ImageDraw.Draw(canvas)
        sb = sd.textbbox((0, 0), spaced, font=f_sub)
        sw = sb[2] - sb[0]
        if sw > w - 360:
            spaced = subtitle.upper()
            sb = sd.textbbox((0, 0), spaced, font=f_sub)
            sw = sb[2] - sb[0]
        sx = (w - sw) // 2 - sb[0]
        line_y = sub_y + (sb[3] - sb[1]) // 2
        sd.line([(sx - 95, line_y), (sx - 24, line_y)], fill=(*pal["accent"], 190), width=3)
        sd.line([(sx + sw + 24, line_y), (sx + sw + 95, line_y)], fill=(*pal["accent"], 190), width=3)
        sd.text((sx, sub_y - sb[1]), spaced, font=f_sub, fill=(242, 245, 255, 235))


def _draw_hud_and_pills(canvas: Image.Image, badge_top: str, chips: list[str], pal: dict, rng: random.Random):
    w, h = canvas.size
    hud = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(hud)

    pad, arm, ch = 54, 134, 26
    for x0, y0, dx, dy in [(pad, pad, 1, 1), (w - pad, pad, -1, 1), (pad, h - pad, 1, -1), (w - pad, h - pad, -1, -1)]:
        pts = [(x0 + dx * arm, y0), (x0 + dx * ch, y0), (x0, y0 + dy * ch), (x0, y0 + dy * arm)]
        d.line(pts, fill=(*pal["accent"], 170), width=4)
        d.ellipse([x0 + dx * arm - 5, y0 - 5, x0 + dx * arm + 5, y0 + 5], fill=(*pal["secondary"], 225))

    f_top = _load_banner_font(32, "heavy")
    tb = d.textbbox((0, 0), badge_top, font=f_top)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    pw, ph = tw + 104, 72
    px0, py0 = (w - pw) // 2, 62
    d.rounded_rectangle([px0, py0, px0 + pw, py0 + ph], radius=36, fill=(12, 12, 30, 212), outline=(*pal["accent"], 195), width=3)
    d.line([(px0 + 42, py0 + 3), (px0 + pw - 42, py0 + 3)], fill=(255, 255, 255, 95), width=2)
    d.polygon([(px0 + 36, py0 + ph // 2 - 10), (px0 + 46, py0 + ph // 2), (px0 + 36, py0 + ph // 2 + 10), (px0 + 26, py0 + ph // 2)], fill=(*pal["secondary"], 255))
    d.text((px0 + 64 - tb[0], py0 + (ph - th) // 2 - tb[1]), badge_top, font=f_top, fill=(250, 252, 255, 248))

    f_chip = _load_banner_font(30, "heavy")
    chip_boxes, gap = [], 26
    for ch_txt in chips:
        cb = d.textbbox((0, 0), ch_txt, font=f_chip)
        chip_boxes.append((ch_txt, cb, (cb[2] - cb[0]) + 86, 68))
    total_cw = sum(x[2] for x in chip_boxes) + gap * (len(chip_boxes) - 1)
    cur_x, cy0 = (w - total_cw) // 2, h - 142
    for idx, (ch_txt, cb, box_w, box_h) in enumerate(chip_boxes):
        bcol = pal["primary"] if idx == 1 else pal["secondary"]
        d.rounded_rectangle([cur_x, cy0, cur_x + box_w, cy0 + box_h], radius=34, fill=(12, 12, 30, 215), outline=(*bcol, 185), width=3)
        d.line([(cur_x + 36, cy0 + 3), (cur_x + box_w - 36, cy0 + 3)], fill=(255, 255, 255, 80), width=2)
        dx_d, dy_d = cur_x + 32, cy0 + box_h // 2
        d.polygon([(dx_d, dy_d - 8), (dx_d + 8, dy_d), (dx_d, dy_d + 8), (dx_d - 8, dy_d)], fill=(*pal["accent"], 255))
        d.text((cur_x + 52 - cb[0], cy0 + (box_h - (cb[3] - cb[1])) // 2 - cb[1]), ch_txt, font=f_chip, fill=(246, 249, 255, 245))
        cur_x += box_w + gap

    sparks = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    spd = ImageDraw.Draw(sparks)
    for _ in range(60):
        sx, sy = rng.randint(70, w - 70), rng.randint(90, h - 90)
        if 520 < sx < w - 520 and 180 < sy < 1180:
            continue
        sr = rng.choice([3, 4, 5, 8, 12])
        col = pal["accent"] if rng.random() < 0.5 else pal["secondary"]
        spd.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(*col, rng.randint(85, 205)))
    canvas.alpha_composite(sparks.filter(ImageFilter.GaussianBlur(2.0)))
    canvas.alpha_composite(hud)


def generate_studio_banner(filepath: str, spec: tuple):
    theme, scene, emblem, line1, line2, subtitle, badge_top, chips = spec
    W, H = 2560, 1440
    pal = PALETTES.get(theme, PALETTES["cyber_purple"])
    rng = random.Random(sum(ord(c) * (i + 1) for i, c in enumerate(f"{theme}_{scene}_{line1}_{line2}")))

    base = Image.new("RGBA", (W, H), (*pal["bg_top"], 255))
    bd = ImageDraw.Draw(base)
    for y in range(0, H, 4):
        t = y / H
        c = tuple(int(pal["bg_top"][i] + (pal["bg_bot"][i] - pal["bg_top"][i]) * t) for i in range(3))
        bd.rectangle([0, y, W, y + 4], fill=(*c, 255))

    _add_radial_glow(base, int(W * 0.18), int(H * 0.25), 980, 680, pal["secondary"], 0.30)
    _add_radial_glow(base, int(W * 0.84), int(H * 0.72), 1020, 700, pal["primary"], 0.32)
    _add_radial_glow(base, W // 2, 410, 840, 560, pal["primary"], 0.44)
    _add_radial_glow(base, W // 2, 850, 980, 440, pal["secondary"], 0.22)

    _draw_god_rays(base, pal, rng)

    if scene == "mythic":
        _draw_scene_mythic(base, pal, rng)
    elif scene == "cyber":
        _draw_scene_cyber_arena(base, pal, rng)
    elif scene == "vice":
        _draw_scene_vice(base, pal, rng)
    else:
        _draw_scene_fintech(base, pal, rng)

    vig = Image.radial_gradient("L").resize((W, H), Image.Resampling.BILINEAR)
    dark_vig = Image.new("RGBA", (W, H), (3, 3, 10, 0))
    dark_vig.putalpha(vig.point(lambda p: int(((p / 255.0) ** 1.95) * 160)))
    base.alpha_composite(dark_vig)

    _draw_emblem(base, emblem, pal)
    _render_3d_title(base, line1, line2, subtitle, pal)
    _draw_hud_and_pills(base, badge_top, chips, pal, rng)

    final = base.convert("RGB").resize((1280, 720), Image.Resampling.LANCZOS)
    final.save(filepath, "JPEG", quality=92, subsampling=0, optimize=True)


# ================= ЮРИДИЧЕСКИЕ PDF И ПРЕВЬЮ =================
def _make_doc_thumbnail(banner_path: str, thumb_path: str):
    src = Image.open(banner_path).convert("RGB")
    bg = Image.blend(src.resize((320, 320), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(14)), Image.new("RGB", (320, 320), (10, 7, 26)), 0.42)
    bh = int(src.height * (320 / src.width))
    bg.paste(src.resize((320, bh), Image.Resampling.LANCZOS), (0, (320 - bh) // 2))
    bg.save(thumb_path, "JPEG", quality=88, optimize=True)


def _generate_legal_pdf(pdf_path: str, banner_path: str, title: str, subtitle: str, sections: list, reg_fp: str, bold_fp: str):
    W, H, ML, MR, MT, MB = 1000, 1414, 68, 68, 64, 88
    CW = W - ML - MR
    f_sub = ImageFont.truetype(reg_fp, 16)
    f_sec = ImageFont.truetype(bold_fp, 22)
    f_body = ImageFont.truetype(reg_fp, 19)
    f_foot = ImageFont.truetype(reg_fp, 15)
    f_title = ImageFont.truetype(bold_fp, 28)
    pages = []

    def new_page(first=False):
        pg = Image.new("RGB", (W, H), (252, 251, 255))
        dr = ImageDraw.Draw(pg)
        if first:
            yc = 0
            if os.path.exists(banner_path):
                bi = Image.open(banner_path).convert("RGB")
                scaled_h = int(bi.height * (W / bi.width))
                bi_scaled = bi.resize((W, scaled_h), Image.Resampling.LANCZOS)
                # Sleek header crop preserving central emblem + 3D title
                crop_h = min(340, scaled_h)
                top_off = max(0, (scaled_h - crop_h) // 2)
                pg.paste(bi_scaled.crop((0, top_off, W, top_off + crop_h)), (0, 0))
                yc = crop_h
            dr.rectangle([0, yc, W, yc + 6], fill=(132, 48, 245))
            dr.text((ML, yc + 26), title, font=f_title, fill=(22, 14, 46))
            dr.text((ML, yc + 66), subtitle, font=f_sub, fill=(108, 112, 134))
            return pg, dr, yc + 104
        dr.rectangle([0, 0, W, 8], fill=(132, 48, 245))
        return pg, dr, MT

    page, draw, y = new_page(True)
    pages.append(page)
    for st, paras in sections:
        if y + 86 > H - MB:
            page, draw, y = new_page(False)
            pages.append(page)
        draw.text((ML, y), st, font=f_sec, fill=(84, 28, 178))
        y += 32
        draw.line([(ML, y), (W - MR, y)], fill=(226, 218, 246), width=2)
        y += 14
        for p in paras:
            ind = 16 if p.startswith("•") else 0
            for ln in _wrap_text(draw, p, f_body, CW - ind):
                if y + 27 > H - MB:
                    page, draw, y = new_page(False)
                    pages.append(page)
                draw.text((ML + ind, y), ln, font=f_body, fill=(30, 32, 44))
                y += 27
            y += 9
        y += 12

    for i, pg in enumerate(pages, 1):
        dr = ImageDraw.Draw(pg)
        dr.line([(ML, H - 64), (W - MR, H - 64)], fill=(226, 224, 238), width=1)
        dr.text((ML, H - 48), f"Bombych Store  •  Официальная оферта  •  Поддержка: {SUPPORT_USERNAME}", font=f_foot, fill=(120, 124, 142))
        lbl = f"Стр. {i} из {len(pages)}"
        dr.text((W - MR - dr.textlength(lbl, font=f_foot), H - 48), lbl, font=f_foot, fill=(120, 124, 142))

    pages[0].save(pdf_path, "PDF", resolution=120.0, save_all=(len(pages) > 1), append_images=pages[1:])


def prepare_legal_documents():
    os.makedirs(IMG_DIR, exist_ok=True)
    reg_f, bold_f = _resolve_doc_fonts()
    specs = [
        ("terms", "terms.jpg", "Пользовательское соглашение", "Bombych Store  •  Актуальная редакция", TERMS_SECTIONS, "terms_doc", "Пользовательское_соглашение_BombychStore"),
        ("privacy", "privacy.jpg", "Политика конфиденциальности", "Bombych Store  •  Актуальная редакция", PRIVACY_SECTIONS, "privacy_doc", "Политика_конфиденциальности_BombychStore"),
    ]
    DOC_META.clear()
    for key, bname, title, sub, secs, dbase, sbase in specs:
        bpath = os.path.join(IMG_DIR, bname)
        tpath = os.path.join(IMG_DIR, f"{key}_thumb.jpg")
        if os.path.exists(bpath):
            _make_doc_thumbnail(bpath, tpath)
        ext = ".pdf" if (reg_f and bold_f) else ".txt"
        dpath = os.path.join(IMG_DIR, f"{dbase}{ext}")
        if ext == ".pdf":
            try:
                _generate_legal_pdf(dpath, bpath, title, sub, secs, reg_f, bold_f)
            except Exception:
                ext = ".txt"
                dpath = os.path.join(IMG_DIR, f"{dbase}.txt")
        if ext == ".txt":
            with open(dpath, "w", encoding="utf-8") as f:
                f.write(f"{title}\n\n" + "\n\n".join(f"{s}\n" + "\n".join(ps) for s, ps in secs))
        ckey = f"doc:{key}"
        DOC_META[key] = {"disk_path": dpath, "thumb_path": tpath, "send_name": f"{sbase}{ext}", "cache_key": ckey}
        FILE_HASHES[ckey] = f"{_file_md5(dpath)}:{_file_md5(tpath) if os.path.exists(tpath) else ''}"


def prepare_all_banners(force_regenerate: bool = False):
    cleanup_old_files()
    os.makedirs(IMG_DIR, exist_ok=True)

    for _, _, _, img_name, spec, _, _ in CATEGORIES_DATA:
        dest = os.path.join(IMG_DIR, img_name)
        if force_regenerate or not os.path.exists(dest):
            generate_studio_banner(dest, spec)

    for img_name, spec in SERVICE_BANNERS:
        dest = os.path.join(IMG_DIR, img_name)
        if force_regenerate or not os.path.exists(dest):
            generate_studio_banner(dest, spec)

    FILE_HASHES.clear()
    for fn in os.listdir(IMG_DIR):
        if fn.endswith((".jpg", ".png")) and not fn.endswith("_thumb.jpg"):
            FILE_HASHES[fn] = _file_md5(os.path.join(IMG_DIR, fn))
    prepare_legal_documents()


# ================= БАЗА ДАННЫХ И КЭШ КАТАЛОГА =================
def _format_btn_price(short_btn: str, price: float) -> str:
    clean = short_btn.split("•")[0].strip()
    return f"{clean} • {price:.0f}₽"


def _parent_hub_back(cid: int) -> tuple[str, str]:
    if cid in FORTNITE_CAT_IDS:
        return ("⬅️ К Fortnite", "nav_fortnite")
    if cid in HUB_PC_CAT_IDS:
        return ("⬅️ ПК и Консоли", "nav_hub_pc")
    if cid in HUB_MOBILE_CAT_IDS:
        return ("⬅️ Мобильные", "nav_hub_mobile")
    if cid in HUB_SERVICES_CAT_IDS:
        return ("⬅️ Сервисы", "nav_hub_services")
    return ("⬅️ В каталог", "nav_catalog")


async def init_db_and_cache():
    global DB_CONN
    DB_CONN = await aiosqlite.connect(DB_PATH, timeout=15)
    await DB_CONN.execute("PRAGMA journal_mode=WAL")
    await DB_CONN.execute("PRAGMA synchronous=NORMAL")
    await DB_CONN.execute("PRAGMA busy_timeout=5000")

    async with DB_LOCK:
        await DB_CONN.execute(
            "CREATE TABLE IF NOT EXISTS users ("
            "user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT, "
            "balance REAL DEFAULT 0, joined_at TEXT, accepted_terms INTEGER DEFAULT 0, "
            "referrer_id INTEGER DEFAULT NULL, ref_earnings REAL DEFAULT 0)"
        )
        async with DB_CONN.execute("PRAGMA table_info(users)") as cur:
            ucols = {r[1] for r in await cur.fetchall()}
        if "accepted_terms" not in ucols:
            await DB_CONN.execute("ALTER TABLE users ADD COLUMN accepted_terms INTEGER DEFAULT 0")
        if "referrer_id" not in ucols:
            await DB_CONN.execute("ALTER TABLE users ADD COLUMN referrer_id INTEGER DEFAULT NULL")
        if "ref_earnings" not in ucols:
            await DB_CONN.execute("ALTER TABLE users ADD COLUMN ref_earnings REAL DEFAULT 0")
        await DB_CONN.execute("CREATE INDEX IF NOT EXISTS idx_users_referrer ON users(referrer_id)")

        await DB_CONN.execute("CREATE TABLE IF NOT EXISTS categories (id INTEGER PRIMARY KEY, short_name TEXT NOT NULL, full_title TEXT NOT NULL, image_name TEXT, description TEXT)")
        await DB_CONN.execute("CREATE TABLE IF NOT EXISTS products (id INTEGER PRIMARY KEY AUTOINCREMENT, category_id INTEGER, full_name TEXT NOT NULL, btn_label TEXT NOT NULL, old_price REAL NOT NULL, price REAL NOT NULL, image_name TEXT)")
        await DB_CONN.execute("CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, product_name TEXT, price REAL, pay_method TEXT, status TEXT DEFAULT 'pending', created_at TEXT, ref_paid INTEGER DEFAULT 0)")
        async with DB_CONN.execute("PRAGMA table_info(orders)") as cur:
            ocols = {r[1] for r in await cur.fetchall()}
        if "ref_paid" not in ocols:
            await DB_CONN.execute("ALTER TABLE orders ADD COLUMN ref_paid INTEGER DEFAULT 0")

        await DB_CONN.execute("CREATE TABLE IF NOT EXISTS media_cache_v2 (image_name TEXT PRIMARY KEY, file_id TEXT NOT NULL, file_hash TEXT NOT NULL)")
        await DB_CONN.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")

        async with DB_CONN.execute("SELECT COUNT(*) FROM categories") as cur:
            cat_count = (await cur.fetchone())[0]
        async with DB_CONN.execute("SELECT value FROM settings WHERE key = 'catalog_ver'") as cur:
            ver_row = await cur.fetchone()
        cur_ver = ver_row[0] if ver_row else None

        if cat_count == 0:
            for cid, sn, ft, cimg, _, cd, items in CATEGORIES_DATA:
                await DB_CONN.execute("INSERT INTO categories (id, short_name, full_title, image_name, description) VALUES (?, ?, ?, ?, ?)", (cid, sn, ft, cimg, cd))
                for fn, sb, op, np in items:
                    lbl = _format_btn_price(sb, np)
                    await DB_CONN.execute("INSERT INTO products (category_id, full_name, btn_label, old_price, price, image_name) VALUES (?, ?, ?, ?, ?, ?)", (cid, fn, lbl, op, np, cimg))
        elif cur_ver != CATALOG_SCHEMA_VERSION:
            for cid, sn, ft, cimg, _, cd, items in CATEGORIES_DATA:
                await DB_CONN.execute(
                    "INSERT INTO categories (id, short_name, full_title, image_name, description) VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(id) DO UPDATE SET short_name=excluded.short_name, full_title=excluded.full_title, image_name=excluded.image_name, description=excluded.description",
                    (cid, sn, ft, cimg, cd),
                )
                await DB_CONN.execute("UPDATE products SET image_name = ? WHERE category_id = ?", (cimg, cid))
                # Sync seeded items while preserving any custom admin-added items
                async with DB_CONN.execute("SELECT id FROM products WHERE category_id = ? ORDER BY id", (cid,)) as cur:
                    existing_ids = [r[0] for r in await cur.fetchall()]
                if len(existing_ids) == len(items):
                    for pid_row, (fn, sb, op, np) in zip(existing_ids, items):
                        await DB_CONN.execute(
                            "UPDATE products SET full_name = ?, btn_label = ?, old_price = ?, price = ?, image_name = ? WHERE id = ?",
                            (fn, _format_btn_price(sb, np), op, np, cimg, pid_row),
                        )

        await DB_CONN.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('catalog_ver', ?)", (CATALOG_SCHEMA_VERSION,))
        await DB_CONN.commit()

        PHOTO_CACHE.clear()
        DOC_CACHE.clear()
        async with DB_CONN.execute("SELECT image_name, file_id, file_hash FROM media_cache_v2") as cur:
            for k, fid, fh in await cur.fetchall():
                if FILE_HASHES.get(k) == fh:
                    (DOC_CACHE if k.startswith("doc:") else PHOTO_CACHE)[k] = fid

        KNOWN_USERS.clear()
        ACCEPTED_USERS.clear()
        async with DB_CONN.execute("SELECT user_id, COALESCE(accepted_terms, 0) FROM users") as cur:
            for uid, acc in await cur.fetchall():
                KNOWN_USERS.add(uid)
                if acc == 1:
                    ACCEPTED_USERS.add(uid)

    await reload_catalog_cache()


async def reload_catalog_cache():
    global RAM_CATALOG_KB, RAM_ALL_CATS_KB, RAM_HUB_PC_KB, RAM_HUB_MOBILE_KB, RAM_HUB_SERVICES_KB, RAM_FORTNITE_KB
    RAM_CATS.clear()
    RAM_CAT_ORDER.clear()
    RAM_PRODS.clear()
    RAM_CAT_KBS.clear()
    RAM_CAT_CAPTIONS.clear()

    async with DB_LOCK:
        async with DB_CONN.execute("SELECT id, short_name, full_title, image_name, description FROM categories ORDER BY id") as cur:
            cats = await cur.fetchall()
        async with DB_CONN.execute("SELECT id, category_id, full_name, btn_label, old_price, price, image_name FROM products ORDER BY id") as cur:
            prods = await cur.fetchall()

    for cid, sn, ft, cimg, cd in cats:
        RAM_CAT_ORDER.append(cid)
        RAM_CATS[cid] = {"id": cid, "short_name": sn, "full_title": ft, "image_name": cimg, "description": cd}

    # 1. Главная витрина каталога (сгруппированная по разделам + хиты)
    RAM_CATALOG_KB = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎮 Игры ПК и Консоли", callback_data="nav_hub_pc")],
        [InlineKeyboardButton(text="📱 Мобильные игры", callback_data="nav_hub_mobile")],
        [InlineKeyboardButton(text="💻 Подписки, ИИ и Банки", callback_data="nav_hub_services")],
        [
            InlineKeyboardButton(text="💎 Fortnite", callback_data="nav_fortnite"),
            InlineKeyboardButton(text="⭐ Brawl Stars", callback_data="cat_5"),
        ],
        [
            InlineKeyboardButton(text="✈️ Telegram", callback_data="cat_14"),
            InlineKeyboardButton(text="💠 Steam", callback_data="cat_15"),
        ],
        [InlineKeyboardButton(text="📋 Все категории списком", callback_data="nav_catalog_all")],
        [InlineKeyboardButton(text="🏠 Главное меню", callback_data="nav_home")],
    ])

    # 2. Полный список всех категорий (для быстрого обзора)
    all_b = InlineKeyboardBuilder()
    all_b.button(text="🎮 Fortnite (3 раздела)", callback_data="nav_fortnite")
    for cid in RAM_CAT_ORDER:
        if cid not in FORTNITE_CAT_IDS:
            all_b.button(text=RAM_CATS[cid]["short_name"], callback_data=f"cat_{cid}")
    all_b.adjust(2)
    all_b.row(
        InlineKeyboardButton(text="⬅️ По разделам", callback_data="nav_catalog"),
        InlineKeyboardButton(text="🏠 Меню", callback_data="nav_home"),
    )
    RAM_ALL_CATS_KB = all_b.as_markup()

    # 3. Хаб: ПК и Консоли
    pc_b = InlineKeyboardBuilder()
    pc_b.button(text="🎮 Fortnite (ВБ / Подарки / Отряд)", callback_data="nav_fortnite")
    for cid in HUB_PC_CAT_IDS:
        if cid in RAM_CATS:
            pc_b.button(text=RAM_CATS[cid]["short_name"], callback_data=f"cat_{cid}")
    pc_b.adjust(1, 2, 2)
    pc_b.row(
        InlineKeyboardButton(text="⬅️ В каталог", callback_data="nav_catalog"),
        InlineKeyboardButton(text="🏠 Меню", callback_data="nav_home"),
    )
    RAM_HUB_PC_KB = pc_b.as_markup()

    # 4. Хаб: Мобильные игры
    mob_b = InlineKeyboardBuilder()
    for cid in HUB_MOBILE_CAT_IDS:
        if cid in RAM_CATS:
            mob_b.button(text=RAM_CATS[cid]["short_name"], callback_data=f"cat_{cid}")
    mob_b.adjust(2)
    mob_b.row(
        InlineKeyboardButton(text="⬅️ В каталог", callback_data="nav_catalog"),
        InlineKeyboardButton(text="🏠 Меню", callback_data="nav_home"),
    )
    RAM_HUB_MOBILE_KB = mob_b.as_markup()

    # 5. Хаб: Подписки и сервисы
    srv_b = InlineKeyboardBuilder()
    for cid in HUB_SERVICES_CAT_IDS:
        if cid in RAM_CATS:
            srv_b.button(text=RAM_CATS[cid]["short_name"], callback_data=f"cat_{cid}")
    srv_b.adjust(2, 2, 1)
    srv_b.row(
        InlineKeyboardButton(text="⬅️ В каталог", callback_data="nav_catalog"),
        InlineKeyboardButton(text="🏠 Меню", callback_data="nav_home"),
    )
    RAM_HUB_SERVICES_KB = srv_b.as_markup()

    # 6. Подхаб: Fortnite
    fn_b = InlineKeyboardBuilder()
    for cid in FORTNITE_CAT_IDS:
        if cid in RAM_CATS:
            fn_b.button(text=RAM_CATS[cid]["short_name"], callback_data=f"cat_{cid}")
    fn_b.adjust(2, 1)
    fn_b.row(InlineKeyboardButton(text="🔗 Инструкция по привязке Xbox", callback_data="nav_xbox"))
    fn_b.row(
        InlineKeyboardButton(text="⬅️ ПК и Консоли", callback_data="nav_hub_pc"),
        InlineKeyboardButton(text="🏠 Меню", callback_data="nav_home"),
    )
    RAM_FORTNITE_KB = fn_b.as_markup()

    # 7. Экраны отдельных категорий и позиций
    by_cat: dict[int, list] = {cid: [] for cid in RAM_CAT_ORDER}
    for pid, cid, fn, bl, op, pr, pi in prods:
        p = {"id": pid, "category_id": cid, "full_name": fn, "btn_label": bl, "old_price": op, "price": pr, "image_name": pi}
        RAM_PRODS[pid] = p
        by_cat.setdefault(cid, []).append(p)

    for cid, cat in RAM_CATS.items():
        pb, lines = InlineKeyboardBuilder(), []
        for p in by_cat.get(cid, []):
            pb.button(text=p["btn_label"], callback_data=f"prod_{p['id']}")
            if p["old_price"] > p["price"]:
                lines.append(f"▫️ <b>{html.escape(p['full_name'])}</b> — <s>{p['old_price']:.0f}₽</s> <b><code>{p['price']:.0f} ₽</code></b>")
            else:
                lines.append(f"▫️ <b>{html.escape(p['full_name'])}</b> — <b><code>{p['price']:.0f} ₽</code></b>")
        pb.adjust(2)
        if cid in (1, 3):
            pb.row(InlineKeyboardButton(text="🔗 Инструкция по привязке Xbox", callback_data="nav_xbox"))
        back_lbl, back_cb = _parent_hub_back(cid)
        pb.row(
            InlineKeyboardButton(text=back_lbl, callback_data=back_cb),
            InlineKeyboardButton(text="🏠 Меню", callback_data="nav_home"),
        )
        RAM_CAT_KBS[cid] = pb.as_markup()
        RAM_CAT_CAPTIONS[cid] = (
            f"<b>{cat['full_title']}</b>\n\n"
            f"{cat['description']}\n\n"
            f"<blockquote>" + "\n".join(lines) + "</blockquote>\n"
            f"👇 <b>Выберите нужную позицию:</b>"
        )


async def _save_file_id_bg(k: str, fid: str):
    try:
        async with DB_LOCK:
            await DB_CONN.execute("INSERT OR REPLACE INTO media_cache_v2 (image_name, file_id, file_hash) VALUES (?, ?, ?)", (k, fid, FILE_HASHES.get(k, "")))
            await DB_CONN.commit()
    except Exception:
        pass


def _clean_username(u: str | None) -> str:
    u = (u or "").strip().lstrip("@")
    return u if (u and u.lower() not in ("клиент", "none", "без_ника") and re.fullmatch(r"[A-Za-z0-9_]{3,64}", u)) else ""


async def register_user(user, force_update: bool = False, referrer_id: int | None = None):
    uname, fname = user.username or "", user.first_name or "Гость"
    if user.id in KNOWN_USERS and not force_update:
        return
    is_new = user.id not in KNOWN_USERS
    valid_ref = referrer_id if (is_new and referrer_id and referrer_id != user.id and referrer_id in KNOWN_USERS) else None
    KNOWN_USERS.add(user.id)
    try:
        async with DB_LOCK:
            if is_new:
                await DB_CONN.execute(
                    "INSERT OR IGNORE INTO users (user_id, username, first_name, joined_at, accepted_terms, referrer_id) VALUES (?, ?, ?, ?, 0, ?)",
                    (user.id, uname, fname, datetime.now().strftime("%d.%m.%Y"), valid_ref),
                )
            await DB_CONN.execute("UPDATE users SET username = ?, first_name = ? WHERE user_id = ?", (uname, fname, user.id))
            await DB_CONN.commit()
    except Exception:
        if is_new:
            KNOWN_USERS.discard(user.id)


async def set_user_accepted(user, accepted: bool):
    val = 1 if accepted else 0
    async with DB_LOCK:
        await DB_CONN.execute(
            "INSERT INTO users (user_id, username, first_name, joined_at, accepted_terms) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, first_name=excluded.first_name, accepted_terms=excluded.accepted_terms",
            (user.id, user.username or "", user.first_name or "Гость", datetime.now().strftime("%d.%m.%Y"), val),
        )
        await DB_CONN.commit()
    KNOWN_USERS.add(user.id)
    (ACCEPTED_USERS.add if accepted else ACCEPTED_USERS.discard)(user.id)


# ================= ОТРИСОВКА ЭКРАНОВ =================
def _is_duplicate_click(uid: int, data: str | None) -> bool:
    if not data:
        return False
    now = time.monotonic()
    key = (uid, data)
    if now - LAST_CLICK.get(key, 0.0) < 0.35:
        return True
    LAST_CLICK[key] = now
    return False


async def _safe_delete(msg: Message | None):
    if msg:
        try:
            await msg.delete(request_timeout=5)
        except Exception:
            pass


async def _quick_answer(call: CallbackQuery, text: str | None = None, show_alert: bool = False):
    try:
        await call.answer(text=text, show_alert=show_alert, request_timeout=5)
    except Exception:
        pass


async def _send_fresh_photo(msg: Message, image_name: str, caption: str, kb: InlineKeyboardMarkup | None):
    fid = PHOTO_CACHE.get(image_name)
    sent = await msg.answer_photo(photo=fid or FSInputFile(os.path.join(IMG_DIR, image_name)), caption=caption, reply_markup=kb, request_timeout=REQ_TIMEOUT)
    LAST_SCREEN_TAG[(sent.chat.id, sent.message_id)] = f"photo:{image_name}"
    if not fid and sent.photo:
        PHOTO_CACHE[image_name] = sent.photo[-1].file_id
        asyncio.create_task(_save_file_id_bg(image_name, sent.photo[-1].file_id))
    return sent


async def _send_fresh_doc(msg: Message, doc_key: str, caption: str, kb: InlineKeyboardMarkup | None):
    meta = DOC_META[doc_key]
    ckey = meta["cache_key"]
    fid = DOC_CACHE.get(ckey)
    if fid:
        sent = await msg.answer_document(document=fid, caption=caption, reply_markup=kb, request_timeout=REQ_TIMEOUT)
    else:
        thumb = FSInputFile(meta["thumb_path"]) if os.path.exists(meta["thumb_path"]) else None
        sent = await msg.answer_document(document=FSInputFile(meta["disk_path"], filename=meta["send_name"]), thumbnail=thumb, caption=caption, reply_markup=kb, request_timeout=REQ_TIMEOUT)
    LAST_SCREEN_TAG[(sent.chat.id, sent.message_id)] = ckey
    if not fid and sent.document:
        DOC_CACHE[ckey] = sent.document.file_id
        asyncio.create_task(_save_file_id_bg(ckey, sent.document.file_id))
    return sent


async def show_doc_screen(target: Message | CallbackQuery, doc_key: str, caption: str, kb: InlineKeyboardMarkup):
    meta = DOC_META[doc_key]
    ckey = meta["cache_key"]
    if isinstance(target, CallbackQuery):
        asyncio.create_task(_quick_answer(target))
        msg = target.message
        if not msg:
            return
        if LAST_SCREEN_TAG.get((msg.chat.id, msg.message_id)) == ckey and msg.document:
            try:
                await msg.edit_caption(caption=caption, reply_markup=kb, request_timeout=REQ_TIMEOUT)
                return
            except Exception:
                pass
        if msg.document:
            fid = DOC_CACHE.get(ckey)
            media = InputMediaDocument(media=fid, caption=caption, parse_mode=ParseMode.HTML) if fid else InputMediaDocument(media=FSInputFile(meta["disk_path"], filename=meta["send_name"]), thumbnail=FSInputFile(meta["thumb_path"]) if os.path.exists(meta["thumb_path"]) else None, caption=caption, parse_mode=ParseMode.HTML)
            try:
                ed = await msg.edit_media(media=media, reply_markup=kb, request_timeout=REQ_TIMEOUT)
                LAST_SCREEN_TAG[(msg.chat.id, msg.message_id)] = ckey
                if not fid and ed and ed.document:
                    DOC_CACHE[ckey] = ed.document.file_id
                    asyncio.create_task(_save_file_id_bg(ckey, ed.document.file_id))
                return
            except Exception:
                pass
        LAST_SCREEN_TAG.pop((msg.chat.id, msg.message_id), None)
        await _send_fresh_doc(msg, doc_key, caption, kb)
        asyncio.create_task(_safe_delete(msg))
    else:
        await _send_fresh_doc(target, doc_key, caption, kb)


async def show_screen(target: Message | CallbackQuery, image_name: str, caption: str, kb: InlineKeyboardMarkup, answer_cb: bool = True):
    tag = f"photo:{image_name}"
    if isinstance(target, CallbackQuery):
        if answer_cb:
            asyncio.create_task(_quick_answer(target))
        msg = target.message
        if not msg:
            return
        if msg.photo and LAST_SCREEN_TAG.get((msg.chat.id, msg.message_id)) == tag:
            try:
                await msg.edit_caption(caption=caption, reply_markup=kb, request_timeout=REQ_TIMEOUT)
                return
            except TelegramBadRequest as e:
                if "not modified" in str(e).lower():
                    return
            except Exception:
                pass
        if msg.photo:
            fid = PHOTO_CACHE.get(image_name)
            try:
                ed = await msg.edit_media(media=InputMediaPhoto(media=fid or FSInputFile(os.path.join(IMG_DIR, image_name)), caption=caption, parse_mode=ParseMode.HTML), reply_markup=kb, request_timeout=REQ_TIMEOUT)
                LAST_SCREEN_TAG[(msg.chat.id, msg.message_id)] = tag
                if not fid and ed and ed.photo:
                    PHOTO_CACHE[image_name] = ed.photo[-1].file_id
                    asyncio.create_task(_save_file_id_bg(image_name, ed.photo[-1].file_id))
                return
            except TelegramBadRequest as e:
                if "not modified" in str(e).lower():
                    return
            except Exception:
                pass
        LAST_SCREEN_TAG.pop((msg.chat.id, msg.message_id), None)
        await _send_fresh_photo(msg, image_name, caption, kb)
        asyncio.create_task(_safe_delete(msg))
    else:
        await _send_fresh_photo(target, image_name, caption, kb)


async def show_dynamic_photo(call: CallbackQuery, fid: str | None, fallback: str, caption: str, kb: InlineKeyboardMarkup):
    if not fid:
        return await show_screen(call, fallback, caption, kb)
    asyncio.create_task(_quick_answer(call))
    msg = call.message
    if not msg:
        return
    LAST_SCREEN_TAG.pop((msg.chat.id, msg.message_id), None)
    if msg.photo:
        try:
            await msg.edit_media(media=InputMediaPhoto(media=fid, caption=caption, parse_mode=ParseMode.HTML), reply_markup=kb, request_timeout=REQ_TIMEOUT)
            return
        except Exception:
            pass
    try:
        await msg.answer_photo(photo=fid, caption=caption, reply_markup=kb, request_timeout=REQ_TIMEOUT)
    except Exception:
        await _send_fresh_photo(msg, fallback, caption, kb)
    asyncio.create_task(_safe_delete(msg))


# ================= КЛАВИАТУРЫ И ТЕКСТЫ =================
def reply_main_kb(uid: int) -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text="🛍 Каталог"), KeyboardButton(text="👤 Профиль")],
        [KeyboardButton(text="💎 Рефералка"), KeyboardButton(text="ℹ️ О магазине")],
        [KeyboardButton(text="💬 Поддержка")],
    ]
    if uid == ADMIN_ID:
        rows[-1].append(KeyboardButton(text="⚙️ Админка"))
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, input_field_placeholder="Навигация Bombych Store...")


def inline_home_kb(uid: int) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="🛍 Открыть каталог товаров", callback_data="nav_catalog")],
        [
            InlineKeyboardButton(text="🎮 ПК и Консоли", callback_data="nav_hub_pc"),
            InlineKeyboardButton(text="📱 Мобильные игры", callback_data="nav_hub_mobile"),
        ],
        [
            InlineKeyboardButton(text="💻 Подписки и сервисы", callback_data="nav_hub_services"),
            InlineKeyboardButton(text=f"💎 Рефералка {REF_PERCENT}%", callback_data="nav_ref"),
        ],
        [
            InlineKeyboardButton(text="👤 Личный кабинет", callback_data="nav_profile"),
            InlineKeyboardButton(text="💬 Поддержка", callback_data="nav_support"),
        ],
        [InlineKeyboardButton(text="ℹ️ О магазине, гарантии и правила", callback_data="nav_info")],
    ]
    if uid == ADMIN_ID:
        rows.append([InlineKeyboardButton(text="⚙️ Панель управления", callback_data="nav_admin")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


HOME_KB_USER, HOME_KB_ADMIN = inline_home_kb(0), inline_home_kb(ADMIN_ID)

GATE_KB = InlineKeyboardMarkup(inline_keyboard=[
    [InlineKeyboardButton(text="✅ Принимаю условия — Войти в магазин", callback_data="legal_accept")],
    [
        InlineKeyboardButton(text="📄 Соглашение", callback_data="gate_terms"),
        InlineKeyboardButton(text="🔒 Конфиденциальность", callback_data="gate_privacy"),
    ],
    [InlineKeyboardButton(text="❌ Отказаться и выйти", callback_data="legal_decline")],
])

GATE_DOC_KB = InlineKeyboardMarkup(inline_keyboard=[
    [InlineKeyboardButton(text="✅ Принимаю условия", callback_data="legal_accept")],
    [
        InlineKeyboardButton(text="📄 Соглашение", callback_data="gate_terms"),
        InlineKeyboardButton(text="🔒 Политика", callback_data="gate_privacy"),
    ],
    [
        InlineKeyboardButton(text="⬅️ Назад", callback_data="gate_back"),
        InlineKeyboardButton(text="❌ Выйти", callback_data="legal_decline"),
    ],
])

INFO_KB = InlineKeyboardMarkup(inline_keyboard=[
    [
        InlineKeyboardButton(text="📕 Правила магазина", callback_data="nav_rules"),
        InlineKeyboardButton(text="🔗 Привязка Xbox", callback_data="nav_xbox"),
    ],
    [
        InlineKeyboardButton(text="📄 Соглашение (PDF)", callback_data="nav_terms"),
        InlineKeyboardButton(text="🔒 Политика (PDF)", callback_data="nav_privacy"),
    ],
    [
        InlineKeyboardButton(text="💬 Поддержка", callback_data="nav_support"),
        InlineKeyboardButton(text="🛍 Каталог", callback_data="nav_catalog"),
    ],
    [InlineKeyboardButton(text="🏠 Главное меню", callback_data="nav_home")],
])

RULES_KB = InlineKeyboardMarkup(inline_keyboard=[
    [
        InlineKeyboardButton(text="📄 Соглашение", callback_data="nav_terms"),
        InlineKeyboardButton(text="🔒 Политика", callback_data="nav_privacy"),
    ],
    [
        InlineKeyboardButton(text="⬅️ О магазине", callback_data="nav_info"),
        InlineKeyboardButton(text="🏠 Меню", callback_data="nav_home"),
    ],
])

LEGAL_KB = InlineKeyboardMarkup(inline_keyboard=[
    [
        InlineKeyboardButton(text="📄 Соглашение", callback_data="nav_terms"),
        InlineKeyboardButton(text="🔒 Политика", callback_data="nav_privacy"),
    ],
    [
        InlineKeyboardButton(text="⬅️ О магазине", callback_data="nav_info"),
        InlineKeyboardButton(text="🏠 Главное меню", callback_data="nav_home"),
    ],
])

SUPPORT_KB = InlineKeyboardMarkup(inline_keyboard=[
    [InlineKeyboardButton(text=f"💬 Написать оператору ({SUPPORT_USERNAME})", url=SUPPORT_LINK)],
    [
        InlineKeyboardButton(text="🛍 Каталог", callback_data="nav_catalog"),
        InlineKeyboardButton(text="🏠 Главное меню", callback_data="nav_home"),
    ],
])

BACK_XBOX_KB = InlineKeyboardMarkup(inline_keyboard=[
    [
        InlineKeyboardButton(text="🎮 Перейти в Fortnite", callback_data="nav_fortnite"),
        InlineKeyboardButton(text="🏠 Меню", callback_data="nav_home"),
    ],
])

SAFE_SUPPORT_USER = html.escape(SUPPORT_USERNAME)

GATE_TEXT = (
    "💜 <b>Добро пожаловать в Bombych Store</b>\n\n"
    "<blockquote>Перед началом работы подтвердите согласие с <b>Пользовательским соглашением</b> "
    "и <b>Политикой конфиденциальности</b> нашего магазина.</blockquote>\n\n"
    "👇 Ознакомьтесь с документами ниже или нажмите <b>«Принимаю условия»</b>:"
)

TERMS_DOC_CAPTION = (
    "📄 <b>Пользовательское соглашение • Bombych Store</b>\n\n"
    "<blockquote>Условия оформления, оплаты и выдачи цифровых товаров (05:00–22:00 МСК), "
    "правила возврата и гарантии сторон.</blockquote>\n\n"
    "👆 <b>Нажмите на PDF-файл выше, чтобы открыть полный документ.</b>"
)

PRIVACY_DOC_CAPTION = (
    "🔒 <b>Политика конфиденциальности • Bombych Store</b>\n\n"
    "<blockquote>Порядок защиты персональных данных, однократное использование игровых реквизитов "
    "и гарантия нераспространения третьим лицам.</blockquote>\n\n"
    "👆 <b>Нажмите на PDF-файл выше, чтобы открыть полный документ.</b>"
)

HOME_TEXT = (
    "💜 <b>Bombych Store — Магазин игрового доната и подписок</b>\n\n"
    "<blockquote>⚡ <b>Выгодные цены:</b> скидки до <b>25%</b> на игры, валюту и зарубежные сервисы\n"
    "🛡 <b>Безопасность:</b> 100% официальное пополнение с гарантией выдачи\n"
    f"💎 <b>Партнёрка:</b> получайте <b>{REF_PERCENT}%</b> на баланс с покупок друзей</blockquote>\n\n"
    "🕒 <b>Выдача заказов:</b> <code>05:00 – 22:00 (МСК)</code>  •  Приём <b>24/7</b>\n"
    "👇 <b>Выберите нужный раздел:</b>"
)

CATALOG_TEXT = (
    "🛍 <b>Каталог товаров • Bombych Store</b>\n\n"
    "<blockquote>🎮 <b>ПК и Консоли</b> — Fortnite, GTA VI, Steam, PUBG, Вирты\n"
    "📱 <b>Мобильные игры</b> — Brawl Stars, Clash, Roblox, Genshin, Standoff 2, Free Fire\n"
    "💻 <b>Сервисы и Банки</b> — Telegram, Discord Nitro, ChatGPT, Spotify, ExitLag</blockquote>\n\n"
    "👇 <b>Выберите направление или популярный раздел:</b>"
)

ALL_CATS_TEXT = (
    "📋 <b>Все категории магазина • Bombych Store</b>\n\n"
    "<blockquote>Полный перечень всех 19 игровых и цифровых разделов магазина.</blockquote>\n\n"
    "👇 <b>Нажмите на нужную категорию:</b>"
)

HUB_PC_TEXT = (
    "🎮 <b>Игры для ПК и Консолей • Bombych Store</b>\n\n"
    "<blockquote>Пополнение баланса Steam, лицензионные издания GTA VI, G-Coin для PUBG, "
    "вирты на RP-серверы и полный каталог Fortnite.</blockquote>\n\n"
    "👇 <b>Выберите игру:</b>"
)

HUB_MOBILE_TEXT = (
    "📱 <b>Мобильные игры • Bombych Store</b>\n\n"
    "<blockquote>Моментальное зачисление валюты и пропусков по вашему UID, игровому ID или Supercell ID "
    "без риска для аккаунта.</blockquote>\n\n"
    "👇 <b>Выберите мобильную игру:</b>"
)

HUB_SERVICES_TEXT = (
    "💻 <b>Подписки, ИИ и Банки • Bombych Store</b>\n\n"
    "<blockquote>Telegram Premium и Stars по @username, Discord Nitro, ChatGPT Plus, Spotify, "
    "ключи ExitLag и зарубежные платёжные кабинеты.</blockquote>\n\n"
    "👇 <b>Выберите нужный сервис:</b>"
)

FORTNITE_TEXT = (
    "🎮 <b>Fortnite • Bombych Store</b>\n\n"
    "<blockquote>💎 <b>В-Баксы</b> — официальное пополнение на ваш аккаунт\n"
    "🎁 <b>Подарки FN</b> — любые скины, кирки и эмоции из магазина\n"
    "📦 <b>Наборы и Отряд</b> — подписка Fortnite Crew, БП и стартер-паки</blockquote>\n\n"
    "👇 <b>Выберите категорию Fortnite:</b>"
)

INFO_TEXT = (
    "ℹ️ <b>О магазине и гарантиях • Bombych Store</b>\n\n"
    "🕒 <b>График выдачи заказов:</b> <code>05:00 – 22:00 (МСК)</code>\n"
    "⚡ <b>Приём заявок в боте:</b> <code>круглосуточно (24/7)</code>\n\n"
    "<blockquote>🛡 <b>100% безопасность аккаунта:</b> все пополнения выполняются официальными методами. "
    "Временные данные доступа используются однократно только для зачисления товара и удаляются сразу после выдачи.</blockquote>\n\n"
    "👇 <b>Полезные инструкции и официальные документы:</b>"
)

RULES_TEXT = (
    "📕 <b>Правила сервиса • Bombych Store</b>\n\n"
    "<blockquote><b>1. Взаимное уважение</b> — вежливое общение со службой поддержки ускоряет решение любого вопроса.\n\n"
    "<b>2. Проверка реквизитов</b> — внимательно указывайте свой игровой ID, UID, @username и точную сумму перевода.\n\n"
    "<b>3. Подлинность чеков</b> — отправляйте только реальные скриншоты оплаты; попытки обмана ведут к блокировке.\n\n"
    "<b>4. 100% гарантия</b> — каждый оплаченный заказ гарантированно выполняется либо оформляется полный возврат.</blockquote>"
)

SUPPORT_TEXT = (
    "💬 <b>Служба поддержки • Bombych Store</b>\n\n"
    "<blockquote>Поможем подобрать товар, подскажем по привязке аккаунта, проверим статус оплаты "
    "и ответим на любые вопросы по сотрудничеству.</blockquote>\n\n"
    f"👤 <b>Оператор поддержки:</b> {SAFE_SUPPORT_USER}\n"
    "🕒 <b>Время ответа:</b> <code>05:00 – 22:00 (МСК)</code>\n\n"
    "👇 <b>Нажмите кнопку ниже, чтобы открыть диалог:</b>"
)

XBOX_TEXT = (
    "🔗 <b>Привязка аккаунта Xbox к Epic Games</b>\n\n"
    "<blockquote><b>Шаг 1.</b> Создайте профиль Microsoft (укажите регион <b>Россия</b> и возраст <b>18+</b>):\n"
    "🌐 <a href='https://www.microsoft.com/ru-ru'>microsoft.com/ru-ru</a>\n\n"
    "<b>Шаг 2.</b> Авторизуйтесь в Epic Games, откройте <b>Учётная запись → Соединения → Xbox</b> и нажмите <b>Подключить</b>:\n"
    "🌐 <a href='https://www.epicgames.com/account/connections'>epicgames.com/account/connections</a>\n\n"
    "<b>Шаг 3.</b> Готово! Теперь вы можете заказывать В-Баксы и наборы Fortnite.</blockquote>"
)


def _build_invoice_caption(oid: int, prod_name: str, price: float, method: str) -> str:
    header = (
        f"🧾 <b>Счёт на оплату • Заказ #{oid}</b>\n\n"
        f"💎 <b>Товар:</b> {html.escape(prod_name)}\n"
        f"💰 <b>Сумма к оплате:</b> <b><code>{price:.0f}</code> ₽</b>\n\n"
    )
    if method == "da":
        body = (
            "🧡 <b>Способ оплаты: DonationAlerts</b>\n"
            "<blockquote>1. Нажмите <b>«🧡 Перейти к оплате»</b> ниже.\n"
            f"2. Введите точную сумму: <code>{price:.0f}</code> ₽\n"
            f"3. В комментарии к донату укажите: <code>Заказ #{oid}</code>\n"
            "4. После оплаты нажмите <b>«📸 Отправить чек»</b>.</blockquote>"
        )
    else:
        body = (
            "💎 <b>Способ оплаты: Криптовалюта (TON / USDT)</b>\n"
            "<blockquote>🌐 <b>Сеть:</b> TON (The Open Network)\n"
            f"👛 <b>Кошелёк:</b> <code>{TON_WALLET}</code>\n"
            f"💵 <b>Эквивалент:</b> <code>{price:.0f}</code> ₽ по текущему курсу</blockquote>\n\n"
            "📌 Нажмите на адрес кошелька выше, чтобы скопировать его в 1 касание.\n"
            "После перевода нажмите <b>«📸 Отправить чек»</b>."
        )
    return header + body


def _build_invoice_kb(oid: int, pid: int, cid: int, method: str) -> InlineKeyboardMarkup:
    rows = []
    if method == "da":
        rows.append([InlineKeyboardButton(text="🧡 Перейти к оплате (DonationAlerts)", url=DONATIONALERTS_URL)])
    rows.append([InlineKeyboardButton(text="📸 Я оплатил — Отправить чек", callback_data=f"sendcheck_{oid}_{pid}_{method}")])
    rows.append([
        InlineKeyboardButton(text="⬅️ Способ оплаты", callback_data=f"prod_{pid}"),
        InlineKeyboardButton(text="❌ Отмена", callback_data=f"cat_{cid}"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ================= MIDDLEWARE (СОГЛАСИЕ + АНТИ-ДАБЛКЛИК) =================
class TermsGateMiddleware(BaseMiddleware):
    async def __call__(self, handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]], event: TelegramObject, data: Dict[str, Any]) -> Any:
        user = getattr(event, "from_user", None)
        if not user:
            return await handler(event, data)
        if isinstance(event, CallbackQuery) and _is_duplicate_click(user.id, event.data):
            await _quick_answer(event)
            return None
        if user.id in ACCEPTED_USERS:
            return await handler(event, data)
        if isinstance(event, Message):
            t = (event.text or "").strip()
            if t.startswith("/start") or (user.id == ADMIN_ID and t.startswith("/reset_terms")):
                return await handler(event, data)
            await _send_fresh_photo(event, "main.jpg", GATE_TEXT, GATE_KB)
            return None
        if isinstance(event, CallbackQuery):
            if (event.data or "") in {"legal_accept", "legal_decline", "gate_terms", "gate_privacy", "gate_back"}:
                return await handler(event, data)
            await _quick_answer(event, "Сначала подтвердите согласие с условиями магазина.", show_alert=True)
            await show_screen(event, "main.jpg", GATE_TEXT, GATE_KB, answer_cb=False)
            return None
        return await handler(event, data)


router.message.middleware(TermsGateMiddleware())
router.callback_query.middleware(TermsGateMiddleware())


# ================= СОГЛАСИЕ И НАВИГАЦИЯ =================
@router.callback_query(F.data == "gate_terms")
async def cb_gate_terms(call: CallbackQuery):
    await show_doc_screen(call, "terms", TERMS_DOC_CAPTION, GATE_DOC_KB)


@router.callback_query(F.data == "gate_privacy")
async def cb_gate_privacy(call: CallbackQuery):
    await show_doc_screen(call, "privacy", PRIVACY_DOC_CAPTION, GATE_DOC_KB)


@router.callback_query(F.data == "gate_back")
async def cb_gate_back(call: CallbackQuery):
    await show_screen(call, "main.jpg", GATE_TEXT, GATE_KB)


@router.callback_query(F.data == "legal_accept")
async def cb_legal_accept(call: CallbackQuery, state: FSMContext):
    asyncio.create_task(_quick_answer(call, "✅ Условия приняты!"))
    await state.clear()
    await set_user_accepted(call.from_user, True)
    msg = call.message
    if msg:
        LAST_SCREEN_TAG.pop((msg.chat.id, msg.message_id), None)
        await msg.answer("💜 <b>Добро пожаловать в Bombych Store!</b> Быстрое меню закреплено внизу 👇", reply_markup=reply_main_kb(call.from_user.id), request_timeout=REQ_TIMEOUT)
        await _send_fresh_photo(msg, "main.jpg", HOME_TEXT, HOME_KB_ADMIN if call.from_user.id == ADMIN_ID else HOME_KB_USER)
        asyncio.create_task(_safe_delete(msg))


@router.callback_query(F.data == "legal_decline")
async def cb_legal_decline(call: CallbackQuery, state: FSMContext):
    await _quick_answer(call, "Без принятия условий использование магазина невозможно.", show_alert=True)
    await state.clear()
    await set_user_accepted(call.from_user, False)
    msg = call.message
    if msg:
        LAST_SCREEN_TAG.pop((msg.chat.id, msg.message_id), None)
        await msg.answer("🚪 <b>Вы вышли из Bombych Store.</b>\nЧтобы вернуться в любое время — нажмите /start.", reply_markup=ReplyKeyboardRemove(), request_timeout=REQ_TIMEOUT)
        asyncio.create_task(_safe_delete(msg))


@router.message(Command("reset_terms"))
async def cmd_reset_terms(message: Message, state: FSMContext):
    if message.from_user.id == ADMIN_ID:
        await state.clear()
        await set_user_accepted(message.from_user, False)
        await _send_fresh_photo(message, "main.jpg", GATE_TEXT, GATE_KB)


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    ref_id = None
    parts = (message.text or "").split()
    if len(parts) > 1 and parts[1].startswith("ref_"):
        try:
            ref_id = int(parts[1][4:])
        except ValueError:
            pass
    await register_user(message.from_user, force_update=True, referrer_id=ref_id)
    if message.from_user.id not in ACCEPTED_USERS:
        await _send_fresh_photo(message, "main.jpg", GATE_TEXT, GATE_KB)
        return
    await message.answer("💜 <b>Bombych Store</b> — быстрое меню обновлено 👇", reply_markup=reply_main_kb(message.from_user.id), request_timeout=REQ_TIMEOUT)
    await show_screen(message, "main.jpg", HOME_TEXT, HOME_KB_ADMIN if message.from_user.id == ADMIN_ID else HOME_KB_USER)


@router.callback_query(F.data == "nav_home")
async def cb_home(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_screen(call, "main.jpg", HOME_TEXT, HOME_KB_ADMIN if call.from_user.id == ADMIN_ID else HOME_KB_USER)


@router.message(Command("catalog"))
@router.message(F.text.in_({"🛍 Каталог", "🛒 Каталог"}))
async def msg_catalog(m: Message, state: FSMContext):
    await state.clear()
    await show_screen(m, "catalog.jpg", CATALOG_TEXT, RAM_CATALOG_KB)


@router.callback_query(F.data == "nav_catalog")
async def cb_catalog(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_screen(c, "catalog.jpg", CATALOG_TEXT, RAM_CATALOG_KB)


@router.callback_query(F.data == "nav_catalog_all")
async def cb_catalog_all(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_screen(c, "catalog.jpg", ALL_CATS_TEXT, RAM_ALL_CATS_KB)


@router.callback_query(F.data == "nav_hub_pc")
async def cb_hub_pc(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_screen(c, "hub_pc.jpg", HUB_PC_TEXT, RAM_HUB_PC_KB)


@router.callback_query(F.data == "nav_hub_mobile")
async def cb_hub_mobile(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_screen(c, "hub_mobile.jpg", HUB_MOBILE_TEXT, RAM_HUB_MOBILE_KB)


@router.callback_query(F.data == "nav_hub_services")
async def cb_hub_services(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_screen(c, "hub_services.jpg", HUB_SERVICES_TEXT, RAM_HUB_SERVICES_KB)


@router.callback_query(F.data == "nav_fortnite")
async def cb_fortnite(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_screen(c, "fortnite.jpg", FORTNITE_TEXT, RAM_FORTNITE_KB)


@router.message(Command("info"))
@router.message(F.text.in_({"ℹ️ О магазине", "ℹ️ Инфо", "ℹ️ Информация"}))
async def msg_info(m: Message, state: FSMContext):
    await state.clear()
    await show_screen(m, "info.jpg", INFO_TEXT, INFO_KB)


@router.callback_query(F.data == "nav_info")
async def cb_info(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_screen(c, "info.jpg", INFO_TEXT, INFO_KB)


@router.message(Command("rules"))
@router.message(F.text == "📕 Правила")
async def msg_rules(m: Message, state: FSMContext):
    await state.clear()
    await show_screen(m, "rules.jpg", RULES_TEXT, RULES_KB)


@router.callback_query(F.data == "nav_rules")
async def cb_rules(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_screen(c, "rules.jpg", RULES_TEXT, RULES_KB)


@router.message(Command("terms"))
async def msg_terms(m: Message, state: FSMContext):
    await state.clear()
    await show_doc_screen(m, "terms", TERMS_DOC_CAPTION, LEGAL_KB)


@router.callback_query(F.data == "nav_terms")
async def cb_terms(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_doc_screen(c, "terms", TERMS_DOC_CAPTION, LEGAL_KB)


@router.message(Command("privacy"))
async def msg_privacy(m: Message, state: FSMContext):
    await state.clear()
    await show_doc_screen(m, "privacy", PRIVACY_DOC_CAPTION, LEGAL_KB)


@router.callback_query(F.data == "nav_privacy")
async def cb_privacy(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_doc_screen(c, "privacy", PRIVACY_DOC_CAPTION, LEGAL_KB)


@router.message(Command("xbox"))
@router.message(F.text.in_({"🔗 Привязка Xbox", "🧶 Привязка", "🧶 Привязка Xbox"}))
async def msg_xbox(m: Message, state: FSMContext):
    await state.clear()
    await show_screen(m, "xbox.jpg", XBOX_TEXT, BACK_XBOX_KB)


@router.callback_query(F.data == "nav_xbox")
async def cb_xbox(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_screen(c, "xbox.jpg", XBOX_TEXT, BACK_XBOX_KB)


@router.message(Command("support"))
@router.message(F.text.in_({"💬 Поддержка", "🆘 Поддержка"}))
async def cmd_support(m: Message, state: FSMContext):
    await state.clear()
    await show_screen(m, "support.jpg", SUPPORT_TEXT, SUPPORT_KB)


@router.callback_query(F.data == "nav_support")
async def cb_support(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_screen(c, "support.jpg", SUPPORT_TEXT, SUPPORT_KB)


# ================= ПРОФИЛЬ И РЕФЕРАЛЬНАЯ ПРОГРАММА (25%) =================
async def build_ref_view(user):
    await register_user(user)
    async with DB_LOCK:
        async with DB_CONN.execute("SELECT balance, COALESCE(ref_earnings, 0) FROM users WHERE user_id = ?", (user.id,)) as cur:
            row = await cur.fetchone()
        async with DB_CONN.execute("SELECT COUNT(*) FROM users WHERE referrer_id = ?", (user.id,)) as cur:
            invited = (await cur.fetchone())[0]
    bal, earned = row if row else (0.0, 0.0)
    link = f"https://t.me/{BOT_USERNAME}?start=ref_{user.id}"
    share_url = f"https://t.me/share/url?url={urllib.parse.quote(link)}&text={urllib.parse.quote('💜 Выгодный донат в игры и подписки со скидками в Bombych Store! Заходи по моей ссылке:')}"
    text = (
        f"💎 <b>Партнёрская программа • {REF_PERCENT}% с покупок</b>\n\n"
        f"<blockquote>Приглашайте друзей по личной ссылке и получайте <b>{REF_PERCENT}%</b> "
        f"на баланс с каждого их выполненного заказа без ограничений!</blockquote>\n\n"
        f"🔗 <b>Ваша ссылка</b> <i>(нажмите, чтобы скопировать)</i>:\n<code>{link}</code>\n\n"
        f"<blockquote>👥 <b>Приглашено друзей:</b> <code>{invited} чел.</code>\n"
        f"📈 <b>Заработано всего:</b> <code>{earned:.0f} ₽</code>\n"
        f"💰 <b>Доступный баланс:</b> <code>{bal:.0f} ₽</code></blockquote>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📤 Поделиться ссылкой с другом", url=share_url)],
        [
            InlineKeyboardButton(text="👤 Личный кабинет", callback_data="nav_profile"),
            InlineKeyboardButton(text="🏠 Главное меню", callback_data="nav_home"),
        ],
    ])
    return text, kb


@router.message(Command("ref"))
@router.message(F.text.in_({"💎 Рефералка", "👥 Рефералка"}))
async def msg_ref(m: Message, state: FSMContext):
    await state.clear()
    t, kb = await build_ref_view(m.from_user)
    await show_screen(m, "referral.jpg", t, kb)


@router.callback_query(F.data == "nav_ref")
async def cb_ref(c: CallbackQuery, state: FSMContext):
    await state.clear()
    t, kb = await build_ref_view(c.from_user)
    await show_screen(c, "referral.jpg", t, kb)


async def build_profile_view(user):
    await register_user(user)
    async with DB_LOCK:
        async with DB_CONN.execute("SELECT balance, joined_at FROM users WHERE user_id = ?", (user.id,)) as cur:
            row = await cur.fetchone()
        async with DB_CONN.execute("SELECT COUNT(*), COALESCE(SUM(price), 0) FROM orders WHERE user_id = ? AND status = 'completed'", (user.id,)) as cur:
            done_cnt, spent = await cur.fetchone()
    bal, joined = row if row else (0.0, datetime.now().strftime("%d.%m.%Y"))
    if user.id == ADMIN_ID:
        role = "👑 Основатель"
    elif done_cnt >= 10:
        role = "💎 Легенда Bombych"
    elif done_cnt >= 5:
        role = "🔥 VIP Покупатель"
    elif done_cnt >= 1:
        role = "⚡ Постоянный клиент"
    else:
        role = "🎮 Участник"

    text = (
        f"👤 <b>Личный кабинет • {html.escape(user.first_name or 'Гость')}</b>\n\n"
        f"🆔 <b>Ваш ID:</b> <code>{user.id}</code>\n"
        f"🏆 <b>Статус:</b> <b>{role}</b>\n"
        f"📅 <b>С нами с:</b> <code>{joined}</code>\n\n"
        f"<blockquote>💰 <b>Бонусный баланс:</b> <code>{bal:.0f} ₽</code>\n"
        f"📦 <b>Выполнено заказов:</b> <code>{done_cnt} шт.</code>\n"
        f"💎 <b>Сумма покупок:</b> <code>{spent:.0f} ₽</code></blockquote>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📦 Мои заказы", callback_data="my_orders"),
            InlineKeyboardButton(text=f"💎 Рефералка {REF_PERCENT}%", callback_data="nav_ref"),
        ],
        [
            InlineKeyboardButton(text="🛍 Каталог", callback_data="nav_catalog"),
            InlineKeyboardButton(text="🏠 Меню", callback_data="nav_home"),
        ],
    ])
    return text, kb


@router.message(Command("profile"))
@router.message(F.text == "👤 Профиль")
async def msg_profile(m: Message, state: FSMContext):
    await state.clear()
    t, kb = await build_profile_view(m.from_user)
    await show_screen(m, "profile.jpg", t, kb)


@router.callback_query(F.data == "nav_profile")
async def cb_profile(c: CallbackQuery, state: FSMContext):
    await state.clear()
    t, kb = await build_profile_view(c.from_user)
    await show_screen(c, "profile.jpg", t, kb)


@router.callback_query(F.data == "my_orders")
async def cb_my_orders(c: CallbackQuery, state: FSMContext):
    await state.clear()
    async with DB_LOCK:
        async with DB_CONN.execute("SELECT id, product_name, price, status FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT 8", (c.from_user.id,)) as cur:
            rows = await cur.fetchall()
    st_map = {
        "pending": "⏳ Ожидает оплаты",
        "checking": "🔎 На проверке",
        "completed": "✅ Выдан",
        "rejected": "❌ Отклонён",
    }
    if rows:
        body = "<blockquote>" + "\n".join(f"▫️ <b>#{o}</b> • {html.escape(p)} (<b>{pr:.0f}₽</b>) — {st_map.get(s, s)}" for o, p, pr, s in rows) + "</blockquote>"
    else:
        body = "<blockquote><i>У вас пока нет оформленных заказов. Откройте каталог, чтобы выбрать первый товар!</i></blockquote>"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⬅️ В кабинет", callback_data="nav_profile"),
            InlineKeyboardButton(text="🛍 В каталог", callback_data="nav_catalog"),
        ]
    ])
    await show_screen(c, "profile.jpg", f"📦 <b>История последних заказов</b>\n\n{body}", kb)


# ================= КАТЕГОРИИ, КАРТОЧКИ ТОВАРОВ И ОПЛАТА =================
@router.callback_query(F.data.startswith("cat_"))
async def cb_category(c: CallbackQuery, state: FSMContext):
    await state.clear()
    cid = int(c.data.split("_")[1])
    if cid not in RAM_CATS:
        return await _quick_answer(c, "Раздел не найден", show_alert=True)
    await show_screen(c, RAM_CATS[cid]["image_name"], RAM_CAT_CAPTIONS[cid], RAM_CAT_KBS[cid])


@router.callback_query(F.data.startswith("prod_"))
async def cb_product(c: CallbackQuery, state: FSMContext):
    await state.clear()
    pid = int(c.data.split("_")[1])
    prod = RAM_PRODS.get(pid)
    if not prod:
        return await _quick_answer(c, "Товар не найден", show_alert=True)
    cat = RAM_CATS[prod["category_id"]]

    old_p, cur_p = prod["old_price"], prod["price"]
    if old_p > cur_p:
        disc_pct = int(round((1.0 - cur_p / old_p) * 100))
        saved = old_p - cur_p
        price_block = (
            f"💰 <b>Цена:</b> <s>{old_p:.0f} ₽</s>  <b><code>{cur_p:.0f} ₽</code></b>\n"
            f"🔥 <b>Выгода:</b> <code>−{disc_pct}%</code> <i>(экономия {saved:.0f} ₽)</i>\n"
        )
    else:
        price_block = f"💰 <b>Цена:</b> <b><code>{cur_p:.0f} ₽</code></b>\n"

    cap = (
        f"🛍 <b>Оформление заказа</b>\n\n"
        f"📂 <b>Раздел:</b> {cat['full_title']}\n"
        f"💎 <b>Позиция:</b> <b>{html.escape(prod['full_name'])}</b>\n"
        f"{price_block}"
        f"🕒 <b>Выдача:</b> <code>05:00 – 22:00 (МСК)</code>\n\n"
        f"<blockquote>{cat['description']}</blockquote>\n\n"
        f"👇 <b>Выберите удобный способ оплаты:</b>"
    )
    _, hub_cb = _parent_hub_back(prod["category_id"])
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🧡 Оплатить через DonationAlerts", callback_data=f"pay_da_{pid}")],
        [InlineKeyboardButton(text="💎 Криптовалюта (TON / USDT)", callback_data=f"pay_crypto_{pid}")],
        [
            InlineKeyboardButton(text="⬅️ К позициям", callback_data=f"cat_{prod['category_id']}"),
            InlineKeyboardButton(text="🏠 В меню", callback_data="nav_home" if hub_cb == "nav_catalog" else hub_cb),
        ],
    ])
    await show_screen(c, prod["image_name"], cap, kb)


@router.callback_query(F.data == "pay_sbp_soon")
async def cb_sbp_soon(c: CallbackQuery):
    await _quick_answer(c, "Сейчас доступны DonationAlerts и Криптовалюта (TON / USDT).", show_alert=True)


@router.callback_query(F.data.startswith(("pay_da_", "pay_crypto_")))
async def cb_pay(c: CallbackQuery, state: FSMContext):
    parts = c.data.split("_")
    method, pid = parts[1], int(parts[2])
    prod = RAM_PRODS.get(pid)
    if not prod:
        return await _quick_answer(c, "Товар не найден", show_alert=True)
    asyncio.create_task(_quick_answer(c))
    await register_user(c.from_user)
    m_name = "DonationAlerts" if method == "da" else "Криптовалюта (TON)"
    async with DB_LOCK:
        async with DB_CONN.execute(
            "INSERT INTO orders (user_id, product_name, price, pay_method, status, created_at) VALUES (?, ?, ?, ?, 'pending', ?)",
            (c.from_user.id, prod["full_name"], prod["price"], m_name, datetime.now().strftime("%d.%m.%Y %H:%M")),
        ) as cur:
            oid = cur.lastrowid
        await DB_CONN.commit()
    await state.update_data(order_id=oid, fname=prod["full_name"], price=prod["price"], pid=pid, method=method)
    cap = _build_invoice_caption(oid, prod["full_name"], prod["price"], method)
    kb = _build_invoice_kb(oid, pid, prod["category_id"], method)
    await show_screen(c, prod["image_name"], cap, kb, answer_cb=False)


@router.callback_query(F.data.startswith("invoice_"))
async def cb_return_invoice(c: CallbackQuery, state: FSMContext):
    parts = c.data.split("_")
    oid, pid = int(parts[1]), int(parts[2])
    method = parts[3] if len(parts) > 3 else "da"
    await state.clear()
    prod = RAM_PRODS.get(pid)
    if not prod:
        return await cb_catalog(c, state)
    cap = _build_invoice_caption(oid, prod["full_name"], prod["price"], method)
    kb = _build_invoice_kb(oid, pid, prod["category_id"], method)
    await show_screen(c, prod["image_name"], cap, kb)


@router.callback_query(F.data.startswith("sendcheck_"))
async def cb_sendcheck(c: CallbackQuery, state: FSMContext):
    parts = c.data.split("_")
    oid, pid = int(parts[1]), int(parts[2])
    method = parts[3] if len(parts) > 3 else "da"
    data = await state.get_data()
    fname, price = data.get("fname"), data.get("price")
    if not fname or price is None:
        async with DB_LOCK:
            async with DB_CONN.execute("SELECT product_name, price FROM orders WHERE id = ?", (oid,)) as cur:
                row = await cur.fetchone()
        if row:
            fname, price = row
    prod = RAM_PRODS.get(pid)
    img_name = prod["image_name"] if prod else "main.jpg"

    await state.update_data(order_id=oid, fname=fname or "Товар", price=price or 0, pid=pid, method=method)
    await state.set_state(OrderFlow.waiting_receipt)

    cap = (
        f"📸 <b>Отправка чека • Заказ #{oid}</b>\n\n"
        f"💎 <b>Товар:</b> {html.escape(str(fname or 'Товар'))}\n"
        f"💰 <b>Сумма:</b> <code>{float(price or 0):.0f} ₽</code>\n\n"
        f"<blockquote>Пришлите в чат <b>скриншот или файл чека</b> об оплате.\n"
        f"✏️ В подписи к фото укажите данные для выдачи: <b>игровой ID, UID, @username или почту</b>.</blockquote>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⬅️ Назад к реквизитам", callback_data=f"invoice_{oid}_{pid}_{method}"),
            InlineKeyboardButton(text="❌ Отмена", callback_data="nav_home"),
        ]
    ])
    await show_screen(c, img_name, cap, kb)


@router.message(OrderFlow.waiting_receipt, F.photo | F.document)
async def receive_receipt(m: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    oid, fname, price = data.get("order_id", 0), data.get("fname", "Товар"), data.get("price", 0)
    await state.clear()
    async with DB_LOCK:
        await DB_CONN.execute("UPDATE orders SET status = 'checking' WHERE id = ?", (oid,))
        await DB_CONN.commit()

    adm_kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Выдать заказ", callback_data=f"adm_ok_{oid}_{m.from_user.id}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"adm_no_{oid}_{m.from_user.id}"),
        ]
    ])
    adm_cap = (
        f"🔔 <b>Новый чек • Заказ #{oid}</b>\n\n"
        f"👤 <b>Клиент:</b> @{html.escape(m.from_user.username or 'без_ника')} (<code>{m.from_user.id}</code>)\n"
        f"💎 <b>Товар:</b> {html.escape(str(fname))}\n"
        f"💰 <b>Сумма:</b> <b>{float(price):.0f} ₽</b>\n"
        f"💬 <b>Реквизиты / комментарий:</b>\n<blockquote>{html.escape(m.caption or 'Без комментария')}</blockquote>"
    )
    try:
        if m.photo:
            await bot.send_photo(ADMIN_ID, m.photo[-1].file_id, caption=adm_cap, reply_markup=adm_kb, request_timeout=REQ_TIMEOUT)
        else:
            await bot.send_document(ADMIN_ID, m.document.file_id, caption=adm_cap, reply_markup=adm_kb, request_timeout=REQ_TIMEOUT)
    except Exception as e:
        logging.error(f"Ошибка пересылки чека #{oid}: {e}")

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📦 Мои заказы", callback_data="my_orders"),
            InlineKeyboardButton(text="🏠 Главное меню", callback_data="nav_home"),
        ]
    ])
    await m.answer(
        f"✅ <b>Чек по заказу #{oid} принят на проверку!</b>\n\n"
        f"<blockquote>Статус заказа: <b>🔎 На проверке</b>.\n"
        f"Мы уведомим вас сразу после подтверждения оплаты (выдача с 05:00 до 22:00 МСК).</blockquote>",
        reply_markup=kb,
        request_timeout=REQ_TIMEOUT,
    )


@router.message(OrderFlow.waiting_receipt)
async def wrong_receipt(m: Message):
    await m.answer(
        "⚠️ Пожалуйста, прикрепите <b>изображение (скриншот) или PDF-файл</b> чека об оплате.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="nav_home")]]),
        request_timeout=REQ_TIMEOUT,
    )


# ================= АДМИН-ПАНЕЛЬ, УЧАСТНИКИ И ВЫПЛАТА 25% =================
@router.callback_query(F.data.startswith("adm_ok_"))
async def cb_adm_ok(c: CallbackQuery, bot: Bot):
    if c.from_user.id != ADMIN_ID:
        return await _quick_answer(c)
    _, _, oid_s, uid_s = c.data.split("_")
    oid, uid = int(oid_s), int(uid_s)
    reward, ref_uid = 0, None
    async with DB_LOCK:
        async with DB_CONN.execute("SELECT price, COALESCE(ref_paid, 0) FROM orders WHERE id = ?", (oid,)) as cur:
            o_row = await cur.fetchone()
        await DB_CONN.execute("UPDATE orders SET status = 'completed' WHERE id = ?", (oid,))
        if o_row and o_row[1] == 0:
            async with DB_CONN.execute("SELECT referrer_id FROM users WHERE user_id = ?", (uid,)) as cur:
                u_row = await cur.fetchone()
            if u_row and u_row[0]:
                ref_uid = u_row[0]
                reward = int(round(float(o_row[0] or 0) * REF_PERCENT / 100))
                if reward > 0:
                    await DB_CONN.execute("UPDATE users SET balance = balance + ?, ref_earnings = COALESCE(ref_earnings, 0) + ? WHERE user_id = ?", (reward, reward, ref_uid))
                    await DB_CONN.execute("UPDATE orders SET ref_paid = 1 WHERE id = ?", (oid,))
        await DB_CONN.commit()
    try:
        await bot.send_message(
            uid,
            f"🎉 <b>Оплата по заказу #{oid} подтверждена!</b>\n"
            f"Заказ передан на выдачу. Спасибо, что выбираете <b>Bombych Store</b>! 💜",
            request_timeout=REQ_TIMEOUT,
        )
    except Exception:
        pass
    if ref_uid and reward > 0:
        try:
            await bot.send_message(
                ref_uid,
                f"💎 <b>Реферальное начисление +{reward} ₽!</b>\n"
                f"Ваш друг совершил покупку — вам зачислено <b>{REF_PERCENT}%</b> на баланс.",
                request_timeout=REQ_TIMEOUT,
            )
        except Exception:
            pass
    try:
        await c.message.edit_caption(caption=(c.message.caption or "") + "\n\n✅ <b>ВЫПОЛНЕНО</b>", request_timeout=REQ_TIMEOUT)
    except Exception:
        pass
    await _quick_answer(c, "Заказ подтвержден!")


@router.callback_query(F.data.startswith("adm_no_"))
async def cb_adm_no(c: CallbackQuery, bot: Bot):
    if c.from_user.id != ADMIN_ID:
        return await _quick_answer(c)
    _, _, oid_s, uid_s = c.data.split("_")
    oid, uid = int(oid_s), int(uid_s)
    async with DB_LOCK:
        await DB_CONN.execute("UPDATE orders SET status = 'rejected' WHERE id = ?", (oid,))
        await DB_CONN.commit()
    try:
        await bot.send_message(
            uid,
            f"❌ <b>Заказ #{oid} отклонён.</b>\n"
            f"Платёж не обнаружен или чек нечитаем. Напишите нам в поддержку: {SAFE_SUPPORT_USER}.",
            request_timeout=REQ_TIMEOUT,
        )
    except Exception:
        pass
    try:
        await c.message.edit_caption(caption=(c.message.caption or "") + "\n\n❌ <b>ОТКЛОНЕНО</b>", request_timeout=REQ_TIMEOUT)
    except Exception:
        pass
    await _quick_answer(c, "Отклонено.")


@router.message(Command("admin"))
@router.message(F.text.in_({"⚙️ Админка", "⚙️ Админ-панель"}))
async def msg_admin(m: Message, state: FSMContext):
    await state.clear()
    if m.from_user.id == ADMIN_ID:
        await render_admin(m)


@router.callback_query(F.data == "nav_admin")
async def cb_admin(c: CallbackQuery, state: FSMContext):
    await state.clear()
    if c.from_user.id == ADMIN_ID:
        await render_admin(c)
    else:
        await _quick_answer(c)


async def render_admin(target):
    async with DB_LOCK:
        async with DB_CONN.execute("SELECT COUNT(*) FROM users") as cur:
            u_cnt = (await cur.fetchone())[0]
        async with DB_CONN.execute("SELECT COUNT(*), COALESCE(SUM(price), 0) FROM orders WHERE status = 'completed'") as cur:
            o_cnt, rev = await cur.fetchone()
        async with DB_CONN.execute("SELECT COUNT(*) FROM orders WHERE status = 'checking'") as cur:
            chk_cnt = (await cur.fetchone())[0]
    text = (
        f"⚙️ <b>Панель управления • Bombych Store</b>\n\n"
        f"<blockquote>👥 <b>Клиентов в базе:</b> <code>{u_cnt}</code>\n"
        f"🔎 <b>Чеков на проверке:</b> <code>{chk_cnt}</code>\n"
        f"✅ <b>Выполнено заказов:</b> <code>{o_cnt}</code>\n"
        f"💰 <b>Общая выручка:</b> <code>{rev:.0f} ₽</code></blockquote>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"👥 Участники ({u_cnt})", callback_data="adm_users_0")],
        [
            InlineKeyboardButton(text="➕ Добавить товар", callback_data="adm_add_item"),
            InlineKeyboardButton(text="📢 Рассылка", callback_data="adm_broadcast"),
        ],
        [InlineKeyboardButton(text="🏠 Главное меню", callback_data="nav_home")],
    ])
    await show_screen(target, "main.jpg", text, kb)


@router.callback_query(F.data.startswith("adm_users_"))
async def cb_adm_users(c: CallbackQuery, state: FSMContext):
    if c.from_user.id != ADMIN_ID:
        return await _quick_answer(c)
    await state.clear()
    page = max(0, int(c.data.split("_")[2]))
    async with DB_LOCK:
        async with DB_CONN.execute("SELECT COUNT(*) FROM users") as cur:
            total = (await cur.fetchone())[0]
        tp = max(1, math.ceil(total / USERS_PER_PAGE))
        page = min(page, tp - 1)
        async with DB_CONN.execute("SELECT user_id, username, first_name FROM users ORDER BY rowid DESC LIMIT ? OFFSET ?", (USERS_PER_PAGE, page * USERS_PER_PAGE)) as cur:
            rows = await cur.fetchall()
    b, lines = InlineKeyboardBuilder(), []
    for i, (uid, un, fn) in enumerate(rows, page * USERS_PER_PAGE + 1):
        cu = _clean_username(un)
        lines.append(f"{i}. <b>{html.escape((fn or 'Гость')[:24])}</b> ({'@' + html.escape(cu) if cu else 'без ника'}) • <code>{uid}</code>")
        bt = f"@{cu}" if cu else (fn or str(uid))
        b.button(text=f"👤 {bt[:17]}", callback_data=f"adm_user_{uid}_{page}")
    b.adjust(2)
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️ Пред.", callback_data=f"adm_users_{page - 1}"))
    if tp > 1:
        nav.append(InlineKeyboardButton(text=f"📄 {page + 1}/{tp}", callback_data="noop"))
    if page + 1 < tp:
        nav.append(InlineKeyboardButton(text="След. ➡️", callback_data=f"adm_users_{page + 1}"))
    if nav:
        b.row(*nav)
    b.row(InlineKeyboardButton(text="⚙️ В админку", callback_data="nav_admin"), InlineKeyboardButton(text="🏠 Меню", callback_data="nav_home"))
    await show_screen(c, "profile.jpg", f"👥 <b>Участники • Всего: {total}</b> (стр. {page + 1}/{tp})\n\n<blockquote>" + ("\n".join(lines) or "<i>Пусто</i>") + "</blockquote>", b.as_markup())


@router.callback_query(F.data == "noop")
async def cb_noop(c: CallbackQuery):
    await _quick_answer(c)


@router.callback_query(F.data.startswith("adm_user_"))
async def cb_adm_user_card(c: CallbackQuery, state: FSMContext, bot: Bot):
    if c.from_user.id != ADMIN_ID:
        return await _quick_answer(c)
    await state.clear()
    parts = c.data.split("_")
    uid, page = int(parts[2]), int(parts[3]) if len(parts) > 3 else 0
    async with DB_LOCK:
        async with DB_CONN.execute("SELECT username, first_name, balance, joined_at FROM users WHERE user_id = ?", (uid,)) as cur:
            row = await cur.fetchone()
        async with DB_CONN.execute("SELECT COUNT(*), SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END), COALESCE(SUM(CASE WHEN status='completed' THEN price ELSE 0 END), 0) FROM orders WHERE user_id = ?", (uid,)) as cur:
            tot_o, done_o, spent = await cur.fetchone()
    if not row:
        return await _quick_answer(c, "Не найден", show_alert=True)
    uname, fname, bal, joined = row
    avatar_fid = None
    try:
        ph = await bot.get_user_profile_photos(uid, limit=1, request_timeout=5)
        if ph.total_count > 0:
            avatar_fid = ph.photos[0][-1].file_id
    except Exception:
        pass
    cu = _clean_username(uname)
    cap = (
        f"👤 <b>Карточка участника</b>\n\n"
        f"📛 <b>Имя:</b> {html.escape(fname or 'Гость')}\n"
        f"🔗 <b>Юзернейм:</b> {'@' + html.escape(cu) if cu else '<i>нет</i>'}\n"
        f"🆔 <b>ID:</b> <code>{uid}</code>\n"
        f"📅 <b>В боте с:</b> <code>{joined or '—'}</code>\n\n"
        f"<blockquote>💰 <b>Баланс:</b> <code>{bal:.0f} ₽</code>\n"
        f"📦 <b>Заказов всего / выдано:</b> <code>{tot_o} / {done_o or 0}</code>\n"
        f"💎 <b>Сумма покупок:</b> <code>{spent:.0f} ₽</code></blockquote>"
    )
    btns = [[InlineKeyboardButton(text=f"💬 Написать @{cu}", url=f"https://t.me/{cu}")]] if cu else []
    btns.append([InlineKeyboardButton(text="⬅️ К списку", callback_data=f"adm_users_{page}"), InlineKeyboardButton(text="⚙️ Админка", callback_data="nav_admin")])
    await show_dynamic_photo(c, avatar_fid, "profile.jpg", cap, InlineKeyboardMarkup(inline_keyboard=btns))


@router.callback_query(F.data == "adm_add_item")
async def cb_adm_add_item(c: CallbackQuery):
    if c.from_user.id != ADMIN_ID:
        return await _quick_answer(c)
    asyncio.create_task(_quick_answer(c))
    b = InlineKeyboardBuilder()
    for cid in RAM_CAT_ORDER:
        b.button(text=f"FN: {RAM_CATS[cid]['short_name']}" if cid in FORTNITE_CAT_IDS else RAM_CATS[cid]["short_name"], callback_data=f"admcat_{cid}")
    b.adjust(2)
    b.row(InlineKeyboardButton(text="⬅️ Отмена", callback_data="nav_admin"))
    await c.message.answer("📂 <b>Выберите категорию для нового товара:</b>", reply_markup=b.as_markup(), request_timeout=REQ_TIMEOUT)


@router.callback_query(F.data.startswith("admcat_"))
async def cb_adm_pick_cat(c: CallbackQuery, state: FSMContext):
    if c.from_user.id != ADMIN_ID:
        return await _quick_answer(c)
    asyncio.create_task(_quick_answer(c))
    await state.update_data(cid=int(c.data.split("_")[1]))
    await state.set_state(AdminFlow.add_full_name)
    await c.message.answer("✏️ Введите <b>полное название товара</b>:", request_timeout=REQ_TIMEOUT)


@router.message(AdminFlow.add_full_name)
async def adm_set_fname(m: Message, state: FSMContext):
    await state.update_data(fname=(m.text or "").strip())
    await state.set_state(AdminFlow.add_short_btn)
    await m.answer("🔘 Введите <b>короткое название для кнопки</b> (например: <code>💎 1000 ВБ</code>):", request_timeout=REQ_TIMEOUT)


@router.message(AdminFlow.add_short_btn)
async def adm_set_sbtn(m: Message, state: FSMContext):
    await state.update_data(sbtn=(m.text or "").strip())
    await state.set_state(AdminFlow.add_price)
    await m.answer("💰 Введите <b>цену в рублях</b> (или две цены через пробел: <code>старая новая</code>):", request_timeout=REQ_TIMEOUT)


@router.message(AdminFlow.add_price)
async def adm_save_product(m: Message, state: FSMContext):
    parts = (m.text or "").replace(",", ".").split()
    try:
        if len(parts) >= 2:
            old_p, new_p = int(float(parts[0])), int(float(parts[1]))
        else:
            new_p = int(float(parts[0]))
            old_p = int(round(new_p * 1.25))
    except (ValueError, IndexError):
        return await m.answer("⚠️ Введите корректное число:", request_timeout=REQ_TIMEOUT)
    d = await state.get_data()
    await state.clear()
    lbl = _format_btn_price(d["sbtn"], new_p)
    async with DB_LOCK:
        await DB_CONN.execute(
            "INSERT INTO products (category_id, full_name, btn_label, old_price, price, image_name) VALUES (?, ?, ?, ?, ?, ?)",
            (d["cid"], d["fname"], lbl, old_p, new_p, RAM_CATS.get(d["cid"], {}).get("image_name", "catalog.jpg")),
        )
        await DB_CONN.commit()
    await reload_catalog_cache()
    await m.answer(f"✅ Товар <b>{html.escape(d['fname'])}</b> добавлен (<code>{new_p} ₽</code>)!", request_timeout=REQ_TIMEOUT)


@router.callback_query(F.data == "adm_broadcast")
async def cb_broadcast(c: CallbackQuery, state: FSMContext):
    if c.from_user.id != ADMIN_ID:
        return await _quick_answer(c)
    asyncio.create_task(_quick_answer(c))
    await state.set_state(AdminFlow.waiting_broadcast)
    await c.message.answer(
        "📢 Введите текст рассылки для всех пользователей:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Отмена", callback_data="nav_admin")]]),
        request_timeout=REQ_TIMEOUT,
    )


@router.message(AdminFlow.waiting_broadcast)
async def run_broadcast(m: Message, state: FSMContext, bot: Bot):
    await state.clear()
    async with DB_LOCK:
        async with DB_CONN.execute("SELECT user_id FROM users") as cur:
            users = await cur.fetchall()
    txt, sent = html.escape(m.text or ""), 0
    for (uid,) in users:
        try:
            await bot.send_message(uid, f"💜 <b>Новости • Bombych Store</b>\n\n{txt}", request_timeout=8)
            sent += 1
            await asyncio.sleep(0.05)
        except Exception:
            pass
    await m.answer(f"✅ Рассылка успешно доставлена <b>{sent}</b> пользователям.", request_timeout=REQ_TIMEOUT)


@router.error()
async def global_error_handler(event: ErrorEvent):
    logging.exception(f"Ошибка: {event.exception}")
    if event.update.callback_query:
        await _quick_answer(event.update.callback_query, "⚠️ Временный сбой, попробуйте ещё раз.")


async def main():
    global BOT_USERNAME
    if not BOT_TOKEN:
        raise RuntimeError("Не найден BOT_TOKEN!")
    prepare_all_banners()
    await init_db_and_cache()

    session = AiohttpSession(timeout=25)
    if hasattr(session, "_connector_init") and isinstance(session._connector_init, dict):
        session._connector_init["keepalive_timeout"] = 10

    bot = Bot(token=BOT_TOKEN, session=session, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    BOT_USERNAME = (await bot.get_me()).username or ""

    await bot.set_my_commands([
        BotCommand(command="start", description="🏠 Главное меню"),
        BotCommand(command="catalog", description="🛍 Каталог товаров"),
        BotCommand(command="profile", description="👤 Личный кабинет"),
        BotCommand(command="ref", description="💎 Рефералка 25%"),
        BotCommand(command="info", description="ℹ️ О магазине и гарантии"),
        BotCommand(command="xbox", description="🔗 Привязка Xbox"),
        BotCommand(command="rules", description="📕 Правила магазина"),
        BotCommand(command="terms", description="📄 Соглашение"),
        BotCommand(command="privacy", description="🔒 Конфиденциальность"),
        BotCommand(command="support", description="💬 Поддержка"),
    ], scope=BotCommandScopeDefault())

    dp = Dispatcher()
    dp.include_router(router)
    await bot.delete_webhook(drop_pending_updates=True)
    logging.info(f"Bombych Store v20.0 (@{BOT_USERNAME}) успешно запущен!")
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types(), polling_timeout=10)
    finally:
        await bot.session.close()
        if DB_CONN:
            await DB_CONN.close()


if __name__ == "__main__":
    asyncio.run(main())
