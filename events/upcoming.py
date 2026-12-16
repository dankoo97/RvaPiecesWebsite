"""What's coming up: the next week of meetings, holidays with no event, and featured events.

Shared by the Discord bot's /schedule card and the schedule page's link preview, and worked
out the same way as the schedule page and calendar feed (event_occurrences, closed_holiday),
so they always agree.
"""

import datetime
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from django.utils import timezone

from events.calendar_feed import event_occurrences
from events.holidays import closed_holiday
from events.models import Event

WINDOW_DAYS = 7
# How far ahead to look for an event's next meeting
NEXT_MEETING_DAYS = 180


@dataclass(frozen=True)
class UpcomingItem:
    """A meeting, or (with `holiday` set) a day with no event because of a holiday."""

    day: datetime.date
    start: datetime.datetime | None = None  # local time; None for holidays
    event: Event | None = None
    holiday: str | None = None


@dataclass(frozen=True)
class FeaturedItem:
    event: Event
    next: datetime.datetime | None


def format_day(day: datetime.date) -> str:
    """e.g. "Tue Nov 24" """
    return f"{day:%a %b} {day.day}"


def format_time(when: datetime.datetime) -> str:
    """e.g. "6:00 PM", built by hand because %-I isn't portable."""
    return f"{when.hour % 12 or 12}:{when:%M %p}"


def format_meeting(when: datetime.datetime) -> str:
    """e.g. "Tue Nov 24, 6:00 PM" """
    return f"{format_day(when)}, {format_time(when)}"


def _local_midnight(day: datetime.date) -> datetime.datetime:
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time()))


def next_meeting(
    event: Event, days: int = NEXT_MEETING_DAYS
) -> datetime.datetime | None:
    """When `event` next meets (local time), skipping closed holidays, or None."""
    now = timezone.now()
    occurrences = event_occurrences(event, now, now + datetime.timedelta(days=days))
    return occurrences[0][0] if occurrences else None


def upcoming(days: int = WINDOW_DAYS) -> list[UpcomingItem]:
    """Published events' meetings from midnight today for `days` days, plus holidays."""
    today = timezone.localdate()
    start = _local_midnight(today)
    # Midnight on the last day rather than start + N*24h, so DST changes don't shift it
    end = _local_midnight(today + datetime.timedelta(days=days))

    items = []
    for event in Event.objects.public().exclude(calendar=None):
        for when, _ in event_occurrences(event, start, end):
            if when < end:  # the lookup includes the end itself
                items.append(UpcomingItem(day=when.date(), start=when, event=event))
    for offset in range(days):
        day = today + datetime.timedelta(days=offset)
        if holiday := closed_holiday(day):
            items.append(UpcomingItem(day=day, holiday=holiday))

    return sorted(
        items,
        key=lambda item: (
            item.day,
            item.start is not None,  # a holiday comes first on its day
            item.start.timestamp() if item.start else 0,
            item.event.name if item.event else "",
        ),
    )


def featured(exclude: Iterable[Event] = ()) -> list[FeaturedItem]:
    """Published, promoted events (except `exclude`), soonest first; undated ones last."""
    excluded = {event.pk for event in exclude}
    items = [
        FeaturedItem(event=event, next=next_meeting(event))
        for event in Event.objects.public()
        .filter(is_promoted=True)
        .exclude(pk__in=excluded)
    ]
    return sorted(
        items,
        key=lambda item: (
            item.next is None,
            item.next.timestamp() if item.next else 0,
            item.event.name,
        ),
    )


def _label(event: Event, link: Callable[[Event], str] | None) -> str:
    label = f"[{event.name}]({link(event)})" if link else event.name
    return f"⭐ {label}" if event.is_promoted else label


def describe(item: UpcomingItem, link: Callable[[Event], str] | None = None) -> str:
    """One line, e.g. "Tue Nov 24 · 6:00 PM · Club Night" or "Thu Nov 26 · No event (Thanksgiving)".

    Holidays say "No event", never "Closed": the venue itself isn't closed.
    """
    if item.holiday:
        return f"{format_day(item.day)} · No event ({item.holiday})"
    return f"{format_day(item.day)} · {format_time(item.start)} · {_label(item.event, link)}"


def describe_featured(
    item: FeaturedItem, link: Callable[[Event], str] | None = None
) -> str:
    """e.g. "⭐ Winter Open · next Sat Jan 16", or "⭐ Winter Open" with no date."""
    label = _label(item.event, link)
    return f"{label} · next {format_day(item.next)}" if item.next else label
