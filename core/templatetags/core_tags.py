from django import template

from core import money

register = template.Library()


@register.filter
def cents(value):
    return money.cents_to_display(value)


@register.filter
def cents_whole(value):
    return money.cents_to_display(value, with_cents=False)


@register.filter
def bps(value):
    return money.bps_to_display(value)
