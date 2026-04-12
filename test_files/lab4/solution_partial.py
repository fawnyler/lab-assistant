"""Лабораторная №4: не обрабатывает пустой ввод."""

import sys

text = sys.stdin.read()
lines = len(text.split('\n'))
words = len(text.split())
chars = len(text)
print(f"{lines} {words} {chars}")
