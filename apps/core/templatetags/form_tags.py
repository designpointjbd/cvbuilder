from django import template

register = template.Library()


@register.filter
def add_class(field, css: str):
    """Render a bound field with extra CSS classes without losing existing ones."""
    base = field.field.widget.attrs.get("class", "")
    return field.as_widget(attrs={"class": f"{base} {css}".strip()})


@register.filter
def initials(value) -> str:
    """Return 1-2 initials for an avatar fallback."""
    text = str(value or "").strip()
    if not text:
        return "?"
    if "@" in text:
        text = text.split("@", 1)[0].replace(".", " ").replace("_", " ")
    parts = [part for part in text.split() if part]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()
