"""Turn user input into an Instagram post shortcode.

The API never fetches the URL the caller sent. It extracts the shortcode and rebuilds a fixed
``https://www.instagram.com/p/<shortcode>/`` URL, so a caller cannot point the server at an
internal address, a look-alike domain, or a different port (server-side request forgery).
"""

import re
from urllib.parse import urlsplit

MAX_URL_LENGTH = 2048
ALLOWED_HOSTS = frozenset({"instagram.com", "www.instagram.com", "m.instagram.com"})
# Optional "<username>/" prefix: Instagram also shares posts as /<user>/p/<code>/.
POST_PATH = re.compile(r"^/(?:[A-Za-z0-9._]{1,30}/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]{5,40})/?$")


class InvalidInstagramUrlError(ValueError):
    """The input is not a public Instagram post or reel URL."""


def parse_post_url(url: str) -> str:
    """Return the post shortcode, or raise :class:`InvalidInstagramUrlError`."""
    url = url.strip()
    if not url or len(url) > MAX_URL_LENGTH:
        raise InvalidInstagramUrlError("URL is empty or too long")
    parts = urlsplit(url)
    if parts.scheme.lower() not in {"http", "https"}:
        raise InvalidInstagramUrlError("URL must use http or https")
    if parts.username or parts.password or parts.port is not None:
        raise InvalidInstagramUrlError("URL must not contain credentials or a port")
    if (parts.hostname or "") not in ALLOWED_HOSTS:
        raise InvalidInstagramUrlError("URL must be on instagram.com")
    match = POST_PATH.match(parts.path)
    if match is None:
        raise InvalidInstagramUrlError("URL must point to a post: instagram.com/p/<code>/")
    return match.group(1)


def canonical_post_url(shortcode: str) -> str:
    return f"https://www.instagram.com/p/{shortcode}/"
