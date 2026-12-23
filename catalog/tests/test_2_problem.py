"""문제 2 회원가 — 재현 테스트(고치기 전에는 실패가 정상, 고친 뒤 통과).

검증 기준: harness/CONTRACT-2.md 「재현 테스트」. 정답은 업무 규칙(docs/rules-2.md)으로 계산했다.
"""

from django.test import TestCase, override_settings

from catalog.tests.factories import make_category, make_product
from catalog.tests.pricing_flow import screen_prices
from harness.problems.p2_member_price import follow_report, source_report


class MemberPriceProblem(TestCase):
    def setUp(self):
        category = make_category("하드빵", "hard", display_order=1)
        make_product("호두 깜빠뉴", category, price=4350, slug="walnut-campagne")

    # 기능: 장바구니 단가도 상세 화면의 회원가와 같다 (C1) · F-PRICING-005 · T-PRICING-005-REG-001
    def test_c1_cart_price_matches_detail(self):
        # Given: 골드, 호두 깜빠뉴(정가 4,350원) 2개. 4,350 × 90 ÷ 100 = 3,915 → 3,910원, × 2 = 7,820원
        expected = {"detail": "3,910원", "cart_unit": "3,910원", "cart_line": "7,820원",
                    "cart_total": "7,820원", "order_total": "7,820원"}
        # When
        seen = screen_prices(self.client, "walnut-campagne", quantity=2, tier="gold")
        # Then
        self.assertEqual({key: seen[key] for key in expected}, expected)

    # 기능: 할인율 설정만 바꾸면 다섯 화면이 모두 따라간다 (G1) · F-PRICING-006 · T-PRICING-006-REG-001
    def test_g1_screens_follow_rate_setting(self):
        # Given: 테스트 안에서만 골드 할인율 15%
        with override_settings(MEMBER_DISCOUNT_RATES={"basic": 0, "gold": 15}):
            # When
            report = follow_report(screen_prices(self.client, "walnut-campagne", quantity=2, tier="gold"))
        # Then: 규칙을 따르지 않는 화면이 없다(5/5)
        self.assertEqual({name: value for name, (ok, value) in report.items() if not ok}, {})

    # 기능: 할인율은 설정 한 곳에서만 읽고, 화면 코드에 숫자를 적지 않는다 (G2) · F-PRICING-007 · T-PRICING-007-REG-001
    def test_g2_rate_read_in_one_place(self):
        # Given: 화면 코드(뷰 · 템플릿)
        # When
        report = source_report()
        # Then
        self.assertEqual(report["literals"], [])
        self.assertEqual(len(report["setting_reads"]), 1, report["setting_reads"])
