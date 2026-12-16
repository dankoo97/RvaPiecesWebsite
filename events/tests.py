import datetime
import re
from unittest.mock import Mock, patch

import requests

from django.contrib.admin import AdminSite
from django.contrib.auth.models import User
from django.http import HttpRequest
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from .admin import EventAdmin
from .chessnut import Chessnut
from .models import Event, LichessStudy
from .views import EventView


test_events = {
    "test1": {
        "name": "Test Event",
        "short_description": "This is a test event",
        "long_description": "This is a test event with a longer description",
        "slug": "test-event",
        "tournament_event_link": "https://www.example.com/tournament-event",  # Disables chessnut integration
    },
    "test2": {
        "name": "Test Event 2",
        "short_description": "This is a test event 2",
        "long_description": "This is a test event 2 with a longer description",
        "slug": "test-event-2",
        "tournament_event_link": "https://www.example.com/tournament-event-2",  # Disables chessnut integration
    },
    "rvapieces": {
        "name": "RVAPieces",
        "short_description": "The official RVAPieces event",
        "long_description": "The official RVAPieces event with a longer description",
        "slug": "rvapieces",
        # Enable chessnut integration
    },
}

section_data = (
    [
        {
            "id": 1,
            "name": "Open",
            "player_count": 16,
        },
        {
            "id": 2,
            "name": "U1200",
            "player_count": 8,
        },
    ],
)


test_chessnut_events = {
    "ongoing_event": {
        "id": 1,
        "name": "RVAPieces Ongoing Event",
        "slug": "ongoing-event",
        "visibility": "public",
        "city": "Richmond",
        "state": "VA",
        "country": "US",
        "rating_system": "custom",
        "start_date": datetime.date(2026, 1, 1),
        "end_date": datetime.date(2026, 1, 31),
        "created": "2026-01-01T00:00:00Z",
        "sections": section_data,
    },
    "past_event": {
        "id": 2,
        "name": "RVAPieces Past Event",
        "slug": "past-event",
        "visibility": "public",
        "city": "Richmond",
        "state": "VA",
        "country": "US",
        "rating_system": "custom",
        "start_date": datetime.date(2025, 1, 1),
        "end_date": datetime.date(2025, 1, 31),
        "created": "2025-01-01T00:00:00Z",
        "sections": section_data,
    },
    "upcoming_event": {
        "id": 3,
        "name": "RVAPieces Upcoming Event",
        "slug": "upcoming-event",
        "visibility": "public",
        "city": "Richmond",
        "state": "VA",
        "country": "US",
        "rating_system": "custom",
        "start_date": datetime.date(2025, 1, 1),
        "end_date": datetime.date(2027, 1, 31),
        "created": "2027-01-01T00:00:00Z",
        "sections": section_data,
    },
    "ongoing_one_day_event": {
        "id": 4,
        "name": "RVAPieces Ongoing One Day Event",
        "slug": "ongoing-one-day-event",
        "visibility": "public",
        "city": "Richmond",
        "state": "VA",
        "country": "US",
        "rating_system": "custom",
        "start_date": datetime.date(2025, 1, 1),
        "created": "2026-01-01T00:00:00Z",
        "sections": section_data,
    },
    "past_one_day_event": {
        "id": 5,
        "name": "RVAPieces Past One Day Event",
        "slug": "past-one-day-event",
        "visibility": "public",
        "city": "Richmond",
        "state": "VA",
        "country": "US",
        "rating_system": "custom",
        "start_date": "2025-01-01",
        "created": "2025-01-01T00:00:00Z",
        "sections": section_data,
    },
    "upcoming_one_day_event": {
        "id": 6,
        "name": "RVAPieces Upcoming One Day Event",
        "slug": "upcoming-one-day-event",
        "visibility": "public",
        "city": "Richmond",
        "state": "VA",
        "country": "US",
        "rating_system": "custom",
        "start_date": "2027-01-01",
        "created": "2027-01-01T00:00:00Z",
        "sections": section_data,
    },
}


class EventTests(TestCase):
    def setUp(self):
        self.draft_event = Event.objects.create(**test_events["test1"])
        self.published_event = self.draft_event.publish()
        self.archived_event = Event.objects.create(**test_events["test2"]).archive()

    def test_public_events_resolve(self):
        resolve = self.client.get(self.published_event.get_absolute_url())
        self.assertEqual(resolve.status_code, 200, "Failed to resolve published event")

    def test_save_stores_chessnut_event_dates_as_iso_strings(self):
        self.published_event.chessnut_events = {
            "events": [
                {
                    "id": 1,
                    "name": "Dated Event",
                    "start_date": datetime.date(2026, 1, 1),
                    "end_date": datetime.datetime(2026, 1, 31, 18, 30),
                }
            ]
        }
        self.published_event.save()

        self.published_event.refresh_from_db()
        (saved,) = self.published_event.chessnut_events["events"]
        self.assertEqual(saved["start_date"], "2026-01-01")
        self.assertEqual(saved["end_date"], "2026-01-31T18:30:00")

    def test_draft_events_return_404_for_anon_users(self):
        resolve = self.client.get(self.draft_event.get_absolute_url())
        self.assertEqual(resolve.status_code, 404, "Resolved draft event for anon user")

    def test_archived_events_return_404_for_anon_users(self):
        resolve = self.client.get(self.archived_event.get_absolute_url())
        self.assertEqual(
            resolve.status_code, 404, "Resolved archived event for anon user"
        )


class PublishTests(TestCase):
    def setUp(self):
        self.draft = Event.objects.create(**test_events["test1"])
        self.live = self.draft.publish()
        self.draft.refresh_from_db()

    def test_republish_archives_old_version(self):
        new_live = self.draft.publish()
        self.live.refresh_from_db()
        self.assertTrue(self.live.is_archived)
        self.assertTrue(new_live.is_published)
        self.assertEqual(self.draft.published_version, new_live)

    def test_failed_publish_keeps_live_version(self):
        with patch.object(Event.objects, "create", side_effect=RuntimeError("boom")):
            with self.assertRaisesMessage(RuntimeError, "boom"):
                self.draft.publish()

        self.live.refresh_from_db()
        self.draft.refresh_from_db()
        self.assertTrue(self.live.is_published)
        self.assertFalse(self.live.is_archived)
        self.assertEqual(self.draft.published_version, self.live)

    def test_republish_moves_lichess_studies(self):
        study = LichessStudy.objects.create(
            study_id="abc123", name="Study", event=self.live
        )
        new_live = self.draft.publish()
        study.refresh_from_db()
        self.assertEqual(study.event, new_live)


class ChessnutEventTests(TestCase):
    def setUp(self):
        self.event = Event.objects.create(**test_events["rvapieces"]).publish()

    def tearDown(self):
        pass

    def test_ongoing_event_matches_chessnut_event(self, *args, **kwargs):
        pass

    def test_past_event_matches_chessnut_event(self):
        pass

    def test_upcoming_event_matches_chessnut_event(self):
        pass

    def test_ongoing_one_day_event_matches_chessnut_event(self):
        pass

    def test_past_one_day_event_matches_chessnut_event(self):
        pass

    def test_upcoming_one_day_event_matches_chessnut_event(self):
        pass


# Staff renders of an event page list the club's Lichess studies and Chessnut events for the
# admin forms; return none so these tests don't need API keys or the network.
@patch.object(LichessStudy, "get_all_lichess_studies", return_value=[])
@patch.object(Chessnut, "get_all_chessnut_events", return_value=[])
@patch(
    "django.contrib.messages.add_message", return_value=None
)  # Ignore if the message is not displayed
class EventAdminTests(TestCase):
    def setUp(self):
        self.site = AdminSite()
        self.admin = EventAdmin(Event, self.site)
        self.user = User.objects.create_user(
            username="admin", password="", is_staff=True, is_superuser=True
        )
        self.request = HttpRequest()
        self.request.user = self.user

    def test_create_event(self, *args, **kwargs):
        # Create event from admin
        self.admin.save_model(
            obj=Event(**test_events["test2"]),
            request=self.request,
            form=None,
            change=None,
        )
        event = Event.objects.get(name=test_events["test2"]["name"])
        self.assertIsNotNone(event, "Failed to create event from admin")
        self.assertFalse(
            event.is_published,
            "Event created from admin is published before entering draft state",
        )

    def test_view_draft_as_admin(self, *args, **kwargs):
        # View draft as admin user
        self.client.force_login(self.user)
        draft_event = Event.objects.create(**test_events["test2"])
        resolve = self.client.get(draft_event.get_absolute_url(), follow=True)
        self.assertEqual(
            resolve.status_code, 200, "Failed to resolve event created from admin"
        )
        self.assertEqual(
            Event.objects.drafts().count(), 1, "Draft event not created from admin"
        )

    def test_publish_draft_as_admin(self, *args, **kwargs):
        # Publish and view event as admin user
        draft_event = Event.objects.create(**test_events["test2"])
        self.admin.publish_draft(
            request=self.request, queryset=Event.objects.filter(pk=draft_event.pk)
        )
        public_event = Event.objects.get(
            name=test_events["test2"]["name"], is_published=True
        )
        self.assertTrue(
            public_event.is_published, "Failed to publish event published from admin"
        )
        resolve = self.client.get(public_event.get_absolute_url(), follow=True)
        self.assertEqual(
            resolve.status_code, 200, "Failed to resolve event published from admin"
        )
        self.assertEqual(
            Event.objects.public().count(),
            1,
            "Published event not created from admin",
        )

    def test_archive_as_admin(self, *args, **kwargs):
        self.client.force_login(self.user)
        draft_event = Event.objects.create(**test_events["test2"])
        self.admin.archive_event(
            request=self.request, queryset=Event.objects.filter(pk=draft_event.pk)
        )
        archived_event = Event.objects.get(
            name=test_events["test2"]["name"], is_archived=True
        )
        self.assertTrue(
            archived_event.is_archived, "Failed to archive event archived from admin"
        )
        self.assertFalse(
            archived_event.is_published, "Archived event is still published"
        )
        resolve = self.client.get(archived_event.get_absolute_url(), follow=True)
        self.assertEqual(
            resolve.status_code, 200, "Failed to resolve event archived from admin"
        )
        self.assertEqual(
            Event.objects.archived().count(), 1, "Archived event not created from admin"
        )


LOCMEM_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


@override_settings(CACHES=LOCMEM_CACHE)
@patch.dict("os.environ", {"CHESSNUT_API_KEY": "test-key"})
class MagicChessnutHandlerTests(TestCase):
    def setUp(self):
        cache.clear()
        Chessnut._api_key = None
        today = datetime.date.today()
        self.api_event = {
            "id": 101,
            "name": "RVA Pieces Tournament Practice - This Month",
            "start_date": (today - datetime.timedelta(days=3)).isoformat(),
            "end_date": (today + datetime.timedelta(days=3)).isoformat(),
        }
        self.event = Event.objects.create(
            name="Magic Test",
            chessnut_handler={
                "enabled": True,
                "title_regex": "Tournament Practice",
                "days_before_start": 14,
                "days_after_end": 7,
                "ignored_event_ids": [],
            },
        )

    def tearDown(self):
        cache.clear()
        Chessnut._api_key = None

    @staticmethod
    def api_response(events, status=200):
        response = Mock(status_code=status, headers={}, text="", url="", request=None)
        response.json.side_effect = lambda **kwargs: {"events": events}
        return response

    def sync_with(self, response=None, error=None):
        cache.clear()
        with patch("events.chessnut.requests.get") as get:
            if error:
                get.side_effect = error
            else:
                get.return_value = response
            return self.event.sync_magic_chessnut_events()

    def magic_event_ids(self):
        self.event.refresh_from_db()
        return [e["id"] for e in self.event.chessnut_events["events"]]

    def test_matching_event_is_added(self):
        self.assertTrue(self.sync_with(self.api_response([self.api_event])))
        self.assertEqual(self.magic_event_ids(), [101])

    def test_request_failure_keeps_magic_events(self):
        self.sync_with(self.api_response([self.api_event]))
        self.assertFalse(self.sync_with(error=requests.ConnectionError()))
        self.assertEqual(self.magic_event_ids(), [101])

    def test_error_status_keeps_magic_events(self):
        self.sync_with(self.api_response([self.api_event]))
        self.assertFalse(self.sync_with(self.api_response([], status=500)))
        self.assertEqual(self.magic_event_ids(), [101])

    def test_empty_response_keeps_magic_events_and_is_not_cached(self):
        self.sync_with(self.api_response([self.api_event]))
        self.assertFalse(self.sync_with(self.api_response([])))
        self.assertEqual(self.magic_event_ids(), [101])
        self.assertIsNone(cache.get(Chessnut._cache_key))

    def test_missing_api_key_keeps_magic_events(self):
        self.sync_with(self.api_response([self.api_event]))
        Chessnut._api_key = None
        with patch.dict("os.environ", {"CHESSNUT_API_KEY": ""}):
            self.assertFalse(self.event.sync_magic_chessnut_events())
        self.assertEqual(self.magic_event_ids(), [101])

    def test_event_outside_window_is_removed_on_good_response(self):
        self.sync_with(self.api_response([self.api_event]))
        long_ago = datetime.date.today() - datetime.timedelta(days=60)
        finished = {
            **self.api_event,
            "start_date": long_ago.isoformat(),
            "end_date": long_ago.isoformat(),
        }
        self.assertTrue(self.sync_with(self.api_response([finished])))
        self.assertEqual(self.magic_event_ids(), [])

    def test_form_choices_still_fail_silently(self):
        with patch(
            "events.chessnut.requests.get", side_effect=requests.ConnectionError()
        ):
            self.assertEqual(Chessnut.get_all_chessnut_events(), [])

    def test_refresh_bypasses_cached_event_list(self):
        cache.set(
            Chessnut._cache_key, [{"id": 1, "name": "Old", "start_date": "2000-01-01"}]
        )
        with patch("events.chessnut.requests.get") as get:
            get.return_value = self.api_response([self.api_event])
            self.assertTrue(self.event.sync_magic_chessnut_events(refresh=True))
        self.assertEqual(self.magic_event_ids(), [101])
        self.assertEqual(cache.get(Chessnut._cache_key)[0]["id"], 101)

    def test_without_refresh_uses_cached_event_list(self):
        cache.set(Chessnut._cache_key, [self.api_event])
        with patch("events.chessnut.requests.get") as get:
            self.event.sync_magic_chessnut_events()
            get.assert_not_called()
        self.assertEqual(self.magic_event_ids(), [101])

    def test_one_day_event_with_null_end_date_is_added(self):
        one_day = {**self.api_event, "start_date": datetime.date.today().isoformat()}
        one_day["end_date"] = None
        self.assertTrue(self.sync_with(self.api_response([one_day])))
        self.event.refresh_from_db()
        (added,) = self.event.chessnut_events["events"]
        self.assertEqual(added["end_date"], one_day["start_date"])
        expected_expiry = datetime.date.today() + datetime.timedelta(days=7)
        self.assertEqual(added["expires"], expected_expiry.isoformat())


@patch.object(LichessStudy, "get_all_lichess_studies", return_value=[])
class LichessStudyQuickCreateTests(TestCase):
    def setUp(self):
        self.event = Event.objects.create(**test_events["test1"]).publish()
        self.event.chessnut_events = {
            "events": [
                {
                    "id": 42,
                    "name": "Thursday Rapid",
                    "slug": "thursday-rapid",
                    "start_date": "2026-11-20",
                    "end_date": "2026-11-20",
                    "sections": [{"id": 7, "name": "Open"}],
                }
            ]
        }
        self.event.save()
        staff = User.objects.create_user("staff", password="pw", is_staff=True)
        self.client.force_login(staff)

    def post_study(self, **data):
        return self.client.post(
            self.event.get_absolute_url(),
            {
                "_study": "Add Study",
                "tournament_date": "2026-11-15",
                "chessnut_event_id": "42",
                **data,
            },
        )

    def test_study_needs_a_chessnut_event(self, _studies):
        with patch.object(LichessStudy, "create_lichess_study") as create:
            response = self.post_study(
                name="Old Study", study_id="abc123", chessnut_event_id=""
            )
        self.assertEqual(response.status_code, 200)
        create.assert_not_called()
        self.assertFalse(LichessStudy.objects.exists())
        # The section holding the form opens so the error is visible
        self.assertRegex(
            response.content.decode(),
            r'id="chessnut-accordion-collapse-lichess-study"\s+class="[^"]*\bshow\b',
        )

    def test_staff_see_link_study_section(self, studies):
        response = self.client.get(self.event.get_absolute_url())
        self.assertContains(response, "Link a Lichess study")
        studies.assert_called()

    def test_new_name_creates_study_on_lichess(self, _studies):
        with patch.object(
            LichessStudy, "create_lichess_study", side_effect=["new111", "new222"]
        ) as create:
            first = self.post_study(name="November Open", study_id="")
            second = self.post_study(name="December Open", study_id="")

        self.assertRedirects(first, self.event.get_absolute_url())
        self.assertRedirects(second, self.event.get_absolute_url())
        create.assert_any_call(name="November Open")
        create.assert_any_call(name="December Open")
        self.assertEqual(
            sorted(self.event.lichess_studies.values_list("study_id", "name")),
            [("new111", "November Open"), ("new222", "December Open")],
        )

    def test_existing_study_is_linked_without_creating(self, _studies):
        with patch.object(LichessStudy, "create_lichess_study") as create:
            response = self.post_study(name="Old Study", study_id="abc123")
        self.assertRedirects(response, self.event.get_absolute_url())
        create.assert_not_called()
        self.assertTrue(self.event.lichess_studies.filter(study_id="abc123").exists())

    @override_settings(EXTERNAL_WRITES_ENABLED=False)
    def test_external_writes_disabled_shows_error_and_saves_nothing(self, _studies):
        response = self.post_study(name="November Open", study_id="")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "turned off on this test site")
        self.assertFalse(LichessStudy.objects.exists())

    def test_lichess_error_shows_error_and_saves_nothing(self, _studies):
        with patch.object(
            LichessStudy, "create_lichess_study", side_effect=ValueError("no token")
        ):
            response = self.post_study(name="November Open", study_id="")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "no token")
        self.assertFalse(LichessStudy.objects.exists())

    def test_name_matching_existing_lichess_study_links_it(self, studies):
        studies.return_value = [{"id": "old999", "name": "November Open"}]
        with patch.object(LichessStudy, "create_lichess_study") as create:
            response = self.post_study(name="November Open", study_id="")
        self.assertRedirects(response, self.event.get_absolute_url())
        create.assert_not_called()
        self.assertTrue(self.event.lichess_studies.filter(study_id="old999").exists())

    def test_chessnut_quick_create_button_submits_the_study_form(self, _studies):
        import re

        from django.template.loader import render_to_string
        from django.test import RequestFactory

        chessnut_event = {
            "id": 42,
            "name": "Thursday Rapid",
            "slug": "thursday-rapid",
            "start_date": "2026-11-20",
            "end_date": "2026-11-20",
            "sections": [{"id": 7, "name": "Open"}],
        }
        self.event.chessnut_events = {"events": [chessnut_event]}
        self.event.save()

        request = RequestFactory().get(self.event.get_absolute_url())
        request.user = User.objects.create_superuser("admin", password="pw")
        html = render_to_string(
            "events/chessnut/chessnut-event-details.html",
            {"event": self.event, "chessnut_event": chessnut_event},
            request=request,
        )
        fields = dict(
            re.findall(r'<input type="hidden"\s+name="(\w+)"\s+value="([^"]*)">', html)
        )
        fields.pop("csrfmiddlewaretoken", None)
        self.assertIn('name="_study"', html)

        with patch.object(
            LichessStudy, "create_lichess_study", return_value="quick1"
        ) as create:
            response = self.client.post(
                self.event.get_absolute_url(), {"_study": "quick create", **fields}
            )

        self.assertRedirects(response, self.event.get_absolute_url())
        create.assert_called_once_with(name="Thursday Rapid")
        study = LichessStudy.objects.get(study_id="quick1")
        self.assertEqual(study.chessnut_event_id, "42")
        self.assertEqual(study.tournament_date, datetime.date(2026, 11, 20))


@patch.object(LichessStudy, "get_all_lichess_studies")
class EventStaffToolbarTests(TestCase):
    def setUp(self):
        self.draft = Event.objects.create(**test_events["test1"])
        self.published = self.draft.publish()
        self.draft.refresh_from_db()

    def test_visitors_get_no_staff_controls_or_lichess_call(self, studies):
        response = self.client.get(self.published.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "event-staff-toolbar")
        self.assertNotContains(response, "lichess-study-form")
        studies.assert_not_called()

    def test_published_event_edit_links_to_its_draft(self, studies):
        studies.return_value = []
        staff = User.objects.create_user("staff", password="pw", is_staff=True)
        self.client.force_login(staff)
        response = self.client.get(self.published.get_absolute_url())
        self.assertContains(
            response, reverse("admin:events_event_change", args=[self.draft.pk])
        )
        self.assertNotContains(response, 'name="_publish"')

    def test_draft_shows_publish_edit_and_delete(self, studies):
        studies.return_value = []
        staff = User.objects.create_user("staff", password="pw", is_staff=True)
        self.client.force_login(staff)
        response = self.client.get(self.draft.get_absolute_url())
        self.assertContains(response, 'name="_publish"')
        self.assertContains(
            response, reverse("admin:events_event_change", args=[self.draft.pk])
        )
        self.assertContains(
            response, reverse("admin:events_event_delete", args=[self.draft.pk])
        )


class ChessnutAccordionOpenTests(TestCase):
    """Ongoing Chessnut events and the next upcoming one start open."""

    today = datetime.date(2026, 12, 1)

    def open_ids(self, *events):
        view = EventView()
        view.object = Event(chessnut_events={"events": list(events)})
        return view.chessnut_event_ids_to_open(self.today)

    @staticmethod
    def chessnut_event(event_id, start, end=None):
        return {"id": event_id, "start_date": start, "end_date": end}

    def test_opens_every_ongoing_event_and_the_next_upcoming_one(self):
        ids = self.open_ids(
            self.chessnut_event(1, "2026-11-01", "2026-11-30"),  # finished
            self.chessnut_event(2, "2026-11-28", "2026-12-05"),  # ongoing
            self.chessnut_event(3, "2026-12-01"),  # one-day, today
            self.chessnut_event(4, "2027-02-01"),  # later upcoming
            self.chessnut_event(5, "2027-01-15", "2027-01-16"),  # next upcoming
        )
        self.assertEqual(sorted(ids), [2, 3, 5])

    def test_next_upcoming_event_opens_however_far_away(self):
        ids = self.open_ids(self.chessnut_event(1, "2027-06-01"))
        self.assertEqual(ids, [1])

    def test_upcoming_events_sharing_the_next_start_date_all_open(self):
        ids = self.open_ids(
            self.chessnut_event(1, "2026-12-10"),
            self.chessnut_event(2, "2026-12-10"),
            self.chessnut_event(3, "2026-12-17"),
        )
        self.assertEqual(sorted(ids), [1, 2])

    def test_only_past_events_open_nothing(self):
        ids = self.open_ids(self.chessnut_event(1, "2026-10-01", "2026-10-02"))
        self.assertEqual(ids, [])

    def test_events_with_unreadable_dates_are_skipped(self):
        ids = self.open_ids(
            {"id": 1, "start_date": None},
            {"id": 2, "start_date": "not a date"},
            self.chessnut_event(3, "2026-12-08"),
        )
        self.assertEqual(ids, [3])


class HolidayClosureTests(TestCase):
    def setUp(self):
        # The schedule page is cached; don't get another test's copy
        cache.clear()

    def test_closed_holidays(self):
        from .holidays import closed_holiday

        self.assertEqual(closed_holiday(datetime.date(2026, 11, 26)), "Thanksgiving")
        self.assertEqual(closed_holiday(datetime.date(2027, 11, 25)), "Thanksgiving")
        self.assertEqual(closed_holiday(datetime.date(2030, 11, 28)), "Thanksgiving")
        self.assertEqual(closed_holiday(datetime.date(2026, 12, 25)), "Christmas")
        # Other holidays are fair game
        self.assertIsNone(closed_holiday(datetime.date(2026, 11, 19)))
        self.assertEqual(closed_holiday(datetime.date(2026, 12, 24)), "Christmas Eve")
        self.assertIsNone(closed_holiday(datetime.date(2026, 12, 23)))
        self.assertEqual(closed_holiday(datetime.date(2026, 12, 31)), "New Year's Eve")
        self.assertIsNone(closed_holiday(datetime.date(2027, 1, 1)))
        self.assertIsNone(closed_holiday(datetime.date(2026, 7, 4)))

    def test_schedule_skips_closed_holidays(self):
        from recurring.models import CalendarEntry

        calendar_entry = CalendarEntry(name="Daily")
        calendar_entry.from_dict(
            {
                "events": [
                    {
                        "start_time": "2026-11-01T23:00:00+00:00",
                        "end_time": "2026-11-02T01:00:00+00:00",
                        "is_full_day": False,
                        "recurrence_rule": {"frequency": "DAILY", "interval": 1},
                    }
                ]
            }
        )
        Event.objects.create(
            name="Daily Chess",
            slug="daily-chess",
            is_published=True,
            calendar=calendar_entry,
        )

        now = datetime.datetime(2026, 11, 20, 12, tzinfo=datetime.timezone.utc)
        with patch("events.views.timezone.now", return_value=now):
            response = self.client.get(reverse("schedule"))

        instances = response.context["event_instances"]
        self.assertIn(datetime.date(2026, 11, 25), instances)
        self.assertNotIn(datetime.date(2026, 11, 26), instances)
        self.assertIn(datetime.date(2026, 11, 27), instances)
        self.assertIn(datetime.date(2026, 12, 23), instances)
        self.assertNotIn(datetime.date(2026, 12, 24), instances)
        self.assertNotIn(datetime.date(2026, 12, 25), instances)
        self.assertNotIn(datetime.date(2026, 12, 31), instances)
        self.assertIn(datetime.date(2027, 1, 1), instances)
        self.assertEqual(
            response.context["closed_days"],
            {
                datetime.date(2026, 11, 26): {"name": "Thanksgiving", "icon": "🦃"},
                datetime.date(2026, 12, 24): {
                    "name": "Christmas Eve",
                    "icon": "🎁",
                },
                datetime.date(2026, 12, 25): {
                    "name": "Christmas",
                    "icon": "🎄",
                },
                datetime.date(2026, 12, 31): {
                    "name": "New Year's Eve",
                    "icon": "🥂",
                },
            },
        )
        self.assertContains(response, "🦃")
        self.assertContains(response, "🎄")
        self.assertContains(response, "No meetings")


class CalendarFeedTests(TestCase):
    now = datetime.datetime(2026, 11, 20, 12, tzinfo=datetime.timezone.utc)

    def setUp(self):
        from recurring.models import CalendarEntry

        cache.clear()
        calendar_entry = CalendarEntry(name="Tuesdays and Thursdays")
        calendar_entry.from_dict(
            {
                "events": [
                    {
                        # 6-9pm Eastern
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
        self.event = Event.objects.create(
            name="Club Night",
            slug="club-night",
            location="Richmond, VA",
            is_published=True,
            calendar=calendar_entry,
            chessnut_events={
                "events": [
                    {
                        "id": 1,
                        "name": "December Swiss",
                        "slug": "december-swiss",
                        "start_date": "2026-12-01",
                        "end_date": "2026-12-10",
                    },
                    {
                        "id": 2,
                        "name": "January Rapid",
                        "slug": "january-rapid",
                        "start_date": "2027-01-16",
                    },
                ]
            },
        )
        Event.objects.create(name="Draft", slug="draft-event", calendar=calendar_entry)

    def get_feed(self):
        from icalendar import Calendar

        with patch("events.calendar_feed.timezone.now", return_value=self.now):
            response = self.client.get(reverse("calendar_feed"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/calendar; charset=utf-8")
        entries = Calendar.from_ical(response.content).walk("VEVENT")
        # Keyed by start: a datetime for meetings, a date for all-day entries
        return response, {entry.decoded("dtstart"): entry for entry in entries}

    def test_meetings_are_listed_in_utc(self):
        _, entries = self.get_feed()
        start = datetime.datetime(2026, 11, 24, 23, tzinfo=datetime.timezone.utc)
        self.assertIn(start, entries)
        entry = entries[start]
        self.assertEqual(str(entry["summary"]), "Club Night")
        self.assertEqual(
            entry.decoded("dtend"),
            datetime.datetime(2026, 11, 25, 2, tzinfo=datetime.timezone.utc),
        )
        self.assertEqual(str(entry["location"]), "Richmond, VA")
        self.assertEqual(
            str(entry["url"]), "http://testserver/events/event/club-night/"
        )
        self.assertEqual(str(entry["uid"]), "club-night-20261124T230000Z@rvapieces.org")

    def test_closed_holidays_and_drafts_are_left_out(self):
        _, entries = self.get_feed()
        dates = sorted(
            start.date() for start in entries if isinstance(start, datetime.datetime)
        )
        # Thanksgiving (Thu Nov 26) and Christmas Eve (Thu Dec 24) are skipped
        self.assertIn(datetime.date(2026, 11, 24), dates)
        self.assertNotIn(datetime.date(2026, 11, 26), dates)
        self.assertIn(datetime.date(2026, 12, 22), dates)
        self.assertNotIn(datetime.date(2026, 12, 24), dates)
        # The draft shares the calendar but isn't published, so nothing is doubled
        self.assertEqual(len(dates), len(set(dates)))

    def test_meetings_during_a_tournament_are_labeled_with_it(self):
        _, entries = self.get_feed()
        summaries = {
            start.date(): str(entry["summary"])
            for start, entry in entries.items()
            if isinstance(start, datetime.datetime)
        }
        self.assertEqual(summaries[datetime.date(2026, 11, 24)], "Club Night")
        self.assertEqual(summaries[datetime.date(2026, 12, 1)], "December Swiss")
        self.assertEqual(summaries[datetime.date(2026, 12, 10)], "December Swiss")
        self.assertEqual(summaries[datetime.date(2026, 12, 15)], "Club Night")
        description = str(
            entries[datetime.datetime(2026, 12, 1, 23, tzinfo=datetime.timezone.utc)][
                "description"
            ]
        )
        self.assertIn("https://chessnut.club/e/december-swiss", description)

    def test_tournament_outside_meetings_is_an_all_day_entry(self):
        _, entries = self.get_feed()
        # Saturday Jan 16 isn't a club night
        entry = entries[datetime.date(2027, 1, 16)]
        self.assertEqual(str(entry["summary"]), "January Rapid")
        self.assertEqual(entry.decoded("dtend"), datetime.date(2027, 1, 17))

    def test_schedule_links_to_the_feed(self):
        response = self.client.get(reverse("schedule"))
        self.assertContains(response, "webcal://testserver/events/calendar.ics")
        self.assertContains(
            response,
            "https://calendar.google.com/calendar/r?cid=webcal%3A%2F%2Ftestserver%2Fevents%2Fcalendar.ics",
        )

    def get_feed_for(self, events):
        from icalendar import Calendar

        with patch("events.calendar_feed.timezone.now", return_value=self.now):
            response = self.client.get(reverse("calendar_feed"), {"events": events})
        return Calendar.from_ical(response.content)

    def test_feed_can_be_limited_to_some_events(self):
        Event.objects.create(
            name="Other Night",
            slug="other-night",
            is_published=True,
            calendar=self.event.calendar,
        )
        everything = self.get_feed_for("")
        self.assertEqual(
            {str(e["url"]).rsplit("/", 2)[1] for e in everything.walk("VEVENT")},
            {"club-night", "other-night"},
        )

        one = self.get_feed_for("club-night")
        self.assertEqual(str(one["x-wr-calname"]), "RVA Pieces: Club Night")
        self.assertTrue(
            all(str(e["url"]).endswith("/club-night/") for e in one.walk("VEVENT"))
        )

        both = self.get_feed_for("club-night,other-night")
        self.assertEqual(str(both["x-wr-calname"]), "RVA Pieces")
        self.assertEqual(
            {str(e["url"]).rsplit("/", 2)[1] for e in both.walk("VEVENT")},
            {"club-night", "other-night"},
        )

        # A subscription to an event that's gone stays valid, just empty
        gone = self.get_feed_for("no-such-event")
        self.assertEqual(gone.walk("VEVENT"), [])

    def test_event_page_links_to_its_own_feed(self):
        response = self.client.get(self.event.get_absolute_url())
        self.assertContains(
            response, "webcal://testserver/events/calendar.ics?events=club-night"
        )


class UploadGameErrorTests(TestCase):
    PGN = '[Event "Test"]\n\n1. e4 e5 2. Nf3 Nc6 *'

    def setUp(self):
        cache.clear()
        self.event = Event.objects.create(**test_events["test1"]).publish()
        self.study = LichessStudy.objects.create(
            study_id="study1", name="Study", event=self.event
        )
        self.url = reverse("upload_game", kwargs={"slug": self.event.slug})

    def post(self, **data):
        return self.client.post(
            self.url,
            {
                "study": self.study.study_id,
                "pgn": self.PGN,
                "discord_game_orientation": "white",
                **data,
            },
        )

    def test_lichess_error_shows_form_again_with_the_game(self):
        from berserk.exceptions import ApiError

        with patch.object(
            LichessStudy, "add_chapters", side_effect=ApiError(Exception("study full"))
        ):
            response = self.post()

        self.assertEqual(response.status_code, 502)
        self.assertTemplateUsed(response, "events/forms/submit_game_form.html")
        # The submitted PGN is sent back so the page can restore the board.
        self.assertContains(response, "1. e4 e5 2. Nf3 Nc6", status_code=502)
        self.assertContains(response, "study full", status_code=502)
        self.assertContains(response, "bg-danger", status_code=502)

    def test_missing_pgn_explains_what_went_wrong(self):
        response = self.post(pgn="")

        self.assertEqual(response.status_code, 400)
        self.assertTemplateUsed(response, "events/forms/submit_game_form.html")
        self.assertContains(
            response, "PGN Preview: This field is required.", status_code=400
        )

    def test_unreadable_pgn_shows_form_again(self):
        with patch("events.views.chess.pgn.read_game", return_value=None):
            response = self.post()

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "couldn", status_code=400)


def weekly_calendar(name, start, end, weekdays):
    """A CalendarEntry repeating weekly on `weekdays` (e.g. ["TU", "TH"]) from `start`."""
    from recurring.models import CalendarEntry

    calendar_entry = CalendarEntry(name=name)
    calendar_entry.from_dict(
        {
            "events": [
                {
                    "start_time": start,
                    "end_time": end,
                    "is_full_day": False,
                    "recurrence_rule": {
                        "frequency": "WEEKLY",
                        "interval": 1,
                        "byweekday": weekdays,
                    },
                }
            ]
        }
    )
    return calendar_entry


def one_off_calendar(name, start, end):
    """A CalendarEntry with a single meeting."""
    from recurring.models import CalendarEntry

    calendar_entry = CalendarEntry(name=name)
    calendar_entry.from_dict(
        {"events": [{"start_time": start, "end_time": end, "is_full_day": False}]}
    )
    return calendar_entry


def utc(*args):
    return datetime.datetime(*args, tzinfo=datetime.UTC)


class UpcomingTests(TestCase):
    """The coming week's meetings, shared by the /schedule card and the schedule preview."""

    def setUp(self):
        # Tuesdays and Thursdays, 6-9pm Eastern; Thu Nov 26 2026 is Thanksgiving
        self.club_night = Event.objects.create(
            name="Club Night",
            is_published=True,
            calendar=weekly_calendar(
                "Tue/Thu",
                "2026-11-03T23:00:00+00:00",
                "2026-11-04T02:00:00+00:00",
                ["TU", "TH"],
            ),
        )
        self.freeze(utc(2026, 11, 20, 12))  # a Friday

    def freeze(self, now):
        patcher = patch("django.utils.timezone.now", return_value=now)
        patcher.start()
        self.addCleanup(patcher.stop)

    def lines(self):
        from .upcoming import describe, upcoming

        return [describe(item) for item in upcoming()]

    def promote_club_night(self):
        self.club_night.is_promoted = True
        self.club_night.save()

    def add_winter_open(self):
        return Event.objects.create(
            name="Winter Open",
            is_published=True,
            is_promoted=True,
            calendar=one_off_calendar(
                "Winter Open", "2027-01-16T15:00:00+00:00", "2027-01-16T22:00:00+00:00"
            ),
        )

    def test_next_seven_days_with_closure(self):
        self.assertEqual(
            self.lines(),
            [
                "Tue Nov 24 · 6:00 PM · Club Night",
                "Thu Nov 26 · No event (Thanksgiving)",
            ],
        )

    def test_link_formatting(self):
        from .upcoming import describe, upcoming

        self.assertEqual(
            describe(upcoming()[0], link=lambda event: "https://x/e"),
            "Tue Nov 24 · 6:00 PM · [Club Night](https://x/e)",
        )

    def test_drafts_and_events_without_calendar_skipped(self):
        Event.objects.create(name="Club Night", calendar=self.club_night.calendar)
        Event.objects.create(name="Simul", is_published=True)
        self.assertEqual(
            self.lines(),
            [
                "Tue Nov 24 · 6:00 PM · Club Night",
                "Thu Nov 26 · No event (Thanksgiving)",
            ],
        )

    def test_same_day_ordered_by_time(self):
        Event.objects.create(
            name="Morning Puzzles",
            is_published=True,
            calendar=one_off_calendar(
                "Puzzles", "2026-11-24T15:00:00+00:00", "2026-11-24T16:00:00+00:00"
            ),
        )
        self.assertEqual(
            self.lines()[:2],
            [
                "Tue Nov 24 · 10:00 AM · Morning Puzzles",
                "Tue Nov 24 · 6:00 PM · Club Night",
            ],
        )

    def test_window_includes_earlier_today(self):
        self.freeze(utc(2026, 11, 24, 23, 30))  # Tue 6:30pm Eastern
        self.assertEqual(self.lines()[0], "Tue Nov 24 · 6:00 PM · Club Night")

    def test_window_ends_after_seven_days(self):
        self.freeze(utc(2026, 11, 17, 12))  # Tue
        self.assertEqual(
            self.lines(),
            ["Tue Nov 17 · 6:00 PM · Club Night", "Thu Nov 19 · 6:00 PM · Club Night"],
        )

    def test_empty(self):
        from .upcoming import upcoming

        Event.objects.all().delete()
        self.freeze(utc(2026, 6, 1, 12))
        self.assertEqual(upcoming(), [])

    def test_promoted_in_week_is_starred(self):
        self.promote_club_night()
        self.assertEqual(self.lines()[0], "Tue Nov 24 · 6:00 PM · ⭐ Club Night")

    def test_featured_outside_week(self):
        from .upcoming import describe_featured, featured

        self.add_winter_open()
        Event.objects.create(name="Simul", is_published=True, is_promoted=True)
        self.assertEqual(
            [describe_featured(item) for item in featured()],
            ["⭐ Winter Open · next Sat Jan 16", "⭐ Simul"],
        )

    def test_featured_link_formatting(self):
        from .upcoming import describe_featured, featured

        self.add_winter_open()
        self.assertEqual(
            describe_featured(featured()[0], link=lambda event: "https://x/w"),
            "⭐ [Winter Open](https://x/w) · next Sat Jan 16",
        )

    def test_featured_excludes_events_in_week_and_drafts(self):
        from .upcoming import featured, upcoming

        self.promote_club_night()
        Event.objects.create(name="Draft Open", is_promoted=True)
        in_week = [item.event for item in upcoming() if item.event]
        self.assertEqual(featured(exclude=in_week), [])


@override_settings(SITE_URL="https://example.org")
class SchedulePreviewTests(TestCase):
    """The schedule page's link preview (Open Graph tags) lists the coming week."""

    def setUp(self):
        self.club_night = Event.objects.create(
            name="Club Night",
            is_published=True,
            calendar=weekly_calendar(
                "Tue/Thu",
                "2026-11-03T23:00:00+00:00",
                "2026-11-04T02:00:00+00:00",
                ["TU", "TH"],
            ),
        )
        patcher = patch("django.utils.timezone.now", return_value=utc(2026, 11, 20, 12))
        patcher.start()
        self.addCleanup(patcher.stop)

    def get(self, url):
        cache.clear()  # pages are cached until midnight
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_schedule_has_preview_tags(self):
        html = self.get(reverse("schedule"))
        self.assertIn('<meta property="og:title" content="RVA Pieces schedule">', html)
        self.assertIn(
            '<meta property="og:url" content="https://example.org/events/schedule/">',
            html,
        )
        self.assertIn("Tue Nov 24 · 6:00 PM · Club Night", html)
        self.assertIn("Thu Nov 26 · No event (Thanksgiving)", html)
        self.assertIn('<meta property="og:image" content="https://example.org/', html)
        self.assertIn("<title>RVA Pieces schedule</title>", html)

    def test_featured_line(self):
        Event.objects.create(
            name="Winter Open",
            is_published=True,
            is_promoted=True,
            calendar=one_off_calendar(
                "Winter Open", "2027-01-16T15:00:00+00:00", "2027-01-16T22:00:00+00:00"
            ),
        )
        Event.objects.create(name="Simul", is_published=True, is_promoted=True)
        self.assertIn(
            "Featured: Winter Open (Sat Jan 16), Simul", self.get(reverse("schedule"))
        )

    def test_names_are_escaped(self):
        self.club_night.name = 'Knights & "Rooks"'
        self.club_night.save()
        html = self.get(reverse("schedule"))
        # The whole description must stay inside the attribute's quotes
        match = re.search(r'<meta property="og:description" content="([^"]*)">', html)
        self.assertIsNotNone(match, "no og:description tag")
        self.assertIn("Knights &amp; &quot;Rooks&quot;", match.group(1))

    def test_other_pages_unchanged(self):
        html = self.get("/")
        self.assertIn("<title>RVA Pieces</title>", html)
        self.assertNotIn("og:title", html)


@override_settings(SITE_URL="https://example.org")
class EventPreviewTests(TestCase):
    """A pasted event link previews as that event, not the generic site card."""

    def setUp(self):
        self.event = Event.objects.create(
            name="Club Night",
            short_description="Casual chess every week",
            location="Hardywood",
            is_published=True,
            calendar=weekly_calendar(
                "Tue/Thu",
                "2026-11-03T23:00:00+00:00",
                "2026-11-04T02:00:00+00:00",
                ["TU", "TH"],
            ),
            tournament_event_link="https://www.example.com/tournament-event",
        )
        patcher = patch("django.utils.timezone.now", return_value=utc(2026, 11, 20, 12))
        patcher.start()
        self.addCleanup(patcher.stop)

    def page(self, event=None):
        cache.clear()  # pages are cached until midnight
        response = self.client.get((event or self.event).get_absolute_url())
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    @staticmethod
    def tag(html, attribute, name):
        match = re.search(rf'<meta {attribute}="{name}"\s+content="([^"]*)">', html)
        if match is None:
            raise AssertionError(f"no {name} tag")
        return match.group(1)

    def bare_event(self, **fields):
        return Event.objects.create(
            name="Simul",
            short_description="One against many",
            is_published=True,
            tournament_event_link="https://www.example.com/tournament-event",
            **fields,
        )

    def test_event_preview_tags(self):
        html = self.page()
        self.assertIn("<title>Club Night · RVA Pieces</title>", html)
        self.assertEqual(self.tag(html, "property", "og:title"), "Club Night")
        self.assertEqual(
            self.tag(html, "property", "og:url"),
            "https://example.org/events/event/club-night/",
        )
        self.assertEqual(
            self.tag(html, "property", "og:description"),
            "Casual chess every week\nNext: Tue Nov 24, 6:00 PM · Hardywood",
        )

    def test_image_is_large(self):
        self.event.image.name = "media/images/events/big.png"
        self.event.save()
        html = self.page()
        image = self.tag(html, "property", "og:image")
        self.assertTrue(image.startswith("https://example.org/"), image)
        self.assertTrue(image.endswith("big.png"), image)
        self.assertEqual(self.tag(html, "name", "twitter:card"), "summary_large_image")

    def test_icon_is_thumbnail(self):
        self.event.icon.name = "media/images/events/icon.png"
        self.event.save()
        html = self.page()
        self.assertTrue(self.tag(html, "property", "og:image").endswith("icon.png"))
        self.assertEqual(self.tag(html, "name", "twitter:card"), "summary")

    def test_bare_event(self):
        html = self.page(self.bare_event())
        self.assertEqual(
            self.tag(html, "property", "og:description"), "One against many"
        )
        self.assertIn(
            "rvapieces-logo-transparent.png", self.tag(html, "property", "og:image")
        )
        self.assertEqual(self.tag(html, "name", "twitter:card"), "summary")

    def test_location_without_date(self):
        html = self.page(self.bare_event(location="Hardywood"))
        self.assertEqual(
            self.tag(html, "property", "og:description"),
            "One against many\nHardywood",
        )

    def test_names_escaped(self):
        self.event.name = 'Knights & "Rooks"'
        self.event.save()
        html = self.page()
        self.assertEqual(
            self.tag(html, "property", "og:title"), "Knights &amp; &quot;Rooks&quot;"
        )

    def test_draft_has_no_preview(self):
        draft = Event.objects.create(
            name="Secret Night",
            tournament_event_link="https://www.example.com/tournament-event",
        )
        cache.clear()
        self.assertEqual(self.client.get(draft.get_absolute_url()).status_code, 404)


@override_settings(EXTERNAL_WRITES_ENABLED=True)
class ShareToDiscordTests(TestCase):
    def test_posts_game_card_to_event_channel(self):
        import chess.pgn
        from io import StringIO

        event = Event.objects.create(name="Club Night", discord_channel_id="222")
        study = LichessStudy.objects.create(study_id="study1", name="S", event=event)
        game = chess.pgn.read_game(StringIO('[White "A"]\n[Black "B"]\n\n1. e4 *'))

        with patch("events.models.post_to_channel") as post:
            study.share_to_discord(game, "c1")

        post.assert_called_once()
        self.assertEqual(post.call_args.args, ("222",))
        (embed,) = post.call_args.kwargs["embeds"]
        self.assertEqual(embed["url"], f"{study.study_url}/c1")
        self.assertTrue(embed["image"]["url"].endswith("/c1.gif"))
        self.assertEqual(embed["title"], "A vs B")


class ChannelLinkTests(TestCase):
    def test_channel_link_becomes_id(self):
        from .admin_forms import parse_channel_id

        self.assertEqual(
            parse_channel_id("https://discord.com/channels/111/222"), "222"
        )

    def test_message_link_gives_channel(self):
        from .admin_forms import parse_channel_id

        self.assertEqual(
            parse_channel_id("https://discord.com/channels/111/222/333"), "222"
        )

    def test_bare_id_and_whitespace(self):
        from .admin_forms import parse_channel_id

        self.assertEqual(parse_channel_id("  222 "), "222")

    def test_blank_is_none(self):
        from .admin_forms import parse_channel_id

        self.assertIsNone(parse_channel_id(""))
        self.assertIsNone(parse_channel_id(None))

    def test_bad_value_explains(self):
        from django.core.exceptions import ValidationError

        from .admin_forms import parse_channel_id

        with self.assertRaisesMessage(ValidationError, "Copy Link"):
            parse_channel_id("#general")

    def test_admin_form_stores_channel_id(self):
        from .admin_forms import EventAdminForm

        form = EventAdminForm(
            data={
                "name": "Club Night",
                "slug": "club-night",
                "short_description": "x",
                "long_description": "x",
                "discord_channel_id": " https://discord.com/channels/111/222 ",
                "chessnut_events": '{"events": []}',
                "chessnut_handler": "{}",
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["discord_channel_id"], "222")


@override_settings(EXTERNAL_WRITES_ENABLED=True)
class DiscordTestMessageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("boss", password="pw")
        self.client.force_login(self.user)
        self.event = Event.objects.create(
            name="Club Night",
            short_description="x",
            long_description="x",
            discord_channel_id="222",
        )
        self.url = reverse("admin:events_event_change", args=[self.event.pk])

    def press_test_button(self):
        return self.client.post(
            self.url,
            {
                "name": "Club Night",
                "short_description": "x",
                "long_description": "x",
                "discord_channel_id": "222",
                "chessnut_events": '{"events": []}',
                "chessnut_handler": '{"enabled": false}',
                "_test_discord": "1",
            },
            follow=True,
        )

    def messages(self, response):
        return [str(m) for m in response.context["messages"]]

    def test_success(self):
        with patch("events.models.post_to_channel") as post:
            response = self.press_test_button()
        post.assert_called_once()
        self.assertEqual(post.call_args.args, ("222",))
        self.assertEqual(response.redirect_chain[-1][0], self.url)
        self.assertTrue(any("Test message sent" in m for m in self.messages(response)))

    def test_discord_refuses(self):
        from discord_bot.client import DiscordPostError

        with patch(
            "events.models.post_to_channel",
            side_effect=DiscordPostError("The bot doesn't have permission here."),
        ):
            response = self.press_test_button()
        self.assertEqual(response.status_code, 200)
        self.assertIn("The bot doesn't have permission here.", self.messages(response))

    @override_settings(EXTERNAL_WRITES_ENABLED=False)
    def test_external_writes_off(self):
        with patch("discord_bot.client.requests.post") as post:
            response = self.press_test_button()
        post.assert_not_called()
        self.assertTrue(any("turned off" in m for m in self.messages(response)))

    def test_button_only_with_a_channel(self):
        self.assertContains(self.client.get(self.url), 'name="_test_discord"')
        self.event.discord_channel_id = ""
        self.event.save()
        self.assertNotContains(self.client.get(self.url), 'name="_test_discord"')


@override_settings(EXTERNAL_WRITES_ENABLED=True)
class ShareOnlyWithChannelTests(TestCase):
    PGN = UploadGameErrorTests.PGN

    def setUp(self):
        cache.clear()
        self.event = Event.objects.create(**test_events["test1"]).publish()
        self.study = LichessStudy.objects.create(
            study_id="study1", name="Study", event=self.event
        )
        self.url = reverse("upload_game", kwargs={"slug": self.event.slug})

    def set_channel(self, channel_id):
        self.event.discord_channel_id = channel_id
        self.event.save()

    def submit(self, **patches):
        with (
            patch.object(LichessStudy, "add_chapters", return_value=[{"id": "c1"}]),
            patch.object(LichessStudy, "share_to_discord", **patches) as share,
        ):
            response = self.client.post(
                self.url,
                {
                    "study": self.study.study_id,
                    "pgn": self.PGN,
                    "discord_game_orientation": "white",
                    "share_to_discord": "True",
                },
                follow=True,
            )
        return response, share

    def test_no_channel_skips_sharing(self):
        response, share = self.submit()
        share.assert_not_called()
        self.assertContains(response, "Game added successfully")

    def test_no_channel_hides_discord_section(self):
        response = self.client.get(self.url)
        self.assertNotContains(response, "share-to-discord-accordion")
        self.assertContains(response, "discord_game_orientation")

    def test_channel_shows_discord_section(self):
        self.set_channel("222")
        self.assertContains(self.client.get(self.url), "share-to-discord-accordion")

    def test_discord_failure_is_a_warning(self):
        from discord_bot.client import DiscordPostError

        self.set_channel("222")
        response, share = self.submit(side_effect=DiscordPostError("x"))
        share.assert_called_once()
        self.assertEqual(response.redirect_chain[0][1], 302)
        texts = [str(m) for m in response.context["messages"]]
        self.assertTrue(any("Game added successfully" in t for t in texts))
        self.assertTrue(any("sharing to Discord failed" in t for t in texts))


@override_settings(EXTERNAL_WRITES_ENABLED=True)
class DiscordTestMessageReviewFixTests(DiscordTestMessageTests):
    def press(self, channel):
        return self.client.post(
            self.url,
            {
                "name": "Club Night",
                "short_description": "x",
                "long_description": "x",
                "discord_channel_id": channel,
                "chessnut_events": '{"events": []}',
                "chessnut_handler": '{"enabled": false}',
                "_test_discord": "1",
            },
            follow=True,
        )

    def test_cleared_channel_skips_discord(self):
        with patch("events.models.post_to_channel") as post:
            response = self.press("")
        post.assert_not_called()
        self.assertTrue(
            any("No Discord channel is set" in m for m in self.messages(response))
        )

    def test_draft_reminds_to_publish(self):
        with patch("events.models.post_to_channel"):
            response = self.press("222")
        self.assertTrue(any("publish" in m.lower() for m in self.messages(response)))

    def test_published_event_has_no_publish_reminder(self):
        live = self.event.publish()
        url = reverse("admin:events_event_change", args=[live.pk])
        with patch("events.models.post_to_channel"):
            response = self.client.post(url, {"_test_discord": "1"}, follow=True)
        texts = self.messages(response)
        self.assertTrue(any("Test message sent" in m for m in texts), texts)
        self.assertFalse(any("publish" in m.lower() for m in texts), texts)
