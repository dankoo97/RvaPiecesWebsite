import datetime
import json
import os
from unittest.mock import Mock, patch

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from nacl.signing import SigningKey

from discord_bot.commands import (
    COMMANDS,
    NOT_FOUND,
    SOMETHING_WENT_WRONG,
    WHICH_EVENT,
    site_url,
)
from events.models import Announcement, Event
from events.tests import one_off_calendar

SIGNING_KEY = SigningKey.generate()
PUBLIC_KEY = SIGNING_KEY.verify_key.encode().hex()


def post_interaction(client, payload, *, key=SIGNING_KEY, timestamp="1700000000"):
    """POST `payload` to the interactions endpoint, signed the way Discord signs it."""
    body = json.dumps(payload).encode()
    signature = key.sign(timestamp.encode() + body).signature.hex()
    return client.post(
        reverse("discord_interactions"),
        body,
        content_type="application/json",
        HTTP_X_SIGNATURE_ED25519=signature,
        HTTP_X_SIGNATURE_TIMESTAMP=timestamp,
    )


@override_settings(DISCORD_PUBLIC_KEY=PUBLIC_KEY)
class InteractionEndpointTests(TestCase):
    def test_ping_gets_pong(self):
        response = post_interaction(self.client, {"type": 1})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"type": 1})

    def test_wrong_key_is_rejected(self):
        response = post_interaction(self.client, {"type": 1}, key=SigningKey.generate())
        self.assertEqual(response.status_code, 401)

    def test_missing_headers_are_rejected(self):
        response = self.client.post(
            reverse("discord_interactions"), "{}", content_type="application/json"
        )
        self.assertEqual(response.status_code, 401)

    def test_garbage_signature_is_rejected(self):
        response = self.client.post(
            reverse("discord_interactions"),
            "{}",
            content_type="application/json",
            HTTP_X_SIGNATURE_ED25519="not-hex",
            HTTP_X_SIGNATURE_TIMESTAMP="1",
        )
        self.assertEqual(response.status_code, 401)

    @override_settings(DISCORD_PUBLIC_KEY="")
    def test_unconfigured_key_rejects_everything(self):
        self.assertEqual(post_interaction(self.client, {"type": 1}).status_code, 401)

    def test_get_not_allowed(self):
        self.assertEqual(
            self.client.get(reverse("discord_interactions")).status_code, 405
        )

    def test_unknown_interaction_type_is_bad_request(self):
        self.assertEqual(post_interaction(self.client, {"type": 99}).status_code, 400)


NOW = datetime.datetime(2026, 11, 20, 12, tzinfo=datetime.UTC)


def club_night_calendar():
    """Tuesdays and Thursdays, 6-9pm Eastern, from Nov 3 2026 (as in events.tests)."""
    from recurring.models import CalendarEntry

    calendar_entry = CalendarEntry(name="Tuesdays and Thursdays")
    calendar_entry.from_dict(
        {
            "events": [
                {
                    "start_time": "2026-11-03T23:00:00+00:00",
                    "end_time": "2026-11-04T02:00:00+00:00",
                    "is_full_day": False,
                    "recurrence_rule": {
                        "frequency": "WEEKLY",
                        "interval": 1,
                        "byweekday": ["TU", "TH"],
                    },
                }
            ]
        }
    )
    return calendar_entry


@override_settings(DISCORD_PUBLIC_KEY=PUBLIC_KEY, SITE_URL="https://example.org")
class CommandTests(TestCase):
    def setUp(self):
        self.event = Event.objects.create(
            name="Club Night",
            short_description="Casual chess every week",
            location="Richmond, VA",
            is_published=True,
            calendar=club_night_calendar(),
            discord_channel_id="111",
            tournament_event_link="https://t.example/x",
            tournament_pairings_link="https://p.example/x",
        )
        now_patcher = patch("django.utils.timezone.now", return_value=NOW)
        now_patcher.start()
        self.addCleanup(now_patcher.stop)

    def command(self, command_name, channel_id="999", **options):
        response = post_interaction(
            self.client,
            {
                "type": 2,
                "channel_id": channel_id,
                "data": {
                    "name": command_name,
                    "options": [
                        {"name": k, "type": 3, "value": v} for k, v in options.items()
                    ],
                },
            },
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["type"], 4)
        return body["data"]

    @staticmethod
    def fields(embed):
        return {field["name"]: field["value"] for field in embed.get("fields", [])}

    def assert_private_reply(self, data, content):
        self.assertEqual(data["content"], content)
        self.assertEqual(data["flags"], 64)

    def schedule_card(self):
        data = self.command("schedule")
        self.assertNotIn("flags", data)
        return data["embeds"][0]

    def test_schedule_card(self):
        embed = self.schedule_card()
        self.assertEqual(embed["title"], "Coming up at RVA Pieces")
        self.assertEqual(embed["url"], "https://example.org/events/schedule/")
        self.assertEqual(
            embed["description"],
            "Tue Nov 24 · 6:00 PM · [Club Night](https://example.org/events/event/club-night/)\n"
            "Thu Nov 26 · No event (Thanksgiving)\n\n"
            "[Full schedule](https://example.org/events/schedule/)",
        )

    def test_schedule_card_announcements_first(self):
        Announcement.objects.create(
            content="No meeting Tuesday", expires=NOW + datetime.timedelta(days=1)
        )
        Announcement.objects.create(content="Old news", expires=None)
        description = self.schedule_card()["description"]
        self.assertTrue(
            description.startswith("📣 No meeting Tuesday\n\nTue Nov 24"), description
        )
        self.assertNotIn("Old news", description)

    def test_schedule_card_featured(self):
        Event.objects.create(
            name="Winter Open",
            is_published=True,
            is_promoted=True,
            calendar=one_off_calendar(
                "Winter Open", "2027-01-16T15:00:00+00:00", "2027-01-16T22:00:00+00:00"
            ),
        )
        self.assertIn(
            "\n\n**Featured**\n"
            "⭐ [Winter Open](https://example.org/events/event/winter-open/) · next Sat Jan 16"
            "\n\n[Full schedule]",
            self.schedule_card()["description"],
        )

    def test_schedule_card_fits_discords_limit(self):
        # Discord rejects an embed description over 4096 characters ("interaction failed")
        for i in range(30):
            Announcement.objects.create(
                content=f"Announcement {i} " + "x" * 180,
                expires=NOW + datetime.timedelta(days=1),
            )
        description = self.schedule_card()["description"]
        self.assertLessEqual(len(description), 4096)
        self.assertIn("…and more on the full schedule", description)
        self.assertTrue(
            description.endswith(
                "[Full schedule](https://example.org/events/schedule/)"
            )
        )

    def test_schedule_card_empty(self):
        Event.objects.all().delete()
        with patch(
            "django.utils.timezone.now",
            return_value=datetime.datetime(2026, 6, 1, 12, tzinfo=datetime.UTC),
        ):
            description = self.schedule_card()["description"]
        self.assertEqual(
            description,
            "Nothing scheduled in the next 7 days.\n\n"
            "[Full schedule](https://example.org/events/schedule/)",
        )

    def test_event_by_slug(self):
        data = self.command("event", name="club-night")
        self.assertNotIn("flags", data)
        embed = data["embeds"][0]
        self.assertEqual(embed["title"], "Club Night")
        self.assertEqual(embed["url"], "https://example.org/events/event/club-night/")
        self.assertEqual(embed["description"], "Casual chess every week")
        fields = self.fields(embed)
        self.assertEqual(fields["Next"], "Tue Nov 24, 6:00 PM")
        self.assertEqual(fields["Location"], "Richmond, VA")
        self.assertEqual(fields["Links"], "[Pairings](https://p.example/x)")

    def test_event_by_name_case_insensitive(self):
        data = self.command("event", name="club night")
        self.assertEqual(data["embeds"][0]["title"], "Club Night")

    def test_event_without_calendar_has_no_next_field(self):
        Event.objects.create(name="Simul", is_published=True)
        fields = self.fields(self.command("event", name="simul")["embeds"][0])
        self.assertNotIn("Next", fields)
        self.assertNotIn("Location", fields)
        self.assertNotIn("Links", fields)

    def test_draft_and_archived_not_found(self):
        draft = Event.objects.create(name="Club Night")
        archived = Event.objects.create(
            name="Old Night", is_archived=True, archived_at=NOW
        )
        for value in (draft.slug, archived.slug, "Old Night"):
            with self.subTest(value=value):
                self.assert_private_reply(self.command("event", name=value), NOT_FOUND)

    def test_event_channel_default(self):
        data = self.command("event", channel_id="111")
        self.assertEqual(data["embeds"][0]["title"], "Club Night")

    def test_no_name_outside_event_channel_asks_which_event(self):
        self.assert_private_reply(self.command("event"), WHICH_EVENT)

    def test_draft_only_channel_asks_which_event(self):
        Event.objects.create(name="Draft Night", discord_channel_id="222")
        self.assert_private_reply(self.command("event", channel_id="222"), WHICH_EVENT)

    def test_unknown_command(self):
        self.assert_private_reply(self.command("nope"), "I don't know that command.")

    def test_relative_icon_made_absolute(self):
        self.event.icon.name = "media/images/events/x.png"
        self.event.save()
        embed = self.command("event", name="club-night")["embeds"][0]
        self.assertTrue(embed["thumbnail"]["url"].startswith("https://example.org/"))

    def test_unexpected_error_gets_a_private_reply(self):
        with (
            patch("discord_bot.commands.event_embed", side_effect=RuntimeError),
            self.assertLogs("discord_bot.views", level="ERROR"),
        ):
            data = self.command("event", name="club-night")
        self.assert_private_reply(data, SOMETHING_WENT_WRONG)

    def test_site_url_keeps_absolute_urls(self):
        self.assertEqual(
            site_url("https://cdn.example/x.png"), "https://cdn.example/x.png"
        )


@override_settings(DISCORD_PUBLIC_KEY=PUBLIC_KEY)
class AutocompleteTests(TestCase):
    def setUp(self):
        Event.objects.create(name="Club Night", is_published=True)
        Event.objects.create(name="Club Night")  # its draft
        Event.objects.create(name="Old Night", is_archived=True, archived_at=NOW)

    def choices(self, typed):
        response = post_interaction(
            self.client,
            {
                "type": 4,
                "channel_id": "1",
                "data": {
                    "name": "event",
                    "options": [
                        {"name": "name", "type": 3, "value": typed, "focused": True}
                    ],
                },
            },
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["type"], 8)
        return body["data"]["choices"]

    def test_matches_published_by_substring(self):
        self.assertEqual(
            self.choices("night"), [{"name": "Club Night", "value": "club-night"}]
        )

    def test_empty_input_lists_published(self):
        for i in range(30):
            Event.objects.create(name=f"Event {i:02}", is_published=True)
        self.assertEqual(len(self.choices("")), 25)


DISCORD_ENV = {"DISCORD_APPLICATION_ID": "123", "DISCORD_BOT_TOKEN": "secret-token"}


@patch("discord_bot.management.commands.register_discord_commands.requests.put")
class RegisterCommandTests(TestCase):
    def test_puts_definitions(self, put):
        put.return_value = Mock(status_code=200, text="[]")
        with patch.dict(os.environ, DISCORD_ENV):
            call_command("register_discord_commands", stdout=Mock())
        put.assert_called_once_with(
            "https://discord.com/api/v10/applications/123/commands",
            headers={"Authorization": "Bot secret-token"},
            json=COMMANDS,
            timeout=10,
        )

    def test_missing_env_raises(self, put):
        blank = dict.fromkeys(DISCORD_ENV, "")
        with patch.dict(os.environ, blank), self.assertRaises(CommandError):
            call_command("register_discord_commands")
        put.assert_not_called()

    def test_discord_error_raises(self, put):
        put.return_value = Mock(status_code=401, text="401: Unauthorized")
        with patch.dict(os.environ, DISCORD_ENV), self.assertRaises(CommandError):
            call_command("register_discord_commands")


def discord_response(status_code, body=None):
    response = Mock(
        status_code=status_code, text="" if body is None else json.dumps(body)
    )
    if body is None:
        response.json.side_effect = ValueError("no json")
    else:
        response.json.return_value = body
    return response


@override_settings(DISCORD_BOT_TOKEN="tok", EXTERNAL_WRITES_ENABLED=True)
@patch("discord_bot.client.requests.post")
class PostToChannelTests(TestCase):
    def send(self, **kwargs):
        from discord_bot.client import post_to_channel

        post_to_channel("222", **kwargs)

    def error_for(self, post, response):
        from discord_bot.client import DiscordPostError

        post.return_value = response
        with self.assertRaises(DiscordPostError) as caught:
            self.send(content="hi")
        self.assertNotIn("tok", str(caught.exception))
        return str(caught.exception)

    def test_posts_as_the_bot(self, post):
        post.return_value = discord_response(200, {"id": "1"})
        self.send(content="hi", embeds=[{"title": "t"}])
        post.assert_called_once_with(
            "https://discord.com/api/v10/channels/222/messages",
            headers={"Authorization": "Bot tok"},
            json={
                "content": "hi",
                "embeds": [{"title": "t"}],
                "allowed_mentions": {"parse": []},
            },
            timeout=10,
        )

    @override_settings(DISCORD_BOT_TOKEN="")
    def test_missing_token(self, post):
        from discord_bot.client import DiscordPostError

        with self.assertRaisesMessage(
            DiscordPostError, "isn't connected to the Discord bot"
        ):
            self.send(content="hi")
        post.assert_not_called()

    def test_missing_permission(self, post):
        for code in (50013, 50001):
            self.assertIn(
                "permission",
                self.error_for(post, discord_response(403, {"code": code})),
            )

    def test_unknown_channel(self, post):
        self.assertIn(
            "Copy Link", self.error_for(post, discord_response(404, {"code": 10003}))
        )

    def test_other_error_shows_status(self, post):
        self.assertIn("500", self.error_for(post, discord_response(500)))

    def test_network_error(self, post):
        import requests

        from discord_bot.client import DiscordPostError

        post.side_effect = requests.ConnectionError("down")
        with self.assertRaisesMessage(DiscordPostError, "couldn't reach Discord"):
            self.send(content="hi")

    @override_settings(EXTERNAL_WRITES_ENABLED=False)
    def test_external_writes_off(self, post):
        from helpers.external_writes import ExternalWritesDisabled

        with self.assertRaises(ExternalWritesDisabled):
            self.send(content="hi")
        post.assert_not_called()


@override_settings(DISCORD_BOT_TOKEN="tok\n", EXTERNAL_WRITES_ENABLED=True)
@patch("discord_bot.client.requests.post")
class PostToChannelReviewFixTests(TestCase):
    def test_token_whitespace_is_stripped(self, post):
        from discord_bot.client import post_to_channel

        post.return_value = discord_response(200, {"id": "1"})
        post_to_channel("222", content="hi")
        self.assertEqual(post.call_args.kwargs["headers"], {"Authorization": "Bot tok"})

    def test_unauthorized_points_at_the_token(self, post):
        from discord_bot.client import DiscordPostError, post_to_channel

        post.return_value = discord_response(
            401, {"message": "401: Unauthorized", "code": 0}
        )
        with self.assertRaisesMessage(DiscordPostError, "bot token"):
            post_to_channel("222", content="hi")
