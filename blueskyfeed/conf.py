from django.conf import settings


def get_handle() -> str:
    return getattr(settings, "BLUESKYFEED_HANDLE", "").strip()


def get_sidebar_title() -> str:
    return getattr(settings, "BLUESKYFEED_SIDEBAR_TITLE", "Recent Posts")


def get_feed_limit() -> int:
    return max(1, min(int(getattr(settings, "BLUESKYFEED_FEED_LIMIT", 5)), 20))


def get_timeout() -> float:
    return float(getattr(settings, "BLUESKYFEED_TIMEOUT", 5))


def get_cache_seconds() -> int:
    return int(getattr(settings, "BLUESKYFEED_CACHE_SECONDS", 300))


def get_user_agent() -> str:
    return getattr(settings, "BLUESKYFEED_USER_AGENT", "blueskyfeed/1.0")
