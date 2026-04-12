"""Лабораторная работа №1: Основы Python — сумма чисел от 1 до N."""


def sum_to_n(n):
    """Возвращает сумму целых чисел от 1 до n. Для n <= 0 возвращает 0."""
    if n <= 0:
        return 0
    return n * (n + 1) // 2


if __name__ == "__main__":
    number = int(input())
    print(sum_to_n(number))
