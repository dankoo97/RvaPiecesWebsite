import datetime
import time
from unittest import mock

from django.contrib.auth.models import AnonymousUser, User
from django.core.cache import cache, caches
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from events.models import Announcement, LichessStudy
from helpers.external_writes import ExternalWritesDisabled, require_external_writes
from helpers.middleware import (
    BrowserRevalidateMiddleware,
    ClearCacheOnStaffWriteMiddleware,
    seconds_until_midnight,
)


class ExternalWritesTests(SimpleTestCase):
    @override_settings(EXTERNAL_WRITES_ENABLED=True)
    def test_allowed_when_enabled(self):
        require_external_writes("Anything")

    @override_settings(EXTERNAL_WRITES_ENABLED=False)
    def test_blocked_when_disabled(self):
        with self.assertRaises(ExternalWritesDisabled):
            require_external_writes("Anything")

    @override_settings(EXTERNAL_WRITES_ENABLED=False)
    def test_lichess_and_discord_writes_never_reach_the_network(self):
        study = LichessStudy(study_id="abc12345")
        with (
            mock.patch("events.models.berserk.Client") as client,
            mock.patch("discord_bot.client.requests.post") as webhook,
        ):
            with self.assertRaises(ExternalWritesDisabled):
                study.add_chapters("1. e4 e5")
            with self.assertRaises(ExternalWritesDisabled):
                study.share_to_discord(mock.Mock(), "chapter")
            with self.assertRaises(ExternalWritesDisabled):
                LichessStudy.create_lichess_study(name="Test")
        client.assert_not_called()
        webhook.assert_not_called()


@override_settings(ALLOWED_HOSTS=["rvapieces.org", "www.rvapieces.org"])
class WwwRedirectTests(SimpleTestCase):
    def test_www_redirects_to_bare_domain(self):
        response = self.client.get("/events/?page=2", HTTP_HOST="www.rvapieces.org")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], "https://rvapieces.org/events/?page=2")

    def test_bare_domain_is_not_redirected(self):
        response = self.client.get("/does-not-exist/", HTTP_HOST="rvapieces.org")
        self.assertNotEqual(response.status_code, 301)


LOCMEM_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


def eastern(*args):
    return timezone.make_aware(datetime.datetime(*args))


class SecondsUntilMidnightTests(SimpleTestCase):
    def test_counts_to_the_next_eastern_midnight(self):
        self.assertEqual(seconds_until_midnight(eastern(2026, 12, 15, 23, 0)), 60 * 60)
        self.assertEqual(
            seconds_until_midnight(eastern(2026, 12, 15, 0, 0)), 24 * 60 * 60
        )

    def test_handles_the_short_daylight_saving_day(self):
        # 8 March 2026 has 23 hours in New York.
        self.assertEqual(
            seconds_until_midnight(eastern(2026, 3, 8, 0, 0)), 23 * 60 * 60
        )

    def test_uses_eastern_time_not_utc(self):
        # 03:00 UTC on the 16th is 22:00 on the 15th in New York.
        utc = datetime.datetime(2026, 12, 16, 3, 0, tzinfo=datetime.timezone.utc)
        self.assertEqual(seconds_until_midnight(utc), 2 * 60 * 60)


@override_settings(CACHES=LOCMEM_CACHE)
class PageCacheTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_pages_are_cached_until_midnight(self):
        with mock.patch("helpers.middleware.seconds_until_midnight", return_value=120):
            self.client.get(reverse("schedule"))
        # Only the page cache's entries; other code (e.g. icons) caches things too.
        expiries = [
            expiry
            for key, expiry in caches["default"]._expire_info.items()
            if "views.decorators.cache" in key
        ]
        self.assertTrue(expiries)
        for expiry in expiries:
            self.assertAlmostEqual(expiry - time.time(), 120, delta=5)

    def test_schedule_expires_when_the_next_announcement_does(self):
        Announcement.objects.create(
            content="Closed Friday",
            expires=timezone.now() + datetime.timedelta(minutes=10),
        )
        self.client.get(reverse("schedule"))
        expiries = [
            expiry
            for key, expiry in caches["default"]._expire_info.items()
            if "views.decorators.cache" in key
        ]
        self.assertTrue(expiries)
        for expiry in expiries:
            self.assertAlmostEqual(expiry - time.time(), 600, delta=5)

    def test_browsers_revalidate_fresh_and_cached_pages(self):
        first = self.client.get(reverse("schedule"))
        second = self.client.get(reverse("schedule"))
        self.assertIn("Age", second, "second request should come from the page cache")
        for response in (first, second):
            self.assertEqual(response["Cache-Control"], "no-cache")
            self.assertNotIn("Expires", response)


class BrowserRevalidateTests(SimpleTestCase):
    def run_middleware(self, response):
        return BrowserRevalidateMiddleware(lambda request: response)(
            RequestFactory().get("/")
        )

    def test_leaves_pages_that_opt_out_of_caching_alone(self):
        response = HttpResponse()
        response["Cache-Control"] = (
            "max-age=0, no-cache, no-store, must-revalidate, private"
        )
        self.assertIn("no-store", self.run_middleware(response)["Cache-Control"])

    def test_leaves_non_html_alone(self):
        response = HttpResponse(content_type="text/calendar")
        response["Cache-Control"] = "max-age=3600"
        self.assertEqual(self.run_middleware(response)["Cache-Control"], "max-age=3600")


@override_settings(CACHES=LOCMEM_CACHE)
class ClearCacheOnStaffWriteTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user("staff", is_staff=True)
        self.member = User.objects.create_user("member")

    def cache_survives(self, method, user, status=200):
        cache.set("page", "cached")
        request = getattr(RequestFactory(), method)("/")
        request.user = user
        ClearCacheOnStaffWriteMiddleware(lambda r: HttpResponse(status=status))(request)
        return cache.get("page") == "cached"

    def test_staff_changes_clear_the_cache(self):
        for method in ("post", "put", "patch", "delete"):
            self.assertFalse(self.cache_survives(method, self.staff), method)
        self.assertFalse(self.cache_survives("post", self.staff, status=302))

    def test_reads_failures_and_non_staff_leave_it(self):
        self.assertTrue(self.cache_survives("get", self.staff))
        self.assertTrue(self.cache_survives("post", self.staff, status=400))
        self.assertTrue(self.cache_survives("post", self.member))
        self.assertTrue(self.cache_survives("post", AnonymousUser()))
