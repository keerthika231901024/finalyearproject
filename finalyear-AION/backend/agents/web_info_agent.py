"""WebInfoAgent: quick everyday answers.

* weather for a city (Open-Meteo, a free public service; only the city name is sent);
* open a website in the default browser ("open YouTube", "open Gmail");
* Google search in the default browser;
* the current time and date (on this PC);
* calculations ("what is 15% of 2400") with a safe arithmetic evaluator:
  the expression is parsed, never executed as code.
"""

from __future__ import annotations

import ast
import math
import operator
import re
import webbrowser
from datetime import datetime
from typing import Any, Callable
from urllib.parse import quote_plus, urlparse

import httpx

from backend.agents.base_agent import BaseAgent

SITES = {
    "youtube": "https://www.youtube.com", "gmail": "https://mail.google.com", "google": "https://www.google.com",
    "maps": "https://www.google.com/maps", "google maps": "https://www.google.com/maps",
    "whatsapp web": "https://web.whatsapp.com", "facebook": "https://www.facebook.com",
    "instagram": "https://www.instagram.com", "twitter": "https://x.com", "x": "https://x.com",
    "linkedin": "https://www.linkedin.com", "wikipedia": "https://www.wikipedia.org",
    "amazon": "https://www.amazon.in", "flipkart": "https://www.flipkart.com", "netflix": "https://www.netflix.com",
    "github": "https://github.com", "chatgpt": "https://chatgpt.com", "news": "https://news.google.com",
    "google news": "https://news.google.com", "drive": "https://drive.google.com",
    "google drive": "https://drive.google.com", "translate": "https://translate.google.com",
    "google translate": "https://translate.google.com", "outlook": "https://outlook.live.com",
    "spotify": "https://open.spotify.com", "hotstar": "https://www.hotstar.com",
    "prime video": "https://www.primevideo.com", "irctc": "https://www.irctc.co.in",
}

WEATHER_CODES = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
    66: "freezing rain", 67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "rain showers", 81: "rain showers", 82: "violent rain showers", 85: "snow showers", 86: "snow showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail",
}

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {"sqrt": math.sqrt, "round": round, "abs": abs}


def site_url(name: str) -> str | None:
    key = name.lower().strip().removesuffix(".com").strip()
    if key in SITES:
        return SITES[key]
    if re.fullmatch(r"(https?://)?[\w-]+(\.[\w-]+)+(/\S*)?", name.strip()):
        return name if name.startswith("http") else "https://" + name.strip()
    return None


def normalise_expression(text: str) -> str:
    t = re.sub(r"^\s*(?:the|a)\s+", "", text.lower())
    t = re.sub(r"\s*(?:percent|per cent)\b", "%", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*%\s*of\s*(\d+(?:\.\d+)?)", r"(\1/100*\2)", t)
    words = {"plus": "+", "minus": "-", "times": "*", "multiplied by": "*", "into": "*", "x": "*",
             "divided by": "/", "by": "/", "over": "/", "to the power of": "**", "power": "**", "squared": "**2",
             "cubed": "**3", "mod": "%", "modulo": "%"}
    for word in sorted(words, key=len, reverse=True):
        t = re.sub(rf"(?<=[\d)\s]){re.escape(word)}(?=[\s\d(])" if word == "x" else rf"\b{re.escape(word)}\b",
                   f" {words[word]} ", t)
    t = re.sub(r"square root of\s*(\d+(?:\.\d+)?)", r"sqrt(\1)", t)
    t = t.replace("×", "*").replace("÷", "/").replace("^", "**").replace(",", "")
    return t.strip(" ?=")


def safe_eval(expression: str) -> float:
    tree = ast.parse(expression, mode="eval")

    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("Exponent too large")
            return _OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS
                and not node.keywords and len(node.args) == 1):
            return _FUNCS[node.func.id](ev(node.args[0]))
        raise ValueError("Only numbers and + - * / % ** and sqrt are allowed")

    return ev(tree)


class WebInfoAgent(BaseAgent):
    """Weather, websites, Google search, the time and calculations."""

    name = "WebInfoAgent"
    EXECUTABLE_ACTIONS = frozenset({"get_weather", "open_website", "google_search", "current_time", "calculate"})

    def __init__(self, fetch_json: Callable[[str, dict], dict] | None = None,
                 browser: Callable[[str], Any] | None = None, clock: Callable[[], datetime] | None = None) -> None:
        self._get = fetch_json or self._http_json
        self._browse = browser or webbrowser.open
        self._now = clock or datetime.now

    @staticmethod
    def _http_json(url: str, params: dict) -> dict:
        r = httpx.get(url, params=params, timeout=8)
        r.raise_for_status()
        return r.json()

    def get_weather(self, city: str) -> dict[str, Any]:
        city = city.strip()
        if not city:
            raise ValueError("Say which city, for example \"weather in Chennai\".")
        geo = self._get("https://geocoding-api.open-meteo.com/v1/search",
                        {"name": city, "count": 1, "language": "en", "format": "json"})
        places = geo.get("results") or []
        if not places:
            return {"action": "get_weather", "status": "FAILED", "error": "Unknown place",
                    "message": f"I couldn't find a place called {city}."}
        p = places[0]
        data = self._get("https://api.open-meteo.com/v1/forecast", {
            "latitude": p["latitude"], "longitude": p["longitude"], "timezone": "auto",
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
            "forecast_days": 3})
        cur = data.get("current") or {}
        daily = data.get("daily") or {}
        sky = WEATHER_CODES.get(cur.get("weather_code"), "")
        place = ", ".join(x for x in (p.get("name"), p.get("admin1"), p.get("country")) if x)
        days = []
        for i, day in enumerate(daily.get("time") or []):
            days.append({"date": day, "max": daily["temperature_2m_max"][i], "min": daily["temperature_2m_min"][i],
                         "rain_chance": (daily.get("precipitation_probability_max") or [None] * 9)[i],
                         "sky": WEATHER_CODES.get(daily["weather_code"][i], "")})
        rain = days[0]["rain_chance"] if days else None
        message = (f"{place}: {round(cur.get('temperature_2m', 0))}°C, {sky}"
                   f" (feels like {round(cur.get('apparent_temperature', 0))}°C)."
                   + (f" Today {round(days[0]['min'])}–{round(days[0]['max'])}°C" if days else "")
                   + (f", {rain}% chance of rain." if rain is not None else "."))
        return {"action": "get_weather", "status": "COMPLETED", "place": place, "message": message,
                "current": {"temperature": cur.get("temperature_2m"), "feels_like": cur.get("apparent_temperature"),
                            "humidity": cur.get("relative_humidity_2m"), "wind_kmh": cur.get("wind_speed_10m"),
                            "sky": sky},
                "forecast": days, "source": "Open-Meteo (open-meteo.com)"}

    def open_website(self, url: str) -> dict[str, Any]:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Only web addresses (http/https) can be opened.")
        self._browse(url)
        return {"action": "open_website", "status": "COMPLETED", "url": url,
                "message": f"Opened {parsed.netloc.removeprefix('www.')} in your browser."}

    def google_search(self, query: str) -> dict[str, Any]:
        if not query.strip():
            raise ValueError("Say what to search for.")
        url = f"https://www.google.com/search?q={quote_plus(query.strip())}"
        self._browse(url)
        return {"action": "google_search", "status": "COMPLETED", "url": url, "query": query,
                "message": f"Searching Google for \"{query.strip()}\"."}

    def current_time(self) -> dict[str, Any]:
        now = self._now()
        return {"action": "current_time", "status": "COMPLETED", "time": now.strftime("%I:%M %p").lstrip("0"),
                "date": now.strftime("%A, %d %B %Y"),
                "message": f"It's {now.strftime('%I:%M %p').lstrip('0')} on {now.strftime('%A, %d %B %Y')}."}

    def calculate(self, expression: str) -> dict[str, Any]:
        expr = normalise_expression(expression)
        if not expr or len(expr) > 200:
            raise ValueError("Say a calculation, for example \"what is 25 times 4\".")
        try:
            value = safe_eval(expr)
        except ZeroDivisionError as exc:
            raise ValueError("Can't divide by zero.") from exc
        except (SyntaxError, ValueError, TypeError, OverflowError) as exc:
            raise ValueError("I couldn't work that out. Try something like \"15% of 2400\".") from exc
        shown = int(value) if isinstance(value, float) and value.is_integer() else (
            round(value, 6) if isinstance(value, float) else value)
        return {"action": "calculate", "status": "COMPLETED", "expression": expr, "result": shown,
                "message": f"{expression.strip(' ?')} = {shown}"}

    def execute(self, action: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if action not in self.EXECUTABLE_ACTIONS:
            raise ValueError(f"Unsupported action: {action}")
        return getattr(self, action)(**parameters)
