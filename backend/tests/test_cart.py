"""Cart guardrails, per-user isolation and the audit log, through the real REST API."""

import pytest

from app.models import AuditEvent
from app.services.catalog import profiles_for, verdict
from app.models import Dish

from .conftest import find_dish


def add(client, h, dish_id, qty=1, **extra):
    return client.post("/api/cart/items", headers=h, json={"dish_id": dish_id, "quantity": qty, **extra})


def test_add_d0001_and_view_cart_with_honest_bill(client, new_user):
    _, h = new_user(diet="veg", city="Bengaluru")
    r = add(client, h, "D0001", 2)
    assert r.status_code == 200, r.text
    cart = r.json()
    assert cart["restaurant_id"] == "R001" and cart["item_count"] == 2
    b = cart["bill"]
    assert b["subtotal"] == 343 * 2
    assert b["total"] == b["subtotal"] + b["delivery_fee"] + b["gst_food"] + b["gst_delivery"]
    assert cart["eta"]["low_min"] < cart["eta"]["high_min"]
    assert cart["cart_hash"] and len(cart["cart_hash"]) == 64
    assert cart["delivery_address"] == "City centre, Bengaluru"
    assert client.get("/api/cart", headers=h).json()["cart_hash"] == cart["cart_hash"]


def test_make_it_two_and_remove(client, new_user):
    _, h = new_user(diet="veg")
    first = add(client, h, "D0001").json()
    two = client.patch("/api/cart/items/D0001", headers=h, json={"quantity": 2}).json()
    assert two["items"][0]["quantity"] == 2 and two["cart_hash"] != first["cart_hash"]  # change => new hash
    empty = client.patch("/api/cart/items/D0001", headers=h, json={"quantity": 0}).json()
    assert empty["items"] == [] and empty["restaurant_id"] is None


def test_allergen_refusal_with_safe_alternatives(client, db, new_user):
    _, h = new_user(diet="veg", allergens=["peanut"], city="Bengaluru")
    bhel = find_dish(db, "Bhel Puri", city="Bengaluru")
    r = add(client, h, bhel.id)
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "ALLERGEN_CONFLICT" and "peanut" in err["message"]
    assert 1 <= len(err["alternatives"]) <= 3
    # every alternative must itself be safe for this user
    me = client.get("/api/me", headers=h).json()
    from app.services.safety import DietProfile, check_dish
    prof = DietProfile(me["diet"], frozenset(me["allergens"]))
    for alt in err["alternatives"]:
        d = db.get(Dish, alt["dish_id"])
        assert check_dish(prof, name=d.name, veg_type=d.veg_type, jain_friendly=d.jain_friendly,
                          allergens=d.allergens).safe
        assert d.restaurant.is_open
    assert client.get("/api/cart", headers=h).json()["items"] == []  # nothing was added


def test_fish_allergy_blocks_fish_fry_that_declares_no_allergens(client, db, new_user):
    fish = find_dish(db, "Fish Fry")
    assert fish.allergens == []  # the data gap
    _, h = new_user(diet="nonveg", allergens=["fish"], city=fish.restaurant.city)
    r = add(client, h, fish.id)
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "ALLERGEN_CONFLICT"
    assert err["details"]["may_contain_from_name"] == ["fish"]
    assert "may contain fish (from dish name" in err["message"]


def test_nuts_blocks_peanut_and_tree_nut_dishes(client, db, new_user):
    _, h = new_user(diet="veg", allergens=["nuts"])
    for base in ("Peanut Chikki", "Quinoa Salad"):
        r = add(client, h, find_dish(db, base).id)
        assert r.status_code == 409 and r.json()["error"]["code"] == "ALLERGEN_CONFLICT", base


def test_diet_refusals(client, db, new_user):
    _, veg = new_user(diet="veg")
    assert add(client, veg, find_dish(db, "Egg Biryani").id).json()["error"]["code"] == "DIET_CONFLICT"
    _, jain = new_user(diet="jain")
    assert add(client, jain, "D0001").json()["error"]["code"] == "DIET_CONFLICT"  # Mysore Masala Dosa: not jain
    assert add(client, jain, find_dish(db, "Idli Sambar", city="Bengaluru").id).status_code == 200
    egg_biryani = find_dish(db, "Egg Biryani")
    _, egg = new_user(diet="eggetarian", city=egg_biryani.restaurant.city)
    assert add(client, egg, egg_biryani.id).status_code == 200
    assert add(client, egg, "D0002", replace_cart=True).json()["error"]["code"] == "DIET_CONFLICT"  # chicken


def test_outside_delivery_area_refused_with_local_alternatives(client, db, new_user):
    """Addendum 4: restaurants deliver only inside the user's city and radius."""
    _, h = new_user(diet="veg", city="Pune")
    r = add(client, h, "D0001")  # a Bengaluru dish
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "OUTSIDE_DELIVERY_AREA" and err["details"]["reason"] == "outside_delivery_area"
    assert 1 <= len(err["alternatives"]) <= 3
    assert all(db.get(Dish, a["dish_id"]).restaurant.city == "Pune" for a in err["alternatives"])
    assert all(a["final_total"] > a["price"] for a in err["alternatives"])


@pytest.mark.parametrize("city", ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"])
def test_every_open_restaurant_in_the_city_delivers(client, db, new_user, city):
    """Day 3 decision 1: the service area covers every restaurant in the city (R118 included);
    distance changes only ETA and fee."""
    from app.models import Restaurant

    _, h = new_user(diet="nonveg", city=city)
    open_ids = [r.id for r in db.query(Restaurant).filter(Restaurant.city == city, Restaurant.is_open.is_(True))]
    assert open_ids
    for rid in open_ids:
        dish = db.query(Dish).filter(Dish.restaurant_id == rid).order_by(Dish.id).first()
        r = add(client, h, dish.id, replace_cart=True)
        assert r.status_code == 200, (rid, r.text)
    if city == "Hyderabad":
        assert "R118" in open_ids


def test_closed_restaurant_refusal(client, db, new_user):
    closed = find_dish(db, "Dabeli", is_open=False)
    _, h = new_user(diet="veg", city=closed.restaurant.city)
    r = add(client, h, closed.id)
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "RESTAURANT_CLOSED" and err["alternatives"]
    assert all(db.get(Dish, a["dish_id"]).restaurant.is_open for a in err["alternatives"])


def test_one_restaurant_per_cart(client, db, new_user):
    _, h = new_user(diet="veg", city="Bengaluru")
    add(client, h, "D0001")
    other = find_dish(db, "Masala Dosa", city="Bengaluru", not_restaurant="R001")
    r = add(client, h, other.id)
    assert r.status_code == 409 and r.json()["error"]["code"] == "DIFFERENT_RESTAURANT"
    replaced = add(client, h, other.id, replace_cart=True).json()
    assert replaced["restaurant_id"] == other.restaurant_id and len(replaced["items"]) == 1


def test_unknown_dish_and_quantity_limits(client, new_user):
    _, h = new_user()
    assert add(client, h, "D9999").status_code == 404
    assert add(client, h, "D0001", 0).status_code == 422
    assert add(client, h, "D0001", 21).status_code == 422
    assert add(client, h, "D0001", 15).status_code == 200
    assert add(client, h, "D0001", 6).json()["error"]["code"] == "INVALID_QUANTITY"  # 21 in total


def test_per_user_isolation(client, new_user):
    _, a = new_user(diet="veg")
    _, b = new_user(diet="veg")
    add(client, a, "D0001", 3)
    assert client.get("/api/cart", headers=b).json()["items"] == []        # B never sees A's cart
    r = client.patch("/api/cart/items/D0001", headers=b, json={"quantity": 1})
    assert r.status_code == 404                                            # B cannot touch A's item
    assert client.get("/api/cart", headers=a).json()["items"][0]["quantity"] == 3
    b_tools = {e["tool"] for e in client.get("/api/me/audit", headers=b).json()}
    assert "add_to_cart" not in b_tools                                     # nor A's audit log


def test_profile_change_rechecks_cart(client, new_user):
    _, h = new_user(diet="nonveg")
    add(client, h, "D0003")  # Rava Upma: gluten + tree_nut
    client.patch("/api/me", headers=h, json={"allergens": ["tree_nut"]})
    cart = client.get("/api/cart", headers=h).json()
    assert cart["items"][0]["still_safe"] is False and cart["warnings"]


def test_spend_check_flags_high_value(client, new_user):
    _, h = new_user(diet="veg", city="Bengaluru", budget=400)
    cart = add(client, h, "D0001", 10).json()  # 3430 food, far above 2000 and the 400 budget
    sc = cart["spend_check"]
    assert sc["needs_reconfirmation"] is True
    assert any("2000" in r for r in sc["reasons"]) and any("budget" in r for r in sc["reasons"])


def test_audit_records_ok_and_blocked(client, db, new_user):
    _, h = new_user(diet="veg", allergens=["peanut"])
    add(client, h, "D0001")
    add(client, h, find_dish(db, "Bhel Puri").id)
    events = client.get("/api/me/audit", headers=h).json()
    tools = [(e["tool"], e["outcome"]) for e in events]
    assert ("add_to_cart", "ok") in tools and ("add_to_cart", "blocked") in tools
    blocked = next(e for e in events if e["outcome"] == "blocked")
    assert blocked["blocked_reason"].startswith("ALLERGEN_CONFLICT") and blocked["actor"] == "web"
    assert ("eval_token_created", "ok") in tools
    # every audit row belongs to exactly this user
    me_id = client.get("/api/me", headers=h).json()["id"]
    assert {e.user_id for e in db.query(AuditEvent).filter(AuditEvent.id.in_([e["id"] for e in events]))} == {me_id}


def test_service_layer_directly_with_mcp_actor(ctx_for):
    """The same guardrail fires when called as the MCP surface would call it (no HTTP)."""
    import pytest
    from app.schemas import AddToCartIn
    from app.services import cart
    from app.services.errors import Refusal

    ctx = ctx_for(actor="mcp", diet="veg")
    with pytest.raises(Refusal) as e:
        cart.add_to_cart(ctx, AddToCartIn(dish_id="D0002"))  # Chettinad Chicken
    assert e.value.code == "DIET_CONFLICT"
    ev = ctx.db.query(AuditEvent).filter_by(user_id=ctx.user.id, tool="add_to_cart").one()
    assert ev.actor == "mcp" and ev.outcome == "blocked"
    assert verdict(profiles_for(ctx), ctx.db.get(Dish, "D0001")).safe
