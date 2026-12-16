"""Posting messages as the club's Discord bot.

https://discord.com/developers/docs/resources/message#create-message
"""

import logging

import requests
from django.conf import settings

from helpers.external_writes import require_external_writes

logger = logging.getLogger(__name__)

API_BASE = "https://discord.com/api/v10"

# https://discord.com/developers/docs/topics/opcodes-and-status-codes#json-json-error-codes
MISSING_ACCESS = 50001
MISSING_PERMISSIONS = 50013
UNKNOWN_CHANNEL = 10003


class DiscordPostError(Exception):
    """Discord didn't take the message. The text is meant for an organizer to act on."""


def post_to_channel(
    channel_id: str, *, content: str | None = None, embeds: list[dict] | None = None
) -> None:
    """Post a message as the bot in `channel_id`. Raises DiscordPostError if it doesn't go through."""
    require_external_writes("Posting to Discord")
    # Secrets created with `echo ... | gcloud secrets create` keep a trailing newline.
    token = settings.DISCORD_BOT_TOKEN.strip()
    if not token:
        raise DiscordPostError(
            "The site isn't connected to the Discord bot yet (its token isn't set), "
            "so nothing was posted."
        )

    body = {"allowed_mentions": {"parse": []}}
    if content is not None:
        body["content"] = content
    if embeds is not None:
        body["embeds"] = embeds

    try:
        response = requests.post(
            f"{API_BASE}/channels/{channel_id}/messages",
            headers={"Authorization": f"Bot {token}"},
            json=body,
            timeout=10,
        )
    except requests.RequestException as e:
        logger.warning("Couldn't reach Discord: %s", type(e).__name__)
        raise DiscordPostError(
            "The site couldn't reach Discord. Try again in a minute."
        ) from None

    if 200 <= response.status_code < 300:
        return
    raise DiscordPostError(_explain(response))


def _explain(response) -> str:
    try:
        error = response.json()
    except ValueError:
        error = {}
    code = error.get("code")
    if response.status_code == 401:
        return (
            "Discord rejected the site's bot token (it's wrong or was reset). "
            "Ask the developer to update the DISCORD_BOT_TOKEN secret."
        )
    if code in (MISSING_ACCESS, MISSING_PERMISSIONS) or response.status_code == 403:
        return (
            "The bot doesn't have permission to post in that channel. In Discord, check that "
            "the bot can see the channel and has Send Messages and Embed Links."
        )
    if code == UNKNOWN_CHANNEL or response.status_code == 404:
        return (
            "Discord says that channel doesn't exist. Right-click the channel in Discord, "
            "choose Copy Link, and paste it into the event again."
        )
    detail = error.get("message") or "no details"
    return (
        f"Discord didn't accept the message (status {response.status_code}: {detail})."
    )
