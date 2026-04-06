from app.services.plagiarism_checker import compare_submissions, normalize_ast, tokenize_code


def test_identical_code():
    code = "def solve(x):\n    return x * 2\n"
    result = compare_submissions(code, code)
    assert result["similarity_score"] == 1.0
    assert result["method"] == "ast_hash"


def test_renamed_variables():
    code_a = "def solve(x):\n    result = x * 2\n    return result\n"
    code_b = "def calc(y):\n    answer = y * 2\n    return answer\n"
    result = compare_submissions(code_a, code_b)
    assert result["similarity_score"] == 1.0
    assert result["method"] == "ast_hash"


def test_different_code():
    code_a = "def solve(x):\n    return x * 2\n"
    code_b = "def solve(x, y, z):\n    if x > 0:\n        return y + z\n    return 0\n"
    result = compare_submissions(code_a, code_b)
    assert result["similarity_score"] < 0.85


def test_tokenize():
    code = "x = 1 + 2"
    tokens = tokenize_code(code)
    assert len(tokens) > 0
