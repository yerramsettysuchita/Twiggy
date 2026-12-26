"""D1 mood to meal: 3 safe picks per mood, from existing discovery modes; honest when fewer exist."""
import pytest

from app.models import Dish, Restaurant
from app.services.mood import MOODS

STRICT = ["dairy", "gluten", "peanut", "tree_nut", "soy", "egg", "shellfish", "fish"]


def test_moods_list_is_public_and_names_existing_modes(client):
    r = client.get("/api/mood")
    assert r.status_code == 200
    assert {m["id"] for m in r.json()} == set(MOODS)
    assert client.get("/api/mood/comfort").status_code == 401  # the picks are personal: they need a token


@pytest.mark.parametrize("mood", sorted(MOODS))
def test_every_mood_gives_safe_open_picks_from_different_restaurants(client, new_user, db, mood):
    _, h = new_user(diet="veg", allergens=["peanut", "dairy"], city="Bengaluru")
    out = client.get(f"/api/mood/{mood}", headers=h).json()
    assert out["mode"] == MOODS[mood][1] and len(out["picks"]) <= 3
    assert len({p["restaurant_id"] for p in out["picks"]}) == len(out["picks"])
    for p in out["picks"]:
        d, r = db.get(Dish, p["dish_id"]), db.get(Restaurant, p["restaurant_id"])
        assert r.is_open and r.city == "Bengaluru" and d.restaurant_id == r.id
        assert d.veg_type == "veg" and not ({"peanut", "dairy"} & set(d.allergens or []))
        assert p["reasons"] and p["reasons"][0] == MOODS[mood][2]
    if len(out["picks"]) < 3:
        assert "nothing was relaxed" in out["note"]


def test_pick_total_is_the_real_bill(client, new_user):
    _, h = new_user(diet="nonveg", city="Mumbai")
    pick = client.get("/api/mood/hurry", headers=h).json()["picks"][0]
    client.post("/api/cart/items", headers=h, json={"dish_id": pick["dish_id"], "quantity": 1})
    preview = client.post("/api/orders/preview", headers=h).json()
    assert preview["bill"]["total"] == pick["total_if_ordered_alone"]


def test_strict_profile_never_gets_an_unsafe_pick(client, new_user, db):
    _, h = new_user(diet="jain", allergens=STRICT, city="Pune")
    for mood in MOODS:
        out = client.get(f"/api/mood/{mood}", headers=h).json()
        for p in out["picks"]:
            d = db.get(Dish, p["dish_id"])
            assert d.jain_friendly and not (set(STRICT) & set(d.allergens or []))
            name = d.name.lower()
            assert not any(w in name for w in ("paneer", "cheese", "ghee", "egg", "fish", "prawn", "butter"))
        assert len(out["picks"]) == 3 or "nothing was relaxed" in out["note"]


def test_unknown_mood_is_refused_clearly(client, new_user):
    _, h = new_user()
    r = client.get("/api/mood/grumpy", headers=h)
    assert r.status_code in (400, 422) and "comfort" in r.text


def test_late_night_is_honest_where_nothing_is_open_late(client, new_user):
    _, h = new_user(diet="veg", city="Bengaluru")  # the dataset's late-night kitchens are in Hyderabad, Mumbai, Chennai
    out = client.get("/api/mood/late", headers=h).json()
    assert out["picks"] == [] and "open past midnight" in out["note"] and "nothing was relaxed" in out["note"]
    _, h = new_user(diet="veg", city="Mumbai")
    assert client.get("/api/mood/late", headers=h).json()["picks"]


def test_late_night_with_nothing_open_lists_the_3_that_open_earliest(client, new_user, db):
    _, h = new_user(diet="veg", allergens=["peanut", "dairy"], city="Bengaluru")
    out = client.get("/api/mood/late", headers=h).json()
    opens = out["opens_earliest"]
    assert out["picks"] == [] and len(opens) == 3 and "open earliest" in out["note"]
    assert len({o["restaurant_id"] for o in opens}) == 3
    for o in opens:
        r = db.get(Restaurant, o["restaurant_id"])
        assert r.city == "Bengaluru" and r.is_open and o["open_hours"] == r.open_hours
        assert o["opens_at"] == r.open_hours.split("-")[0]
        d = next(d for d in r.dishes if d.name == o["dish_name"])
        assert d.veg_type == "veg" and not ({"peanut", "dairy"} & set(d.allergens or []))
    # earliest first: no restaurant in the city opens before the ones listed
    earliest = min(r.open_hours.split("-")[0] for r in db.query(Restaurant).filter_by(city="Bengaluru", is_open=True))
    assert all(o["opens_at"] == earliest for o in opens)


def test_picks_elsewhere_never_carry_the_fallback(client, new_user):
    _, h = new_user(diet="veg", city="Mumbai")
    out = client.get("/api/mood/late", headers=h).json()
    assert out["picks"] and out["opens_earliest"] == []
    assert client.get("/api/mood/comfort", headers=h).json()["opens_earliest"] == []

