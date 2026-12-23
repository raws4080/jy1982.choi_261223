"""문제 1 회귀 테스트: 상품 목록에서 고친 뒤에도 그대로여야 하는 기능(harness/CONTRACT-1.md 「지킬 기능」)."""

import re

from django.test import TestCase

from catalog.models import Review, Stock
from catalog.tests.factories import make_category, make_product, make_store
from catalog.tests.pages import by_name, names, read_rows


class ListFeatureTest(TestCase):
    def setUp(self):
        self.cake = make_category("케이크", "cake", display_order=1)
        self.main = make_store("본점")

    def html(self, url="/products/"):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.content.decode("utf-8")

    def rows(self, url="/products/"):
        return by_name(read_rows(self.html(url)))

    def detail_rating(self, slug):
        found = re.search(r"<h2>리뷰\s*<span[^>]*>(.*?)</span>", self.html(f"/products/{slug}/"), re.S)
        return " ".join(found.group(1).split())

    # 판매 중인 상품만 목록에 보인다
    def test_r1_only_active_products(self):
        for name in ["녹차 롤", "우유 롤", "호두 롤"]:
            make_product(name, self.cake)
        make_product("단종 롤", self.cake, is_active=False)
        self.assertEqual(names(read_rows(self.html())), ["녹차 롤", "우유 롤", "호두 롤"])

    # 종류 순서대로, 같은 종류 안에서는 상품명 가나다순으로 나열한다
    def test_r2_category_order_then_name(self):
        bread = make_category("식빵", "bread", display_order=2)
        make_product("우유 식빵", bread)
        make_product("호두 롤", self.cake)
        make_product("녹차 롤", self.cake)
        self.assertEqual(names(read_rows(self.html())), ["녹차 롤", "호두 롤", "우유 식빵"])

    # 주요 재료는 가나다순 3개까지 보이고, 더 있으면 「외 N개」로 줄인다
    def test_r3_ingredients_three_then_rest(self):
        make_product("재료0", self.cake)
        make_product("재료3", self.cake, ingredients=["버터", "달걀", "밀가루"])
        make_product("재료4", self.cake, ingredients=["호두", "버터", "밀가루", "달걀"])
        make_product("재료5", self.cake, ingredients=["호두", "버터", "밀가루", "설탕", "달걀"])
        rows = self.rows()
        for name, expected in [
            ("재료0", ""),
            ("재료3", "달걀, 밀가루, 버터"),
            ("재료4", "달걀, 밀가루, 버터 외 1개"),
            ("재료5", "달걀, 밀가루, 버터 외 2개"),
        ]:
            with self.subTest(name=name):
                self.assertEqual(rows[name]["ingredients"], expected)

    # 재고는 영업 중인 매장만 더하고, 0이면 「품절」로 보인다
    def test_r4_stock_of_open_stores_only(self):
        second = make_store("강남점")
        closed = make_store("수원점", is_open=False)
        make_product("재고0", self.cake, stocks=[(self.main, 0)])
        make_product("재고1", self.cake, stocks=[(self.main, 1)])
        make_product("재고행없음", self.cake)
        make_product("휴업만", self.cake, stocks=[(self.main, 0), (closed, 5)])
        # 리뷰가 여러 개여도 재고 합계는 부풀지 않는다
        make_product("합계", self.cake, stocks=[(self.main, 3), (second, 4), (closed, 10)], reviews=[5, 4, 3])
        rows = self.rows()
        for name, expected in [("재고0", "품절"), ("재고1", "1개"), ("재고행없음", "품절"), ("휴업만", "품절"), ("합계", "7개")]:
            with self.subTest(name=name):
                self.assertEqual(rows[name]["stock"], expected)

    # 별점은 숨김 리뷰를 뺀 평균과 리뷰 수로 보이고, 없으면 「리뷰 없음」이다
    def test_r5_rating_without_hidden_reviews(self):
        second = make_store("강남점")
        # 4.25 → 4.3 (재고 행이 여러 개여도 리뷰 수는 부풀지 않는다)
        make_product("반올림올림", self.cake, stocks=[(self.main, 1), (second, 1)], reviews=[4, 4, 5, 4, (1, True)])
        # 4.24 → 4.2
        make_product("반올림버림", self.cake, reviews=[4] * 19 + [5] * 6)
        make_product("한개", self.cake, reviews=[4])
        make_product("숨김만", self.cake, reviews=[(5, True)])
        make_product("리뷰0", self.cake)
        rows = self.rows()
        for name, expected in [
            ("반올림올림", "4.3 (4)"),
            ("반올림버림", "4.2 (25)"),
            ("한개", "4.0 (1)"),
            ("숨김만", "리뷰 없음"),
            ("리뷰0", "리뷰 없음"),
        ]:
            with self.subTest(name=name):
                self.assertEqual(rows[name]["rating"], expected)

    # 상품명을 누르면 그 상품의 상세 화면으로 간다
    def test_r6_name_links_to_detail(self):
        make_product("호두 롤", self.cake, slug="cake-001")
        href = self.rows()["호두 롤"]["href"]
        self.assertEqual(href, "/products/cake-001/")
        self.assertIn("호두 롤", self.html(href))

    # 재고 · 리뷰를 바꾸면 다음 요청에 바로 보인다
    def test_r7_changes_show_on_next_request(self):
        second = make_store("강남점")
        product = make_product("호두 롤", self.cake, stocks=[(self.main, 3), (second, 4)])
        before = self.rows()["호두 롤"]
        self.assertEqual((before["stock"], before["rating"]), ("7개", "리뷰 없음"))
        Stock.objects.filter(product=product, store=self.main).update(quantity=8)
        Review.objects.create(product=product, rating=5)
        after = self.rows()["호두 롤"]
        self.assertEqual((after["stock"], after["rating"]), ("12개", "5.0 (1)"))

    # 상품 상세의 리뷰 별점
    def test_r8_detail_rating(self):
        make_product("호두 롤", self.cake, slug="rated", reviews=[4, 4, 5, 4, (1, True)])
        make_product("녹차 롤", self.cake, slug="unrated", reviews=[(5, True)])
        self.assertEqual(self.detail_rating("rated"), "4.3 (4)")
        self.assertEqual(self.detail_rating("unrated"), "리뷰 없음")

    # 종류를 고르면 그 종류의 상품만 보이고, 없는 종류는 404다
    def test_r9_category_filter(self):
        bread = make_category("식빵", "bread", display_order=2)
        make_product("호두 롤", self.cake)
        make_product("우유 식빵", bread)
        self.assertEqual(names(read_rows(self.html("/products/?category=cake"))), ["호두 롤"])
        self.assertEqual(names(read_rows(self.html("/products/?category=bread"))), ["우유 식빵"])
        self.assertEqual(self.client.get("/products/?category=none").status_code, 404)

    # 제목 옆에 목록의 상품 개수가 보인다
    def test_r10_row_count(self):
        self.assertIn('id="row-count">0개<', self.html())
        make_product("호두 롤", self.cake)
        make_product("녹차 롤", self.cake)
        make_product("단종 롤", self.cake, is_active=False)
        self.assertIn('id="row-count">2개<', self.html())

    # 종류 칸에 그 상품의 종류 이름이 보인다
    def test_r11_category_column(self):
        bread = make_category("식빵", "bread", display_order=2)
        make_product("호두 롤", self.cake)
        make_product("우유 식빵", bread)
        rows = self.rows()
        self.assertEqual((rows["호두 롤"]["category"], rows["우유 식빵"]["category"]), ("케이크", "식빵"))

    # 골드 회원에게만 회원가 칸이 보인다(끝자리 처리와 무관한 가격으로 확인한다)
    def test_r12_member_price_column(self):
        make_product("호두 롤", self.cake, price=4000)
        self.assertNotIn("member_price", self.rows()["호두 롤"])
        self.client.post("/member/tier/", {"tier": "gold"})
        row = self.rows()["호두 롤"]
        self.assertEqual((row["price"], row["member_price"]), ("4,000원", "3,600원"))
