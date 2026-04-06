"""Решение лабораторной работы: Калькулятор"""


def add(a, b):
    return a + b


def subtract(a, b):
    return a - b


def multiply(a, b):
    return a * b


def divide(a, b):
    if b == 0:
        return "Ошибка: деление на ноль"
    return a / b


if __name__ == "__main__":
    line = input()
    parts = line.split()
    a = int(parts[0])
    b = int(parts[1])
    print(add(a, b))
