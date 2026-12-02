import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests
from telebot import types

with patch.dict(
    os.environ,
    {
        "TELEGRAM_TOKEN": "123456:test-token",
        "KINOPOISK_TOKEN": "test-token",
    },
):
    import bot
    import database
    import kinopoisk
    import run

MOVIE = {"id": 1, "name": "Интерстеллар", "year": 2014, "rating": {"kp": 8.7}}


class MoviebotTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.object(database, "DB_PATH", Path(temp) / "test.db")
        )
        database.init_db()
        self.reply = self.enterContext(patch.object(bot.bot, "reply_to"))
        self.get = self.enterContext(patch("kinopoisk.requests.get"))
        self.get.return_value.json.return_value = {"docs": [MOVIE]}

    def send(self, text, user_id=1):
        message = types.Message.de_json(
            {
                "message_id": 1,
                "date": 0,
                "chat": {"id": user_id, "type": "private"},
                "from": {"id": user_id, "is_bot": False, "first_name": "Тест"},
                "text": text,
            }
        )
        bot.bot.process_new_messages([message])
        return self.reply.call_args.args[1]

    def test_start_displays_genre_keyboard(self):
        self.send("/start")
        keyboard = self.reply.call_args.kwargs["reply_markup"].keyboard
        self.assertIn(
            "Фантастика",
            [button["text"] for row in keyboard for button in row],
        )
        self.get.assert_not_called()

    def test_genre_search_applies_saved_filters(self):
        for action in ("⭐ Рейтинг 8+", "📅 С 2000", bot.TOGGLE):
            self.send(action)
        self.assertIn("Интерстеллар", self.send("Фантастика"))
        self.assertEqual(self.get.call_args.args[0], kinopoisk.API_URL)
        self.assertEqual(
            self.get.call_args.kwargs["params"],
            {
                "genres.name": "фантастика",
                "rating.kp": "8-10",
                "year": database.get_user_settings(1)["year"],
                "typeNumber": 1,
                "limit": 20,
            },
        )
        self.assertTrue(
            database.get_user_settings(1)["year"].startswith("2000-")
        )

    def test_title_search_supports_text_and_command(self):
        for text, query in (
            ("  Интерстеллар  ", "Интерстеллар"),
            ("/find@Moviebot Драма", "Драма"),
        ):
            with self.subTest(text=text):
                self.assertIn(
                    "https://www.kinopoisk.ru/film/1/", self.send(text)
                )
                self.assertEqual(
                    self.get.call_args.args[0], kinopoisk.API_URL + "/search"
                )
                self.assertEqual(
                    self.get.call_args.kwargs["params"],
                    {"query": query, "limit": 3},
                )

    def test_invalid_title_skips_api(self):
        for text in ("/find", " " * 3, "ф" * 101):
            self.assertIn("от 1 до 100", self.send(text))
        self.get.assert_not_called()

    def test_filters_persist_per_user_and_reset(self):
        self.send("⭐ Рейтинг 8+")
        self.send("📅 Любой год")
        self.send("⭐ Рейтинг 7+", user_id=2)
        database.init_db()
        self.assertIn("8-10", self.send("/filters"))
        self.assertEqual(database.get_user_settings(1)["year"], "")
        self.send(bot.RESET)
        self.assertEqual(database.get_user_settings(1), {})
        self.assertIn("7-10", self.send("/filters", user_id=2))

    def test_startup_keeps_legacy_data(self):
        database.save_user_settings(1, {"rating": "8-10"})
        with database.connect_db() as db:
            db.execute("CREATE TABLE favorites (movie_id INTEGER)")
            db.execute("INSERT INTO favorites VALUES (1)")
        database.init_db()
        self.assertEqual(database.get_user_settings(1)["rating"], "8-10")
        with database.connect_db() as db:
            self.assertEqual(
                db.execute("SELECT movie_id FROM favorites").fetchone(), (1,)
            )

    def test_empty_results_and_bad_payload_are_distinct(self):
        self.get.return_value.json.return_value = {"docs": []}
        self.assertIn("Ничего не найдено", self.send("Запрос"))
        self.get.return_value.json.return_value = {"docs": "не список"}
        self.assertIn("некорректный ответ", self.send("Запрос"))
        self.get.return_value.json.side_effect = ValueError()
        self.assertIn("некорректный ответ", self.send("Запрос"))

    def test_network_and_http_errors_are_reported(self):
        self.get.side_effect = requests.Timeout()
        self.assertIn("не ответил", self.send("Драма"))
        self.get.side_effect = requests.ConnectionError()
        self.assertIn("Не удалось связаться", self.send("Драма"))
        self.get.side_effect = None
        response = requests.Response()
        for status, expected in (
            (401, "API-ключ"),
            (429, "ограничил"),
            (503, "вернул ошибку"),
        ):
            with self.subTest(status=status):
                response.status_code = status
                self.get.return_value = response
                self.assertIn(expected, self.send("Драма"))

    def test_missing_optional_movie_fields(self):
        self.get.return_value.json.return_value = {
            "docs": [{"id": 1, "rating": None}]
        }
        for expected in (
            "Без названия",
            "год неизвестен",
            "нет данных",
            "Описание отсутствует",
        ):
            self.assertIn(expected, self.send("Фильм"))

    def test_database_error_is_reported(self):
        with patch.object(
            bot, "get_user_settings", side_effect=sqlite3.OperationalError()
        ):
            with self.assertLogs(level="WARNING"):
                self.assertIn("Не удалось", self.send("/filters"))

    def test_missing_tokens_stop_startup(self):
        with (
            patch("config.TELEGRAM_TOKEN", None),
            patch("config.KINOPOISK_TOKEN", None),
        ):
            with self.assertLogs(level="ERROR") as logs:
                self.assertEqual(run.main(), 1)
        self.assertIn("TELEGRAM_TOKEN", logs.output[0])
        self.assertIn("KINOPOISK_TOKEN", logs.output[0])
