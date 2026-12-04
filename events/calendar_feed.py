"""
The club's schedule as an iCalendar (.ics) feed that people can subscribe to.

Every meeting is written out as its own entry, worked out the same way as the schedule
page (holiday closures and admin exclusions included), rather than as a repeating rule.
Calendar apps then show exactly what the website shows, and Chessnut tournaments can
label the meetings that are their rounds.
"""

import datetime

from dateutil.rrule import rruleset
from django.utils import timezone
from icalendar import Calendar
from icalendar import Event as ICalEvent
from icalendar import vDuration

from events.holidays import closed_holiday

CALENDAR_NAME = "RVA Pieces"
PRODID = "-//RVA Pieces//Club schedule//EN"
DAYS_BEFORE = 30
DAYS_AFTER = 180
# How often calendar apps that honor it should re-check the feed
REFRESH_INTERVAL = datetime.timedelta(hours=6)


def event_occurrences(event, start, end):
    """
    Meetings of `event` that start between `start` and `end` (aware datetimes), as
    sorted (start, end) pairs in local time. `end` is None when the entry has no end time.
    Meetings on closed holidays are left out.
    """
    if not event.calendar:
        return []
    current_tz = timezone.get_current_timezone()

    occurrences = {}
    for calendar_event in event.calendar.events.all():
        rset = rruleset()
        rset.rdate(calendar_event.start_time)
        if calendar_event.recurrence_rule:
            rset.rrule(
                calendar_event.recurrence_rule.to_rrule(calendar_event.start_time)
            )
        for exclusion in calendar_event.exclusions.all():
            for exclusion_date in exclusion.get_all_dates():
                rset.exdate(exclusion_date)

        duration = (
            calendar_event.end_time - calendar_event.start_time
            if calendar_event.end_time
            else None
        )
        for occurrence in rset.between(start, end, inc=True):
            if timezone.is_naive(occurrence):
                occurrence = timezone.make_aware(occurrence, current_tz)
            occurrence = timezone.localtime(occurrence, current_tz)
            if closed_holiday(occurrence.date()):
                continue
            # Two calendar entries can produce the same meeting; keep one
            occurrences.setdefault(
                occurrence, occurrence + duration if duration else None
            )
    return sorted(occurrences.items())


def _parse_date(value):
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def chessnut_tournaments(event):
    """The event's Chessnut tournaments that have readable dates."""
    tournaments = []
    for chessnut_event in (event.chessnut_events or {}).get("events", []):
        start_date = _parse_date(chessnut_event.get("start_date"))
        if start_date is None:
            continue
        end_date = _parse_date(chessnut_event.get("end_date")) or start_date
        tournaments.append(
            {
                "name": chessnut_event.get("name") or event.name,
                "start_date": start_date,
                "end_date": end_date,
                "url": f"https://chessnut.club/e/{chessnut_event.get('slug')}"
                if chessnut_event.get("slug")
                else None,
            }
        )
    return tournaments


def _uid(*parts):
    return "-".join(str(part) for part in parts) + "@rvapieces.org"


def _description(*paragraphs):
    return "\n\n".join(paragraph for paragraph in paragraphs if paragraph)


def build_calendar(events, build_absolute_uri, now=None, name=CALENDAR_NAME):
    """Return the feed for `events` as bytes. `build_absolute_uri` turns a path into a URL."""
    now = now or timezone.now()
    start = now - datetime.timedelta(days=DAYS_BEFORE)
    end = now + datetime.timedelta(days=DAYS_AFTER)

    cal = Calendar()
    cal.add("prodid", PRODID)
    cal.add("version", "2.0")
    cal.add("calscale", "GREGORIAN")
    cal.add("method", "PUBLISH")
    cal.add("x-wr-calname", name)
    cal.add("x-wr-timezone", timezone.get_current_timezone_name())
    cal.add(
        "refresh-interval",
        vDuration(REFRESH_INTERVAL),
        parameters={"VALUE": "DURATION"},
    )
    cal.add("x-published-ttl", vDuration(REFRESH_INTERVAL))

    for event in events:
        event_url = build_absolute_uri(event.get_absolute_url())
        tournaments = chessnut_tournaments(event)
        tournaments_with_meetings = set()

        for occurrence_start, occurrence_end in event_occurrences(event, start, end):
            tournament = next(
                (
                    t
                    for t in tournaments
                    if t["start_date"] <= occurrence_start.date() <= t["end_date"]
                ),
                None,
            )
            ical_event = ICalEvent()
            ical_event.add(
                "uid",
                _uid(
                    event.slug,
                    occurrence_start.astimezone(datetime.timezone.utc).strftime(
                        "%Y%m%dT%H%M%SZ"
                    ),
                ),
            )
            ical_event.add("dtstamp", now)
            # UTC times need no VTIMEZONE definitions, and every calendar app reads them
            ical_event.add(
                "dtstart", occurrence_start.astimezone(datetime.timezone.utc)
            )
            if occurrence_end:
                ical_event.add(
                    "dtend", occurrence_end.astimezone(datetime.timezone.utc)
                )
            if tournament:
                tournaments_with_meetings.add(tournament["name"])
                ical_event.add("summary", tournament["name"])
                ical_event.add(
                    "description",
                    _description(
                        f"Part of {event.name}.",
                        tournament["url"] and f"Register: {tournament['url']}",
                        event_url,
                    ),
                )
            else:
                ical_event.add("summary", event.name)
                ical_event.add(
                    "description", _description(event.short_description, event_url)
                )
            if event.location:
                ical_event.add("location", event.location)
            ical_event.add("url", event_url)
            cal.add_component(ical_event)

        # A tournament outside the event's regular meetings still goes on the
        # calendar, as an all-day entry across its dates
        for tournament in tournaments:
            if tournament["name"] in tournaments_with_meetings:
                continue
            if not (
                start.date() <= tournament["end_date"]
                and tournament["start_date"] <= end.date()
            ):
                continue
            ical_event = ICalEvent()
            ical_event.add(
                "uid",
                _uid(event.slug, "tournament", tournament["start_date"].isoformat()),
            )
            ical_event.add("dtstamp", now)
            ical_event.add("dtstart", tournament["start_date"])
            ical_event.add("dtend", tournament["end_date"] + datetime.timedelta(days=1))
            ical_event.add("summary", tournament["name"])
            ical_event.add(
                "description",
                _description(
                    tournament["url"] and f"Register: {tournament['url']}", event_url
                ),
            )
            if event.location:
                ical_event.add("location", event.location)
            ical_event.add("url", event_url)
            cal.add_component(ical_event)

    return cal.to_ical()
