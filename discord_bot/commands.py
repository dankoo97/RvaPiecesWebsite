"""The bot's slash commands: what Discord is told they are, and how each one is answered.

Each handler takes the interaction payload Discord sent and returns the JSON body to reply with.
https://discord.com/developers/docs/interactions/receiving-and-responding
"""

import datetime

from django.urls import reverse
from django.utils import timezone

from events.models import Announcement, Event
from events.upcoming import (
    WINDOW_DAYS,
    describe,
    describe_featured,
    featured,
    format_day,
    format_time,
    next_meeting,
    upcoming,
)
from helpers.urls import absolute_url as site_url

# Registered with Discord by `manage.py register_discord_commands`. Rerun it after changing these.
COMMANDS = [
    {"name": "schedule", "type": 1, "description": "What's coming up at RVA Pieces"},
    {
        "name": "event",
        "type": 1,
        "description": "Link to an RVA Pieces event",
        "options": [
            {
                "name": "name",
                "type": 3,
                "description": "Which event",
                "required": False,
                "autocomplete": True,
            }
        ],
    },
]

# Response types and flags
CHANNEL_MESSAGE = 4
AUTOCOMPLETE_RESULT = 8
EPHEMERAL = 64  # only the person who ran the command sees the reply
MAX_CHOICES = 25  # Discord's limit for autocomplete suggestions
MAX_DESCRIPTION = 4096  # Discord's limit for an embed description
TRIMMED = "…and more on the full schedule"

NOT_FOUND = "I couldn't find that event. Try /schedule to see everything coming up."
WHICH_EVENT = (
    "Which event? Start typing a name, or use /schedule to see everything coming up."
)
UNKNOWN_COMMAND = "I don't know that command."
NOTHING_SCHEDULED = f"Nothing scheduled in the next {WINDOW_DAYS} days."
SOMETHING_WENT_WRONG = "Something went wrong on my end. Try /schedule in the meantime."

EMBED_COLOR = 0x1F4E79


def _format_meeting(when: datetime.datetime) -> str:
    # e.g. "Tue Nov 24, 6:00 PM"
    return f"{format_day(when)}, {format_time(when)}"


def event_embed(event: Event) -> dict:
    """A Discord embed (card) describing `event` with a link to its page."""
    fields = []
    if when := next_meeting(event):
        fields.append({"name": "Next", "value": _format_meeting(when), "inline": True})
    if event.location:
        fields.append({"name": "Location", "value": event.location, "inline": True})
    links = [
        f"[{label}]({url})"
        for label, url in (
            ("Pairings", event.tournament_pairings_link),
            ("Standings", event.tournament_standings_link),
        )
        if url
    ]
    if links:
        fields.append({"name": "Links", "value": " · ".join(links)})

    embed = {
        "title": event.name,
        "url": site_url(event.get_absolute_url()),
        "description": event.short_description,
        "color": EMBED_COLOR,
        "fields": fields,
    }
    if event.icon:
        embed["thumbnail"] = {"url": site_url(event.icon.url)}
    return embed


def _options(interaction: dict) -> dict:
    return {
        option["name"]: option.get("value")
        for option in interaction.get("data", {}).get("options", [])
    }


def private_reply(content: str) -> dict:
    """A reply only the person who ran the command sees."""
    return {"type": CHANNEL_MESSAGE, "data": {"content": content, "flags": EPHEMERAL}}


def _find_event(name: str) -> Event | None:
    """A published event by slug (what autocomplete sends) or, failing that, by exact name."""
    events = Event.objects.public()
    return events.filter(slug=name).first() or events.filter(name__iexact=name).first()


def _channel_event(channel_id: str | None) -> Event | None:
    """The published event whose Discord channel this is, if any."""
    if not channel_id:
        return None
    return (
        Event.objects.public()
        .filter(discord_channel_id=channel_id)
        .order_by("-published_at")
        .first()
    )


def schedule_embed() -> dict:
    """A card with announcements, the coming week, featured events and a schedule link."""
    schedule_link = site_url(reverse("schedule"))

    def event_link(event: Event) -> str:
        return site_url(event.get_absolute_url())

    week = upcoming()
    parts = []
    announcements = Announcement.objects.filter(expires__gt=timezone.now())
    if announcements:
        parts.append("\n".join(f"📣 {a.content}" for a in announcements))
    parts.append(
        "\n".join(describe(item, link=event_link) for item in week) or NOTHING_SCHEDULED
    )
    if featured_items := featured(exclude=[item.event for item in week if item.event]):
        parts.append(
            "\n".join(
                ["**Featured**"]
                + [describe_featured(item, link=event_link) for item in featured_items]
            )
        )
    return {
        "title": "Coming up at RVA Pieces",
        "url": schedule_link,
        "description": _fit_description(
            "\n\n".join(parts), f"[Full schedule]({schedule_link})"
        ),
        "color": EMBED_COLOR,
    }


def _fit_description(body: str, footer: str) -> str:
    """`body` then `footer`, cutting whole lines from the end of `body` to stay within
    Discord's description limit (over it, Discord fails the whole reply)."""
    full = f"{body}\n\n{footer}"
    if len(full) <= MAX_DESCRIPTION:
        return full
    cut_off = f"\n{TRIMMED}\n\n{footer}"
    kept = body[: MAX_DESCRIPTION - len(cut_off)]
    kept = kept[: kept.rfind("\n")] if "\n" in kept else kept
    return kept.rstrip() + cut_off


def handle_command(interaction: dict) -> dict:
    """The reply to a slash command."""
    command = interaction.get("data", {}).get("name")
    if command == "schedule":
        return {"type": CHANNEL_MESSAGE, "data": {"embeds": [schedule_embed()]}}
    if command == "event":
        if name := (_options(interaction).get("name") or "").strip():
            event = _find_event(name)
            if event is None:
                return private_reply(NOT_FOUND)
        else:
            event = _channel_event(interaction.get("channel_id"))
            if event is None:
                return private_reply(WHICH_EVENT)
        return {"type": CHANNEL_MESSAGE, "data": {"embeds": [event_embed(event)]}}
    return private_reply(UNKNOWN_COMMAND)


def handle_autocomplete(interaction: dict) -> dict:
    """Published events whose names contain what the member has typed so far."""
    options = interaction.get("data", {}).get("options", [])
    typed = next(
        (str(option.get("value") or "") for option in options if option.get("focused")),
        "",
    )
    events = (
        Event.objects.public()
        .filter(name__icontains=typed.strip())
        .order_by("-is_promoted", "name")[:MAX_CHOICES]
    )
    return {
        "type": AUTOCOMPLETE_RESULT,
        "data": {
            "choices": [{"name": event.name, "value": event.slug} for event in events]
        },
    }
