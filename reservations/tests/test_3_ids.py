"""ID 검사(문제 3): 매핑의 ID 형식 · 중복, 매핑과 문제 3 테스트 주석의 어긋남."""

from django.test import SimpleTestCase

from catalog.tests import ids


class FeatureIdTest(SimpleTestCase):
    def test_id_format(self):
        self.assertEqual(ids.format_errors(ids.read_map()), [])

    def test_id_unique(self):
        self.assertEqual(ids.duplicate_errors(ids.read_map()), [])

    def test_comments_match_map(self):
        self.assertEqual(ids.problem_errors(3), [])
