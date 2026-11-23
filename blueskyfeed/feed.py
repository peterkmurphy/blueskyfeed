"""Cached Bluesky author feed for Django templates.

Designed as a Bluesky counterpart to Mezzanine's twitter sidebar widget
(feature and placement), using the public AT Protocol API rather than
Mezzanine's Twitter integration.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from django.core.cache import cache
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.html import escape
from django.utils.safestring import SafeString, mark_safe

from blueskyfeed.conf import (
    get_cache_seconds,
    get_feed_limit,
    get_handle,
    get_sidebar_title,
    get_timeout,
    get_user_agent,
)

logger = logging.getLogger(__name__)

BLUESKY_PUBLIC_API = "https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed"
POST_URI_RE = re.compile(r"/app\.bsky\.feed\.post/([^/]+)$")
REPOST_REASON = "app.bsky.feed.defs#reasonRepost"


@dataclass(frozen=True)
class BlueskyPost:
    text_html: SafeString
    created_at: datetime | None
    url: str
    author_full_name: str
    author_handle: str
    author_display_handle: str
    author_profile_url: str
    author_avatar_url: str
    is_repost: bool = False
    reposter_full_name: str = ""
    reposter_handle: str = ""
    reposter_display_handle: str = ""
    reposter_profile_url: str = ""


@dataclass(frozen=True)
class BlueskyFeedResult:
    posts: list[BlueskyPost]
    profile_url: str
    handle: str = ""
    error: str | None = None


def _cache_key(handle: str, limit: int) -> str:
    return f"blueskyfeed:author-feed:{handle}:{limit}"


def profile_url(handle: str) -> str:
    return f"https://bsky.app/profile/{quote(handle, safe='.')}"


def display_handle(handle: str) -> str:
    if handle.endswith(".bsky.social"):
        return f"@{handle.removesuffix('.bsky.social')}"
    return f"@{handle}"


def _post_url(handle: str, uri: str) -> str:
    match = POST_URI_RE.search(uri)
    if match:
        return f"{profile_url(handle)}/post/{match.group(1)}"
    return profile_url(handle)


def _parse_created_at(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = parse_datetime(value)
    if parsed is None:
        return None
    if timezone.is_naive(parsed):
        return timezone.make_aware(parsed, timezone=timezone.utc)
    return parsed


def _author_identity(author: dict[str, Any]) -> dict[str, str]:
    handle = str(author.get("handle") or "")
    full_name = str(author.get("displayName") or handle or "Unknown")
    return {
        "full_name": full_name,
        "handle": handle,
        "display_handle": display_handle(handle) if handle else "",
        "profile_url": profile_url(handle) if handle else "",
        "avatar_url": str(author.get("avatar") or ""),
    }


def _safe_href(uri: str) -> str | None:
    """Return uri if it uses an allowlisted scheme; otherwise None."""
    cleaned = (uri or "").strip()
    if not cleaned:
        return None
    lower = cleaned.lower()
    if lower.startswith("https://") or lower.startswith("http://"):
        return cleaned
    logger.warning("Rejected Bluesky facet URI with disallowed scheme: %r", cleaned[:120])
    return None


def render_richtext(text: str, facets: list[Any] | None) -> SafeString:
    if not text:
        return mark_safe("")

    if not facets:
        return mark_safe(escape(text).replace("\n", "<br>"))

    encoded = text.encode("utf-8")
    # Third value is href or None (plain-text label only).
    link_spans: list[tuple[int, int, str | None]] = []
    for facet in facets:
        index = facet.get("index") or {}
        start = int(index.get("byteStart", 0))
        end = int(index.get("byteEnd", 0))
        for feature in facet.get("features") or []:
            feature_type = feature.get("$type", "")
            if feature_type == "app.bsky.richtext.facet#link":
                uri = feature.get("uri")
                if uri:
                    link_spans.append((start, end, _safe_href(str(uri))))
            elif feature_type == "app.bsky.richtext.facet#mention":
                handle = feature.get("handle")
                if handle:
                    link_spans.append((start, end, profile_url(str(handle))))

    if not link_spans:
        return mark_safe(escape(text).replace("\n", "<br>"))

    link_spans.sort(key=lambda item: item[0])
    parts: list[str] = []
    cursor = 0
    for start, end, href in link_spans:
        if start < cursor or end <= start or end > len(encoded):
            continue
        parts.append(escape(encoded[cursor:start].decode("utf-8")))
        label = encoded[start:end].decode("utf-8")
        if href:
            parts.append(f'<a href="{escape(href)}">{escape(label)}</a>')
        else:
            parts.append(escape(label))
        cursor = end
    parts.append(escape(encoded[cursor:].decode("utf-8")))
    return mark_safe("".join(parts).replace("\n", "<br>"))

def _normalize_post(feed_handle: str, item: dict[str, Any]) -> BlueskyPost | None:
    post = item.get("post") or {}
    record = post.get("record") or {}
    text = str(record.get("text") or "").strip()
    if not text:
        return None

    author = _author_identity(post.get("author") or {})
    uri = str(post.get("uri") or "")
    post_url = _post_url(feed_handle, uri)

    is_repost = False
    reposter = {
        "full_name": "",
        "handle": "",
        "display_handle": "",
        "profile_url": "",
    }
    reason = item.get("reason") or {}
    if reason.get("$type") == REPOST_REASON:
        is_repost = True
        reposter = _author_identity(reason.get("by") or {})

    return BlueskyPost(
        text_html=render_richtext(text, record.get("facets")),
        created_at=_parse_created_at(record.get("createdAt")),
        url=post_url,
        author_full_name=author["full_name"],
        author_handle=author["handle"],
        author_display_handle=author["display_handle"],
        author_profile_url=author["profile_url"],
        author_avatar_url=author["avatar_url"],
        is_repost=is_repost,
        reposter_full_name=reposter["full_name"],
        reposter_handle=reposter["handle"],
        reposter_display_handle=reposter["display_handle"],
        reposter_profile_url=reposter["profile_url"],
    )


def fetch_author_feed(handle: str, limit: int, timeout: float) -> BlueskyFeedResult:
    sidebar_title = get_sidebar_title()
    profile = profile_url(handle)
    params = f"actor={quote(handle, safe='.')}&limit={limit}"
    request = Request(
        f"{BLUESKY_PUBLIC_API}?{params}",
        headers={"Accept": "application/json", "User-Agent": get_user_agent()},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.load(response)
    except HTTPError as exc:
        logger.warning("Bluesky feed HTTP error for %s: %s", handle, exc)
        return BlueskyFeedResult(
            [], profile, handle, f"{sidebar_title} are temporarily unavailable."
        )
    except URLError as exc:
        logger.warning("Bluesky feed network error for %s: %s", handle, exc)
        return BlueskyFeedResult(
            [], profile, handle, f"{sidebar_title} are temporarily unavailable."
        )
    except (TimeoutError, json.JSONDecodeError, ValueError) as exc:
        logger.warning("Bluesky feed parse error for %s: %s", handle, exc)
        return BlueskyFeedResult([], profile, handle, f"{sidebar_title} could not be loaded.")

    if not isinstance(payload, dict):
        return BlueskyFeedResult(
            [], profile, handle, f"{sidebar_title} returned unexpected data."
        )

    posts: list[BlueskyPost] = []
    for item in payload.get("feed") or []:
        if not isinstance(item, dict):
            continue
        post = _normalize_post(handle, item)
        if post:
            posts.append(post)

    return BlueskyFeedResult(posts, profile, handle)


def get_author_feed() -> BlueskyFeedResult:
    handle = get_handle()
    if not handle:
        return BlueskyFeedResult([], "", "")

    limit = get_feed_limit()
    timeout = get_timeout()
    cache_seconds = get_cache_seconds()
    cache_key = _cache_key(handle, limit)

    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    result = fetch_author_feed(handle, limit, timeout)
    cache.set(cache_key, result, cache_seconds)
    return result
