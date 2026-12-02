"""Deutsche Schreibweisen für Tage, Zeiten und Anzahlen in den Begründungen."""

from datetime import date

_WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
_NUMBERS = ["kein", "ein", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun"]


def day_text(day: date) -> str:
    """Mittwoch, 25.11."""
    return f"{_WEEKDAYS[day.weekday()]}, {day:%d.%m.}"


def weekday_text(weekday: int) -> str:
    """0 → "Montag" """
    return _WEEKDAYS[weekday]


def dates_text(days: list[date]) -> str:
    """11.11., 18.11., 25.11."""
    return ", ".join(f"{day:%d.%m.}" for day in days)


def minutes_text(minutes: float) -> str:
    """38 → "38 min", 87 → "1:27 h" """
    total = round(minutes)
    return f"{total} min" if total < 60 else f"{total // 60}:{total % 60:02} h"


def runs_text(count: int) -> str:
    """0 → "kein Lauf", 1 → "ein Lauf", 2 → "zwei Läufe" """
    number = _NUMBERS[count] if count < len(_NUMBERS) else str(count)
    return f"{number} {'Lauf' if count < 2 else 'Läufe'}"


def days_before_text(days: int) -> str:
    """1 → "am Tag davor", 2 → "2 Tage vorher" """
    return "am Tag davor" if days == 1 else f"{days} Tage vorher"
