"""Photo relevance guard (scripts/check_photos.py): the shipped photos pass, and each kind of mistake is caught.

Offline: reads the dataset, frontend/src/lib/photos.json and images/photo_review.json; calls nothing.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import check_photos as cp  # noqa: E402
import restaurant_covers as rc  # noqa: E402


@pytest.fixture(scope="module")
def data():
    restaurants, dishes = rc.load()
    photos = json.loads(rc.PHOTOS.read_text(encoding="utf-8"))
    review = json.loads(cp.REVIEW.read_text(encoding="utf-8"))
    return restaurants, dishes, photos, review


def run(data, photos=None, review=None, dishes=None):
    restaurants, d, p, r = data
    return cp.check(photos or p, review or r, restaurants, dishes or d)


def first(restaurants, sigs, cuisine=None, base=None):
    return next(r for r in restaurants if (cuisine is None or r["cuisine"] == cuisine)
                and (base is None or sigs[r["id"]][0] == base))


def test_shipped_photos_pass(data):
    assert run(data) == []


def test_signature_follows_the_menu_not_the_name(data):
    restaurants, _, photos, _ = data
    names = {r["id"]: r["name"] for r in restaurants}
    sig = photos["signatures"]
    assert names["R002"].startswith("Dosa") and "Dosa" in sig["R002"][0]       # name food on the menu: used
    assert names["R031"].startswith("Biryani") and sig["R031"][0] == "Fruit Custard"  # Desserts menu: no biryani
    assert "mismatch" in sig["R031"][1]


def test_cover_of_another_dish_fails(data):
    restaurants, _, photos, _ = data
    p = copy.deepcopy(photos)
    r = first(restaurants, p["signatures"], cuisine="Seafood")
    p["restaurants"][r["id"]][0] = "dish/idli-sambar:0"
    assert any(r["id"] in m and "not its signature" in m for m in run(data, photos=p))


def test_dessert_cover_on_non_dessert_restaurant_fails(data):
    restaurants, _, photos, _ = data
    p = copy.deepcopy(photos)
    r = first(restaurants, p["signatures"], cuisine="Biryani")
    p["signatures"][r["id"]][0] = "Gulab Jamun"  # pretend a wrong signature slipped through
    p["restaurants"][r["id"]][0] = "dish/gulab-jamun:0"
    problems = run(data, photos=p)
    assert any("dessert photo on a Biryani restaurant" in m for m in problems)
    assert any("not on its menu" in m for m in problems)


def test_veg_dish_with_meat_photo_fails(data):
    _, dishes, photos, _ = data
    p = copy.deepcopy(photos)
    veg = next(d for d in dishes if rc.base_of(d["name"]) == "Paneer Biryani")
    p["dishes"][veg["id"]] = "dish/mutton-biryani:0"
    problems = run(data, photos=p)
    assert any(veg["id"] in m and "shows nonveg" in m for m in problems)


def test_dessert_photo_on_a_main_dish_fails(data):
    _, dishes, photos, _ = data
    p = copy.deepcopy(photos)
    dal = next(d for d in dishes if rc.base_of(d["name"]) == "Dal Makhani")
    p["dishes"][dal["id"]] = "dish/rasmalai:0"
    assert any(dal["id"] in m and "dessert photo" in m for m in run(data, photos=p))


def test_veg_only_restaurant_with_non_veg_cover_fails(data):
    restaurants, dishes, photos, _ = data
    r = first(restaurants, photos["signatures"], base="Crab Masala")
    veg_menu = [dict(d, veg_type="veg") if d["restaurant_id"] == r["id"] else d for d in dishes]
    assert any(r["id"] in m and "vegetarian-only" in m for m in run(data, dishes=veg_menu))


def test_unreviewed_photo_fails(data):
    _, _, photos, review = data
    rv = copy.deepcopy(review)
    key = next(k for k in rv["photos"] if k.startswith("dish/"))
    del rv["photos"][key]
    assert any("not in images/photo_review.json" in m for m in run(data, review=rv))


def test_repeated_city_cover_fails_when_avoidable(data):
    restaurants, _, photos, _ = data
    p = copy.deepcopy(photos)
    by_city = {}
    for r in restaurants:  # two restaurants in one city with the same signature dish that has 2+ photos
        g = f"dish/{rc.slug(p['signatures'][r['id']][0])}"
        if sum(1 for s in p["groups"][g] if s[0]) >= 2:
            by_city.setdefault((r["city"], g), []).append(r["id"])
    (city, g), ids = next((k, v) for k, v in by_city.items() if len(v) >= 2)
    live = next(i for i, s in enumerate(p["groups"][g]) if s[0])
    for rid in ids:
        p["restaurants"][rid][0] = f"{g}:{live}"
    assert any(city in m and g in m for m in run(data, photos=p))


def test_every_cover_is_unique_per_city_when_possible(data):
    restaurants, _, photos, _ = data
    seen = {}
    for r in restaurants:
        slot = photos["restaurants"][r["id"]][0]
        g = slot.rsplit(":", 1)[0]
        seen.setdefault((r["city"], g), []).append(slot)
    for (city, g), slots in seen.items():
        live = sum(1 for s in photos["groups"][g] if s[0])
        assert len(set(slots)) == min(len(slots), max(live, 1)), (city, g, slots)


def test_cuisine_circle_with_meat_fails_when_a_veg_photo_exists(data):
    _, _, photos, _ = data
    p = copy.deepcopy(photos)
    p["cuisine_circles"]["cuisine/north-indian"] = "cuisine/north-indian:0"  # chicken curry
    assert any("cuisine/north-indian" in m and "neutral photo shows" in m for m in run(data, photos=p))


# ---- the personal photo rule (owner, 25 Dec 2026): never a photo of food unsafe for the user ----

def test_every_cuisine_has_a_neutral_photo_without_meat_fish_or_egg(data):
    restaurants, _, photos, review = data
    for c in {r["cuisine"] for r in restaurants}:
        slot = photos["cuisine_circles"][f"cuisine/{rc.slug(c)}"]
        g, i = slot.rsplit(":", 1)
        src = photos["groups"][g][int(i)][0]
        assert review["photos"][f"{g}|{rc.image_id(src)}"]["diet"] == "veg", c


def test_seafood_neutral_photo_is_not_fish(data):
    _, _, photos, _ = data
    assert photos["cuisine_circles"]["cuisine/seafood"].startswith("dish/veg-thali-coastal:")
    p = copy.deepcopy(photos)
    p["cuisine_circles"]["cuisine/seafood"] = "cuisine/seafood:0"  # fish and crab curry
    assert any("cuisine/seafood" in m and "must have no meat, fish or egg" in m for m in run(data, photos=p))


def test_missing_neutral_photo_fails(data):
    _, _, photos, _ = data
    p = copy.deepcopy(photos)
    del p["cuisine_circles"]["cuisine/chinese"]
    assert any("cuisine/chinese: no neutral" in m for m in run(data, photos=p))


def test_rule8_catches_a_non_veg_photo_a_veg_user_could_be_shown(data):
    """A photo recorded as fish in a vegetarian dish's group: every vegetarian and Jain profile would be shown it."""
    _, _, _, review = data
    r = copy.deepcopy(review)
    key = next(k for k in r["photos"] if k.startswith("dish/rava-upma|"))
    r["photos"][key].update(diet="nonveg", shows="fish fry")
    problems = [m for m in run(data, review=r) if "not the safe dish" in m]
    assert any(m.startswith("veg[]") for m in problems) and any(m.startswith("jain[]") for m in problems)
    assert any(m.startswith("eggetarian[]") for m in problems)


def test_rule8_profiles_cover_every_diet_and_allergens():
    diets = {d for d, _ in cp.PROFILES}
    assert diets == {"veg", "eggetarian", "jain", "nonveg"}
    assert any(a for d, a in cp.PROFILES if d == "veg") and any(a for d, a in cp.PROFILES if d == "eggetarian")


# ---- rule 9: Jain neutral photos (owner, 25 Dec 2026) ----

def _jain_review():
    return json.loads(rc.JAIN_REVIEW.read_text(encoding="utf-8"))


def test_every_cuisine_has_a_jain_reviewed_neutral_photo(data):
    """Every cuisine has a Jain neutral photo, each one recorded jain_ok by the eye review, all different (the home
    screen shows the cuisine circles side by side)."""
    restaurants, _, photos, _ = data
    jain, review = photos["cuisine_circles_jain"], _jain_review()
    cuisines = {f"cuisine/{rc.slug(r['cuisine'])}" for r in restaurants}
    assert set(jain) == cuisines and all(jain.values())
    for g, slot in jain.items():
        grp, i = slot.rsplit(":", 1)
        key = f"{grp}|{rc.image_id(photos['groups'][grp][int(i)][0])}"
        assert review["photos"][key]["jain_ok"] is True, g
    assert len(set(jain.values())) == len(jain)


def test_jain_set_never_reuses_a_neutral_photo_the_review_rejected(data):
    """The regular neutral photos for Biryani (fried onions), Chinese (spring onion, carrot), Street Food (onion
    pakoras), Healthy (mushrooms), Seafood (thali with carrot) and South Indian (sambar) are not shown to Jain users."""
    _, _, photos, _ = data
    rejected = {k for k, v in _jain_review()["photos"].items() if not v["jain_ok"]}
    for g in ("cuisine/biryani", "cuisine/chinese", "cuisine/street-food", "cuisine/healthy", "cuisine/seafood",
              "cuisine/south-indian"):
        grp, i = photos["cuisine_circles"][g].rsplit(":", 1)
        assert f"{grp}|{rc.image_id(photos['groups'][grp][int(i)][0])}" in rejected, g
        assert photos["cuisine_circles_jain"][g] != photos["cuisine_circles"][g], g


def test_rule9_catches_an_onion_photo_in_the_jain_set(data):
    _, _, photos, _ = data
    p = copy.deepcopy(photos)
    p["cuisine_circles_jain"]["cuisine/street-food"] = photos["cuisine_circles"]["cuisine/street-food"]  # onion pakoras
    problems = run(data, photos=p)
    assert any("cuisine/street-food: Jain neutral photo" in m and "not recorded as jain_ok" in m for m in problems)
    assert any("cuisine_circles_jain differs" in m for m in problems)


def test_rule9_fails_without_a_jain_set(data):
    _, _, photos, _ = data
    p = copy.deepcopy(photos)
    del p["cuisine_circles_jain"]
    assert any("no Jain neutral photo set" in m for m in run(data, photos=p))


def test_a_cuisine_with_no_jain_photo_gets_the_placeholder_not_another_photo(data, monkeypatch, tmp_path):
    """If the review lists no served jain_ok photo for a cuisine, the set says null (placeholder) for it."""
    _, _, photos, _ = data
    review = _jain_review()
    review["neutral"]["cuisine/chinese"] = []
    f = tmp_path / "jain_review.json"
    f.write_text(json.dumps(review), encoding="utf-8")
    monkeypatch.setattr(rc, "JAIN_REVIEW", f)
    jain = rc.cuisine_circles_jain(photos)
    assert jain["cuisine/chinese"] is None and jain["cuisine/biryani"] == photos["cuisine_circles_jain"]["cuisine/biryani"]


# ---- round 2 (25 Dec 2026): names never decide covers; carousel tiles ----

def test_name_food_word_cannot_pick_the_cover(data):
    """Rule 10: "Biryani Express 31" is a Desserts kitchen. A biryani cover, even with biryani faked onto its
    signature, fails: the cover must be food of the restaurant's own cuisine and on its own menu."""
    restaurants, _, photos, _ = data
    p = copy.deepcopy(photos)
    p["signatures"]["R031"][0] = "Veg Dum Biryani"
    p["restaurants"]["R031"][0] = "dish/veg-dum-biryani:0"
    problems = run(data, photos=p)
    assert any("R031" in m and "is Biryani food but the restaurant is Desserts" in m for m in problems)
    assert any("R031" in m and "not on its menu" in m for m in problems)


def test_every_restaurant_cover_matches_cuisine_and_menu(data):
    """The shipped data, restaurant by restaurant: no name keyword ever wins over cuisine and menu."""
    restaurants, dishes, photos, _ = data
    menu = {}
    for d in dishes:
        menu.setdefault(d["restaurant_id"], set()).add(rc.base_of(d["name"]))
    cuisine_dishes = {}
    for d in dishes:
        cuisine_dishes.setdefault(next(r["cuisine"] for r in restaurants if r["id"] == d["restaurant_id"]), set()).add(rc.base_of(d["name"]))
    for r in restaurants:
        base = photos["signatures"][r["id"]][0]
        assert base in menu[r["id"]], r
        assert base in cuisine_dishes[r["cuisine"]], (r["id"], r["name"], r["cuisine"], base)
        assert photos["restaurants"][r["id"]][0].startswith(f"dish/{rc.slug(base)}:"), r["id"]


def _tiles():
    return json.loads(cp.TILES.read_text(encoding="utf-8"))


def test_tile_photo_of_another_dish_fails(data):
    restaurants, dishes, photos, review = data
    tiles = copy.deepcopy(_tiles())
    tiles["tile_photos"]["Masala Dosa"] = "dish/idli-sambar:0"
    assert any("tile Masala Dosa" in m and "another dish" in m for m in cp.check(photos, review, restaurants, dishes, tiles))


def test_tile_photo_stricter_diet_fails(data):
    restaurants, dishes, photos, review = data
    tiles = copy.deepcopy(_tiles())
    g = copy.deepcopy(photos)
    # pretend the review recorded the paneer biryani photo as non-veg: a veg tile may not show it
    rev = copy.deepcopy(review)
    src = g["groups"]["dish/paneer-biryani"][0][0]
    rev["photos"][f"dish/paneer-biryani|{cp.image_id(src)}"]["diet"] = "nonveg"
    assert any("tile Paneer Biryani" in m and "shows nonveg" in m for m in cp.check(g, rev, restaurants, dishes, tiles))


def test_unreviewed_tile_slot_fails(data):
    restaurants, dishes, photos, review = data
    tiles = copy.deepcopy(_tiles())
    tiles["tile_photos"]["Rasmalai"] = "dish/rasmalai:9"
    assert any("tile Rasmalai" in m and "not reviewed" in m for m in cp.check(photos, review, restaurants, dishes, tiles))
