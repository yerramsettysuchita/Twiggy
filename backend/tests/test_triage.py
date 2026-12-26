"""Feedback triage (services/triage.py): English and Hinglish words, allergy concerns first, refund rules in code."""

from types import SimpleNamespace

import pytest

from app.services import triage


def _order(*items, total=500, fee=30, food=None, rider=None, comment=None):
    lines = [SimpleNamespace(name=n, unit_price=p, quantity=q) for n, p, q in items]
    return SimpleNamespace(items=lines, total=total, delivery_fee=fee, food_rating=food, rider_rating=rider,
                           rating_comment=comment)


@pytest.mark.parametrize("text,cat", [
    ("I got a rash after eating this", "allergy_concern"),
    ("there were peanuts in it, my throat is swelling", "allergy_concern"),
    ("khana khane ke baad khujli ho rahi hai", "allergy_concern"),
    ("the raita was missing", "missing_item"),
    ("dal nahi mila bag mein", "missing_item"),
    ("this is not what I ordered", "wrong_item"),
    ("galat order aaya", "wrong_item"),
    ("food was cold", "cold"),
    ("khana thanda tha", "cold"),
    ("came an hour late", "late"),
    ("bahut der se aaya", "late"),
])
def test_words_pick_the_category(text, cat):
    assert triage.classify(text)[0] == cat


def test_allergy_beats_the_ticked_box_and_every_other_word():
    o = _order(("Paneer Tikka", 250, 2), total=560)
    tr = triage.triage(o, "it was late and cold and I got hives", chosen="late")
    assert tr.category == "allergy_concern" and tr.priority == 1
    assert tr.refund_inr == 560 and "whole order" in tr.rule
    assert triage.status(tr) == "allergy_flagged"
    assert "medical help" in triage.message(tr)


def test_missing_item_refunds_the_named_line():
    o = _order(("Masala Dosa (Regular)", 120, 2), ("Filter Coffee", 60, 1))
    tr = triage.triage(o, "the coffee never came", chosen="missing_item")
    assert tr.category == "missing_item" and tr.refund_inr == 60
    unknown = triage.triage(o, "something was missing", chosen="missing_item")
    assert unknown.refund_inr is None and "names" in unknown.rule  # two dishes, none named: nothing owed yet


def test_late_and_cold_owe_the_delivery_fee_only():
    o = _order(("Idli Sambar", 90, 1), fee=33)
    assert triage.triage(o, "arrived cold").refund_inr == 33
    assert triage.triage(o, "", chosen="late").refund_inr == 33


def test_quality_without_words_owes_nothing_automatic():
    tr = triage.triage(_order(("Idli Sambar", 90, 1)), "not great", chosen="quality")
    assert tr.category == "quality" and tr.refund_inr is None and triage.status(tr) == "received"


def test_dish_names_are_not_complaints():
    o = _order(("Cold Coffee (Large)", 150, 1))
    assert triage.triage(o, "the cold coffee was lovely").category == "unclear"


def test_rating_comments_are_triaged_only_when_low_or_an_allergy():
    happy = _order(("Idli Sambar", 90, 1), food=5, rider=5, comment="a bit cold but tasty")
    assert triage.rating_triage(happy) is None
    unhappy = _order(("Idli Sambar", 90, 1), food=2, rider=4, comment="food was cold")
    assert triage.rating_triage(unhappy).category == "cold"
    allergy = _order(("Idli Sambar", 90, 1), food=5, rider=5, comment="lovely but I had a reaction")
    assert triage.rating_triage(allergy).category == "allergy_concern"


def test_replies_promise_no_support_desk():
    o = _order(("Idli Sambar", 90, 1))
    for text in ("rash", "missing", "wrong", "cold", "late", "meh"):
        msg = triage.message(triage.triage(o, text)).lower()
        assert "support" not in msg and "call you" not in msg and "follows up" not in msg
        assert "activity log" in msg


def test_order_view_lists_triage_allergy_first(client, new_user):
    _, h = new_user(diet="veg", city="Bengaluru", budget=5000)
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1})
    cid = client.post("/api/orders/preview", headers=h).json()["confirmation_id"]
    oid = client.post("/api/orders", headers=h, json={"confirmation_id": cid}).json()["order_id"]
    client.post(f"/api/orders/{oid}/issues", headers=h, json={"type": "late", "note": "came very late"})
    r = client.post(f"/api/orders/{oid}/issues", headers=h, json={"type": "quality", "note": "my lips are swelling"})
    assert r.json()["status"] == "allergy_flagged"
    view = client.get(f"/api/orders/{oid}", headers=h).json()
    cats = [t["category"] for t in view["feedback_triage"]]
    assert cats == ["allergy_concern", "late"]
