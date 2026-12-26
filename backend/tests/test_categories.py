"""Dish categories (round 2, Batch B): the home carousel and the category page are built from the dataset's dishes.

Owner decision (25 Dec 2026): no new restaurants and no renames; a category shows only when an open, safe-for-this-user
dish exists in the user's city, and is otherwise left out (never greyed, never "None open").
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.categories import CATEGORIES
from app.services.dish_meta import split_name

DATA = Path(__file__).resolve().parents[1] / "data" / "twiggy_genie_v1"
CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]


def test_every_category_is_made_of_dataset_dishes():
    bases = {split_name(d["name"])[0] for d in json.loads((DATA / "dishes.json").read_text(encoding="utf-8"))}
    for c in CATEGORIES:
        assert c.bases, c.id
        assert set(c.bases) <= bases, f"{c.id}: {set(c.bases) - bases} is not a dish in the dataset"
    assert len({c.id for c in CATEGORIES}) == len(CATEGORIES)


@pytest.mark.parametrize("city", CITIES)
@pytest.mark.parametrize("diet,allergens", [("veg", ["peanut"]), ("jain", ["gluten"]), ("nonveg", []), ("eggetarian", ["dairy"])])
def test_listed_categories_all_have_safe_open_dishes(client, new_user, city, diet, allergens):
    _, h = new_user(diet=diet, allergens=allergens, city=city)
    listed = client.get("/api/categories", headers=h).json()
    assert listed, f"no category at all for {diet} {allergens} in {city}"
    for c in listed:
        assert c["restaurant_count"] >= 1 and c["dish_count"] >= 1 and c["bases"], c
        page = client.get(f"/api/categories/{c['id']}", headers=h).json()
        # the page has exactly the places the tile counted, every one open and orderable, every dish safe
        assert len(page["restaurants"]) == c["restaurant_count"], c["id"]
        assert all(r["is_open"] and r["can_order"] and r["city"] == city and r["safe_dish_count"] > 0 for r in page["restaurants"])
        assert page["dishes"] and all(d["safe"] for d in page["dishes"])
        cat = next(x for x in CATEGORIES if x.id == c["id"])
        assert all(d["base_name"] in cat.bases for d in page["dishes"])
        # a card's photo dishes start with the category's own safe dishes (one per matched base), so its photo shows
        # what the tile promised; the restaurant's other safe dishes follow, only to avoid a repeat on screen
        ids = {d["id"] for d in page["dishes"]}
        for r in page["restaurants"]:
            assert set(r["matched_dishes"]) <= set(cat.bases) and r["matched_dishes"]
            lead = r["photo_dishes"][:len(r["matched_dishes"])]
            assert lead and all(p["id"] in ids for p in lead), r["id"]
        # and every extra is safe for this user (checked against the menu's own verdict for the first card)
        first = page["restaurants"][0]
        menu = client.get(f"/api/restaurants/{first['id']}/menu", headers=h).json()
        safe_ids = {d["id"] for cat_ in menu["categories"] for d in cat_["dishes"] if d["safe"]}
        assert all(p["id"] in safe_ids for p in first["photo_dishes"]), first["id"]


def test_missing_dishes_stay_missing(client, new_user):
    """Bengaluru has no Biryani, Healthy or Seafood restaurants (dataset fact; intents expect an honest "not
    available" there): their categories are left out, not shown empty."""
    _, h = new_user(diet="nonveg", city="Bengaluru")
    ids = {c["id"] for c in client.get("/api/categories", headers=h).json()}
    assert {"biryani", "seafood", "healthy", "khichdi", "salads", "thali"}.isdisjoint(ids)
    assert {"dosa", "north-indian", "chinese", "chaat", "desserts"} <= ids
    page = client.get("/api/categories/biryani", headers=h)
    assert page.status_code == 200 and page.json()["restaurants"] == [] and page.json()["dishes"] == []


def test_allergen_and_diet_decide_what_a_tile_may_show(client, new_user):
    _, h = new_user(diet="veg", allergens=["peanut"], city="Bengaluru")
    cats = {c["id"]: c for c in client.get("/api/categories", headers=h).json()}
    assert "Peanut Chikki" not in cats["desserts"]["bases"]          # peanut allergy
    assert "chicken" not in cats and "mutton" not in cats and "rolls" not in cats  # veg: Chicken Kathi Roll is the only roll
    assert all("Chicken" not in b for c in cats.values() for b in c["bases"])


def test_unknown_category_is_404(client, new_user):
    _, h = new_user()
    r = client.get("/api/categories/pizza", headers=h)
    assert r.status_code == 404 and r.json()["error"]["code"] == "CATEGORY_NOT_FOUND"


def test_categories_need_a_signed_in_user(client):
    assert client.get("/api/categories").status_code == 401
    assert client.get("/api/categories/dosa").status_code == 401


def test_frontend_category_list_mirrors_the_backend():
    """The web app prerenders /category/<id> titles from frontend/src/lib/category-photos.json: same ids, labels, order."""
    front = json.loads((Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib" / "category-photos.json").read_text(encoding="utf-8"))
    assert front["categories"] == [{"id": c.id, "label": c.label} for c in CATEGORIES]
    # every category has at least one dish with a tile photo (Veg Manchurian has none, Chinese has others)
    assert all(any(b in front["tile_photos"] for b in c.bases) for c in CATEGORIES)
