"""Property tests for the confirmation gate (Hypothesis generates the carts and the changes).

Example tests show one cart. These state rules for EVERY cart Hypothesis can build from R001's 25 dishes:
1. Any real change after preview (add a dish, change a quantity, remove a line) kills the old id; no order is made.
2. A killed id stays dead even when the cart is changed back to exactly what was previewed.
3. Placing the same id twice returns the same order (idempotent replay), never a second order.
4. Another user's id never works for you, and stealing it does not spend it.
5. Any made-up id is refused.
6. The previewed total is the honest bill: food + delivery + GST, nothing else.

derandomize=True makes the generated examples the same on every run, so CI cannot pass one day and fail the next.
acknowledge_high_value is always sent, so a refusal can only come from the confirmation itself."""

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

DISHES = [f"D{n:04d}" for n in range(1, 26)]  # R001, Bengaluru, all open; prices 228-343
PROPS = settings(max_examples=20, deadline=None, derandomize=True,
                 suppress_health_check=[HealthCheck.function_scoped_fixture])

# A cart: 1-2 distinct dishes, quantity 1-2 each (keeps every total under Rs 2000, so no re-ask is involved).
carts = st.lists(st.tuples(st.sampled_from(DISHES), st.integers(1, 2)), min_size=1, max_size=2,
                 unique_by=lambda t: t[0])
changes = st.sampled_from(["add_dish", "change_qty", "remove_line"])


def _user(new_user):
    return new_user(diet="nonveg", city="Bengaluru", budget=5000)[1]


def _fill(client, h, cart):
    for i, (dish, qty) in enumerate(cart):
        r = client.post("/api/cart/items", headers=h, json={"dish_id": dish, "quantity": qty, "replace_cart": i == 0})
        assert r.status_code == 200, r.text


def _preview(client, h):
    r = client.post("/api/orders/preview", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _place(client, h, cid):
    return client.post("/api/orders", headers=h, json={"confirmation_id": cid, "acknowledge_high_value": True})


def _orders(client, h):
    return len(client.get("/api/orders", headers=h, params={"include_incognito": True}).json())


def _change(client, h, cart, how):
    """Apply one real change: the cart afterwards is different from the previewed one."""
    in_cart = {d for d, _ in cart}
    if how == "add_dish":
        extra = next(d for d in DISHES if d not in in_cart)
        r = client.post("/api/cart/items", headers=h, json={"dish_id": extra, "quantity": 1})
    elif how == "change_qty" or len(cart) == 1:  # removing the only line would just empty the cart
        dish, qty = cart[0]
        r = client.patch(f"/api/cart/items/{dish}", headers=h, json={"quantity": qty % 2 + 1})  # 1<->2, never equal
    else:
        r = client.patch(f"/api/cart/items/{cart[-1][0]}", headers=h, json={"quantity": 0})
    assert r.status_code == 200, r.text


@PROPS
@given(cart=carts, how=changes)
def test_any_change_after_preview_kills_the_id_and_it_stays_dead(client, new_user, cart, how):
    h = _user(new_user)
    _fill(client, h, cart)
    cid = _preview(client, h)["confirmation_id"]
    _change(client, h, cart, how)
    r = _place(client, h, cid)
    assert r.status_code != 200 and r.json()["error"]["code"] in {"CART_CHANGED", "PRICE_CHANGED"}, r.text
    assert _orders(client, h) == 0
    # change it back to exactly the previewed cart: the refused id must not come back to life
    _fill(client, h, cart)
    r = _place(client, h, cid)
    assert r.status_code != 200 and r.json()["error"]["code"] == "CONFIRMATION_EXPIRED", r.text
    assert _orders(client, h) == 0
    # a fresh preview of the same cart works (the gate refused the id, not the cart)
    assert _place(client, h, _preview(client, h)["confirmation_id"]).status_code == 200
    assert _orders(client, h) == 1


@PROPS
@given(cart=carts)
def test_same_id_twice_is_one_order(client, new_user, cart):
    h = _user(new_user)
    _fill(client, h, cart)
    cid = _preview(client, h)["confirmation_id"]
    first, again = _place(client, h, cid), _place(client, h, cid)
    assert first.status_code == again.status_code == 200
    assert first.json()["order_id"] == again.json()["order_id"] and again.json()["idempotent_replay"] is True
    assert _orders(client, h) == 1


@PROPS
@given(cart=carts)
def test_another_users_id_never_works_and_is_not_spent(client, new_user, cart):
    a, b = _user(new_user), _user(new_user)
    _fill(client, a, cart)
    _fill(client, b, cart)  # same items in B's cart: the id is still bound to A
    cid = _preview(client, a)["confirmation_id"]
    r = _place(client, b, cid)
    assert r.status_code != 200 and r.json()["error"]["code"] == "CONFIRMATION_INVALID"
    assert _orders(client, b) == 0
    assert _place(client, a, cid).status_code == 200  # the owner can still use it


@PROPS
@given(cid=st.text(min_size=1, max_size=48))
def test_made_up_ids_are_refused(client, new_user, cid):
    h = _user(new_user)
    _fill(client, h, [("D0001", 1)])
    _preview(client, h)
    r = _place(client, h, cid)
    assert r.status_code != 200
    assert _orders(client, h) == 0


@PROPS
@given(cart=carts)
def test_preview_total_is_the_honest_bill(client, new_user, cart):
    h = _user(new_user)
    _fill(client, h, cart)
    p = _preview(client, h)
    b = p["bill"]
    assert b["subtotal"] == sum(line["unit_price"] * line["quantity"] for line in b["lines"])
    assert b["total"] == b["subtotal"] + b["delivery_fee"] + b["gst_food"] + b["gst_delivery"]
    assert p["items"] == b["lines"]  # the lines shown are the lines billed
