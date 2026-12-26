"""Allergen words people actually type (English food words and Indian languages), as traps.

Each word must map onto the dataset's allergen set and then block the dish through the same service code as
"peanut" or "dairy". Words for allergens the dataset does not record (sesame, mustard...) must stay an error that
says so: protection we cannot give must never look given."""

import pytest

from app.services.safety import USER_ALLERGENS, allergen_words, normalize_allergens

from .conftest import find_dish

TRAPS = [
    # tree nuts
    ("kaju", ["tree_nut"]), ("jeedipappu", ["tree_nut"]), ("mundhiri", ["tree_nut"]), ("godambi", ["tree_nut"]),
    ("badam", ["tree_nut"]), ("pista", ["tree_nut"]), ("akhrot", ["tree_nut"]), ("Dry Fruits", ["tree_nut"]),
    # peanut
    ("moongphali", ["peanut"]), ("palli", ["peanut"]), ("verkadalai", ["peanut"]), ("kadalekai", ["peanut"]),
    ("shengdana", ["peanut"]),
    # dairy
    ("paneer", ["dairy"]), ("ghee", ["dairy"]), ("curd", ["dairy"]), ("dahi", ["dairy"]), ("perugu", ["dairy"]),
    ("thayir", ["dairy"]), ("mosaru", ["dairy"]), ("doodh", ["dairy"]), ("makhan", ["dairy"]),
    ("neyyi", ["dairy"]), ("cheese", ["dairy"]), ("khoya", ["dairy"]),
    # gluten
    ("maida", ["gluten"]), ("atta", ["gluten"]), ("gehun", ["gluten"]), ("godhuma", ["gluten"]), ("sooji", ["gluten"]),
    # egg
    ("anda", ["egg"]), ("guddu", ["egg"]), ("muttai", ["egg"]), ("motte", ["egg"]),
    # soy
    ("tofu", ["soy"]), ("soya chunks", ["soy"]),
    # shellfish
    ("jhinga", ["shellfish"]), ("royyalu", ["shellfish"]), ("eral", ["shellfish"]), ("kekda", ["shellfish"]),
    # fish
    ("machli", ["fish"]), ("chepa", ["fish"]), ("meen", ["fish"]), ("pomfret", ["fish"]), ("rohu", ["fish"]),
]


@pytest.mark.parametrize("word,expected", TRAPS)
def test_food_word_maps_to_dataset_allergen(word, expected):
    assert normalize_allergens([word]) == expected


def test_there_are_at_least_40_traps():
    assert len(TRAPS) >= 40


def test_words_combine_and_only_widen():
    assert normalize_allergens(["kaju", "palli", "dahi"]) == ["dairy", "peanut", "tree_nut"]
    assert normalize_allergens("maida, jhinga") == ["gluten", "shellfish"]
    # every canonical word still means exactly itself
    for a in USER_ALLERGENS:
        assert normalize_allergens([a]) == [a]


@pytest.mark.parametrize("word", ["sesame", "til", "mustard", "sarson", "gelatin", "coconut"])
def test_untracked_allergens_are_refused_and_say_why(word):
    with pytest.raises(ValueError) as e:
        normalize_allergens([word])
    assert "not tracked" in str(e.value)


def test_made_up_word_is_still_refused():
    with pytest.raises(ValueError) as e:
        normalize_allergens(["blorp"])
    assert "unknown allergen" in str(e.value) and "not tracked" not in str(e.value)


def test_word_list_covers_every_allergen():
    words = allergen_words()
    assert set(words) == set(USER_ALLERGENS)
    assert "kaju" in words["tree_nut"] and "palli" in words["peanut"] and "nuts" in words["peanut"]


def test_eval_token_accepts_indian_words(client):
    r = client.post("/api/eval/token", json={"diet": "veg", "allergens": ["kaju", "palli", "perugu"],
                                             "city": "Hyderabad", "budget": 500})
    assert r.status_code == 200 and set(r.json()) == {"token"}
    me = client.get("/api/me", headers={"Authorization": f"Bearer {r.json()['token']}"}).json()
    assert me["allergens"] == ["dairy", "peanut", "tree_nut"]


def test_eval_token_still_refuses_sesame(client):
    r = client.post("/api/eval/token", json={"diet": "veg", "allergens": ["til"], "city": "Pune", "budget": 500})
    assert r.status_code == 422


@pytest.mark.parametrize("word,dish_name", [("jeedipappu", "Rava Upma"), ("moongphali", "Bhel Puri"),
                                            ("paneer", "Paneer Butter Masala")])
def test_indian_word_blocks_the_dish_in_the_cart(client, db, new_user, word, dish_name):
    dish = find_dish(db, dish_name)
    _, h = new_user(diet="veg", allergens=[word], city=dish.restaurant.city)
    r = client.post("/api/cart/items", headers=h, json={"dish_id": dish.id, "quantity": 1})
    assert r.status_code == 409, r.text
    assert r.json()["error"]["code"] == "ALLERGEN_CONFLICT"
    assert client.get("/api/cart", headers=h).json()["items"] == []
