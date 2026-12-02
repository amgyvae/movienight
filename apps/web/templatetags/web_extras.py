from django import template

register = template.Library()


@register.filter
def initials(title):
    words = [w for w in str(title).split() if w]
    return ''.join(w[0] for w in words[:2]).upper() or '?'


@register.filter
def hue(pk):
    """Стабильный оттенок для заглушки постера."""
    return (int(pk) * 47) % 360


@register.filter
def percent(part, total):
    try:
        return round(int(part) * 100 / int(total)) if int(total) else 0
    except (TypeError, ValueError):
        return 0


@register.filter
def runtime_text(minutes):
    if not minutes:
        return ''
    h, m = divmod(int(minutes), 60)
    return f'{h} ч {m:02d} мин' if h else f'{m} мин'
