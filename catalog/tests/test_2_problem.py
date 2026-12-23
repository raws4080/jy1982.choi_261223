"""문제 2 재현 테스트: 골드 회원 금액이 화면마다 다르다. 고치기 전에는 실패가 정상이다."""

from django.test import TestCase, override_settings

from catalog.tests.factories import make_category, make_product
from catalog.tests.pricing_flow import screen_prices
from harness.problems.p2_member_price import describe_follow, follow_report, source_report


class MemberPriceProblemTest(TestCase):
    longMessage = False  # 실패하면 아래에 적은 메시지만 보인다

    def setUp(self):
        self.bread = make_category("하드빵", "hard-bread")

    # 기능: 장바구니 단가도 상세 화면의 회원가와 같다 (C1) · F-PRICING-005 · T-PRICING-005-REG-001
    # 경우: 골드 10%, 정가 4,350원·4,310원 2개씩 → 상세 회원가·장바구니 단가 3,910원·3,870원, 장바구니 합계·주문 금액 7,820원·7,740원
    @override_settings(MEMBER_DISCOUNT_RATES={"basic": 0, "gold": 10})
    def test_c1_cart_price_matches_detail(self):
        for price, unit, total in [
            (4350, "3,910원", "7,820원"),  # 3,915 → 3,910
            (4310, "3,870원", "7,740원"),  # 3,879 → 3,870
        ]:
            with self.subTest(price=price):
                # Given
                product = make_product(f"골드 {price}", self.bread, price=price)
                # When
                seen = screen_prices(self.client, product.slug, quantity=2, tier="gold")
                # Then
                self.assertEqual(
                    {key: seen[key] for key in ("detail", "cart_unit", "cart_line", "cart_total", "order_total")},
                    {"detail": unit, "cart_unit": unit, "cart_line": total, "cart_total": total, "order_total": total},
                    f"정가 {price:,}원 2개: 상세 회원가 {seen['detail']}, 장바구니 단가 {seen['cart_unit']} · "
                    f"합계 {seen['cart_total']}, 주문 금액 {seen['order_total']} (규칙: 단가 {unit}, 합계 {total})",
                )

    # 기능: 할인율 설정만 바꾸면 다섯 화면이 모두 따라간다 (G1) · F-PRICING-006 · T-PRICING-006-REG-001
    # 경우: 할인율 설정만 15%로, 골드, 정가 4,350원 2개 → 목록·상세·장바구니·주문 단가 3,690원, 배너 「골드 회원 15% 할인」 (5/5)
    @override_settings(MEMBER_DISCOUNT_RATES={"basic": 0, "gold": 15})
    def test_g1_all_screens_follow_rate_setting(self):
        # Given
        product = make_product("호두 깜빠뉴", self.bread, price=4350)
        # When
        seen = screen_prices(self.client, product.slug, quantity=2, tier="gold")
        # Then
        report = follow_report(seen)
        self.assertEqual(len(report), 5)
        self.assertTrue(all(follows for follows, _ in report.values()), describe_follow(report))

    # 기능: 할인율은 설정 한 곳에서만 읽고, 화면 코드에 숫자를 적지 않는다 (G2) · F-PRICING-007 · T-PRICING-007-REG-001
    # 경우: 앱 코드(뷰·템플릿)를 살핌 → 설정 참조 1곳, 하드코딩 0곳
    def test_g2_rate_is_read_in_one_place(self):
        # Given: 지금 앱 코드(만들 데이터가 없다)
        # When: 화면 요청 대신 코드를 살핀다(검증 기준이 정한 예외)
        found = source_report()
        # Then
        reads, literals = found["setting_reads"], found["literals"]
        self.assertEqual(
            (len(reads), len(literals)), (1, 0),
            f"설정 참조 {len(reads)}곳 {reads}, 하드코딩 {len(literals)}곳 {literals}",
        )
