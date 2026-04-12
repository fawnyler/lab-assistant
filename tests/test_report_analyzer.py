from app.services.report_analyzer import check_structure
from app.services.feedback_generator import calc_structure_score


def test_check_structure_all_found():
    text = """
    Цель работы
    Описание решения
    Результаты
    Выводы
    Длинный текст отчёта для проверки минимального объёма. """ + "x" * 500

    result = check_structure(text, ["Цель работы", "Описание решения", "Результаты", "Выводы"])
    assert all(s["found"] for s in result["required_sections"])
    assert result["extraction_success"]
    assert len(result["warnings"]) == 0


def test_check_structure_missing():
    text = "Цель работы\nОписание решения\n" + "x" * 500
    result = check_structure(text, ["Цель работы", "Описание решения", "Результаты", "Выводы"])

    found_count = sum(1 for s in result["required_sections"] if s["found"])
    assert found_count == 2
    assert len(result["warnings"]) == 2  # 2 missing sections


def test_structure_score():
    payload = {
        "required_sections": [
            {"name": "A", "found": True, "position": 0},
            {"name": "B", "found": True, "position": 1},
            {"name": "C", "found": False, "position": None},
            {"name": "D", "found": True, "position": 3},
        ],
        "text_length": 1000,
    }
    score = calc_structure_score(payload, 20.0)
    assert score == 15.0  # 3/4 * 20 = 15


def test_structure_score_short_text():
    payload = {
        "required_sections": [
            {"name": "A", "found": True, "position": 0},
        ],
        "text_length": 100,
    }
    score = calc_structure_score(payload, 20.0)
    assert score == 10.0  # 1/1 * 20 * 0.5 = 10 (штраф за короткий текст)
