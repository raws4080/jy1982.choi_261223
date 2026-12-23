"""회원 할인율과 회원가 계산. 템플릿 필터이면서 쇼핑 화면(shop_views)도 함께 쓴다.

    {% load member %}
    {{ product.price|member_price:member_tier|won }}
    {{ member_tier|member_discount_rate }}%
"""

from django import template
from django.conf import settings

register = template.Library()


@register.filter
def member_discount_rate(tier):
    """회원 등급의 할인율(%). 할인율 설정은 여기서만 읽는다."""
    return settings.MEMBER_DISCOUNT_RATES[tier]


@register.filter
def member_price(price, tier):
    """정가와 회원 등급으로 회원가(원)를 계산한다."""
    discounted = price * (100 - member_discount_rate(tier)) // 100
    return discounted - discounted % 10  # 10원 미만 버림
