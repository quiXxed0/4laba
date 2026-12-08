import argparse
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
CONFIG_FILE = ROOT / "config.json"
SETTINGS_FILE = ROOT / "settings.json"
FLIGHT_API = "https://api.aviationstack.com/v1/flights"
AIRPORT = re.compile(r"[A-Z]{3}")
FLIGHT = re.compile(r"[A-Z0-9]{2}[0-9]{1,4}[A-Z]?")
MENU = [
    ["По номеру", "По маршруту"],
    ["Мой аэропорт", "Настройки"],
]
HELP = (
    "Бот «Авиарейсы»\n"
    "LH400 — поиск по номеру рейса\n"
    "FRA JFK — поиск рейсов по маршруту\n"
    "FRA — вылеты из аэропорта\n"
    "/airport FRA — запомнить свой аэропорт\n"
    "/limit 3 — показывать до 3 рейсов (можно от 1 до 10)\n"
    "/settings — показать настройки"
)
STATUS = {
    "scheduled": "по расписанию",
    "active": "в полёте",
    "landed": "приземлился",
    "cancelled": "отменён",
    "diverted": "изменён маршрут",
    "incident": "происшествие",
}


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return default


def save_settings(settings):
    temp = SETTINGS_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(SETTINGS_FILE)


def fetch_json(url, payload=None, timeout=12):
    if payload is None:
        request = Request(url)
    else:
        body = json.dumps(payload).encode("utf-8")
        request = Request(url, data=body, headers={"Content-Type": "application/json"})

    with urlopen(request, timeout=timeout) as response:
        return json.load(response)


def demo_flights():
    # Учебный ответ той же структуры, что и у API.
    rows = []
    for number, origin, destination, departure, arrival in [
        ("LH400", "FRA", "JFK", "10:55+01:00", "13:45-05:00"),
        ("LH404", "FRA", "JFK", "17:10+01:00", "20:05-05:00"),
        ("LH900", "FRA", "LHR", "14:00+01:00", "14:45+00:00"),
    ]:
        rows.append({
            "flight": {"iata": number},
            "airline": {"name": "Lufthansa"},
            "flight_status": "scheduled",
            "departure": {"iata": origin, "scheduled": f"2026-01-15T{departure}"},
            "arrival": {"iata": destination, "scheduled": f"2026-01-15T{arrival}"},
        })
    return rows


def find_flights(query, limit, key):
    if key:
        params = {"access_key": key, "limit": limit, **query}
        response = fetch_json(f"{FLIGHT_API}?{urlencode(params)}")
        rows = response.get("data")
        if not isinstance(rows, list) or response.get("error"):
            raise ValueError("Неверный ответ Aviationstack.")
        return rows[:limit]

    rows = demo_flights()
    for field, value in query.items():
        section = {"flight_iata": "flight", "dep_iata": "departure", "arr_iata": "arrival"}
        rows = [row for row in rows if row[section[field]]["iata"] == value]
    return rows[:limit]


def format_flight(row):
    flight = row.get("flight") or {}
    airline = row.get("airline") or {}
    departure = row.get("departure") or {}
    arrival = row.get("arrival") or {}
    status = row.get("flight_status")
    return (
        f"{flight.get('iata') or 'Без номера'} — {airline.get('name') or 'без авиакомпании'}\n"
        f"{departure.get('iata') or '—'} → {arrival.get('iata') or '—'}\n"
        f"Вылет — {departure.get('scheduled') or 'нет данных'}\n"
        f"Прилёт — {arrival.get('scheduled') or 'нет данных'}\n"
        f"Статус — {STATUS.get(status, status or 'нет данных')}"
    )


def answer(text, user_id, settings, key):
    text = text.strip().upper()
    parts = text.split()
    command = parts[0].split("@")[0] if parts else ""
    user = settings.get(str(user_id), {})
    airport = user.get("airport")
    limit = user.get("limit", 5)

    if not text or command in {"/START", "/HELP"}:
        return HELP
    if text == "ПО НОМЕРУ":
        return "Введи номер рейса, например LH400."
    if text == "ПО МАРШРУТУ":
        return "Введи два кода аэропорта через пробел, например FRA JFK."
    if command == "/SETTINGS" or text == "НАСТРОЙКИ":
        return f"Мой аэропорт — {airport or 'не задан'}\nПоказывать до {limit} рейсов."

    if command == "/AIRPORT":
        if len(parts) != 2 or not AIRPORT.fullmatch(parts[1]):
            return "Введи трёхбуквенный код, например /airport FRA."
        user = {**user, "airport": parts[1]}
        settings[str(user_id)] = user
        save_settings(settings)
        return f"Запомнил аэропорт {parts[1]}."

    if command == "/LIMIT":
        if len(parts) != 2 or not re.fullmatch(r"[1-9]|10", parts[1]):
            return "Укажи число от 1 до 10, например /limit 3."
        settings[str(user_id)] = {**user, "limit": int(parts[1])}
        save_settings(settings)
        return f"Теперь покажу до {parts[1]} рейсов."

    if text == "МОЙ АЭРОПОРТ" or command == "/MY":
        if not airport:
            return "Сначала укажи аэропорт, например /airport FRA."
        query = {"dep_iata": airport}
    elif len(parts) == 2 and all(AIRPORT.fullmatch(code) for code in parts):
        if parts[0] == parts[1]:
            return "Коды аэропортов должны быть разными."
        query = {"dep_iata": parts[0], "arr_iata": parts[1]}
    elif AIRPORT.fullmatch(text):
        query = {"dep_iata": text}
    elif FLIGHT.fullmatch("".join(parts)):
        query = {"flight_iata": "".join(parts)}
    else:
        return "Не понял запрос. Для примеров введи /help."

    label = "" if key else "Расписание\n\n"
    try:
        rows = find_flights(query, limit, key)
        if not rows:
            return label + "По такому запросу рейсов не найдено."
        return label + "\n\n".join(format_flight(row) for row in rows)
    except (OSError, ValueError, TypeError, AttributeError):
        return "Не удалось получить рейсы. Проверь интернет, ключ и лимит Aviationstack."


def telegram(token, method, **params):
    response = fetch_json(f"https://api.telegram.org/bot{token}/{method}", params, 35)
    if not response.get("ok"):
        raise ValueError("Ошибка Telegram Bot API.")
    return response["result"]


def run_bot(token, key, settings):
    try:
        bot = telegram(token, "getMe")
    except (OSError, ValueError):
        print("Telegram не ответил. Проверь токен и подключение к интернету.")
        return

    print(f"Бот @{bot['username']} запущен. Для выхода нажми Ctrl+C.")
    offset = 0
    while True:
        try:
            updates = telegram(token, "getUpdates", offset=offset, timeout=25,
                               allowed_updates=["message"])
            for update in updates:
                msg = update.get("message", {})
                chat = msg.get("chat", {})
                sender = msg.get("from", {})
                if chat.get("type") == "private" and sender.get("id") and msg.get("text"):
                    try:
                        reply = answer(msg["text"], sender["id"], settings, key)
                    except OSError:
                        reply = "Не получилось сохранить настройки."
                    telegram(token, "sendMessage", chat_id=chat["id"], text=reply,
                             reply_markup={"keyboard": MENU, "resize_keyboard": True})
                offset = update["update_id"] + 1
        except (OSError, ValueError):
            print("Ошибка связи с Telegram. Повтор через 5 секунд.")
            time.sleep(5)


def run_console(settings):
    print("Деморежим в консоли. Введи exit для выхода.\n")
    print(HELP)
    while True:
        try:
            text = input("\nЗапрос: ")
            if text.strip().lower() == "exit":
                return
            print(answer(text, "demo", settings, ""))
        except OSError:
            print("Не получилось сохранить настройки.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Авиарейсы")
    parser.add_argument("--demo", action="store_true", help="показать бота с учебными данными")
    args = parser.parse_args()
    try:
        config = read_json(CONFIG_FILE, {})
        settings = read_json(SETTINGS_FILE, {})
        if not isinstance(config, dict) or not isinstance(settings, dict):
            raise ValueError
        token = os.environ.get("TELEGRAM_BOT_TOKEN") or config.get("telegram_token", "")
        key = os.environ.get("AVIATIONSTACK_KEY") or config.get("aviationstack_key", "")
        if args.demo or not token:
            run_console(settings)
        elif not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
            print("Проверь формат Telegram-токена в config.json.")
        else:
            run_bot(token, key, settings)
    except (KeyboardInterrupt, EOFError):
        print("\nЗавершено.")
    except (OSError, ValueError, TypeError):
        print("Проверь формат файлов config.json и settings.json.")
