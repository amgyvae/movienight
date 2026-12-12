from typing import Any

from django import template
from django.utils.translation import gettext

register = template.Library()

DEGREES = 360
HUE_STEP = 47
MINUTES_IN_HOUR = 60


@register.filter
def initials(title: Any) -> str:
    """Return the first letters of the first two words of the title."""
    words = [w for w in str(title).split() if w]
    return "".join(w[0] for w in words[:2]).upper() or "?"


@register.filter
def hue(pk: Any) -> int:
    """Stable color shade for the poster placeholder."""
    return (int(pk) * HUE_STEP) % DEGREES


@register.filter
def percent(part: Any, total: Any) -> int:
    """Return part as a percent of total, 0 when it cannot be counted."""
    try:
        return round(int(part) * 100 / int(total)) if int(total) else 0
    except (TypeError, ValueError):
        return 0


@register.filter
def runtime_text(minutes: Any) -> str:
    """Format minutes as "1 h 05 min" in the active language."""
    if not minutes:
        return ""
    hours, mins = divmod(int(minutes), MINUTES_IN_HOUR)
    if hours:
        return gettext("%(h)d h %(m)02d min") % {"h": hours, "m": mins}
    return gettext("%(m)d min") % {"m": mins}
