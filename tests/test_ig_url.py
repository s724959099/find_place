"""Only public Instagram post URLs are accepted, and we always fetch a URL we built ourselves."""

import pytest

from core.instagram_url import InvalidInstagramUrlError, canonical_post_url, parse_post_url


@pytest.mark.parametrize(
    ("url", "shortcode"),
    [
        ("https://www.instagram.com/p/C-jfnszynMf/", "C-jfnszynMf"),
        ("https://instagram.com/p/C-jfnszynMf", "C-jfnszynMf"),
        ("http://m.instagram.com/p/C-jfnszynMf/?igsh=abc123", "C-jfnszynMf"),
        ("https://www.instagram.com/reel/DAbc_12345/", "DAbc_12345"),
        ("https://www.instagram.com/marcohu1216/p/C-jfnszynMf/", "C-jfnszynMf"),
        ("https://www.instagram.com/marcohu1216/reel/DAbc_12345/?igsh=x", "DAbc_12345"),
        ("  https://WWW.INSTAGRAM.COM/p/C-jfnszynMf/  ", "C-jfnszynMf"),
    ],
)
def test_accepts_post_and_reel_urls(url: str, shortcode: str) -> None:
    assert parse_post_url(url) == shortcode


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/p/C-jfnszynMf/",  # not instagram
        "https://www.instagram.com/marcohu1216/",  # profile, not a post
        "http://127.0.0.1/p/C-jfnszynMf/",  # internal address
        "http://169.254.169.254/latest/meta-data/",  # cloud metadata endpoint
        "https://instagram.com.evil.com/p/C-jfnszynMf/",  # look-alike domain
        "https://evil.com/?next=instagram.com/p/C-jfnszynMf/",  # instagram only in query
        "https://www.instagram.com@evil.com/p/C-jfnszynMf/",  # userinfo trick
        "https://www.instagram.com:8443/p/C-jfnszynMf/",  # non-default port
        "file:///etc/passwd",
        "ftp://instagram.com/p/C-jfnszynMf/",
        "https://www.instagram.com/p/../../admin/",
        "https://www.instagram.com/p/C-jf%2Fnszyn/",
        "",
        "https://www.instagram.com/p/" + "A" * 3000,
    ],
)
def test_rejects_everything_else(url: str) -> None:
    with pytest.raises(InvalidInstagramUrlError):
        parse_post_url(url)


def test_canonical_url_is_rebuilt_from_shortcode_only() -> None:
    assert canonical_post_url("C-jfnszynMf") == "https://www.instagram.com/p/C-jfnszynMf/"
