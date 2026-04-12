"""Лабораторная №1: решение с ошибкой — не обрабатывает отрицательные числа."""

n = int(input())
total = 0
for i in range(1, n + 1):
    total += i
print(total)
