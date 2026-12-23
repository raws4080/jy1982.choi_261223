"""문제 3 회귀 테스트: 픽업 예약에서 고친 뒤에도 그대로여야 하는 기능(harness/CONTRACT-3.md 「지킬 기능」).

지금 시각은 모든 테스트에서 NOW로 고정한다.
픽업 날짜는 화~토요일로 잡는다. 월 · 일요일의 휴무 판단은 이번에 고칠 문제라 재현 테스트 C1이 맡는다.
월요일은 휴무 판단보다 먼저 걸리는 안내(수량 · 날짜)를 볼 때만 쓴다.
"""

import re

from django.test import TestCase

from catalog.tests.factories import make_category, make_product
from catalog.tests.pages import read_rows
from reservations.models import DailyCapacity, Reservation
from reservations.tests.flow import at, frozen_now, make_pickup_store, reserve, saved_counts

NOW = "2026-12-01 14:00"  # 화요일
DONE = "예약 완료"
MSG_QUANTITY = "한 번에 1~10개까지 예약할 수 있습니다."
MSG_RANGE = "픽업은 오늘부터 7일 이내로만 예약할 수 있습니다."
MSG_HOURS = "픽업 시각은 08:00~19:30 사이여야 합니다."
MSG_LEAD = "픽업은 지금부터 2시간 뒤부터 예약할 수 있습니다."


def msg_over(left):
    return f"선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 {left}개)."


class PickupScreen:
    """본점(08:00~20:00, 월요일 휴무)과 호두 깜빠뉴를 준비한다. 재현 테스트도 쓴다."""

    def setUp(self):
        self.store = make_pickup_store("본점", opens=8, closes=20, closed_weekday=0)
        self.bread = make_category("식빵·하드빵", "bread")
        self.product = make_product("호두 깜빠뉴", self.bread, slug="walnut-campagne")

    def limit(self, daily_limit):
        """Given: 본점 호두 깜빠뉴의 하루 한도를 정한다."""
        DailyCapacity.objects.create(store=self.store, product=self.product, daily_limit=daily_limit)

    def booked(self, pickup, quantity, store=None, product=None):
        """Given: 먼저 있던 예약을 저장한다."""
        Reservation.objects.create(
            store=store or self.store, product=product or self.product, quantity=quantity, pickup_at=at(pickup), created_at=at(NOW)
        )

    def send(self, pickup, quantity=2, store=None):
        """When: 지금을 NOW로 고정하고 reserve로 예약을 보낸다. 결과 문구와 이번에 늘어난 예약 · 알림 수를 돌려준다."""
        before = saved_counts()
        with frozen_now(NOW):
            message = reserve(self.client, store or self.store, self.product.slug, quantity, *pickup.split(" "))["message"]
        added = {key: count - before[key] for key, count in saved_counts().items()}
        return {"request": f"{pickup} {quantity}개", "message": message, **added}

    def assert_result(self, seen, expected):
        """Then: 완료면 확인 번호와 예약 · 알림 1건씩, 거절이면 안내 문구 그대로와 0건."""
        if expected == DONE:
            right, saved, rule = re.fullmatch(r"예약 완료: 확인 번호 P\d{5}", seen["message"]), 1, "예약 +1 알림 +1"
        else:
            right, saved, rule = seen["message"] == expected, 0, "저장 0"
        if not right or (seen["reservations"], seen["notifications"]) != (saved, saved):
            self.fail(
                f"{seen['request']}: 규칙 「{expected}」 {rule}"
                f" / 화면 「{seen['message']}」 예약 +{seen['reservations']} 알림 +{seen['notifications']}"
            )


class PickupFeatureTest(PickupScreen, TestCase):
    # 기능: 규칙을 모두 지킨 예약은 받고, 예약 1건과 매장 알림 1건을 저장한다 (OK) · F-PICKUP-001 · T-PICKUP-001-FUNC-001
    # 경우: 12-02(수) 11:00 2개 → 「예약 완료: 확인 번호 P…」(저장된 예약의 번호 다섯 자리), 예약 1건·알림 1건
    def test_ok_saves_reservation_and_notification(self):
        # Given
        pickup, quantity = "2026-12-02 11:00", 2
        # When
        seen = self.send(pickup, quantity)
        # Then
        self.assert_result(seen, DONE)
        self.assertEqual(saved_counts(), {"reservations": 1, "notifications": 1})
        self.assertEqual(seen["message"], f"예약 완료: 확인 번호 P{Reservation.objects.get().pk:05d}")

    # 기능: 픽업 시각은 영업시간 안, 마감 30분 전까지만 받는다 (RP2) · F-PICKUP-002 · T-PICKUP-002-FUNC-001
    # 경우: 본점 08:00~20:00, 07:59 → 「픽업 시각은 08:00~19:30 사이여야 합니다.」 / 08:00 → 예약 완료 / 19:30 → 예약 완료 / 19:31 → 같은 안내로 거절
    def test_rp2_opening_to_thirty_minutes_before_closing(self):
        # Given
        cases = [("07:59", MSG_HOURS), ("08:00", DONE), ("19:30", DONE), ("19:31", MSG_HOURS)]
        for time, expected in cases:
            with self.subTest(time):
                # When
                seen = self.send(f"2026-12-02 {time}")
                # Then
                self.assert_result(seen, expected)

    # 기능: 픽업 시각은 영업시간 안, 마감 30분 전까지만 받는다 (RP2) · F-PICKUP-002 · T-PICKUP-002-FUNC-002
    # 경우: 강남점 09:00~21:00, 08:59 → 「픽업 시각은 09:00~20:30 사이여야 합니다.」 / 09:00 → 예약 완료 / 20:30 → 예약 완료 / 20:31 → 같은 안내로 거절
    def test_rp2_uses_hours_of_the_chosen_store(self):
        # Given
        gangnam = make_pickup_store("강남점", opens=9, closes=21, closed_weekday=6)
        message = "픽업 시각은 09:00~20:30 사이여야 합니다."
        cases = [("08:59", message), ("09:00", DONE), ("20:30", DONE), ("20:31", message)]
        for time, expected in cases:
            with self.subTest(time):
                # When
                seen = self.send(f"2026-12-02 {time}", store=gangnam)
                # Then
                self.assert_result(seen, expected)

    # 기능: 픽업은 지금부터 2시간 뒤부터 받는다 (RP3) · F-PICKUP-003 · T-PICKUP-003-FUNC-001
    # 경우: 지금 12-01(화) 14:00, 같은 날 15:59 → 「픽업은 지금부터 2시간 뒤부터 예약할 수 있습니다.」 / 16:00 → 예약 완료
    def test_rp3_from_exactly_two_hours_later(self):
        # Given
        cases = [("15:59", MSG_LEAD), ("16:00", DONE)]
        for time, expected in cases:
            with self.subTest(time):
                # When
                seen = self.send(f"2026-12-01 {time}")
                # Then
                self.assert_result(seen, expected)

    # 기능: 픽업 날짜는 오늘부터 7일 이내만 받는다 (RP4) · F-PICKUP-004 · T-PICKUP-004-FUNC-001
    # 경우: 지금 12-01(화) 14:00, 7일째 12-08(화) 11:00 → 예약 완료 / 8일째 12-09(수) 11:00 → 「픽업은 오늘부터 7일 이내로만 예약할 수 있습니다.」
    def test_rp4_up_to_seventh_day(self):
        # Given
        cases = [("7일째", "2026-12-08 11:00", DONE), ("8일째", "2026-12-09 11:00", MSG_RANGE)]
        for day, pickup, expected in cases:
            with self.subTest(day):
                # When
                seen = self.send(pickup)
                # Then
                self.assert_result(seen, expected)

    # 기능: 픽업 날짜는 오늘부터 7일 이내만 받는다 (RP4) · F-PICKUP-004 · T-PICKUP-004-FUNC-002
    # 경우: 지금 12-01(화) 14:00, 일요일 휴무 강남점, 어제 11-30(월) 18:00 → 「픽업은 오늘부터 7일 이내로만 예약할 수 있습니다.」 / 오늘 12-01(화) 18:00 → 예약 완료
    def test_rp4_from_today(self):
        # Given (어제가 월요일이라, 월요일이 휴무가 아닌 매장으로 날짜 규칙만 본다)
        gangnam = make_pickup_store("강남점", opens=9, closes=21, closed_weekday=6)
        cases = [("어제", "2026-11-30 18:00", MSG_RANGE), ("오늘", "2026-12-01 18:00", DONE)]
        for day, pickup, expected in cases:
            with self.subTest(day):
                # When
                seen = self.send(pickup, store=gangnam)
                # Then
                self.assert_result(seen, expected)

    # 기능: 한 번에 1~10개만 받는다 (RP5) · F-PICKUP-005 · T-PICKUP-005-FUNC-001
    # 경우: 0개 → 「한 번에 1~10개까지 예약할 수 있습니다.」 / 1개 → 예약 완료 / 10개 → 예약 완료 / 11개 → 같은 안내로 거절
    def test_rp5_one_to_ten(self):
        # Given
        cases = [
            (0, "2026-12-02 11:00", MSG_QUANTITY),
            (1, "2026-12-02 11:00", DONE),
            (10, "2026-12-03 11:00", DONE),
            (11, "2026-12-04 11:00", MSG_QUANTITY),
        ]
        for quantity, pickup, expected in cases:
            with self.subTest(f"{quantity}개"):
                # When
                seen = self.send(pickup, quantity)
                # Then
                self.assert_result(seen, expected)

    # 기능: 같은 시각에 몰린 예약이 하루 한도를 넘으면 남은 수량을 안내하고 거절한다 (RP6) · F-PICKUP-006 · T-PICKUP-006-FUNC-001
    # 경우: 한도 12개, 12-02 11:00에 10개가 있을 때 11:00에 3개 → 「선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 2개).」 / 2개 → 예약 완료 / 이어서 1개 → 「…(남은 수량 0개).」
    def test_rp6_same_time_over_store_limit(self):
        # Given
        self.limit(12)
        self.booked("2026-12-02 11:00", 10)
        cases = [("10 + 3 = 13", 3, msg_over(2)), ("10 + 2 = 12", 2, DONE), ("12 + 1 = 13", 1, msg_over(0))]
        for total, quantity, expected in cases:
            with self.subTest(total):
                # When
                seen = self.send("2026-12-02 11:00", quantity)
                # Then
                self.assert_result(seen, expected)

    # 기능: 같은 시각에 몰린 예약이 하루 한도를 넘으면 남은 수량을 안내하고 거절한다 (RP6) · F-PICKUP-006 · T-PICKUP-006-FUNC-002
    # 경우: 한도를 따로 정하지 않은 상품(20개), 12-02 11:00에 15개가 있을 때 11:00에 6개 → 「선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 5개).」 / 5개 → 예약 완료
    def test_rp6_default_limit_is_twenty(self):
        # Given
        self.booked("2026-12-02 11:00", 15)
        cases = [("15 + 6 = 21", 6, msg_over(5)), ("15 + 5 = 20", 5, DONE)]
        for total, quantity, expected in cases:
            with self.subTest(total):
                # When
                seen = self.send("2026-12-02 11:00", quantity)
                # Then
                self.assert_result(seen, expected)

    # 기능: 여러 규칙을 함께 어기면 우선순위가 가장 높은 안내 하나만 보인다 (PRIO) · F-PICKUP-007 · T-PICKUP-007-FUNC-001
    # 경우: 한도 12개가 찬 시각 포함, 수량 11개+8일째+07:59 → 수량 안내 / 수량+날짜 → 수량 안내 / 날짜+영업시간 → 날짜 안내 / 영업시간+2시간 → 영업시간 안내 / 영업시간+한도 → 영업시간 안내 / 2시간+한도 → 2시간 안내
    def test_prio_quantity_range_hours_lead_limit(self):
        # Given
        self.limit(12)
        self.booked("2026-12-02 19:45", 12)
        self.booked("2026-12-01 15:00", 12)
        cases = [
            ("수량 + 날짜 + 영업시간", "2026-12-09 07:59", 11, MSG_QUANTITY),
            ("수량 + 날짜", "2026-12-09 11:00", 11, MSG_QUANTITY),
            ("날짜 + 영업시간", "2026-12-09 19:45", 2, MSG_RANGE),
            ("영업시간 + 2시간", "2026-12-01 07:00", 2, MSG_HOURS),
            ("영업시간 + 한도", "2026-12-02 19:45", 2, MSG_HOURS),
            ("2시간 + 한도", "2026-12-01 15:00", 2, MSG_LEAD),
        ]
        for broken, pickup, quantity, expected in cases:
            with self.subTest(broken):
                # When
                seen = self.send(pickup, quantity)
                # Then
                self.assert_result(seen, expected)

    # 기능: 여러 규칙을 함께 어기면 우선순위가 가장 높은 안내 하나만 보인다 (PRIO) · F-PICKUP-007 · T-PICKUP-007-FUNC-002
    # 경우: 월요일 휴무 본점, 12-07(월) 11개 → 수량 안내 / 12-14(월, 13일 뒤) 2개 → 날짜 안내 / 12-14(월) 19:45 11개 → 수량 안내
    def test_prio_quantity_and_range_before_closed_day(self):
        # 휴무가 영업시간 · 2시간 · 한도보다 앞서는지는 휴무 판단이 맞아야 볼 수 있어 재현 테스트 C1이 맡는다.
        # Given
        cases = [
            ("수량 + 휴무", "2026-12-07 11:00", 11, MSG_QUANTITY),
            ("날짜 + 휴무", "2026-12-14 11:00", 2, MSG_RANGE),
            ("수량 + 날짜 + 휴무 + 영업시간", "2026-12-14 19:45", 11, MSG_QUANTITY),
        ]
        for broken, pickup, quantity, expected in cases:
            with self.subTest(broken):
                # When
                seen = self.send(pickup, quantity)
                # Then
                self.assert_result(seen, expected)


class PickupStatusTest(PickupScreen, TestCase):
    """화면 아래 「예약 현황」 표."""

    def open_page(self):
        """When: 예약 화면을 새로 연다."""
        with frozen_now(NOW):
            return self.client.get("/reservations/new/")

    def status_rows(self, response):
        """「예약 현황」 표의 행마다 (픽업 날짜, 매장, 상품, 예약 합계, 하루 한도, 상태)."""
        self.assertEqual(response.status_code, 200)
        # read_rows는 data-product가 있는 행만 읽으므로 이 표의 행에 붙여 준다.
        rows = read_rows(response.content.decode("utf-8").replace("<tr>", '<tr data-product="">'))
        columns = ("date", "store", "product", "total", "limit", "state")
        return [tuple(row[column] for column in columns) for row in rows if "date" in row]

    # 기능: 「예약 현황」 표는 예약을 픽업 날짜 · 매장 · 상품별로 더해 보이고, 하루 한도를 넘으면 「한도 초과」로 표시한다 (ST) · F-PICKUP-010 · T-PICKUP-010-FUNC-001
    # 경우: 한도 12개, 12-02(수) 11:00 5개 예약 → 「5개」 정상 / 12:00 7개 예약 → 완료 화면과 예약 화면 모두 「12개」 정상 / 이어서 거절된 예약(11개) → 「12개」 그대로
    def test_st_new_reservations_add_up(self):
        # Given
        self.limit(12)
        store = "본점 (08:00~20:00, 월요일 휴무)"
        five = [("12-02(수)", store, "호두 깜빠뉴", "5개", "12개", "정상")]
        full = [("12-02(수)", store, "호두 깜빠뉴", "12개", "12개", "정상")]
        with self.subTest("11:00 5개"):
            # When
            seen = self.send("2026-12-02 11:00", 5)
            page = self.open_page()
            # Then
            self.assert_result(seen, DONE)
            self.assertEqual(self.status_rows(page), five)
        with self.subTest("12:00 7개"):
            # When (reserve는 결과 문구만 돌려주므로, 완료 화면의 표를 보려고 직접 보낸다)
            with frozen_now(NOW):
                done = self.client.post(
                    "/reservations/new/",
                    {"store": self.store.pk, "product": self.product.slug, "quantity": 7, "pickup_date": "2026-12-02", "pickup_time": "12:00"},
                )
            page = self.open_page()
            # Then
            self.assertEqual(self.status_rows(done), full)
            self.assertEqual(self.status_rows(page), full)
        with self.subTest("13:00 11개(거절)"):
            # When
            seen = self.send("2026-12-02 13:00", 11)
            page = self.open_page()
            # Then
            self.assert_result(seen, MSG_QUANTITY)
            self.assertEqual(self.status_rows(page), full)

    # 기능: 「예약 현황」 표는 예약을 픽업 날짜 · 매장 · 상품별로 더해 보이고, 하루 한도를 넘으면 「한도 초과」로 표시한다 (ST) · F-PICKUP-010 · T-PICKUP-010-FUNC-002
    # 경우: 이미 저장된 예약, 한도 12개에 10 + 2개 → 「정상」 / 10 + 3개 → 「한도 초과」 / 한도를 정하지 않은 상품(20개) 10 + 10개 → 「정상」 / 10 + 11개 → 「한도 초과」
    def test_st_over_limit_mark(self):
        # Given
        self.limit(12)
        plain = make_product("우유 식빵", self.bread)
        cases = [
            ("2026-12-02", self.product, 10, 2, ("12-02(수)", "12개", "12개", "정상")),
            ("2026-12-03", self.product, 10, 3, ("12-03(목)", "13개", "12개", "한도 초과")),
            ("2026-12-04", plain, 10, 10, ("12-04(금)", "20개", "20개", "정상")),
            ("2026-12-05", plain, 10, 11, ("12-05(토)", "21개", "20개", "한도 초과")),
        ]
        for day, product, first, second, _ in cases:
            self.booked(f"{day} 11:00", first, product=product)
            self.booked(f"{day} 12:00", second, product=product)
        # When
        page = self.open_page()
        # Then
        rows = [(date, total, limit, state) for date, _, _, total, limit, state in self.status_rows(page)]
        self.assertEqual(len(rows), len(cases))
        for row, (_, product, first, second, expected) in zip(rows, cases):
            with self.subTest(f"{product.name} {first} + {second}개"):
                self.assertEqual(row, expected)

    # 기능: 「예약 현황」 표는 예약을 픽업 날짜 · 매장 · 상품별로 더해 보이고, 하루 한도를 넘으면 「한도 초과」로 표시한다 (ST) · F-PICKUP-010 · T-PICKUP-010-FUNC-003
    # 경우: 본점 호두 깜빠뉴 12-02 08:00 3개 + 19:30 4개, 12-03 08:00 5개, 강남점 12-02 2개, 우유 식빵 12-02 1개 → 12-02 「7개」, 나머지는 「5개」·「2개」·「1개」로 따로
    def test_st_rows_split_by_day_store_product(self):
        # Given
        gangnam = make_pickup_store("강남점", opens=9, closes=21, closed_weekday=6)
        self.booked("2026-12-02 08:00", 3)
        self.booked("2026-12-02 19:30", 4)
        self.booked("2026-12-03 08:00", 5)
        self.booked("2026-12-02 11:00", 2, store=gangnam)
        self.booked("2026-12-02 11:00", 1, product=make_product("우유 식빵", self.bread))
        # When
        page = self.open_page()
        # Then
        self.assertCountEqual(
            [(date, store.split(" ")[0], product, total) for date, store, product, total, _, _ in self.status_rows(page)],
            [
                ("12-02(수)", "본점", "호두 깜빠뉴", "7개"),
                ("12-03(목)", "본점", "호두 깜빠뉴", "5개"),
                ("12-02(수)", "강남점", "호두 깜빠뉴", "2개"),
                ("12-02(수)", "본점", "우유 식빵", "1개"),
            ],
        )
