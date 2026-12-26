"""Honest bill arithmetic and ETA range."""

import pytest

from app.services.billing import NOT_CHARGED, compute_bill, delivery_fee, make_line
from app.services.geo import eta_range, haversine_km, travel_minutes


def test_honest_bill_exact_arithmetic():
    lines = [make_line("D0001", "Mysore Masala Dosa", 343, 1), make_line("D0002", "Chettinad Chicken", 286, 2)]
    bill = compute_bill(lines, straight_km=5.0)
    # subtotal 343 + 572 = 915
    # road km = 5 x 1.4 = 7.0 -> fee = 10 + 3 x 7 = 31
    # GST food 5% of 915 = 45.75 -> 46 ; GST delivery 18% of 31 = 5.58 -> 6
    assert (bill.subtotal, bill.delivery_fee, bill.gst_food, bill.gst_delivery) == (915, 31, 46, 6)
    assert bill.total == 915 + 31 + 46 + 6 == 998
    assert bill.gst_total == 52


def test_bill_has_nothing_else():
    bill = compute_bill([make_line("D0001", "x", 100, 1)], 3.0)
    assert bill.total == bill.subtotal + bill.delivery_fee + bill.gst_food + bill.gst_delivery
    assert set(NOT_CHARGED) == {"platform fee", "packaging fee", "rain fee", "surge fee", "small cart fee"}


def test_delivery_fee_bounds_and_half_up_rounding():
    assert delivery_fee(0.0) == 15     # minimum
    assert delivery_fee(100.0) == 49   # maximum
    assert compute_bill([], 5.0).total == 0  # empty cart: no fee
    # 10 rupees of food -> GST 0.50 -> rounds half up to 1
    assert compute_bill([make_line("D1", "x", 10, 1)], 0.0).gst_food == 1


def test_eta_range_sanity():
    # 10 km straight -> 14 road km -> 42 min at 20 km/h
    assert travel_minutes(10) == pytest.approx(42.0)
    low, high = eta_range(prep_minutes=18, straight_km=10)  # mid = 60
    assert (low, high) == (51, 69)  # about +/- 15%
    for prep in (10, 20, 30):
        for km in (0.0, 1.3, 6.7, 12.1):
            lo, hi = eta_range(prep, km)
            mid = prep + travel_minutes(km)
            assert 1 <= lo < hi and lo <= mid <= hi
            assert hi - lo <= mid * 0.3 + 2


def test_haversine_known_distance():
    # Bengaluru centre to Mysuru, about 126-128 km straight line
    assert 120 < haversine_km(12.9716, 77.5946, 12.2958, 76.6394) < 135
