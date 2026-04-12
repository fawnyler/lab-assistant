"""Лабораторная №4: подсчёт строк, слов и символов (корректное решение)."""

import sys


def count_stats(text):
    """Считает строки, слова и символы."""
    if not text:
        return 0, 0, 0
    lines = text.count('\n') + (1 if text and not text.endswith('\n') else 0)
    words = len(text.split())
    chars = len(text)
    return lines, words, chars


if __name__ == "__main__":
    text = sys.stdin.read()
    lines, words, chars = count_stats(text)
    print(f"{lines} {words} {chars}")
