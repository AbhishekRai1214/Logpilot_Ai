import pytest
from calculator import divide_numbers, calculate_discount, compute_average_good_practice


def test_divide_numbers_normal():
    assert divide_numbers(10.0, 2.0) == 5.0


def test_divide_numbers_by_zero():
    # Demonstrates the bug: division by zero silently returns 0.0 with no log!
    result = divide_numbers(10.0, 0.0)
    assert result == 0.0


def test_calculate_discount_valid():
    assert calculate_discount(100.0, 20.0) == 80.0


def test_compute_average_empty():
    assert compute_average_good_practice([]) == 0.0
