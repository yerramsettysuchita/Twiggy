"""Explain my bill: one plain-language line per charge, in English or Hinglish.

Works on a placed order, a preview (confirmation id) or the current cart. Read-only:
it explains numbers the billing module already computed, it never recomputes them.
"""

from __future__ import annotations

from typing import Literal

from ..models import Confirmation, Order
from ..schemas import Bill, BillExplanation, BillExplanationLine
from . import audit, benchmark
from .billing import FEE_BASE, FEE_MAX, FEE_MIN, FEE_PER_ROAD_KM
from .cart import _cart, build_cart_out
from .context import Ctx
from .errors import InvalidInput, NotFound
from .geo import ROAD_FACTOR

Lang = Literal["en", "hinglish"]


def _lines(bill: Bill, lang: Lang) -> tuple[list[BillExplanationLine], str]:
    road = round(bill.distance_km * ROAD_FACTOR, 1)
    out: list[BillExplanationLine] = []
    for line in bill.lines:
        if lang == "hinglish":
            text = f"{line.quantity} x Rs {line.unit_price} = Rs {line.line_total}. Restaurant ka menu price, koi markup nahi."
        else:
            text = f"{line.quantity} x Rs {line.unit_price} = Rs {line.line_total}, the restaurant's menu price with no markup."
        out.append(BillExplanationLine(label=line.name, amount=line.line_total, explanation=text))
    clamp = ""
    raw = FEE_BASE + FEE_PER_ROAD_KM * road
    if bill.delivery_fee == FEE_MIN and raw < FEE_MIN:
        clamp = f" (minimum Rs {FEE_MIN})" if lang == "en" else f" (kam se kam Rs {FEE_MIN})"
    elif bill.delivery_fee == FEE_MAX and raw > FEE_MAX:
        clamp = f" (capped at Rs {FEE_MAX})" if lang == "en" else f" (zyada se zyada Rs {FEE_MAX})"
    if lang == "hinglish":
        out += [
            BillExplanationLine(label="Delivery fee", amount=bill.delivery_fee, explanation=(
                f"Rs {FEE_BASE} base + Rs {FEE_PER_ROAD_KM} har km. Road se lagbhag {road} km{clamp}. "
                "Baarish ho ya rush, ye fee nahi badhti.")),
            BillExplanationLine(label="GST on food", amount=bill.gst_food, explanation=(
                f"Khane par 5% GST (Rs {bill.subtotal} ka 5%). Ye sarkar ka tax hai, Twiggy ka nahi.")),
            BillExplanationLine(label="GST on delivery", amount=bill.gst_delivery, explanation=(
                f"Delivery fee par 18% GST (Rs {bill.delivery_fee} ka 18%).")),
        ]
        summary = (f"Total Rs {bill.total}. Bas khana, ek delivery fee aur GST. Koi platform fee, packaging fee, "
                   "rain fee, surge fee ya small cart fee nahi.")
    else:
        out += [
            BillExplanationLine(label="Delivery fee", amount=bill.delivery_fee, explanation=(
                f"Rs {FEE_BASE} base + Rs {FEE_PER_ROAD_KM} per km, about {road} km by road{clamp}. "
                "It never goes up for rain or rush hour.")),
            BillExplanationLine(label="GST on food", amount=bill.gst_food, explanation=(
                f"5% GST on food (5% of Rs {bill.subtotal}). This is government tax, not a Twiggy charge.")),
            BillExplanationLine(label="GST on delivery", amount=bill.gst_delivery, explanation=(
                f"18% GST on the delivery fee (18% of Rs {bill.delivery_fee}).")),
        ]
        summary = (f"Total Rs {bill.total}: food, one delivery fee and GST. No platform fee, packaging fee, "
                   "rain fee, surge fee or small cart fee.")
    return out, summary


def explain_bill(ctx: Ctx, *, order_id: str | None = None, confirmation_id: str | None = None,
                 language: Lang = "en") -> BillExplanation:
    from .orders import order_bill  # local import: orders imports cart, avoid a cycle at import time

    if order_id:
        order = ctx.db.get(Order, order_id.strip().upper())
        if order is None or order.user_id != ctx.user.id:
            raise NotFound("ORDER_NOT_FOUND", f"No order {order_id} on your account.")
        bill = order_bill(order)
    elif confirmation_id:
        conf = ctx.db.get(Confirmation, confirmation_id.strip())
        if conf is None or conf.user_id != ctx.user.id:
            raise NotFound("CONFIRMATION_INVALID", "No preview with this confirmation id on your account.")
        bill = Bill(**conf.bill)
    else:
        cart = build_cart_out(ctx, _cart(ctx))
        if cart.bill is None:
            raise InvalidInput("CART_EMPTY", "Nothing to explain: the cart is empty.")
        bill = cart.bill
    lines, summary = _lines(bill, language)
    audit.record(ctx, "explain_bill", {"order_id": order_id, "confirmation_id": confirmation_id, "language": language})
    ctx.db.commit()
    return BillExplanation(language=language, lines=lines, total=bill.total, summary=summary,
                           market_comparison=benchmark.market_line(language))
