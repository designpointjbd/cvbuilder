from django import template

from apps.cvs.presentation import (
    cv_date_range as format_date_range,
    cv_label as get_label,
    cv_language_name as get_language_name,
    cv_month_year as format_month_year,
    translate_cv_display,
)

register = template.Library()


@register.filter
def cv_section_order(cv, slug: str) -> int:
    order = cv.section_order or []
    return order.index(slug) if slug in order else 99


@register.filter
def cv_label(language: str, key: str) -> str:
    return get_label(language, key)


@register.filter
def cv_translate(value: str, language: str) -> str:
    return translate_cv_display(language, value)


@register.filter(name="cv_language_name")
def language_name(language: str) -> str:
    return get_language_name(language)


@register.filter
def cv_date_range(item, language: str) -> str:
    return format_date_range(item, language)


@register.filter
def cv_month_year(value, language: str) -> str:
    return format_month_year(value, language)
