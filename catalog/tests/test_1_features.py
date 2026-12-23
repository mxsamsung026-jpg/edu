"""문제 1 상품 목록 — 회귀 테스트(지킬 기능: 고치기 전후 모두 통과).

검증 기준: harness/CONTRACT-1.md 「지킬 기능」. 정답은 업무 규칙(docs/rules-1.md, 회원가는 docs/rules-2.md P2)으로 계산했다.
"""

import re

from django.test import TestCase

from catalog.models import Review, Stock
from catalog.tests.factories import make_category, make_product, make_store
from catalog.tests.pages import by_name, names, read_rows

DETAIL_RATING = re.compile(r'<h2>리뷰\s*<span class="muted">(.*?)</span>', re.S)


class ProductListFeatures(TestCase):
    def setUp(self):
        self.cake = make_category("케이크", "cake", display_order=1)

    def page(self, url="/products/"):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.content.decode("utf-8")

    def rows(self, url="/products/"):
        return by_name(read_rows(self.page(url)))

    def detail_rating(self, product):
        found = DETAIL_RATING.search(self.page(f"/products/{product.slug}/"))
        self.assertIsNotNone(found, "상품 상세에서 평균 별점을 찾지 못함")
        return found.group(1).strip()

    # 판매 중인 상품만 목록에 보인다
    def test_r1_only_active_products(self):
        for name in ("가 케이크", "나 케이크", "다 케이크"):
            make_product(name, self.cake)
        make_product("중지 케이크", self.cake, is_active=False)

        self.assertEqual(names(read_rows(self.page())), ["가 케이크", "나 케이크", "다 케이크"])

    # 종류 순서대로, 같은 종류 안에서는 상품명 가나다순으로 나열한다
    def test_r2_category_order_then_name(self):
        # 식빵을 케이크보다 먼저 만든다: 표시 순서가 아니라 만든 순서(id)로 정렬하는 실수를 잡는다
        self.cake.delete()
        bread = make_category("식빵", "bread", display_order=2)
        cake = make_category("케이크", "cake", display_order=1)
        make_product("우유 식빵", bread)
        make_product("호두 롤", cake)
        make_product("녹차 롤", cake)

        self.assertEqual(names(read_rows(self.page())), ["녹차 롤", "호두 롤", "우유 식빵"])

    # 주요 재료는 가나다순 3개까지 보이고, 더 있으면 「외 N개」로 줄인다
    def test_r3_ingredients_sorted_and_shortened(self):
        make_product("재료 다섯", self.cake, ingredients=["호두", "버터", "밀가루", "설탕", "달걀"])
        make_product("재료 넷", self.cake, ingredients=["호두", "버터", "밀가루", "달걀"])
        make_product("재료 셋", self.cake, ingredients=["버터", "밀가루", "달걀"])

        rows = self.rows()

        self.assertEqual(rows["재료 다섯"]["ingredients"], "달걀, 밀가루, 버터 외 2개")
        self.assertEqual(rows["재료 넷"]["ingredients"], "달걀, 밀가루, 버터 외 1개")
        self.assertEqual(rows["재료 셋"]["ingredients"], "달걀, 밀가루, 버터")

    # 재고는 영업 중인 매장만 더하고, 0이면 「품절」로 보인다
    def test_r4_stock_of_open_stores_only(self):
        main, gangnam, closed = make_store("본점"), make_store("강남점"), make_store("수원점", is_open=False)
        # 리뷰를 함께 넣는다: 재고와 리뷰를 한 번에 합쳐 재고가 부풀려지는 실수를 잡는다
        make_product("합산", self.cake, stocks=[(main, 3), (gangnam, 4), (closed, 10)], reviews=[4, 5, 3])
        make_product("휴업만", self.cake, stocks=[(main, 0), (closed, 5)])
        make_product("하나", self.cake, stocks=[(main, 1)])
        make_product("재고 없음", self.cake)

        rows = self.rows()

        self.assertEqual(rows["합산"]["stock"], "7개")
        self.assertEqual(rows["휴업만"]["stock"], "품절")
        self.assertEqual(rows["하나"]["stock"], "1개")
        self.assertEqual(rows["재고 없음"]["stock"], "품절")

    # 별점은 숨김 리뷰를 뺀 평균과 리뷰 수로 보이고, 없으면 「리뷰 없음」이다
    def test_r5_rating_without_hidden_reviews(self):
        expected = {
            "반올림": ([4, 4, 5, 4, (1, True)], "4.3 (4)"),  # 17 ÷ 4 = 4.25 → 4.3
            "내림": ([4, 4, 5], "4.3 (3)"),  # 13 ÷ 3 = 4.333… → 4.3
            "반올림 직전": ([4] * 19 + [5] * 6, "4.2 (25)"),  # 106 ÷ 25 = 4.24 → 4.2
            "리뷰 0개": ([], "리뷰 없음"),
            "숨김만": ([(5, True)], "리뷰 없음"),
        }
        products = {name: make_product(name, self.cake, reviews=reviews) for name, (reviews, _) in expected.items()}

        rows = self.rows()

        for name, (_, rating) in expected.items():
            with self.subTest(screen="목록", product=name):
                self.assertEqual(rows[name]["rating"], rating)
            with self.subTest(screen="상세", product=name):
                self.assertEqual(self.detail_rating(products[name]), rating)

    # 상품명을 누르면 그 상품의 상세 화면으로 간다
    def test_r6_name_links_to_detail(self):
        make_product("호두 파운드", self.cake, slug="cake-001")

        href = self.rows()["호두 파운드"]["href"]

        self.assertEqual(href, "/products/cake-001/")
        self.assertIn("호두 파운드", self.page(href))

    # 재고 · 리뷰를 바꾸면 다음 요청에 바로 보인다
    def test_r7_changes_show_on_next_request(self):
        main, gangnam = make_store("본점"), make_store("강남점")
        product = make_product("바뀜", self.cake, stocks=[(main, 3), (gangnam, 4)], reviews=[4])
        before = self.rows()["바뀜"]
        self.assertEqual((before["stock"], before["rating"]), ("7개", "4.0 (1)"))
        self.assertEqual(self.detail_rating(product), "4.0 (1)")

        Stock.objects.filter(product=product, store=main).update(quantity=8)
        Review.objects.create(product=product, rating=5)

        after = self.rows()["바뀜"]
        self.assertEqual((after["stock"], after["rating"]), ("12개", "4.5 (2)"))  # 8 + 4, (4 + 5) ÷ 2
        self.assertEqual(self.detail_rating(product), "4.5 (2)")

    # 종류를 고르면 그 종류의 상품만 보이고, 상품 수가 맞다
    def test_k1_category_filter_and_counts(self):
        bread = make_category("식빵", "bread", display_order=2)
        make_product("녹차 롤", self.cake)
        make_product("호두 롤", self.cake)
        make_product("중지 롤", self.cake, is_active=False)
        make_product("우유 식빵", bread)

        html = self.page("/products/?category=cake")

        self.assertEqual(names(read_rows(html)), ["녹차 롤", "호두 롤"])
        self.assertIn('id="row-count">2개<', html)
        self.assertIn("케이크 (2)", html)
        self.assertIn("식빵 (1)", html)
        self.assertEqual(self.client.get("/products/?category=none").status_code, 404)

    # 골드 회원에게만 회원가 칸이 보인다
    def test_k2_member_price_column(self):
        make_product("호두 깜빠뉴", self.cake, price=4350)
        self.assertNotIn("member_price", self.rows()["호두 깜빠뉴"])

        self.client.post("/member/tier/", {"tier": "gold"})

        row = self.rows()["호두 깜빠뉴"]
        self.assertEqual(row["price"], "4,350원")
        self.assertEqual(row["member_price"], "3,910원")  # 4350 × 90 ÷ 100 = 3915, 10원 미만 버림
