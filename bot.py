import logging
import sqlite3
from datetime import date

import telebot
from telebot import types, util

from config import TELEGRAM_TOKEN
from database import clear_user_settings, get_user_settings, save_user_settings
from kinopoisk import (
    DEFAULT_RATING,
    MovieAPIError,
    find_by_genre,
    search_title,
)

bot = telebot.TeleBot(TELEGRAM_TOKEN, threaded=False)
GENRES = (
    "драма",
    "комедия",
    "мелодрама",
    "боевик",
    "фантастика",
    "триллер",
    "ужасы",
    "детектив",
    "криминал",
    "приключения",
    "фэнтези",
    "мультфильм",
    "семейный",
    "документальный",
    "история",
    "биография",
    "военный",
    "вестерн",
    "музыка",
)
FILTERS = "⚙️ Фильтры"
HOME = "🎭 К жанрам"
RESET = "🗑️ Сбросить фильтры"
TOGGLE = "🎬 Только фильмы"
RATINGS = {
    "⭐ Любой рейтинг": "0-10",
    "⭐ Рейтинг 6+": "6-10",
    "⭐ Рейтинг 7+": "7-10",
    "⭐ Рейтинг 8+": "8-10",
}
YEARS = {
    "📅 Любой год": None,
    "📅 С 2000": 2000,
    "📅 С 2010": 2010,
    "📅 С 2020": 2020,
}
HELP = (
    "Выбери жанр на клавиатуре или отправь название фильма.\n"
    "Команда /find Интерстеллар ищет по названию.\n"
    "В /filters можно изменить фильтры подбора по жанру."
)


def home_keyboard():
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=3)
    keyboard.row(FILTERS)
    keyboard.add(*(genre.capitalize() for genre in GENRES))
    return keyboard


def show_filters(message, settings):
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(*RATINGS)
    keyboard.add(*YEARS)
    keyboard.row(TOGGLE, RESET)
    keyboard.row(HOME)
    rating = settings.get("rating", DEFAULT_RATING)
    year = settings.get("year") or "любой"
    movies_only = "да" if settings.get("movies_only") else "нет"
    bot.reply_to(
        message,
        f"Фильтры подбора по жанру\nРейтинг: {rating}\n"
        f"Год: {year}\nТолько фильмы: {movies_only}",
        reply_markup=keyboard,
    )


def movie_card(movie):
    name = (
        movie.get("name")
        or movie.get("alternativeName")
        or movie.get("enName")
        or "Без названия"
    )
    year = movie.get("year") or "год неизвестен"
    ratings = movie.get("rating")
    rating = ratings.get("kp") if isinstance(ratings, dict) else None
    summary = movie.get("shortDescription") or movie.get("description")
    summary = str(summary or "Описание отсутствует.")
    if len(summary) > 400:
        summary = summary[:400].rstrip() + "…"
    return (
        f"🎬 {str(name)[:160]} ({year})\n"
        f"Рейтинг Кинопоиска: {rating or 'нет данных'}\n"
        f"{summary}\nhttps://www.kinopoisk.ru/film/{movie['id']}/"
    )


def show_movies(message, movies):
    text = "\n\n".join(map(movie_card, movies))
    bot.reply_to(
        message,
        text or "Ничего не найдено. Попробуй другое название или фильтры.",
        reply_markup=home_keyboard(),
        link_preview_options=types.LinkPreviewOptions(is_disabled=True),
    )


def search(message, query):
    if not 1 <= len(query) <= 100:
        bot.reply_to(message, "Введи название фильма от 1 до 100 знаков.")
        return
    show_movies(message, search_title(query))


@bot.message_handler(chat_types=["private"], content_types=["text"])
def handle_text(message):
    text = message.text.strip()
    command = util.extract_command(text)
    genre = text.casefold()
    user_id = message.from_user.id
    try:
        if command in ("start", "help") or text == HOME:
            bot.reply_to(message, HELP, reply_markup=home_keyboard())
        elif command == "find":
            search(message, util.extract_arguments(text).strip())
        elif command == "filters":
            show_filters(message, get_user_settings(user_id))
        elif command is not None:
            bot.reply_to(message, "Команды: /start, /find, /filters.")
        elif text in (FILTERS, RESET, TOGGLE, *RATINGS, *YEARS):
            update_filters(message, user_id, text)
        elif genre in GENRES:
            movie = find_by_genre(genre, get_user_settings(user_id))
            show_movies(message, [movie] if movie else [])
        else:
            search(message, text)
    except MovieAPIError as error:
        bot.reply_to(message, str(error), reply_markup=home_keyboard())
    except sqlite3.Error as error:
        logging.warning("Ошибка SQLite: %s", type(error).__name__)
        bot.reply_to(message, "Не удалось прочитать или сохранить фильтры.")


def update_filters(message, user_id, action):
    if action == RESET:
        clear_user_settings(user_id)
        show_filters(message, {})
        return
    settings = get_user_settings(user_id)
    if action in RATINGS:
        settings["rating"] = RATINGS[action]
    elif action in YEARS:
        year = YEARS[action]
        settings["year"] = f"{year}-{date.today().year}" if year else ""
    elif action == TOGGLE:
        settings["movies_only"] = not settings.get("movies_only", False)
    if action != FILTERS:
        save_user_settings(user_id, settings)
    show_filters(message, settings)


@bot.message_handler(
    chat_types=["private"],
    content_types=["photo", "sticker", "voice", "video", "document", "audio"],
)
def handle_media(message):
    bot.reply_to(message, HELP, reply_markup=home_keyboard())
