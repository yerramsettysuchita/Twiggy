"""The personal photo rule (owner, 25 Dec 2026): a card never shows a photo of a dish that is unsafe for the
current user's diet or allergens, whether the restaurant is open or closed.

The web app may show a dish photo only for a dish in a card's `photo_dishes` or `dish_options` (REST search), so
those lists must contain only dishes the commerce service's own verdict calls safe for this user. A restaurant with
nothing safe has an empty `photo_dishes` (the app then shows a neutral cuisine photo, checked by
scripts/check_photos.py rule 7), and the plain listing shows it last. MCP's search output stays as it was.
"""

from __future__ import annotations

import pytest

from app.models import Dish
from app.schemas import RestaurantCardView, SearchOut, SearchView
from app.services.safety import DietProfile, check_dish, normalize_allergens

CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
PROFILES = [
    ("veg", []), ("veg", ["peanut"]), ("veg", ["dairy", "gluten"]),
    ("eggetarian", []), ("eggetarian", ["egg"]), ("eggetarian", ["gluten", "soy"]),
    ("jain", ["dairy"]), ("nonveg", ["fish", "shellfish"]), ("nonveg", ["nuts"]),
]


def _safe(db, dish_id: str, diet: str, allergens: list[str]) -> bool:
    d = db.get(Dish, dish_id)
    prof = DietProfile(diet, frozenset(normalize_allergens(allergens)))
    return check_dish(prof, name=d.name, veg_type=d.veg_type, jain_friendly=d.jain_friendly,
                      allergens=d.allergens or []).safe


@pytest.mark.parametrize("diet,allergens", PROFILES, ids=[f"{d}-{'+'.join(a) or 'none'}" for d, a in PROFILES])
def test_card_photo_dishes_are_safe_open_or_closed(client, db, new_user, diet, allergens):
    checked = closed_with_photos = 0
    for city in CITIES:
        _, h = new_user(diet=diet, allergens=allergens, city=city)
        res = client.get("/api/restaurants", headers=h)
        assert res.status_code == 200, res.text
        for c in res.json()["restaurants"]:
            ids = [d["id"] for d in c["photo_dishes"]] + [d["id"] for d in c["dish_options"]]
            for dish_id in ids:
                assert dish_id.startswith("D") and db.get(Dish, dish_id).restaurant_id == c["id"]
                assert _safe(db, dish_id, diet, allergens), f"{diet}{allergens} {city} {c['id']}: {dish_id} is unsafe"
                checked += 1
            if c["lead_dish_id"]:
                assert c["lead_dish_id"] in ids
            # empty exactly when nothing here is safe: then no dish photo at all, only the neutral cuisine photo
            assert (c["photo_dishes"] == []) == (c["safe_dish_count"] == 0), c["id"]
            bases = [db.get(Dish, d["id"]).base_name for d in c["photo_dishes"]]
            assert len(bases) == len(set(bases)), "one photo dish per base dish"
            if not c["is_open"] and c["photo_dishes"]:
                closed_with_photos += 1
    assert checked > 100
    if diet != "jain":  # closed restaurants get safe photo dishes too (they have no dish_options)
        assert closed_with_photos > 0


def test_mode_searches_carry_safe_photo_dishes(client, db, new_user):
    _, h = new_user(diet="veg", allergens=["peanut", "dairy"], city="Mumbai")
    for mode in ("best_value", "fastest", "protein_forward"):
        res = client.post("/api/restaurants/search", headers=h, json={"mode": mode, "limit": 20})
        assert res.status_code == 200, res.text
        for c in res.json()["restaurants"]:
            for d in c["photo_dishes"]:
                assert _safe(db, d["id"], "veg", ["peanut", "dairy"])


def test_restaurants_with_nothing_safe_are_listed_last_with_no_photo_dish(client, new_user):
    _, h = new_user(diet="jain", allergens=["dairy", "peanut"], city="Bengaluru")
    body = client.get("/api/restaurants", headers=h).json()
    cards = body["restaurants"]
    assert body["count"] == len(cards) == 20  # every Bengaluru restaurant, honestly counted
    zero = [i for i, c in enumerate(cards) if c["safe_dish_count"] == 0]
    assert zero and zero == list(range(len(cards) - len(zero), len(cards))), "nothing-safe restaurants come last"
    for i in zero:
        assert cards[i]["photo_dishes"] == [] and cards[i]["dish_options"] == [] and not cards[i]["lead_dish_id"]


def test_filtered_search_does_not_add_nothing_safe_restaurants(client, new_user):
    _, h = new_user(diet="jain", allergens=["dairy", "peanut"], city="Bengaluru")
    cards = client.get("/api/restaurants", headers=h, params={"max_total": 300}).json()["restaurants"]
    assert cards and all(c["safe_dish_count"] > 0 for c in cards)


def test_mcp_search_output_is_unchanged():
    """photo_dishes is a web-app field: the MCP tool still returns SearchOut / RestaurantCard."""
    assert "photo_dishes" not in SearchOut.model_fields["restaurants"].annotation.__args__[0].model_fields
    assert "photo_dishes" in RestaurantCardView.model_fields
    assert SearchView.model_fields["restaurants"].annotation.__args__[0] is RestaurantCardView
