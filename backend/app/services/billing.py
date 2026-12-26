"""The honest bill: food subtotal + one distance-based delivery fee + GST. Nothing else.

No platform fee, packaging fee, rain fee, surge fee or small cart fee. The budget, the
daily cap and the 2000 INR check all use `total` from here, so the number the user
approves is the number they pay.

Money is whole rupees (dataset prices are integers). GST is computed with Decimal and
rounded half-up to the rupee per component, so there is no float drift.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable

from ..schemas import Bill, BillLine
from .geo import road_km

FOOD_GST_RATE = Decimal("0.05")      # GST on restaurant food in India
DELIVERY_GST_RATE = Decimal("0.18")  # GST on the delivery service
FEE_BASE = 10
FEE_PER_ROAD_KM = 3
FEE_MIN = 15
FEE_MAX = 49
DELIVERY_FEE_RULE = (
    f"Rs {FEE_BASE} + Rs {FEE_PER_ROAD_KM} per road km, at least Rs {FEE_MIN} and at most Rs {FEE_MAX}"
)
NOT_CHARGED = ["platform fee", "packaging fee", "rain fee", "surge fee", "small cart fee"]
HIGH_VALUE_THRESHOLD = 2000


def _round_rupee(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def delivery_fee(straight_km: float) -> int:
    raw = Decimal(FEE_BASE) + Decimal(FEE_PER_ROAD_KM) * Decimal(str(round(road_km(straight_km), 2)))
    return max(FEE_MIN, min(FEE_MAX, _round_rupee(raw)))


def compute_bill(lines: Iterable[BillLine], straight_km: float) -> Bill:
    lines = list(lines)
    subtotal = sum(line.line_total for line in lines)
    fee = delivery_fee(straight_km) if lines else 0
    gst_food = _round_rupee(Decimal(subtotal) * FOOD_GST_RATE)
    gst_delivery = _round_rupee(Decimal(fee) * DELIVERY_GST_RATE)
    total = subtotal + fee + gst_food + gst_delivery
    return Bill(
        lines=lines,
        subtotal=subtotal,
        delivery_fee=fee,
        delivery_fee_rule=DELIVERY_FEE_RULE,
        distance_km=round(straight_km, 2),
        gst_food=gst_food,
        gst_delivery=gst_delivery,
        gst_total=gst_food + gst_delivery,
        total=total,
        not_charged=NOT_CHARGED,
        note="Food + one delivery fee + GST. No platform, packaging, rain, surge or small cart fees.",
    )


def make_line(dish_id: str, name: str, unit_price: int, quantity: int) -> BillLine:
    return BillLine(dish_id=dish_id, name=name, unit_price=unit_price, quantity=quantity,
                    line_total=unit_price * quantity)
