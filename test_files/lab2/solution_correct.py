"""Лабораторная №2: сортировка пузырьком (корректное решение)."""


def bubble_sort(arr):
    """Сортировка пузырьком."""
    n = len(arr)
    for i in range(n):
        for j in range(0, n - i - 1):
            if arr[j] > arr[j + 1]:
                arr[j], arr[j + 1] = arr[j + 1], arr[j]
    return arr


if __name__ == "__main__":
    numbers = list(map(int, input().split()))
    result = bubble_sort(numbers)
    print(" ".join(map(str, result)))
