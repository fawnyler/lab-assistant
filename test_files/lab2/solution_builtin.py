"""Лабораторная №2: использует встроенную sort() вместо пузырька."""

numbers = list(map(int, input().split()))
numbers.sort()
print(" ".join(map(str, numbers)))
