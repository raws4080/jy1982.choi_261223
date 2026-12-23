"""문제 2 회귀 테스트: 회원가에서 고친 뒤에도 그대로여야 하는 기능(harness/CONTRACT-2.md 「지킬 기능」).

정답은 업무 규칙(docs/rules-2.md)으로 계산한 글자 값이다. 할인율은 규칙의 예시인 10%로 고정한다
(운영팀이 설정값을 바꿔도 이 테스트의 정답은 그대로다).
장바구니 골드 단가는 할인한 값의 일의 자리가 5 이상이면 지금 틀린다. 그 경우는 재현 테스트 C1이 맡는다.
"""

import re

from django.test import TestCase, override_settings

from catalog.models import Order
from catalog.tests.factories import make_category, make_product
from catalog.tests.pricing_flow import _rows, _text, screen_prices, set_tier


@override_settings(MEMBER_DISCOUNT_RATES={"basic": 0, "gold": 10})
class MemberPriceFeatureTest(TestCase):
    def setUp(self):
        self.bread = make_category("하드빵", "hard-bread")

    def html(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.content.decode("utf-8")

    def selected_tier(self, html):
        """머리글의 회원 등급 선택에서 골라져 있는 글자."""
        return re.search(r"<option[^>]*\sselected[^>]*>(.*?)</option>", html).group(1)

    def add_to_cart(self, slug, quantity):
        self.client.post(f"/cart/add/{slug}/", {"quantity": quantity})

    def order(self):
        response = self.client.post("/order/", follow=True)
        self.assertEqual(response.status_code, 200)
        return response.content.decode("utf-8")

    def all_screens(self, slug):
        """머리글이 나오는 화면마다 {화면 이름: HTML}. 상품 1개를 담아 주문까지 간다."""
        self.add_to_cart(slug, 1)
        return {
            "홈": self.html("/"),
            "목록": self.html("/products/"),
            "상세": self.html(f"/products/{slug}/"),
            "장바구니": self.html("/cart/"),
            "주문 완료": self.order(),
            "픽업 예약": self.html("/reservations/new/"),
        }

    # 기능: 일반 등급에는 모든 화면에서 정가가 보인다 (P1) · F-PRICING-001 · T-PRICING-001-FUNC-001
    # 경우: 일반, 정가 4,350원 2개·4,355원 2개·2,995원 3개 → 목록·상세·장바구니·주문 단가 모두 4,350원·4,355원·2,995원, 장바구니 줄 금액·주문 금액 8,700원·8,710원·8,985원, 배너 없음
    def test_p1_basic_pays_list_price(self):
        units, totals = ("list", "detail", "cart_unit", "order_unit"), ("cart_line", "order_total")
        for price, quantity, unit, total in [
            (4350, 2, "4,350원", "8,700원"),
            (4355, 2, "4,355원", "8,710원"),
            (2995, 3, "2,995원", "8,985원"),
        ]:
            with self.subTest(price=price):
                # Given
                product = make_product(f"일반 {price}", self.bread, price=price)
                # When
                seen = screen_prices(self.client, product.slug, quantity=quantity, tier="basic")
                # Then
                self.assertEqual({screen: seen[screen] for screen in units}, dict.fromkeys(units, unit))
                self.assertEqual({screen: seen[screen] for screen in totals}, dict.fromkeys(totals, total))
                self.assertEqual(seen["banner"], "")

    # 기능: 골드 회원가는 정가에서 할인율만큼 깎고 10원 미만을 버린 값이다 (P2) · F-PRICING-002 · T-PRICING-002-FUNC-001
    # 경우: 골드 10%, 정가 4,350원·4,360원·5,000원·2,990원·4,355원 → 목록·상세·주문 단가 3,910원·3,920원·4,500원·2,690원·3,910원
    def test_p2_gold_price_in_list_detail_order(self):
        screens = ("list", "detail", "order_unit")
        for price, expected in [
            (4350, "3,910원"),  # 3,915 → 일의 자리 5를 버린다
            (4360, "3,920원"),  # 3,924 → 일의 자리 4를 버린다
            (5000, "4,500원"),  # 4,500 → 버릴 것이 없다
            (2990, "2,690원"),  # 2,691
            (4355, "3,910원"),  # 3,919.5
        ]:
            with self.subTest(price=price):
                # Given
                product = make_product(f"골드 {price}", self.bread, price=price)
                # When
                seen = screen_prices(self.client, product.slug, quantity=2, tier="gold")
                # Then
                self.assertEqual({screen: seen[screen] for screen in screens}, dict.fromkeys(screens, expected))

    # 기능: 골드 회원가는 정가에서 할인율만큼 깎고 10원 미만을 버린 값이다 (P2) · F-PRICING-002 · T-PRICING-002-FUNC-002
    # 경우: 골드 10%, 정가 4,360원·5,000원·2,990원 → 장바구니 단가 3,920원·4,500원·2,690원
    def test_p2_gold_price_in_cart(self):
        # 할인한 값의 일의 자리가 5 이상인 정가는 지금 틀리므로 C1에서 본다
        for price, expected in [(4360, "3,920원"), (5000, "4,500원"), (2990, "2,690원")]:
            with self.subTest(price=price):
                # Given
                product = make_product(f"장바구니 {price}", self.bread, price=price)
                # When
                seen = screen_prices(self.client, product.slug, quantity=2, tier="gold")
                # Then
                self.assertEqual(seen["cart_unit"], expected)

    # 기능: 줄 금액은 단가 × 수량이고, 합계는 줄 금액을 더한 값이다 (P3) · F-PRICING-003 · T-PRICING-003-FUNC-001
    # 경우: 정가 4,360원 3개 + 5,000원 2개 → 장바구니·주문 모두 일반 13,080원 + 10,000원 = 23,080원 / 골드 11,760원 + 9,000원 = 20,760원
    def test_p3_line_total_and_sum(self):
        # Given
        make_product("호두 깜빠뉴", self.bread, price=4360, slug="walnut")
        make_product("통밀 식빵", self.bread, price=5000, slug="wheat")
        for tier, walnut, wheat, total in [
            ("basic", "13,080원", "10,000원", "23,080원"),
            ("gold", "11,760원", "9,000원", "20,760원"),  # 3,920 × 3, 4,500 × 2
        ]:
            # When
            set_tier(self.client, tier)
            self.add_to_cart("walnut", 3)
            self.add_to_cart("wheat", 2)
            cart = self.html("/cart/")
            order = self.order()
            # Then
            for screen, page, total_id in [("장바구니", cart, "cart-total"), ("주문", order, "order-total")]:
                with self.subTest(tier=tier, screen=screen):
                    line_totals = {row["slug"]: row["line_total"] for row in _rows(page, "data-line")}
                    self.assertEqual(line_totals, {"walnut": walnut, "wheat": wheat})
                    self.assertEqual(_text(page, total_id), total)

    # 기능: 줄 금액은 단가 × 수량이고, 합계는 줄 금액을 더한 값이다 (P3) · F-PRICING-003 · T-PRICING-003-FUNC-002
    # 경우: 골드 주문, 회원가 3,910원 2개 → 줄 금액·주문 금액 7,820원 / 3,910원 2개 + 4,500원 1개 → 주문 금액 12,320원
    def test_p3_gold_order_total(self):
        # Given
        make_product("호두 깜빠뉴", self.bread, price=4350, slug="walnut")  # 회원가 3,910원
        make_product("통밀 식빵", self.bread, price=5000, slug="wheat")  # 회원가 4,500원
        set_tier(self.client, "gold")
        for quantities, lines, total in [
            ({"walnut": 2}, {"walnut": "7,820원"}, "7,820원"),
            ({"walnut": 2, "wheat": 1}, {"walnut": "7,820원", "wheat": "4,500원"}, "12,320원"),
        ]:
            with self.subTest(quantities=quantities):
                # When
                for slug, quantity in quantities.items():
                    self.add_to_cart(slug, quantity)
                order = self.order()
                # Then
                self.assertEqual({row["slug"]: row["line_total"] for row in _rows(order, "data-line")}, lines)
                self.assertEqual(_text(order, "order-total"), total)

    # 기능: 헤더 배너의 할인율은 실제로 적용하는 할인율과 같다 (P4) · F-PRICING-004 · T-PRICING-004-FUNC-001
    # 경우: 골드 10%, 정가 5,000원 → 상세 회원가 4,500원, 홈·목록·상세·장바구니·주문 완료·픽업 예약의 배너 「골드 회원 10% 할인」
    def test_p4_banner_shows_applied_rate(self):
        # Given
        make_product("통밀 식빵", self.bread, price=5000, slug="wheat")
        # When
        set_tier(self.client, "gold")
        screens = self.all_screens("wheat")
        # Then
        self.assertEqual(_text(screens["상세"], "member-price"), "4,500원")
        for screen, page in screens.items():
            with self.subTest(screen=screen):
                self.assertEqual(_text(page, "member-banner"), "골드 회원 10% 할인")

    # 기능: 상품 상세의 회원가는 골드 회원에게만 보인다 (P5) · F-PRICING-009 · T-PRICING-009-FUNC-001
    # 경우: 정가 5,000원, 일반 → 정가 5,000원만 보이고 회원가 없음 / 골드 → 정가 5,000원과 회원가 4,500원
    def test_p5_detail_member_price_only_for_gold(self):
        # Given
        make_product("통밀 식빵", self.bread, price=5000, slug="wheat")
        for tier, shown, member_price in [("basic", False, ""), ("gold", True, "4,500원")]:
            with self.subTest(tier=tier):
                # When
                set_tier(self.client, tier)
                detail = self.html("/products/wheat/")
                # Then
                self.assertEqual(_text(detail, "list-price"), "5,000원")
                self.assertEqual('id="member-price"' in detail, shown)  # _text는 칸이 없어도 비어 있어도 ""라서 칸이 있는지 따로 본다
                self.assertEqual(_text(detail, "member-price"), member_price)

    # 기능: 머리글의 할인 배너는 골드 회원에게만 보인다 (P6) · F-PRICING-010 · T-PRICING-010-FUNC-001
    # 경우: 등급을 고르기 전·골드에서 일반으로 바꾼 뒤 → 홈·목록·상세·장바구니·주문 완료·픽업 예약 모두 배너 없음 / 골드 → 모두 배너 있음
    def test_p6_banner_only_for_gold(self):
        # Given
        make_product("통밀 식빵", self.bread, price=5000, slug="wheat")
        for tier, shown in [(None, False), ("gold", True), ("basic", False)]:
            # When
            if tier:
                set_tier(self.client, tier)
            screens = self.all_screens("wheat")
            # Then
            for screen, page in screens.items():
                with self.subTest(tier=tier, screen=screen):
                    self.assertEqual('id="member-banner"' in page, shown)  # 빈 배너도 「보인다」로 센다

    # 기능: 머리글에서 회원 등급을 고르면 보던 화면으로 돌아오고 고른 등급이 유지된다 (P7) · F-PRICING-011 · T-PRICING-011-FUNC-001
    # 경우: 고르기 전 → 「일반」 / 상품 상세에서 골드 적용 → 같은 상세 화면, 목록에서도 「골드」 / 없는 등급 vip → 「골드」 그대로 / 일반 적용 → 「일반」
    def test_p7_choose_tier_in_header(self):
        # Given
        make_product("통밀 식빵", self.bread, price=5000, slug="wheat")
        # When
        page = self.html("/products/wheat/")
        # Then
        self.assertEqual(self.selected_tier(page), "일반")
        for tier, expected in [("gold", "골드"), ("vip", "골드"), ("basic", "일반")]:
            with self.subTest(tier=tier):
                # When
                back_to = re.search(r'name="next" value="([^"]*)"', page).group(1)
                response = self.client.post("/member/tier/", {"tier": tier, "next": back_to})
                detail, listing = self.html("/products/wheat/"), self.html("/products/")
                # Then
                self.assertRedirects(response, "/products/wheat/")
                self.assertEqual(self.selected_tier(detail), expected)
                self.assertEqual(self.selected_tier(listing), expected)

    # 기능: 주문하면 주문이 저장되고 장바구니가 비워진다 (P8) · F-PRICING-012 · T-PRICING-012-FUNC-001
    # 경우: 골드, 정가 4,350원 2개 + 2,990원 1개 주문 → 주문 1건(골드, 10,510원)·주문 줄 2건 저장, 장바구니 빔 / 빈 장바구니로 주문 → 주문이 늘지 않음
    def test_p8_order_is_saved_and_cart_emptied(self):
        # Given
        make_product("호두 깜빠뉴", self.bread, price=4350, slug="walnut")
        make_product("플레인 베이글", self.bread, price=2990, slug="bagel")
        # When
        set_tier(self.client, "gold")
        self.add_to_cart("walnut", 2)
        self.add_to_cart("bagel", 1)
        self.order()
        cart = self.html("/cart/")
        # Then
        order = Order.objects.get()
        self.assertEqual((order.tier, order.total), ("gold", 10510))  # 3,910 × 2 + 2,690 × 1
        self.assertEqual(
            set(order.lines.values_list("product__slug", "quantity", "unit_price", "line_total")),
            {("walnut", 2, 3910, 7820), ("bagel", 1, 2690, 2690)},
        )
        self.assertIn("장바구니가 비어 있습니다", cart)
        # When
        self.order()
        # Then
        self.assertEqual(Order.objects.count(), 1)
