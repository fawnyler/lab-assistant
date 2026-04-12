"""Лабораторная №2: сортировка с ошибкой — неправильное условие."""


def bubble_sort(arr):
    n = len(arr)
    for i in range(n):
        for j in range(0, n - i - 1):
            if arr[j] < arr[j + 1]:  # ошибка: сортирует по убыванию
                arr[j], arr[j + 1] = arr[j + 1], arr[j]
    return arr


numbers = list(map(int, input().split()))
result = bubble_sort(numbers)
print(" ".join(map(str, result)))
