"""기능 ID · 테스트 ID 검사의 공통 로직(CLAUDE.md 「ID 규칙」, notes/FEATURE_MAP.md).

문제마다 같은 것을 본다: 테스트 위 주석(기능 · 경우) ↔ 매핑 ↔ 함수 이름.
"""

import ast
import re
from collections import Counter
from pathlib import Path

APP = Path(__file__).resolve().parents[2]
MAP = APP / "notes" / "FEATURE_MAP.md"

DOMAINS = "CATALOG|PRICING|PICKUP|COMMON"
TYPES = "FUNC|REG|INT|PERF"
FEATURE_ID = re.compile(rf"F-({DOMAINS})-(?!000)\d{{3}}")
TEST_ID = re.compile(rf"T-({DOMAINS})-(?!000)\d{{3}}-({TYPES})-(?!000)\d{{3}}")
TEST_ENTRY = re.compile(r"(\S+)\s*→\s*(test_\w+)\s*\((.+)\)")  # 테스트 ID → 함수 이름 (경우 → 정답)
CRITERIA = re.compile(r"(\d+):([A-Z]+\d*|-)")  # 문제 번호:검증 기준 번호(R4 · OK · PRIO, 없으면 -)
FEATURE_LINE = re.compile(r"# 기능: (.+?)(?: \(([A-Z]+\d*)\))? · (\S+) · (\S+)")
CASE_LINE = re.compile(r"# 경우: (.*→.*)")

# 문제 번호 → 그 문제의 테스트 파일(아직 없는 파일은 건너뛴다)
SUITES = {
    1: ["catalog/tests/test_1_features.py", "catalog/tests/test_1_problem.py", "catalog/tests/test_smoke.py"],
    2: ["catalog/tests/test_2_features.py", "catalog/tests/test_2_problem.py"],
    3: ["reservations/tests/test_3_features.py", "reservations/tests/test_3_problem.py"],
}


def read_map(text=None):
    """매핑 표의 행: [{"id", "name", "tests": [(테스트 ID, 함수 이름, 경우)], "criteria", "bad": [읽지 못한 글]}]"""
    if text is None:
        text = MAP.read_text(encoding="utf-8")
    rows = []
    for line in text.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not line.startswith("|") or len(cells) != 5 or cells[0] in ("기능 ID", "") or set(cells[0]) <= {"-"}:
            continue
        tests, bad = [], []
        for part in filter(None, (p.strip() for p in cells[3].split("<br>"))):
            found = TEST_ENTRY.fullmatch(part.replace("`", ""))
            if found:
                tests.append(found.groups())
            else:
                bad.append(part)
        rows.append({"id": cells[0], "name": cells[1], "tests": tests, "criteria": cells[4], "bad": bad})
    return rows


def _duplicates(values):
    return sorted(value for value, count in Counter(values).items() if count > 1)


def format_errors(rows):
    """ID 형식 · 테스트 ID와 기능 ID의 짝 · 테스트 칸과 검증 기준 칸의 꼴."""
    errors = []
    for row in rows:
        if not FEATURE_ID.fullmatch(row["id"]):
            errors.append(f"기능 ID 형식이 다르다: {row['id']}")
        if not CRITERIA.fullmatch(row["criteria"]):
            errors.append(f"{row['id']}: 검증 기준 칸이 「문제:번호」가 아니다: {row['criteria']}")
        errors += [f"{row['id']}: 테스트 칸을 읽지 못한다: {part}" for part in row["bad"]]
        for test_id, _, _ in row["tests"]:
            if not TEST_ID.fullmatch(test_id):
                errors.append(f"테스트 ID 형식이 다르다: {test_id}")
            elif not test_id.startswith("T-" + row["id"][2:] + "-"):
                errors.append(f"테스트 ID {test_id}가 기능 ID {row['id']}와 짝이 아니다")
    return errors


def duplicate_errors(rows):
    errors = [f"기능 ID 중복: {i}" for i in _duplicates(row["id"] for row in rows)]
    errors += [f"테스트 ID 중복: {i}" for i in _duplicates(t[0] for row in rows for t in row["tests"])]
    errors += [f"테스트 함수 이름 중복: {i}" for i in _duplicates(t[1] for row in rows for t in row["tests"])]
    return errors


def test_methods(source):
    """테스트 파일 글 → {함수 이름: 바로 위에 이어진 주석 줄들}."""
    lines = source.splitlines()
    methods = {}
    for cls in (n for n in ast.parse(source).body if isinstance(n, ast.ClassDef)):
        for node in cls.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                index = min([node.lineno, *(d.lineno for d in node.decorator_list)]) - 2
                comments = []
                while index >= 0 and lines[index].strip().startswith("#"):
                    comments.insert(0, lines[index].strip())
                    index -= 1
                methods[node.name] = comments
    return methods


def read_sources(problem):
    """{파일 경로: 글} — 지금 있는 파일만."""
    return {rel: (APP / rel).read_text(encoding="utf-8") for rel in SUITES[problem] if (APP / rel).is_file()}


def test_errors(rows, problem, sources):
    """문제 N의 테스트 주석 ↔ 매핑 ↔ 함수 이름이 어긋나는 곳. 테스트 칸이 빈 행은 건너뛴다."""
    mine = [row for row in rows if row["criteria"].split(":")[0] == str(problem)]
    mapped = {name: (row, test_id, case) for row in mine for test_id, name, case in row["tests"]}
    errors, found_names = [], set()
    for rel, source in sources.items():
        for name, comments in test_methods(source).items():
            where = f"{rel}::{name}"
            found_names.add(name)
            feature = FEATURE_LINE.fullmatch(comments[-2]) if len(comments) >= 2 else None
            case = CASE_LINE.fullmatch(comments[-1]) if comments else None
            if not feature:
                errors.append(f"{where}: 「# 기능: 이름 (번호) · 기능 ID · 테스트 ID」 줄이 없다")
            if not case:
                errors.append(f"{where}: 「# 경우: 입력 → 정답」 줄이 없다")
            if name not in mapped:
                errors.append(f"{where}: 매핑에 없는 테스트다")
                continue
            row, test_id, map_case = mapped[name]
            number = row["criteria"].split(":")[1]
            number = None if number == "-" else number
            if number and not name.startswith(f"test_{number.lower()}_"):
                errors.append(f"{where}: 함수 이름이 검증 기준 번호 {number}로 시작하지 않는다")
            if feature:
                title, comment_number, feature_id, comment_test_id = feature.groups()
                if (feature_id, comment_test_id) != (row["id"], test_id):
                    errors.append(f"{where}: 주석 ID {feature_id} · {comment_test_id} ≠ 매핑 {row['id']} · {test_id}")
                if title != row["name"]:
                    errors.append(f"{where}: 주석의 기능 이름이 매핑의 「{row['name']}」과 다르다")
                if comment_number != number:
                    errors.append(f"{where}: 주석의 검증 기준 번호 {comment_number} ≠ 매핑 {number}")
            if case and case.group(1) != map_case:
                errors.append(f"{where}: 「경우」 줄이 매핑의 괄호 글과 다르다")
    errors += [f"{row['id']}: 매핑의 테스트가 없다: {name}" for name, (row, _, _) in mapped.items() if name not in found_names]
    return errors


def problem_errors(problem):
    return test_errors(read_map(), problem, read_sources(problem))
