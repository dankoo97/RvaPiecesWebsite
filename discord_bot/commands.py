"""The bot's slash commands: what Discord is told they are, and how each one is answered.

Each handler takes the interaction payload Discord sent and returns the JSON body to reply with.
https://discord.com/developers/docs/interactions/receiving-and-responding
"""

import datetime

from django.conf import settings
from django.utils import timezone

from events.calendar_feed import event_occurrences
from events.models import Event

# Registered with Discord by `manage.py register_discord_commands`. Rerun it after changing these.
COMMANDS = [
    {"name": "schedule", "type": 1, "description": "Link to the RVA Pieces schedule"},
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

NOT_FOUND = "I couldn't find that event. Try /schedule to see everything coming up."
WHICH_EVENT = (
    "Which event? Start typing a name, or use /schedule to see everything coming up."
)
UNKNOWN_COMMAND = "I don't know that command."
SOMETHING_WENT_WRONG = "Something went wrong on my end. Try /schedule in the meantime."

# How far ahead to look for an event's next meeting
NEXT_MEETING_WINDOW = datetime.timedelta(days=180)
EMBED_COLOR = 0x1F4E79


def site_url(path_or_url: str) -> str:
    """An absolute link to `path_or_url` on this deployment; absolute URLs pass through."""
    if path_or_url.startswith(("http://", "https://")):
        return path_or_url
    return settings.SITE_URL + path_or_url


def next_meeting(event: Event) -> datetime.datetime | None:
    """When `event` next meets (local time), skipping closed holidays, or None."""
    now = timezone.now()
    occurrences = event_occurrences(event, now, now + NEXT_MEETING_WINDOW)
    return occurrences[0][0] if occurrences else None


def _format_meeting(when: datetime.datetime) -> str:
    # e.g. "Tue Nov 24, 6:00 PM", built by hand because %-I isn't portable
    return f"{when:%a %b} {when.day}, {when.hour % 12 or 12}:{when:%M %p}"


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


def handle_command(interaction: dict) -> dict:
    """The reply to a slash command."""
    command = interaction.get("data", {}).get("name")
    if command == "schedule":
        return {
            "type": CHANNEL_MESSAGE,
            "data": {
                "content": f"Here's the schedule: {site_url('/events/schedule/')}"
            },
        }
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
