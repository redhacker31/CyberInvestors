"""Loopback-only verification of the real desk with a local RSS fixture."""

from email.utils import format_datetime
from unittest.mock import patch

from apps.private.__main__ import main
from nifds.connectors.private import ET_URL, now


def sample(url, *args, **kwargs):
    if url != ET_URL:
        raise RuntimeError("No external requests allowed")
    at = now()
    return (
        f"""<rss><channel><item><title>Synthetic market update &amp; test &lt;b&gt;sample&lt;/b&gt;</title>
        <link>https://economictimes.indiatimes.com/markets/example</link>
        <pubDate>{format_datetime(at)}</pubDate></item></channel></rss>""".encode(),
        at,
    )


if __name__ == "__main__":
    with patch("apps.private.service.fetch", sample):
        main()
