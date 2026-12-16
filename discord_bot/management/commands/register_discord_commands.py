"""Tell Discord which slash commands the bot has (discord_bot.commands.COMMANDS).

Run it from your own machine whenever COMMANDS changes, once per Discord application:

    DISCORD_APPLICATION_ID=... DISCORD_BOT_TOKEN=... uv run python manage.py register_discord_commands

The ID and token are read from the environment rather than settings on purpose: the deployed
site never needs them, so they stay out of it.
"""

import os

import requests
from django.core.management.base import BaseCommand, CommandError

from discord_bot.commands import COMMANDS

API_URL = "https://discord.com/api/v10/applications/{application_id}/commands"


class Command(BaseCommand):
    help = "Register the bot's slash commands with Discord (replaces the existing set)."

    def handle(self, *args, **options):
        application_id = os.environ.get("DISCORD_APPLICATION_ID")
        token = os.environ.get("DISCORD_BOT_TOKEN")
        if not (application_id and token):
            raise CommandError(
                "Set DISCORD_APPLICATION_ID and DISCORD_BOT_TOKEN in the environment."
            )

        # PUT replaces the application's whole command list with COMMANDS
        response = requests.put(
            API_URL.format(application_id=application_id),
            headers={"Authorization": f"Bot {token}"},
            json=COMMANDS,
            timeout=10,
        )
        if not 200 <= response.status_code < 300:
            raise CommandError(
                f"Discord refused the commands ({response.status_code}): {response.text}"
            )

        names = ", ".join(f"/{command['name']}" for command in COMMANDS)
        self.stdout.write(self.style.SUCCESS(f"Registered {names}"))
