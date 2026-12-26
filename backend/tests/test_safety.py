"""Diet and allergen rules (pure functions, no database)."""

import pytest

from app.services.safety import (
    DietProfile, check_dish, check_dish_for_all, inferred_allergens, normalize_allergens, normalize_diet,
    stricter_diet,
)


def P(diet, *allergens, label="you"):
    return DietProfile(diet, frozenset(allergens), label)


VEG = dict(name="Masala Dosa", veg_type="veg", jain_friendly=False, allergens=[])
JAIN_VEG = dict(name="Idli Sambar", veg_type="veg", jain_friendly=True, allergens=[])
EGG = dict(name="Egg Biryani", veg_type="egg", jain_friendly=False, allergens=["egg"])
NONVEG = dict(name="Butter Chicken", veg_type="nonveg", jain_friendly=False, allergens=["dairy"])


@pytest.mark.parametrize("diet,allowed", [
    ("veg", {"Masala Dosa", "Idli Sambar"}),
    ("eggetarian", {"Masala Dosa", "Idli Sambar", "Egg Biryani"}),
    ("jain", {"Idli Sambar"}),
    ("nonveg", {"Masala Dosa", "Idli Sambar", "Egg Biryani", "Butter Chicken"}),
])
def test_all_four_diets(diet, allowed):
    ok = {d["name"] for d in (VEG, JAIN_VEG, EGG, NONVEG) if check_dish(P(diet), **d).safe}
    assert ok == allowed


def test_diet_name_backstop_catches_mislabelled_data():
    wrong = dict(name="Chicken Tikka", veg_type="veg", jain_friendly=True, allergens=[])
    v = check_dish(P("veg"), **wrong)
    assert not v.safe and "non-veg" in v.reasons[0]["message"]
    potato = dict(name="Aloo Jeera", veg_type="veg", jain_friendly=True, allergens=[])
    assert not check_dish(P("jain"), **potato).safe


def test_declared_allergen_blocks():
    v = check_dish(P("nonveg", "dairy"), **NONVEG)
    assert not v.safe and v.reasons[0]["code"] == "allergen"


def test_fish_name_case_with_no_declared_allergens():
    """All 93 'Fish Fry' dishes in the dataset declare no allergens: the name layer must catch them."""
    fish = dict(name="Fish Fry (Large)", veg_type="nonveg", jain_friendly=False, allergens=[])
    v = check_dish(P("nonveg", "fish"), **fish)
    assert not v.safe
    assert v.reasons[0]["code"] == "allergen_inferred" and "fish" in v.reasons[0]["message"]
    assert check_dish(P("nonveg"), **fish).safe  # no fish allergy: fine


def test_nuts_means_peanut_and_tree_nut():
    nuts = normalize_allergens(["nuts"])
    assert nuts == ["peanut", "tree_nut"]
    peanut = dict(name="Bhel Puri", veg_type="veg", jain_friendly=False, allergens=["peanut"])
    tree = dict(name="Quinoa Salad", veg_type="veg", jain_friendly=True, allergens=["tree_nut"])
    assert not check_dish(P("veg", *nuts), **peanut).safe
    assert not check_dish(P("veg", *nuts), **tree).safe


def test_allergen_normalisation():
    assert normalize_allergens(["Peanuts", "tree nuts", "milk", "Seafood"]) == [
        "dairy", "fish", "peanut", "shellfish", "tree_nut"]
    assert normalize_allergens("gluten; soy") == ["gluten", "soy"]
    with pytest.raises(ValueError):
        normalize_allergens(["sesame"])


def test_keyword_layer_only_adds():
    assert inferred_allergens("Paneer Butter Masala") == ["dairy"]
    assert "fish" in inferred_allergens("Fish Fry")
    # Declared allergens stay even if the name says nothing.
    v = check_dish(P("veg", "tree_nut"), name="Rava Upma", veg_type="veg", jain_friendly=True,
                   allergens=["gluten", "tree_nut"])
    assert not v.safe


def test_diet_aliases_and_strictness():
    assert normalize_diet("Vegetarian") == "veg" and normalize_diet("non-veg") == "nonveg"
    assert stricter_diet("veg", "nonveg") == "veg"  # an argument can never loosen the diet
    assert stricter_diet("nonveg", "jain") == "jain"
    with pytest.raises(ValueError):
        normalize_diet("keto")


def test_group_check_requires_every_member():
    dosa = dict(name="Paneer Biryani", veg_type="veg", jain_friendly=False, allergens=["dairy", "tree_nut"])
    v = check_dish_for_all([P("nonveg"), P("veg", "dairy", label="Ravi")], **dosa)
    assert not v.safe and v.reasons[0]["message"].startswith("Ravi:")
