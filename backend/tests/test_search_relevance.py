"""Owner audit P0.2: search shows restaurants that serve a matching dish, dish-name matches first, typos corrected
out loud, and a Dishes tab for the web app. The relevance set lives in evals/search_relevance.json
(scripts/search_relevance.py prints the same numbers per query)."""
import json
from pathlib import Path

from app.services.dish_meta import split_name

ROOT = Path(__file__).resolve().parents[2]
CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]


def _serves():
    raw = ROOT / "backend" / "data" / "twiggy_genie_v1"
    city = {r["id"]: r["city"] for r in json.loads((raw / "restaurants.json").read_text(encoding="utf-8"))}
    serves: dict[str, set[str]] = {}
    for d in json.loads((raw / "dishes.json").read_text(encoding="utf-8")):
        serves.setdefault(d["restaurant_id"], set()).add(split_name(d["name"])[0])
    return city, serves


def test_relevance_set_precision_and_recall_are_perfect(client, new_user):
    """Every returned restaurant serves a relevant dish (precision) and none is missed (recall), in all 6 cities.
    Before this change the mean precision was 0.725 and recall 0.812 (evals/results/search-relevance-before.json)."""
    queries = json.loads((ROOT / "evals" / "search_relevance.json").read_text(encoding="utf-8"))["queries"]
    assert len(queries) >= 20
    city_of, serves = _serves()
    wrong, missed = [], []
    for city in CITIES:
        _, h = new_user(city=city, budget=5000)
        for item in queries:
            gold = set(item["relevant"])
            relevant = {rid for rid, s in serves.items() if city_of[rid] == city and s & gold}
            got = {x["id"] for x in client.get("/api/restaurants", params={"query": item["q"], "limit": 50},
                                                headers=h).json()["restaurants"]}
            wrong += [(city, item["q"], rid) for rid in got - relevant]
            missed += [(city, item["q"], rid) for rid in relevant - got]
    assert not wrong, wrong[:10]
    assert not missed, missed[:10]


def test_a_restaurant_name_never_pulls_in_a_restaurant_without_the_dish(client, new_user):
    _, h = new_user(city="Bengaluru")
    r = client.get("/api/restaurants", params={"query": "biryani"}, headers=h).json()
    # Bengaluru has restaurants called "Biryani ..." but no biryani on any menu: an honest not-found.
    assert r["count"] == 0 and r["no_match"] == "not_found"
    assert "Nothing in Bengaluru matches 'biryani'" in r["note"]


def test_a_restaurant_name_still_finds_that_restaurant(client, new_user):
    _, h = new_user(city="Bengaluru")
    r = client.get("/api/restaurants", params={"query": "chaat hub"}, headers=h).json()
    assert [x["name"] for x in r["restaurants"]] == ["Chaat Hub 1"]


def test_typo_is_corrected_and_said_out_loud(client, new_user):
    _, h = new_user(city="Hyderabad")
    r = client.get("/api/restaurants", params={"query": "biriyani"}, headers=h).json()
    assert r["corrected_query"] == "biryani"
    assert r["note"] == 'Showing results for "biryani".'
    assert r["count"] > 0 and all("Biryani" in d["name"] for d in r["dishes"])


def test_ice_cream_is_never_pretended(client, new_user):
    _, h = new_user(city="Delhi")
    r = client.get("/api/restaurants", params={"query": "ice cream"}, headers=h).json()
    assert r["note"] == "No ice cream on these menus; showing desserts."
    assert r["dishes"] and all(d["category"] == "Desserts" for d in r["dishes"])


def test_dishes_tab_is_safe_grouped_and_dish_first(client, new_user):
    _, h = new_user(diet="veg", allergens=["dairy"], city="Mumbai")
    r = client.get("/api/restaurants", params={"query": "biryani"}, headers=h).json()
    assert r["dishes"], r["note"]
    pairs = [(d["restaurant_id"], d["base_name"]) for d in r["dishes"]]
    assert len(pairs) == len(set(pairs))  # one row per restaurant and base dish; sizes are grouped
    for d in r["dishes"]:
        assert d["safe"] and d["veg_type"] == "veg" and "dairy" not in d["allergens"]
        assert "Biryani" in d["base_name"] and d["from_price"] == d["price"] and d["size_count"] >= 1
    listed = {x["id"] for x in r["restaurants"]}
    assert {d["restaurant_id"] for d in r["dishes"]} <= listed


def test_mcp_search_keeps_its_schema(client, new_user):
    """The Dishes tab and corrected_query are REST only: the MCP search_restaurants output schema is unchanged."""
    from app.schemas import SearchOut
    assert "dishes" not in SearchOut.model_fields and "corrected_query" not in SearchOut.model_fields
