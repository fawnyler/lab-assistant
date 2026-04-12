import tempfile
from pathlib import Path

from app.services.grade_calculator import calc_code_correctness_score, calc_code_quality_score


def test_code_correctness_all_passed():
    result = {"summary": {"passed": 10, "total": 10, "compile_error": None, "runtime_error": None}, "cases": []}
    assert calc_code_correctness_score(result, 50.0) == 50.0


def test_code_correctness_partial():
    result = {"summary": {"passed": 7, "total": 10, "compile_error": None, "runtime_error": None}, "cases": []}
    assert calc_code_correctness_score(result, 50.0) == 35.0


def test_code_correctness_compile_error():
    result = {"summary": {"passed": 0, "total": 10, "compile_error": "SyntaxError", "runtime_error": None}, "cases": []}
    assert calc_code_correctness_score(result, 50.0) == 0.0


def test_code_quality_no_issues():
    result = {"issues": [], "metrics": {"maintainability_index": 85}}
    score = calc_code_quality_score(result, 20.0)
    assert score == 20.0  # бонус +10% = 22, но ограничено max_points=20


def test_code_quality_with_issues():
    result = {
        "issues": [
            {"severity": "error"},
            {"severity": "warning"},
            {"severity": "convention"},
        ],
        "metrics": {"maintainability_index": 50},
    }
    score = calc_code_quality_score(result, 20.0)
    # penalty: 0.20 + 0.10 + 0.02 = 0.32 → score = 20 * 0.68 = 13.6
    assert score == 13.6
