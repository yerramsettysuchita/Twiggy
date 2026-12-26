"""Order invoice as a one-page PDF with the GST breakup (Addendum 8). No PDF library: a PDF is plain text objects
plus a byte-offset table (xref), and one page of Helvetica text needs only a few of them, so this stays readable.

GST shown the Indian way, split into CGST and SGST halves: food 5 % (2.5 + 2.5), delivery 18 % (9 + 9). The
amounts are the order's stored bill (what the user confirmed), never recomputed. It is labelled a receipt, not a
tax invoice: Twiggy has no GST registration, so no GSTIN is printed or invented.
"""

from __future__ import annotations

from ..models import Order, Restaurant


def _esc(text: str) -> str:
    """PDF string literal: escape the three special characters; keep to Latin-1 for the built-in Helvetica."""
    text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return text.encode("latin-1", "replace").decode("latin-1")


def _rs(value: float) -> str:
    return f"Rs {value:,.2f}"


def lines_for(order: Order, restaurant: Restaurant) -> list[tuple[str, str, bool]]:
    """(left text, right text, bold) rows, top to bottom; kept separate from the PDF bytes so a test can read it."""
    pay = "Paid online (Razorpay)" if order.payment_method == "online" else "Pay on delivery"
    rows = [
        ("Twiggy - ORDER RECEIPT (not a tax invoice)", "", True),
        (f"Order {order.id}", order.placed_at.strftime("%d %b %Y, %H:%M UTC"), False),
        (f"From {restaurant.name}, {restaurant.city}", "", False),
        (f"Deliver to {order.delivery_address}"[:95], "", False),
        ("", "", False),
    ]
    for it in order.items:
        rows.append((f"{it.quantity} x {it.name}"[:70], _rs(it.line_total), False))
    rows += [
        ("", "", False),
        ("Food subtotal", _rs(order.subtotal), False),
        ("Delivery fee (distance based)", _rs(order.delivery_fee), False),
        ("CGST on food 2.5%", _rs(order.gst_food / 2), False),
        ("SGST on food 2.5%", _rs(order.gst_food / 2), False),
        ("CGST on delivery 9%", _rs(order.gst_delivery / 2), False),
        ("SGST on delivery 9%", _rs(order.gst_delivery / 2), False),
        ("Total GST", _rs(order.gst_food + order.gst_delivery), False),
        ("Total", _rs(order.total), True),
        ("", "", False),
        ("Not charged: platform fee, packaging fee, rain fee, surge fee, small cart fee.", "", False),
        (f"Payment: {pay}", "", False),
    ]
    if order.tip_amount:
        rows.append((f"Rider tip (separate, 100% to the rider): {_rs(order.tip_amount)}", "", False))
    if order.cancelled_at:
        rows.append((f"Cancelled; refund {_rs(order.refund_amount or 0)}: {order.refund_status or ''}", "", True))
    rows.append(("Twiggy has no GST registration, so no GSTIN; GST rates as applied to food delivery in India.",
                 "", False))
    return rows


def render(order: Order, restaurant: Restaurant) -> bytes:
    ops, y = [], 800
    for left, right, bold in lines_for(order, restaurant):
        font, size = ("F2", 13) if bold else ("F1", 10)
        if left:
            ops.append(f"BT /{font} {size} Tf 50 {y} Td ({_esc(left)}) Tj ET")
        if right:  # right column; Helvetica digits are about 0.55 em wide
            x = 545 - int(len(right) * size * 0.55)
            ops.append(f"BT /{font} {size} Tf {x} {y} Td ({_esc(right)}) Tj ET")
        y -= 20 if bold else 16
    stream = "\n".join(ops).encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)
