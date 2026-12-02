"""Holidays the club never meets on. Recurring events skip these days on the schedule."""

import datetime


def _christmas_eve(year):
    return datetime.date(year, 12, 24)


def _christmas(year):
    return datetime.date(year, 12, 25)


def _new_years_eve(year):
    return datetime.date(year, 12, 31)


def _thanksgiving(year):
    """Fourth Thursday of November."""
    november_first = datetime.date(year, 11, 1)
    first_thursday = november_first + datetime.timedelta(
        days=(3 - november_first.weekday()) % 7
    )
    return first_thursday + datetime.timedelta(weeks=3)


CLOSED_HOLIDAYS = {
    "Thanksgiving": _thanksgiving,
    "Christmas Eve": _christmas_eve,
    "Christmas": _christmas,
    "New Year's Eve": _new_years_eve,
}

# Shown on the schedule in place of an event icon
HOLIDAY_ICONS = {
    "Thanksgiving": "🦃",
    "Christmas Eve": "🎁",
    "Christmas": "🎄",
    "New Year's Eve": "🥂",
}


def closed_holiday(date):
    """Return the name of the holiday the club is closed for on `date`, or None."""
    for name, date_in_year in CLOSED_HOLIDAYS.items():
        if date_in_year(date.year) == date:
            return name
    return None
