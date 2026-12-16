import re

from django import forms
from django.core.exceptions import ValidationError

from events.models import Event

CHANNEL_LINK = re.compile(
    r"^https://(?:(?:canary|ptb)\.)?discord(?:app)?\.com/channels/(?:\d+|@me)/(\d+)(?:/\d+)?/?$"
)


def parse_channel_id(value: str | None) -> str | None:
    """The channel ID from a pasted Discord channel (or message) link, or a bare ID."""
    value = (value or "").strip()
    if not value:
        return None
    if value.isdigit():
        return value
    if match := CHANNEL_LINK.match(value):
        return match.group(1)
    raise ValidationError(
        "Paste the channel's link (right-click the channel in Discord → Copy Link) or its ID."
    )


class EventAdminForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = "__all__"

    def clean_discord_channel_id(self):
        return parse_channel_id(self.cleaned_data.get("discord_channel_id"))
