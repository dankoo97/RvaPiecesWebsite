from django.conf import settings


def absolute_url(path_or_url: str) -> str:
    """An absolute link to `path_or_url` on this deployment; absolute URLs pass through.

    Used wherever a link leaves the site (Discord replies, link previews), so dev links
    point at dev. The base comes from settings.SITE_URL.
    """
    if path_or_url.startswith(("http://", "https://")):
        return path_or_url
    return settings.SITE_URL + path_or_url
