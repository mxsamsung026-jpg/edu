"""기능 · 테스트 ID 검사 — 매핑(notes/FEATURE_MAP.md)과 테스트 파일의 주석이 서로 맞는지 본다.

ID 형식은 CLAUDE.md 「ID 규칙」. catalog/tests/test_2_ids.py · reservations/tests/test_3_ids.py가 쓴다.
"""

import ast
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAP_FILE = ROOT / "notes" / "FEATURE_MAP.md"
APPS = ("catalog", "reservations")

DOMAINS = "CATALOG|PRICING|PICKUP|COMMON"
FEATURE_ID = re.compile(rf"F-({DOMAINS})-(\d{{3}})")
TEST_ID = re.compile(rf"T-({DOMAINS})-(\d{{3}})-(FUNC|REG|INT|PERF)-\d{{3}}")
COMMENT_ID = re.compile(r"(?<![\w-])[FT]-[A-Z]+-[\w-]*\d")


def read_map():
    """([(기능 ID, [(테스트 ID, 테스트 라벨)])], [표를 읽다 찾은 문제])."""
    rows, found, in_table = [], [], False
    for line in MAP_FILE.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            in_table = False
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells[0] == "기능 ID":
            in_table = True
            continue
        if not in_table or set(cells[0]) <= set("-: "):
            continue
        if len(cells) != 5:
            found.append(f"{cells[0]}: 표의 칸이 5개가 아니다")
            continue
        tests = []
        for entry in filter(None, (part.strip() for part in cells[3].split("<br>"))):
            test_id, arrow, label = (part.strip() for part in entry.partition("→"))
            if not arrow:
                found.append(f"{cells[0]}: 테스트 칸이 「ID → 이름」 꼴이 아니다: {entry}")
                continue
            tests.append((test_id, label.strip("`")))
        rows.append((cells[0], tests))
    if not rows:
        found.append(f"{MAP_FILE.name}: 매핑 표를 읽지 못했다")
    return rows, found


def read_tests(path):
    """{테스트 라벨: 함수 바로 위 주석에 적힌 ID 목록}."""
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    module = ".".join(path.relative_to(ROOT).with_suffix("").parts)
    tests = {}
    for node in ast.parse(source).body:
        if not isinstance(node, ast.ClassDef):
            continue
        for item in node.body:
            if not (isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test")):
                continue
            index = min([item.lineno] + [d.lineno for d in item.decorator_list]) - 2
            comments = []
            while index >= 0 and lines[index].strip().startswith("#"):
                comments.append(lines[index])
                index -= 1
            tests[f"{module}.{node.name}.{item.name}"] = COMMENT_ID.findall(" ".join(reversed(comments)))
    return tests


def mapping_problems(rows):
    """매핑 표만 보고 알 수 있는 문제: ID 형식 · 중복 · 기능 ID와 테스트 ID의 어긋남."""
    found = []
    ids = [feature for feature, _ in rows] + [test_id for _, tests in rows for test_id, _ in tests]
    found += [f"{one}: ID가 {count}번 쓰였다" for one, count in Counter(ids).items() if count > 1]
    for feature, tests in rows:
        feature_match = FEATURE_ID.fullmatch(feature)
        if not feature_match:
            found.append(f"{feature}: 기능 ID 형식이 아니다")
        for test_id, label in tests:
            test_match = TEST_ID.fullmatch(test_id)
            if not test_match:
                found.append(f"{test_id}: 테스트 ID 형식이 아니다")
            elif feature_match and test_match.group(1, 2) != feature_match.group(1, 2):
                found.append(f"{test_id}: 도메인 · 번호가 그 행의 기능 ID {feature}와 다르다")
            if label.split(".")[0] not in APPS:
                found.append(f"{test_id}: 테스트 이름이 앱 이름으로 시작하지 않는다: {label}")
    return found


def test_problems(app, rows):
    """앱 하나의 테스트 파일과 매핑을 맞춰 본 문제. ID 주석은 test_2_* · test_3_*에 반드시 있어야 한다."""
    tests, id_required = {}, set()
    for path in sorted((ROOT / app / "tests").glob("test_*.py")):
        in_file = read_tests(path)
        tests.update(in_file)
        if re.match(r"test_[23]_", path.name) and not path.stem.endswith("_ids"):
            id_required.update(in_file)

    mapped = {label: (feature, test_id) for feature, entries in rows for test_id, label in entries}
    found = [
        f"{test_id}: 매핑에 적힌 테스트가 없다: {label}"
        for label, (_, test_id) in mapped.items()
        if label.split(".")[0] == app and label not in tests
    ]
    for label, comment_ids in tests.items():
        if label in id_required:
            if label not in mapped:
                found.append(f"{label}: 매핑에 없는 테스트다")
            if not any(one.startswith("T-") for one in comment_ids):
                found.append(f"{label}: 주석에 테스트 ID가 없다")
            if not any(one.startswith("F-") for one in comment_ids):
                found.append(f"{label}: 주석에 기능 ID가 없다")
        if label in mapped:
            feature, test_id = mapped[label]
            for one in comment_ids:
                if one != (feature if one.startswith("F-") else test_id):
                    found.append(f"{label}: 주석의 {one}이 매핑({feature} · {test_id})과 다르다")
    return found


def problems(app):
    rows, found = read_map()
    return found + mapping_problems(rows) + test_problems(app, rows)
