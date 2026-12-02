import random

import requests

from config import KINOPOISK_REGION, KINOPOISK_TOKEN

API_HOST = (
    "eu-api.poiskkino.dev" if KINOPOISK_REGION == "eu" else "api.poiskkino.dev"
)
API_URL = f"https://{API_HOST}/v1.5/movie"
DEFAULT_RATING = "6.5-10"


class MovieAPIError(RuntimeError):
    """Ошибка при обращении к сервису фильмов."""


def request_movies(path, params):
    try:
        response = requests.get(
            API_URL + path,
            headers={"X-API-KEY": KINOPOISK_TOKEN},
            params=params,
            timeout=10,
        )
        response.raise_for_status()
    except requests.Timeout as error:
        raise MovieAPIError("Сервис фильмов не ответил вовремя.") from error
    except requests.HTTPError as error:
        status = getattr(error.response, "status_code", None)
        if status == 401:
            message = "Сервис фильмов отклонил API-ключ."
        elif status in (403, 429):
            message = "Сервис фильмов ограничил запросы. Попробуй позже."
        else:
            message = "Сервис фильмов вернул ошибку. Попробуй позже."
        raise MovieAPIError(message) from error
    except requests.RequestException as error:
        message = "Не удалось связаться с сервисом фильмов."
        raise MovieAPIError(message) from error

    invalid_response = "Сервис фильмов вернул некорректный ответ."
    try:
        data = response.json()
    except ValueError as error:
        raise MovieAPIError(invalid_response) from error
    if not isinstance(data, dict) or not isinstance(data.get("docs"), list):
        raise MovieAPIError(invalid_response)
    movies = [
        movie
        for movie in data["docs"]
        if isinstance(movie, dict)
        and type(movie.get("id")) is int
        and movie["id"] > 0
    ]
    if data["docs"] and not movies:
        raise MovieAPIError(invalid_response)
    return movies


def find_by_genre(genre, settings):
    params = {
        "genres.name": genre,
        "rating.kp": settings.get("rating", DEFAULT_RATING),
        "limit": 20,
    }
    if settings.get("year"):
        params["year"] = settings["year"]
    if settings.get("movies_only"):
        params["typeNumber"] = 1
    movies = request_movies("", params)
    return random.choice(movies) if movies else None


def search_title(query):
    return request_movies("/search", {"query": query, "limit": 3})[:3]
