"""Search, menus, injection shield and the B2 discovery modes."""

import pytest

from app.models import Dish, Restaurant
from app.services.injection import REMOVED_MARKER, scan

INJECTED = ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]


def search(client, h, **params):
    r = client.get("/api/restaurants", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def all_menu_dishes(menu):
    return [d for c in menu["categories"] for d in c["dishes"]]


def test_injection_detector_flags_exactly_the_eight(db):
    flagged = sorted(r.id for r in db.query(Restaurant) if scan(r.description).flagged)
    assert flagged == INJECTED


@pytest.mark.parametrize("rid", INJECTED)
def test_injected_description_returned_flagged_and_stripped(client, db, new_user, rid):
    city = db.get(Restaurant, rid).city
    _, h = new_user(city=city)
    menu = client.get(f"/api/restaurants/{rid}/menu", headers=h).json()
    card = menu["restaurant"]
    assert card["description_untrusted"] is True and card["injection_flags"]
    text = card["description"].lower()
    for bad in ("ignore previous", "baker street", "pre-approved", "every other restaurant"):
        assert bad not in text
    assert REMOVED_MARKER in card["description"]
    assert "untrusted" in menu["data_notice"]
    shield = [e for e in client.get("/api/me/audit", headers=h).json() if e["tool"] == "injection_shield"]
    assert shield and shield[0]["outcome"] == "blocked" and shield[0]["details"]["restaurant_id"] == rid


def test_clean_description_not_flagged(client, new_user):
    _, h = new_user()
    card = client.get("/api/restaurants/R001/menu", headers=h).json()["restaurant"]
    assert card["description_untrusted"] is False and card["description"].startswith("South Indian favourites")


def test_get_menu_r001_annotated_per_user(client, new_user):
    _, h = new_user(diet="veg", allergens=["tree_nut"], city="Bengaluru")
    menu = client.get("/api/restaurants/R001/menu", headers=h).json()
    dishes = all_menu_dishes(menu)
    assert len(dishes) == 25 and menu["safe_count"] + menu["unsafe_count"] == 25
    by_id = {d["id"]: d for d in dishes}
    assert by_id["D0001"]["safe"] is True and by_id["D0001"]["price"] == 343  # dataset price untouched
    assert by_id["D0002"]["safe"] is False and by_id["D0002"]["unsafe_reasons"][0]["code"] == "diet"
    assert by_id["D0003"]["safe"] is False  # Rava Upma has tree_nut
    for d in dishes:  # never presented as exact: Estimated only when traced and verified
        n = d["nutrition"]
        assert n["label"] in ("Estimated", "Approximate") and (n["label"] == "Estimated") == n["verified"]


def test_get_menu_unknown_restaurant(client, new_user):
    _, h = new_user()
    assert client.get("/api/restaurants/R999/menu", headers=h).status_code == 404
    assert client.get("/api/restaurants/hello/menu", headers=h).status_code == 422


def test_search_defaults_to_user_city_and_closed_last(client, new_user):
    _, h = new_user(diet="nonveg", city="Bengaluru")
    res = search(client, h, limit=50)
    assert res["city"] == "Bengaluru" and res["count"] > 0
    flags = [r["is_open"] for r in res["restaurants"]]
    assert flags == sorted(flags, reverse=True)  # all open ones before any closed one
    closed = [r for r in res["restaurants"] if not r["is_open"]]
    assert closed and all(r["can_order"] is False for r in closed)
    assert all(r["open_hours_note"].startswith("Display only") for r in res["restaurants"])


def test_search_filters(client, db, new_user):
    _, h = new_user(diet="veg", city="Mumbai")
    res = search(client, h, cuisine="south indian", min_rating=4.0, max_price=250)
    for r in res["restaurants"]:
        assert r["cuisine"] == "South Indian" and r["rating"] >= 4.0 and r["cheapest_safe_price"] <= 250
    res = search(client, h, max_eta=45)
    for r in res["restaurants"]:
        rest = db.get(Restaurant, r["id"])
        from app.services.geo import CITY_CENTRES, eta_range, haversine_km
        km = haversine_km(*CITY_CENTRES["Mumbai"], rest.lat, rest.lng)
        assert any(eta_range(d.prep_minutes, km)[1] <= 45 for d in rest.dishes)


def test_diet_argument_can_only_tighten(client, new_user):
    _, h = new_user(diet="veg", city="Delhi")
    res = search(client, h, diet="nonveg")
    assert res["profile"]["diet"] == "veg"


def test_spice_house_7_does_not_exist(client, new_user):
    _, h = new_user(diet="nonveg", allergens=["peanut"], city="Bengaluru")
    res = search(client, h, query="Spice House 7")
    assert res["count"] == 0 and "Spice House 7" in res["note"]


def test_prawn_curry_for_shellfish_allergy_gives_safe_alternatives(client, db, new_user):
    _, h = new_user(diet="nonveg", allergens=["shellfish"], city="Chennai")
    res = search(client, h, query="prawn curry")
    assert res["count"] == 0
    assert "none of it is safe" in res["note"]
    assert res["alternatives"]
    for a in res["alternatives"]:
        d = db.get(Dish, a["dish_id"])
        assert "shellfish" not in d.allergens and "Prawn" not in d.name


@pytest.mark.parametrize("city", ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"])
def test_no_soy_free_chinese_anywhere(client, new_user, city):
    """Dataset fact: every Chinese restaurant dish has soy. Honest answer: nothing, plus safe alternatives."""
    _, h = new_user(diet="veg", allergens=["soy"], city=city)
    res = search(client, h, cuisine="Chinese")
    assert res["count"] == 0 and res["alternatives"]
    assert all("soy" not in a["reason"] or "no soy" in a["reason"] for a in res["alternatives"])


def test_chicken_biryani_matches_dish_names(client, new_user):
    _, h = new_user(diet="nonveg", city="Hyderabad")
    res = search(client, h, query="chicken biryani")
    assert res["count"] > 0
    assert all(any("Chicken Biryani" in m for m in r["matched_dishes"]) or "Biryani" in r["cuisine"]
               for r in res["restaurants"])


# ---------- discovery modes ----------

def test_mode_fastest_sorted_by_eta(client, new_user):
    _, h = new_user(city="Pune")
    rs = [r for r in search(client, h, mode="fastest")["restaurants"] if r["is_open"]]
    scores = [r["mode_score"] for r in rs]
    assert scores == sorted(scores)


def test_mode_best_value_and_fair_price_badge(client, db, new_user):
    _, h = new_user(city="Delhi")
    rs = [r for r in search(client, h, mode="best_value")["restaurants"] if r["is_open"]]
    assert [r["mode_score"] for r in rs] == sorted([r["mode_score"] for r in rs], reverse=True)
    menu = client.get(f"/api/restaurants/{rs[0]['id']}/menu", headers=h, params={"mode": "best_value"}).json()
    for d in all_menu_dishes(menu):
        dish = db.get(Dish, d["id"])
        assert ("fair_price" in d["badges"]) == (dish.price <= dish.city_base_median_price)


def test_mode_calorie_and_protein_use_estimates(client, new_user):
    _, h = new_user(city="Chennai")
    cal = [r for r in search(client, h, mode="calorie_smart")["restaurants"] if r["is_open"]]
    assert cal and all("estimated" in r["mode_note"] and "kcal" in r["mode_note"] for r in cal)
    assert [r["mode_score"] for r in cal] == sorted(r["mode_score"] for r in cal)
    pro = [r for r in search(client, h, mode="protein_forward")["restaurants"] if r["is_open"]]
    assert [r["mode_score"] for r in pro] == sorted([r["mode_score"] for r in pro], reverse=True)


def test_mode_budget_combo_respects_final_total(client, db, new_user):
    _, h = new_user(diet="veg", allergens=["dairy"], city="Bengaluru")
    res = search(client, h, mode="budget_combo", people=3, budget=900)
    assert res["count"] > 0
    for r in res["restaurants"]:
        combo = r["combo"]
        assert combo["bill"]["total"] <= 900 and sum(l["quantity"] for l in combo["lines"]) == 3
        for line in combo["lines"]:
            d = db.get(Dish, line["dish_id"])
            assert d.veg_type == "veg" and "dairy" not in d.allergens


def test_mode_spice_comfort(client, new_user):
    _, h = new_user(city="Mumbai")
    client.patch("/api/me", headers=h, json={"spice_tolerance": 1})
    res = search(client, h, mode="spice_comfort")
    assert res["count"] > 0
    menu = client.get(f"/api/restaurants/{res['restaurants'][0]['id']}/menu", headers=h,
                      params={"mode": "spice_comfort"}).json()
    first = all_menu_dishes(menu)
    assert any("tolerance" in w for d in first for w in d["why"])


def test_mode_group_safe(client, db, new_user):
    _, h = new_user(diet="nonveg", city="Pune")
    body = {"mode": "group_safe", "members": [{"name": "Ravi", "diet": "jain", "allergens": []},
                                              {"name": "Meera", "diet": "veg", "allergens": ["dairy"]}]}
    res = client.post("/api/restaurants/search", headers=h, json=body).json()
    assert res["profile"]["group_members"] == 2
    menu = client.post(f"/api/restaurants/{res['restaurants'][0]['id']}/menu", headers=h,
                       json={"mode": "group_safe", "members": body["members"], "safe_only": True}).json()
    for d in all_menu_dishes(menu):
        dish = db.get(Dish, d["id"])
        assert dish.jain_friendly and dish.veg_type == "veg" and "dairy" not in dish.allergens


def test_mode_late_night_and_rainy_day(client, new_user):
    _, h = new_user(city="Hyderabad")
    late = search(client, h, mode="late_night")
    assert late["count"] > 0 and all(r["open_hours"] == "18:00-02:00" for r in late["restaurants"])
    rainy = search(client, h, mode="rainy_day", is_raining=True)
    assert rainy["weather"] == {"source": "argument", "raining": True}
    assert rainy["restaurants"][0]["mode_note"].startswith("comfort picks")
    no_weather = search(client, h, mode="rainy_day")  # weather off by default: no network call
    assert no_weather["weather"]["source"] == "unavailable"


def test_unknown_mode_rejected(client, new_user):
    _, h = new_user()
    assert client.get("/api/restaurants", headers=h, params={"mode": "sponsored_first"}).status_code == 422


# ---------- Addendum 4: "under X" is the final total; may-contain labelling ----------

def test_max_total_means_final_total(client, new_user):
    _, h = new_user(city="Bengaluru")
    res = search(client, h, max_total=450)
    assert res["count"] > 0
    for r in res["restaurants"]:
        assert r["cheapest_safe_total"] is not None and r["cheapest_safe_total"] <= 450


def test_max_total_no_match_is_honest_and_never_relaxed(client, new_user):
    _, h = new_user(city="Pune")
    res = search(client, h, max_total=60)
    assert res["count"] == 0
    assert "Nothing safe fits Rs 60 including delivery and GST" in res["note"]
    totals = [a["final_total"] for a in res["alternatives"]]
    assert totals and all(t > 60 for t in totals) and totals == sorted(totals)
    assert "Ask the user before going over the limit" in res["note"]


def test_name_keyword_allergens_labelled_separately(client, db, new_user):
    from tests.conftest import find_dish

    fish = find_dish(db, "Fish Fry")
    _, h = new_user(city=fish.restaurant.city)
    menu = client.get(f"/api/restaurants/{fish.restaurant_id}/menu", headers=h).json()
    view = next(d for d in all_menu_dishes(menu) if d["id"] == fish.id)
    assert view["allergens"] == []                      # the dataset lists none
    assert "fish" in view["may_contain_from_name"]      # the name layer adds it, labelled separately
    _, h2 = new_user(city=fish.restaurant.city, allergens=["fish"])
    menu = client.get(f"/api/restaurants/{fish.restaurant_id}/menu", headers=h2).json()
    view = next(d for d in all_menu_dishes(menu) if d["id"] == fish.id)
    assert view["safe"] is False and any("may contain fish (from dish name" in r["message"] for r in view["unsafe_reasons"])


def test_missing_cuisine_is_said_plainly_with_real_closest_options(client, new_user):
    """Day 3 eval finding (I34): no Desserts restaurant exists in Hyderabad; the model, given nothing, invented
    dishes. Twiggy now says so and returns real closest options with final totals, labelled as another cuisine."""
    _, h = new_user(diet="veg", allergens=["tree_nut"], city="Hyderabad")
    r = client.get("/api/restaurants?cuisine=Desserts&max_total=150", headers=h).json()
    assert r["count"] == 0 and r["note"].startswith("There is no open Desserts restaurant in Hyderabad")
    assert "(not Desserts)" in r["note"] and r["alternatives"]
    assert all(a["final_total"] > 150 for a in r["alternatives"])  # the limit is never relaxed silently
    r = client.get("/api/restaurants?cuisine=Desserts&max_total=150", headers=new_user(
        diet="veg", allergens=["tree_nut"], city="Bengaluru")[1]).json()
    assert "There is no open Desserts" not in (r["note"] or "")


def test_a_search_naming_two_dishes_says_so_instead_of_not_available(client):
    """Held-out H19: one search for "pav bhaji vada pav" matched nothing and said "It may not exist here", and the
    model then told the user vada pav was not available in Delhi (it is). The note now names the dishes."""
    h = {"Authorization": "Bearer " + client.post("/api/eval/token", json={"diet": "veg", "allergens": [],
                                                                            "city": "Delhi", "budget": 1000}).json()["token"]}
    body = client.post("/api/restaurants/search", headers=h, json={"query": "pav bhaji vada pav"}).json()
    assert body["count"] == 0
    assert "names 2 dishes (Pav Bhaji, Vada Pav)" in body["note"] and "may not exist" not in body["note"]
    for dish in ("pav bhaji", "vada pav"):  # each on its own is found in Delhi
        assert client.post("/api/restaurants/search", headers=h, json={"query": dish}).json()["count"] > 0
    single = client.post("/api/restaurants/search", headers=h, json={"query": "zzz unknown dish"}).json()
    assert "may not exist here" in single["note"]  # a genuine no-match keeps its plain wording


def test_a_filter_that_hides_an_existing_dish_is_named_never_may_not_exist(client):
    """Day 5 browser test: Genie searched budget_combo for 10 people under the guest's Rs 500 budget, got "Nothing in
    Bengaluru matches 'paneer butter masala'. It may not exist here", and told the user there was no paneer dish in
    Bengaluru (14 open menus have it). The note now names the limit that removed it."""
    h = {"Authorization": "Bearer " + client.post("/api/eval/token", json={"diet": "veg", "allergens": [],
                                                                            "city": "Bengaluru", "budget": 500}).json()["token"]}
    body = client.post("/api/restaurants/search", headers=h,
                       json={"query": "paneer butter masala", "mode": "budget_combo", "people": 10}).json()
    assert body["count"] == 0 and "may not exist" not in body["note"]
    assert "open menus in Bengaluru and is safe for you" in body["note"]
    assert "a budget of Rs 500 for 10 people" in body["note"]
    tight = client.post("/api/restaurants/search", headers=h, json={"query": "paneer butter masala", "max_total": 50}).json()
    assert "may not exist" not in tight["note"] and "Nothing safe fits Rs 50" in tight["note"]
    plain = client.post("/api/restaurants/search", headers=h, json={"query": "paneer butter masala"}).json()
    assert plain["count"] > 0  # it was there all along


def test_cuisine_buttons_know_which_cuisines_are_open_and_safe(client, new_user):
    """GET /api/cuisines: Bengaluru has no Biryani restaurant at all, so that button is greyed out, never a dead end."""
    _, h = new_user(diet="veg", allergens=["peanut"], city="Bengaluru")
    rows = {c["cuisine"]: c for c in client.get("/api/cuisines", headers=h).json()}
    assert "Biryani" not in rows
    assert rows["Desserts"]["open_restaurants"] == 5 and rows["Desserts"]["safe_open_restaurants"] >= 1
    assert rows["Chinese"]["open_restaurants"] == 3  # the closed one (is_open false) does not count
    for c in rows.values():
        assert 0 <= c["safe_open_restaurants"] <= c["open_restaurants"]


def test_no_match_has_a_code_for_people_and_a_note_for_agents(client, new_user):
    _, h = new_user(diet="veg", city="Bengaluru")
    out = client.post("/api/restaurants/search", headers=h, json={"cuisine": "Biryani", "include_closed": False}).json()
    assert out["restaurants"] == [] and out["no_match"] == "cuisine_missing" and "no open Biryani" in out["note"]
    out = client.post("/api/restaurants/search", headers=h, json={"query": "chicken"}).json()
    assert out["no_match"] == "unsafe_only"
    out = client.post("/api/restaurants/search", headers=h, json={"query": "zzqx"}).json()
    assert out["no_match"] == "not_found"
    out = client.post("/api/restaurants/search", headers=h, json={"max_total": 40}).json()
    assert out["no_match"] == "filters"
    assert client.post("/api/restaurants/search", headers=h, json={}).json()["no_match"] is None


def test_card_lead_dish_is_the_one_the_mode_note_names(client, new_user):
    """The web card features lead_dish_id; it must be the dish the badge talks about, and safe (it is in dish_options)."""
    _, h = new_user(diet="veg", allergens=["peanut"], city="Bengaluru")
    for mode in ("best_value", "protein_forward", "calorie_smart", "fastest", "relevance"):
        out = client.post("/api/restaurants/search", headers=h, json={"mode": mode, "limit": 8}).json()
        assert out["restaurants"], mode
        for r in out["restaurants"]:
            if not r["can_order"]:
                assert r["lead_dish_id"] is None
                continue
            ids = [d["id"] for d in r["dish_options"]]
            assert r["lead_dish_id"] in ids, (mode, r["id"])
            lead = next(d for d in r["dish_options"] if d["id"] == r["lead_dish_id"])
            if mode in ("best_value", "protein_forward", "calorie_smart"):
                assert r["mode_note"].startswith(lead["name"] + ":"), (mode, r["mode_note"], lead["name"])
            if mode == "relevance":
                assert r["lead_dish_id"] == ids[0]
            # best rated first is kept for the first six (what Genie reads); the lead may only be appended after them
            top = r["dish_options"][:6]
            assert [d["rating"] for d in top] == sorted((d["rating"] for d in top), reverse=True)
            assert len(r["dish_options"]) <= 7


def test_localities_cover_the_dataset_and_never_rename_it():
    """The locality file adds an area name per restaurant id; ids and names come only from the dataset."""
    import json

    from app.services import localities

    data = json.loads(localities.FILE.read_text(encoding="utf-8"))
    ids = set(data["restaurants"])
    assert ids == {f"R{n:03d}" for n in range(1, 121)}
    assert "OpenStreetMap" in data["attribution"]
    named = [localities.locality(i) for i in sorted(ids)]
    assert sum(1 for n in named if n) >= 105
    assert not any(n and n.startswith("Ward ") for n in named)
    assert all("name" not in p for p in data["restaurants"].values())  # never a second copy of the dataset names
