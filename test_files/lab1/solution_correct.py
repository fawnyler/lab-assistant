"""Лабораторная №1: сумма чисел от 1 до N (корректное решение)."""


def sum_to_n(n):
    """Возвращает сумму целых чисел от 1 до n."""
    if n <= 0:
        return 0
    return n * (n + 1) // 2


if __name__ == "__main__":
    number = int(input())
    print(sum_to_n(number))
