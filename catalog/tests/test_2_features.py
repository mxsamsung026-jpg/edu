"""문제 2 회원가 — 회귀 테스트(지킬 기능: 고치기 전후 모두 통과).

검증 기준: harness/CONTRACT-2.md 「지킬 기능」. 정답은 업무 규칙(docs/rules-2.md)으로 계산했다.
데이터: notes/keep-2.md 「정답 데이터셋」 한 줄 = subTest 한 행.
"""

import re

from django.test import TestCase
from django.urls import reverse
from django.utils.html import strip_tags

from catalog.tests.factories import make_category, make_product, make_store
from catalog.tests.pages import read_rows
from catalog.tests.pricing_flow import _rows, _text, screen_prices, set_tier


class MemberPriceFeatures(TestCase):
    def setUp(self):
        self.category = make_category("하드빵", "hard", display_order=1)

    def product(self, price, **extra):
        return make_product(f"빵 {price}", self.category, price=price, **extra)

    def page(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.content.decode("utf-8")

    # 기능: 일반 등급에는 모든 화면에서 정가가 보인다 (P1) · F-PRICING-001 · T-PRICING-001-FUNC-001
    def test_p1_basic_sees_list_price(self):
        # Given
        walnut, odd = self.product(4350), self.product(2995)
        rows = (
            ("일반 4,350원", walnut, "basic", 2,
             {"list": "4,350원", "detail": "4,350원", "cart_unit": "4,350원", "order_unit": "4,350원", "banner": ""}),
            # 골드의 장바구니 값은 지금 틀리므로 재현 C1이 맡는다
            ("골드 4,350원", walnut, "gold", 2, {"list": "3,910원", "detail": "3,910원", "order_unit": "3,910원"}),
            ("일반 2,995원 3개", odd, "basic", 3,
             {"list": "2,995원", "detail": "2,995원", "cart_unit": "2,995원", "cart_line": "8,985원",
              "cart_total": "8,985원", "order_unit": "2,995원", "order_total": "8,985원", "banner": ""}),
        )
        for label, product, tier, quantity, expected in rows:
            with self.subTest(label):
                # When
                seen = screen_prices(self.client, product.slug, quantity=quantity, tier=tier)
                # Then
                self.assertEqual({key: seen[key] for key in expected}, expected)

    # 기능: 골드 회원가는 정가에서 할인율만큼 깎고 10원 미만을 버린 값이다 (P2) · F-PRICING-002 · T-PRICING-002-FUNC-001
    def test_p2_gold_price(self):
        # Given
        rows = (
            # 4,350원의 장바구니 값은 지금 틀리므로 재현 C1이 맡는다
            (4350, {"list": "3,910원", "detail": "3,910원", "order_unit": "3,910원"}),
            (5000, {"list": "4,500원", "detail": "4,500원", "cart_unit": "4,500원", "order_unit": "4,500원"}),
        )
        for price, expected in rows:
            with self.subTest(price=price):
                slug = self.product(price).slug
                # When
                seen = screen_prices(self.client, slug, tier="gold")
                # Then
                self.assertEqual({key: seen[key] for key in expected}, expected)

    # 기능: 줄 금액은 단가 × 수량이고, 합계는 줄 금액을 더한 값이다 (P3) · F-PRICING-003 · T-PRICING-003-FUNC-001
    def test_p3_line_amount_and_total(self):
        # Given: 골드 회원가 3,910원(정가 4,345원) · 4,500원(정가 5,000원)
        first, second = self.product(4345), self.product(5000)
        set_tier(self.client, "gold")
        rows = (
            ("3,910원 2개", [(first, 2)], ["7,820원"], "7,820원"),
            ("3,910원 2개 + 4,500원 1개", [(first, 2), (second, 1)], ["7,820원", "4,500원"], "12,320원"),
        )
        for label, items, line_totals, total in rows:
            with self.subTest(label):
                self.client.post("/cart/clear/")
                for product, quantity in items:
                    self.client.post(f"/cart/add/{product.slug}/", {"quantity": quantity})
                # When
                cart = self.page("/cart/")
                order = self.client.post("/order/", follow=True).content.decode("utf-8")
                # Then
                self.assertEqual([row["line_total"] for row in _rows(cart, "data-line")], line_totals)
                self.assertEqual(_text(cart, "cart-total"), total)
                self.assertEqual([row["line_total"] for row in _rows(order, "data-line")], line_totals)
                self.assertEqual(_text(order, "order-total"), total)

    # 기능: 헤더 배너의 할인율은 실제로 적용하는 할인율과 같다 (P4) · F-PRICING-004 · T-PRICING-004-FUNC-001
    def test_p4_banner_rate(self):
        # Given: 할인율 10%(설정값)인 골드 등급
        slug = self.product(4350).slug
        for tier, banner in (("gold", "골드 회원 10% 할인"),):
            with self.subTest(tier=tier):
                # When: 상세와, 머리글을 함께 쓰는 다른 화면들을 요청
                seen = {"상세": screen_prices(self.client, slug, tier=tier)["banner"]}
                for url in ("/", "/products/", "/cart/", reverse("reservations:new")):
                    seen[url] = _text(self.page(url), "member-banner")
                # Then
                self.assertEqual(seen, dict.fromkeys(seen, banner))

    # 기능: 골드 회원에게만 회원가 칸이 보인다 (K2) · F-PRICING-008 · T-PRICING-008-FUNC-002
    def test_k2_member_price_column_for_gold_only(self):
        # Given
        slug = self.product(4350).slug
        for tier, expected in (("basic", None), ("gold", "3,910원")):
            with self.subTest(tier=tier):
                set_tier(self.client, tier)
                # When
                rows = {row["slug"]: row for row in read_rows(self.page("/products/"))}
                # Then
                self.assertEqual(rows[slug].get("member_price"), expected)

    # 기능: 상품 상세에는 재료, 영업 중인 매장의 재고, 숨기지 않은 리뷰가 보인다 (K3) · F-COMMON-001 · T-COMMON-001-FUNC-001
    def test_k3_detail_ingredients_stock_reviews(self):
        # Given
        main, closed = make_store("본점"), make_store("수원점", is_open=False)
        product = self.product(4350, ingredients=["호두", "밀가루"], stocks=[(main, 3), (closed, 10)],
                               reviews=[5, (1, True)])
        rows = (
            ("재료", "재료: 밀가루, 호두", None),
            ("영업 매장 재고", "본점: 3개", "수원점"),
            ("숨기지 않은 리뷰", "★5", "★1"),
        )
        for label, shown, hidden in rows:
            with self.subTest(label):
                # When
                text = " ".join(strip_tags(self.page(f"/products/{product.slug}/")).split())
                # Then
                self.assertIn(shown, text)
                if hidden:
                    self.assertNotIn(hidden, text)

    # 기능: 머리글에서 고른 회원 등급이 화면에 보이고, 장바구니 개수가 맞다 (K4) · F-COMMON-002 · T-COMMON-002-FUNC-001
    def test_k4_tier_choice_and_cart_count(self):
        # Given: 상품 2개를 담은 장바구니
        product = self.product(4350)
        self.client.post(f"/cart/add/{product.slug}/", {"quantity": 2})
        for tier, label in (("gold", "골드"), ("basic", "일반")):
            with self.subTest(tier=tier):
                set_tier(self.client, tier)
                # When
                cart = self.page("/cart/")
                # Then
                self.assertEqual(re.findall(r"<option[^>]*selected[^>]*>(.*?)</option>", cart), [label])
                self.assertIn(f"장바구니 ({label} 회원)", " ".join(strip_tags(cart).split()))
                self.assertEqual(_text(cart, "nav-cart"), "장바구니 (2)")
