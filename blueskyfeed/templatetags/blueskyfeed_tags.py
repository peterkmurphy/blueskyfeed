from django import template

from blueskyfeed.conf import get_sidebar_title
from blueskyfeed.feed import display_handle, get_author_feed

register = template.Library()


@register.inclusion_tag("blueskyfeed/feed.html", takes_context=False)
def bluesky_feed():
    feed = get_author_feed()
    return {
        "posts": feed.posts,
        "profile_url": feed.profile_url,
        "error": feed.error,
        "handle": feed.handle,
        "display_handle": display_handle(feed.handle) if feed.handle else "",
        "sidebar_title": get_sidebar_title(),
    }
