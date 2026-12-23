"""ID 검사(문제 1)와 검사 도구(ids.py)가 잡는 경우 · 통과하는 경우의 자체 테스트."""

from django.test import SimpleTestCase

from catalog.tests import ids

NAME = "판매 중인 상품만 목록에 보인다"
CASE = "판매 중 3개 + 중지 1개 → 3줄 (4.3 (4))"
MAP_TEXT = f"| F-CATALOG-001 | {NAME} | 코드 | T-CATALOG-001-FUNC-001 → test_r1_x ({CASE}) | 1:R1 |\n"
SOURCE = f'''class T:
    # 기능: {NAME} (R1) · F-CATALOG-001 · T-CATALOG-001-FUNC-001
    # 경우: {CASE}
    def test_r1_x(self):
        pass
'''


class FeatureIdTest(SimpleTestCase):
    def test_id_format(self):
        self.assertEqual(ids.format_errors(ids.read_map()), [])

    def test_id_unique(self):
        self.assertEqual(ids.duplicate_errors(ids.read_map()), [])

    def test_comments_match_map(self):
        self.assertEqual(ids.problem_errors(1), [])


class CheckerTest(SimpleTestCase):
    def errors(self, map_text=MAP_TEXT, source=SOURCE):
        rows = ids.read_map(map_text)
        return ids.format_errors(rows) + ids.duplicate_errors(rows) + ids.test_errors(rows, 1, {"t.py": source})

    def test_passes_matching_pair(self):
        self.assertEqual(self.errors(), [])

    def test_skips_row_without_test(self):
        self.assertEqual(self.errors(MAP_TEXT + "| F-CATALOG-002 | 아직 | 코드 | | 1:R2 |\n"), [])

    def test_passes_criteria_without_digits(self):
        rows = MAP_TEXT.replace("1:R1", "1:OK").replace("test_r1_x", "test_ok_x")
        source = SOURCE.replace("(R1)", "(OK)").replace("test_r1_x", "test_ok_x")
        self.assertEqual(self.errors(rows, source), [])

    def test_catches_comment_mismatch(self):
        for label, old, new in [
            ("기능 줄 없음", "# 기능:", "# 설명:"),
            ("경우 줄 없음", f"    # 경우: {CASE}\n", ""),
            ("경우 글 다름", "# 경우: 판매 중 3개", "# 경우: 판매 중 9개"),
            ("기능 ID 다름", "· F-CATALOG-001", "· F-CATALOG-002"),
            ("테스트 ID 다름", "FUNC-001", "FUNC-002"),
            ("기능 이름 다름", "만 목록에", "도 목록에"),
            ("검증 기준 번호 다름", "(R1)", "(R2)"),
            ("함수 이름 다름", "def test_r1_x", "def test_r1_y"),
        ]:
            with self.subTest(label):
                self.assertIn(old, SOURCE)
                self.assertTrue(self.errors(source=SOURCE.replace(old, new)))

    def test_catches_bad_map(self):
        for label, map_text in [
            ("ID 중복", MAP_TEXT + MAP_TEXT),
            ("ID 형식", MAP_TEXT.replace("F-CATALOG-001", "F-CATALOG-1")),
            ("경우 없는 테스트 칸", MAP_TEXT.replace(f" ({CASE})", "")),
            ("없는 테스트", MAP_TEXT.replace("test_r1_x", "test_r1_gone")),
        ]:
            with self.subTest(label):
                self.assertTrue(self.errors(map_text))
