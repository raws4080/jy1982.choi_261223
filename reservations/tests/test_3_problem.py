"""문제 3 재현 테스트: 휴무 요일이 하루 밀리고(C1), 하루 한도를 같은 시각끼리만 센다(C2). 고치기 전에는 실패가 정상이다."""

from django.test import TestCase

from catalog.tests.factories import make_product
from reservations.tests.flow import make_pickup_store
from reservations.tests.test_3_features import DONE, PickupScreen, msg_over

MSG_CLOSED = "선택한 날(월요일)은 본점 휴무일입니다."


class ClosedWeekdayTest(PickupScreen, TestCase):
    # 기능: 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다 (C1) · F-PICKUP-008 · T-PICKUP-008-REG-001
    # 경우: 월요일 휴무 본점, 12-07(월) 11:00 2개 → 「선택한 날(월요일)은 본점 휴무일입니다.」 저장 0건 / 12-06(일) 11:00 2개 → 예약 완료
    def test_c1_monday_closed_sunday_open(self):
        # Given
        cases = [("월요일", "2026-12-07 11:00", MSG_CLOSED), ("일요일", "2026-12-06 11:00", DONE)]
        for day, pickup, expected in cases:
            with self.subTest(day):
                # When
                seen = self.send(pickup)
                # Then
                self.assert_result(seen, expected)

    # 기능: 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다 (C1) · F-PICKUP-008 · T-PICKUP-008-REG-002
    # 경우: 강남점(일요일 휴무) 12-06(일)·판교점(화요일 휴무) 12-08(화)·일산점(수요일 휴무) 12-02(수) → 그 매장의 휴무 안내로 거절 / 강남점 12-05(토)·판교점 12-07(월)·일산점 12-08(화) → 예약 완료
    def test_c1_closed_weekday_of_each_store(self):
        # Given
        gangnam = make_pickup_store("강남점", closed_weekday=6)
        pangyo = make_pickup_store("판교점", closed_weekday=1)
        ilsan = make_pickup_store("일산점", closed_weekday=2)
        cases = [
            ("강남점 휴무일", gangnam, "2026-12-06 11:00", "선택한 날(일요일)은 강남점 휴무일입니다."),
            ("강남점 영업일", gangnam, "2026-12-05 11:00", DONE),
            ("판교점 휴무일", pangyo, "2026-12-08 11:00", "선택한 날(화요일)은 판교점 휴무일입니다."),
            ("판교점 영업일", pangyo, "2026-12-07 11:00", DONE),
            ("일산점 휴무일", ilsan, "2026-12-02 11:00", "선택한 날(수요일)은 일산점 휴무일입니다."),
            ("일산점 영업일", ilsan, "2026-12-08 11:00", DONE),
        ]
        for day, store, pickup, expected in cases:
            with self.subTest(day):
                # When
                seen = self.send(pickup, store=store)
                # Then
                self.assert_result(seen, expected)

    # 기능: 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다 (C1) · F-PICKUP-008 · T-PICKUP-008-REG-003
    # 경우: 월요일 휴무 본점, 08:00(UTC로는 전날) 픽업 12-07(월) → 「선택한 날(월요일)은 본점 휴무일입니다.」 / 12-08(화) → 예약 완료
    def test_c1_weekday_is_seoul_date(self):
        # Given
        cases = [("월요일 08:00", "2026-12-07 08:00", MSG_CLOSED), ("화요일 08:00", "2026-12-08 08:00", DONE)]
        for day, pickup, expected in cases:
            with self.subTest(day):
                # When
                seen = self.send(pickup)
                # Then
                self.assert_result(seen, expected)

    # 기능: 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다 (C1) · F-PICKUP-008 · T-PICKUP-008-REG-004
    # 경우: 월요일 휴무 본점 12-07(월), 19:45(영업시간 밖)·한도 12개가 찬 11:00 → 「선택한 날(월요일)은 본점 휴무일입니다.」 / 화요일 휴무 판교점, 지금 12-01(화) 14:00, 1시간 뒤 15:00 → 「선택한 날(화요일)은 판교점 휴무일입니다.」
    def test_c1_closed_notice_before_hours_lead_limit(self):
        # Given
        self.limit(12)
        self.booked("2026-12-07 11:00", 12)
        pangyo = make_pickup_store("판교점", closed_weekday=1)
        cases = [
            ("휴무 + 영업시간", self.store, "2026-12-07 19:45", MSG_CLOSED),
            ("휴무 + 2시간", pangyo, "2026-12-01 15:00", "선택한 날(화요일)은 판교점 휴무일입니다."),
            ("휴무 + 한도", self.store, "2026-12-07 11:00", MSG_CLOSED),
        ]
        for broken, store, pickup, expected in cases:
            with self.subTest(broken):
                # When
                seen = self.send(pickup, store=store)
                # Then
                self.assert_result(seen, expected)


class DailyLimitTest(PickupScreen, TestCase):
    # 기능: 하루 한도는 시각이 달라도 그날 합계로 센다 (C2) · F-PICKUP-009 · T-PICKUP-009-REG-001
    # 경우: 한도 12개, 12-02 11:00에 10개가 있을 때 12:00에 3개 → 「선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 2개).」 저장 0건 / 12:00에 2개 → 예약 완료
    def test_c2_other_time_same_day_counts(self):
        # Given
        self.limit(12)
        self.booked("2026-12-02 11:00", 10)
        cases = [("10 + 3 = 13", 3, msg_over(2)), ("10 + 2 = 12", 2, DONE)]
        for total, quantity, expected in cases:
            with self.subTest(total):
                # When
                seen = self.send("2026-12-02 12:00", quantity)
                # Then
                self.assert_result(seen, expected)

    # 기능: 하루 한도는 시각이 달라도 그날 합계로 센다 (C2) · F-PICKUP-009 · T-PICKUP-009-REG-002
    # 경우: 한도 12개, 본점 호두 깜빠뉴 12-02에 4 + 4 + 2개(세 시각), 전날·다음 날·강남점·우유 식빵에도 10개씩 있을 때 12-02 12:00에 3개 → 「선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 2개).」 / 2개 → 예약 완료
    def test_c2_only_same_day_store_product_counts(self):
        # Given
        self.limit(12)
        self.booked("2026-12-02 09:00", 4)
        self.booked("2026-12-02 11:00", 4)
        self.booked("2026-12-02 19:30", 2)
        self.booked("2026-12-01 19:30", 10)
        self.booked("2026-12-03 08:00", 10)
        self.booked("2026-12-02 12:00", 10, store=make_pickup_store("강남점", opens=9, closes=21, closed_weekday=6))
        self.booked("2026-12-02 12:00", 10, product=make_product("우유 식빵", self.bread))
        cases = [("10 + 3 = 13", 3, msg_over(2)), ("10 + 2 = 12", 2, DONE)]
        for total, quantity, expected in cases:
            with self.subTest(total):
                # When
                seen = self.send("2026-12-02 12:00", quantity)
                # Then
                self.assert_result(seen, expected)

    # 기능: 하루 한도는 시각이 달라도 그날 합계로 센다 (C2) · F-PICKUP-009 · T-PICKUP-009-REG-003
    # 경우: 한도 12개, 08:00대는 UTC로 전날, 12-02 08:00에 10개가 있을 때 12:00에 3개 → 「선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 2개).」 / 12-03 12:00에 10개가 있을 때 08:30에 3개 → 같은 안내로 거절
    def test_c2_early_morning_counts_on_seoul_date(self):
        # Given
        self.limit(12)
        self.booked("2026-12-02 08:00", 10)
        self.booked("2026-12-03 12:00", 10)
        cases = [
            ("먼저 있던 예약이 08:00", "2026-12-02 12:00", msg_over(2)),
            ("이번 예약이 08:30", "2026-12-03 08:30", msg_over(2)),
        ]
        for early, pickup, expected in cases:
            with self.subTest(early):
                # When
                seen = self.send(pickup, 3)
                # Then
                self.assert_result(seen, expected)
