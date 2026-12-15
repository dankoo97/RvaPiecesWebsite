import datetime

from django.core.cache import cache
from django.http import HttpResponsePermanentRedirect
from django.middleware.cache import UpdateCacheMiddleware
from django.utils import timezone
from django.utils.cache import get_max_age, patch_cache_control


class WwwRedirectMiddleware:
    """Permanently redirect www.<domain> to the bare <domain>, keeping the path and query.

    Cloud Run terminates TLS for both hostnames, so the redirect always targets https.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        host = request.get_host()
        if host.startswith("www."):
            return HttpResponsePermanentRedirect(
                f"https://{host[4:]}{request.get_full_path()}"
            )
        return self.get_response(request)


def seconds_until_midnight(now=None):
    """Seconds until the next midnight in the site's time zone (America/New_York)."""
    now = timezone.localtime(now)
    midnight = timezone.make_aware(
        datetime.datetime.combine(
            now.date() + datetime.timedelta(days=1), datetime.time.min
        )
    )
    # Subtract in UTC: Python ignores DST changes when both datetimes share a time zone.
    utc = datetime.timezone.utc
    return max(1, int((midnight.astimezone(utc) - now.astimezone(utc)).total_seconds()))


class UpdateCacheUntilMidnightMiddleware(UpdateCacheMiddleware):
    """Django's page cache, but cached pages expire at midnight instead of a fixed time after caching.

    Pages show things "as of today": today's date on the schedule, the next month from the 15th,
    expired Chessnut events. Expiring at midnight keeps those right without shortening the cache.
    """

    def process_response(self, request, response):
        if self._should_update_cache(request, response):
            max_age = get_max_age(response)
            # max-age=0 means "don't cache", which the parent class honours.
            if max_age != 0:
                ttl = min(max_age or self.cache_timeout, seconds_until_midnight())
                patch_cache_control(response, max_age=ttl)
        return super().process_response(request, response)


class BrowserRevalidateMiddleware:
    """Tell browsers to check back with the server before reusing a page.

    The page cache sets max-age to however long the server keeps the page, so browsers would hold
    on to it too, and clearing the server cache wouldn't reach them. Pages still come straight from
    the server's cache, so checking back is cheap. Responses that already opt out of caching (the
    admin) and non-HTML responses (the calendar feed) are left alone.

    Must come before UpdateCacheUntilMidnightMiddleware in MIDDLEWARE so it sees fresh and cached
    responses alike, after the server copy is stored.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not response.get("Content-Type", "").startswith("text/html"):
            return response
        cache_control = response.get("Cache-Control", "").lower()
        if "no-store" in cache_control or "private" in cache_control:
            return response
        response["Cache-Control"] = "no-cache"
        del response["Expires"]
        return response


class ClearCacheOnStaffWriteMiddleware:
    """Clear the page cache whenever staff change something, so visitors see it right away.

    Any successful POST/PUT/PATCH/DELETE by a staff user counts: admin edits and bulk actions, and
    the staff forms on event pages. Must come after AuthenticationMiddleware.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (
            request.method in ("GET", "HEAD", "OPTIONS", "TRACE")
            or response.status_code >= 400
        ):
            return response
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and user.is_staff:
            cache.clear()
        return response
