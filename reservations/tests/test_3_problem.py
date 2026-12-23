"""문제 3 픽업 예약 — 재현 테스트(고치기 전에는 실패가 정상, 고친 뒤 통과).

검증 기준: harness/CONTRACT-3.md 「재현 테스트」. 정답은 업무 규칙(docs/rules-3.md RP1 · RP6)으로 정했다.
지금 시각은 2026-12-01(화) 14:00으로 고정한다. subTest 행마다 예약을 비워 행끼리 한도에 섞이지 않게 한다.
"""

import re

from django.test import TestCase

from catalog.tests.factories import make_category, make_product
from reservations.models import DailyCapacity, Reservation
from reservations.tests.flow import frozen_now, make_pickup_store, reserve, saved_counts

NOW = "2026-12-01 14:00"
SLUG = "walnut-campagne"
DONE = r"^예약 완료: 확인 번호 P\d{5}$"
MSG_CLOSED = "선택한 날(월요일)은 본점 휴무일입니다."
MSG_OVER = "선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 2개)."


class PickupReservationProblems(TestCase):
    def setUp(self):
        self.store = make_pickup_store()
        self.product = make_product("호두 깜빠뉴", make_category(), slug=SLUG)
        DailyCapacity.objects.create(store=self.store, product=self.product, daily_limit=12)

    # 기능: 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다 (C1) · F-PICKUP-008 · T-PICKUP-008-REG-001
    def test_c1_closed_weekday(self):
        for date, time, expected, saved in (  # Given: 데이터셋 한 줄 = 한 행
            ("2026-12-07", "11:00", f"^{re.escape(MSG_CLOSED)}$", 0),  # 월요일(휴무)
            ("2026-12-06", "11:00", DONE, 1),  # 일요일(영업)
            ("2026-12-07", "19:45", f"^{re.escape(MSG_CLOSED)}$", 0),  # 휴무 안내가 영업시간 안내보다 먼저(제약 1)
        ):
            with self.subTest(date=date, time=time):
                Reservation.objects.all().delete()
                with frozen_now(NOW):
                    result = reserve(self.client, self.store, SLUG, 2, date, time)  # When: 예약하기
                self.assertRegex(result["message"], expected)  # Then: 안내 문구와 저장된 수
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})

    # 기능: 하루 한도는 시각이 달라도 그날 합계로 센다 (C2) · F-PICKUP-009 · T-PICKUP-009-REG-001
    def test_c2_daily_limit_across_times(self):
        for booked_date, booked_time, quantity, expected, saved in (  # Given: 데이터셋 한 줄 = 한 행
            ("2026-12-02", "11:00", 3, f"^{re.escape(MSG_OVER)}$", 1),
            ("2026-12-02", "11:00", 2, DONE, 2),
            ("2026-12-02", "08:00", 3, f"^{re.escape(MSG_OVER)}$", 1),  # 08:00 서울 = UTC 전날
            ("2026-12-03", "11:00", 10, DONE, 2),  # 다른 날의 예약은 세지 않는다
        ):
            with self.subTest(booked=f"{booked_date} {booked_time}", quantity=quantity):
                Reservation.objects.all().delete()
                with frozen_now(NOW):
                    reserve(self.client, self.store, SLUG, 10, booked_date, booked_time)  # Given: 이미 10개
                    result = reserve(self.client, self.store, SLUG, quantity, "2026-12-02", "12:00")  # When: 예약하기
                self.assertRegex(result["message"], expected)  # Then: 안내 문구와 저장된 수
                self.assertEqual(saved_counts(), {"reservations": saved, "notifications": saved})
