from django.utils.html import format_html
from django.utils.safestring import SafeString

GREEN = "#2E7D4F"
RED = "#B3261E"
BLUE = "#2F6DB5"
GRAY = "#6B6577"
STATUS_COLORS: dict[str, str] = {
    "open": BLUE,
    "preparing": GRAY,
    "pending": GRAY,
    "voting": BLUE,
    "in_progress": BLUE,
    "processing": BLUE,
    "finished": GREEN,
    "completed": GREEN,
    "accepted": GREEN,
    "failed": RED,
    "cancelled": RED,
    "rejected": RED,
}


def colored_label(text: str, color: str) -> SafeString:
    """Return a small colored badge for the admin list."""
    return format_html(
        '<span style="background:{};color:#fff;padding:2px 8px;'
        'border-radius:10px;font-size:12px">{}</span>',
        color,
        text,
    )


def status_label(value: str, text: str) -> SafeString:
    """Return the badge of a status, red for failures and green for success."""
    return colored_label(text, STATUS_COLORS.get(value, GRAY))


def progress_bar(done: int, total: int) -> SafeString:
    """Return a progress bar with the percent of done items."""
    percent: int = round(done * 100 / total) if total else 0
    return format_html(
        '<div style="width:110px;background:#E3DEEA;border-radius:6px">'
        '<div style="width:{}%;background:#6B1D34;color:#fff;font-size:11px;'
        'text-align:center;border-radius:6px">{}%</div></div>',
        percent,
        percent,
    )
