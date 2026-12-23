"""문제 3 픽업 예약 — 회귀 테스트(지킬 기능: 고치기 전후 모두 통과).

검증 기준: harness/CONTRACT-3.md 「지킬 기능」. 정답은 업무 규칙(docs/rules-3.md)으로 정했다.
지금 시각은 2026-12-01(화) 14:00으로 고정한다. subTest 행마다 예약을 비워 행끼리 한도에 섞이지 않게 한다.
"""

import re

from django.test import TestCase

from catalog.tests.factories import make_category, make_product
from reservations.models import DailyCapacity, Reservation
from reservations.tests.flow import at, frozen_now, make_pickup_store, reserve, saved_counts

NOW = "2026-12-01 14:00"
SLUG = "walnut-campagne"
DONE = r"^예약 완료: 확인 번호 P\d{5}$"
MSG_HOURS = "픽업 시각은 08:00~19:30 사이여야 합니다."
MSG_LEAD = "픽업은 지금부터 2시간 뒤부터 예약할 수 있습니다."
MSG_DAYS = "픽업은 오늘부터 7일 이내로만 예약할 수 있습니다."
MSG_QUANTITY = "한 번에 1~10개까지 예약할 수 있습니다."
MSG_OVER = "선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 2개)."


class PickupReservationFeatures(TestCase):
    def setUp(self):
        self.store = make_pickup_store()
        self.product = make_product("호두 깜빠뉴", make_category(), slug=SLUG)
        DailyCapacity.objects.create(store=self.store, product=self.product, daily_limit=12)

    # 기능: 규칙을 모두 지킨 예약은 받고, 예약 1건과 매장 알림 1건을 저장한다 (OK) · F-PICKUP-001 · T-PICKUP-001-FUNC-001
    def test_ok_saves_reservation_and_notification(self):
        for date, time, quantity in (("2026-12-02", "11:00", 2),):  # Given: 데이터셋 한 줄 = 한 행
            with self.subTest(date=date, time=time, quantity=quantity):
                Reservation.objects.all().delete()
                with frozen_now(NOW):
                    result = reserve(self.client, self.store, SLUG, quantity, date, time)  # When: 예약하기
                self.assertRegex(result["message"], DONE)  # Then: 완료 문구와 저장된 수
                self.assertEqual(saved_counts(), {"reservations": 1, "notifications": 1})

    # 기능: 픽업 시각은 영업시간 안, 마감 30분 전까지만 받는다 (RP2) · F-PICKUP-002 · T-PICKUP-002-FUNC-001
    def test_rp2_opening_hours_boundaries(self):
        for time, expected, saved in (  # Given: 데이터셋 한 줄 = 한 행
            ("19:30", DONE, 1),
            ("19:31", f"^{re.escape(MSG_HOURS)}$", 0),
            ("08:00", DONE, 1),
            ("07:59", f"^{re.escape(MSG_HOURS)}$", 0),
        ):
            with self.subTest(time=time):
                Reservation.objects.all().delete()
                with frozen_now(NOW):
                    result = reserve(self.client, self.store, SLUG, 2, "2026-12-02", time)  # When: 예약하기
                self.assertRegex(result["message"], expected)  # Then: 안내 문구와 저장된 수
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    # 기능: 픽업은 지금부터 2시간 뒤부터 받는다 (RP3) · F-PICKUP-003 · T-PICKUP-003-FUNC-001
    def test_rp3_two_hours_lead_time(self):
        for time, expected, saved in (  # Given: 데이터셋 한 줄 = 한 행
            ("16:00", DONE, 1),
            ("15:59", f"^{re.escape(MSG_LEAD)}$", 0),
        ):
            with self.subTest(time=time):
                Reservation.objects.all().delete()
                with frozen_now(NOW):
                    result = reserve(self.client, self.store, SLUG, 2, "2026-12-01", time)  # When: 예약하기
                self.assertRegex(result["message"], expected)  # Then: 안내 문구와 저장된 수
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    # 기능: 픽업 날짜는 오늘부터 7일 이내만 받는다 (RP4) · F-PICKUP-004 · T-PICKUP-004-FUNC-001
    def test_rp4_within_seven_days(self):
        for date, expected, saved in (  # Given: 데이터셋 한 줄 = 한 행
            ("2026-12-08", DONE, 1),
            ("2026-12-09", f"^{re.escape(MSG_DAYS)}$", 0),
        ):
            with self.subTest(date=date):
                Reservation.objects.all().delete()
                with frozen_now(NOW):
                    result = reserve(self.client, self.store, SLUG, 2, date, "11:00")  # When: 예약하기
                self.assertRegex(result["message"], expected)  # Then: 안내 문구와 저장된 수
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    # 기능: 한 번에 1~10개만 받는다 (RP5) · F-PICKUP-005 · T-PICKUP-005-FUNC-001
    def test_rp5_quantity_from_one_to_ten(self):
        for quantity, expected, saved in (  # Given: 데이터셋 한 줄 = 한 행
            (1, DONE, 1),
            (10, DONE, 1),
            (0, f"^{re.escape(MSG_QUANTITY)}$", 0),
            (11, f"^{re.escape(MSG_QUANTITY)}$", 0),
        ):
            with self.subTest(quantity=quantity):
                Reservation.objects.all().delete()
                with frozen_now(NOW):
                    result = reserve(self.client, self.store, SLUG, quantity, "2026-12-02", "11:00")  # When: 예약하기
                self.assertRegex(result["message"], expected)  # Then: 안내 문구와 저장된 수
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    # 기능: 같은 시각에 몰린 예약이 하루 한도를 넘으면 남은 수량을 안내하고 거절한다 (RP6) · F-PICKUP-006 · T-PICKUP-006-FUNC-001
    def test_rp6_same_time_daily_limit(self):
        for quantity, expected, saved in (  # Given: 데이터셋 한 줄 = 한 행
            (2, DONE, 2),
            (3, f"^{re.escape(MSG_OVER)}$", 1),
        ):
            with self.subTest(quantity=quantity):
                Reservation.objects.all().delete()
                with frozen_now(NOW):
                    reserve(self.client, self.store, SLUG, 10, "2026-12-02", "12:00")  # Given: 같은 시각에 10개
                    result = reserve(self.client, self.store, SLUG, quantity, "2026-12-02", "12:00")  # When: 예약하기
                self.assertRegex(result["message"], expected)  # Then: 안내 문구와 저장된 수
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    # 기능: 여러 규칙을 함께 어기면 우선순위가 가장 높은 안내 하나만 보인다 (PRIO) · F-PICKUP-007 · T-PICKUP-007-FUNC-001
    def test_prio_first_broken_rule_only(self):
        for booked, date, time, quantity, expected in (  # Given: 데이터셋 한 줄 = 한 행
            (None, "2026-12-09", "11:00", 11, MSG_QUANTITY),
            (None, "2026-12-14", "11:00", 2, MSG_DAYS),
            (None, "2026-12-09", "19:45", 2, MSG_DAYS),
            (None, "2026-12-01", "07:59", 2, MSG_HOURS),
            ("2026-12-01 15:00", "2026-12-01", "15:00", 3, MSG_LEAD),
        ):
            with self.subTest(date=date, time=time, quantity=quantity):
                Reservation.objects.all().delete()
                if booked:  # 2시간 안의 예약은 화면으로 만들 수 없어 직접 저장한다
                    Reservation.objects.create(store=self.store, product=self.product, quantity=10, pickup_at=at(booked), created_at=at(NOW))
                before = saved_counts()
                with frozen_now(NOW):
                    result = reserve(self.client, self.store, SLUG, quantity, date, time)  # When: 예약하기
                self.assertEqual(result["message"], expected)  # Then: 안내 하나, 새로 저장된 것 없음
                self.assertEqual(saved_counts(), before)

    # 기능: 「예약 현황」 표는 픽업 날짜별로 저장된 수량을 더해 보여 주고, 하루 한도를 넘으면 「한도 초과」로 표시한다 (ST) · F-PICKUP-010 · T-PICKUP-010-FUNC-001
    def test_st_status_table_totals_by_date(self):
        for booked, expected in (  # Given: 데이터셋 한 줄 = 한 행
            ((("2026-12-02 11:00", 10), ("2026-12-02 12:00", 2)), [("12-02(수)", "12개", "12개", "정상")]),
            ((("2026-12-02 11:00", 10), ("2026-12-02 12:00", 3)), [("12-02(수)", "13개", "12개", "한도 초과")]),
            (
                (("2026-12-02 08:00", 10), ("2026-12-03 11:00", 1)),
                [("12-02(수)", "10개", "12개", "정상"), ("12-03(목)", "1개", "12개", "정상")],
            ),
        ):
            with self.subTest(booked=booked):
                Reservation.objects.all().delete()
                for pickup, quantity in booked:  # 한도를 넘긴 상태는 화면으로 만들지 않고 직접 저장한다
                    Reservation.objects.create(store=self.store, product=self.product, quantity=quantity, pickup_at=at(pickup), created_at=at(NOW))
                with frozen_now(NOW):
                    html = self.client.get("/reservations/new/").content.decode("utf-8")  # When: 예약 화면 열기
                shown = []
                for row in re.findall(r"<tr>(.*?)</tr>", html, flags=re.S):
                    cells = {k: re.sub(r"<[^>]+>", "", v).strip() for k, v in re.findall(r'data-col="(\w+)">(.*?)</td>', row, flags=re.S)}
                    if cells:
                        shown.append((cells["date"], cells["total"], cells["limit"], cells["state"]))
                self.assertEqual(shown, expected)  # Then: 표에 보이는 날짜 · 합계 · 한도 · 상태
