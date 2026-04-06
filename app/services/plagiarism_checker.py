import ast
import hashlib
import io
import tokenize
from difflib import SequenceMatcher


def normalize_ast(source_code: str) -> str:
    try:
        tree = ast.parse(source_code)
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                node.id = "VAR"
            elif isinstance(node, ast.arg):
                node.arg = "VAR"
            elif isinstance(node, ast.FunctionDef):
                node.name = "FUNC"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                node.value = "STR"
        return ast.dump(tree)
    except SyntaxError:
        return source_code


def tokenize_code(source_code: str) -> list[int]:
    tokens = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(source_code).readline):
            if tok.type not in (tokenize.ENCODING, tokenize.NEWLINE, tokenize.NL,
                                tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT):
                tokens.append(tok.type)
    except tokenize.TokenizeError:
        pass
    return tokens


def compare_submissions(code_a: str, code_b: str) -> dict:
    # AST hash
    ast_a = normalize_ast(code_a)
    ast_b = normalize_ast(code_b)
    hash_a = hashlib.md5(ast_a.encode()).hexdigest()
    hash_b = hashlib.md5(ast_b.encode()).hexdigest()

    if hash_a == hash_b:
        return {
            "similarity_score": 1.0,
            "method": "ast_hash",
            "matched_fragments": [{"snippet": "Полное совпадение AST"}],
        }

    # Token sequence
    tokens_a = tokenize_code(code_a)
    tokens_b = tokenize_code(code_b)

    if not tokens_a or not tokens_b:
        return {
            "similarity_score": 0.0,
            "method": "token_sequence",
            "matched_fragments": [],
        }

    ratio = SequenceMatcher(None, tokens_a, tokens_b).ratio()

    matched_fragments = []
    if ratio > 0.6:
        # совпадающие блоки
        matcher = SequenceMatcher(None, tokens_a, tokens_b)
        for block in matcher.get_matching_blocks():
            if block.size > 5:
                matched_fragments.append({
                    "snippet": f"Совпадение токенов: позиции {block.a}-{block.a + block.size}",
                })

    return {
        "similarity_score": round(ratio, 4),
        "method": "token_sequence",
        "matched_fragments": matched_fragments,
    }
