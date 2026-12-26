"""Facts derived from dish names, added on top of the dataset (never replacing it).

The dataset has 230 distinct names but only 46 base dishes: most names are a base dish
plus a portion suffix "(Combo)", "(Large)", "(Regular)" or "(Special)". Note that
"Veg Thali (Coastal)" is itself a base dish; "(Coastal)" is not a portion variant.
"""

from __future__ import annotations

import re

VARIANTS = ("Combo", "Large", "Regular", "Special")
_VARIANT_RE = re.compile(r"\s\((" + "|".join(VARIANTS) + r")\)$")

# Menu category for each base dish (the dataset has no categories).
CATEGORY: dict[str, str] = {
    **dict.fromkeys(["Idli Sambar", "Masala Dosa", "Mysore Masala Dosa", "Medu Vada", "Rava Upma",
                     "Aloo Paratha"], "Breakfast & Tiffin"),
    **dict.fromkeys(["Bhel Puri", "Dabeli", "Pani Puri", "Pav Bhaji", "Vada Pav", "Chicken Kathi Roll",
                     "Sprouts Chaat"], "Street Food & Snacks"),
    **dict.fromkeys(["Butter Chicken", "Chettinad Chicken", "Dal Makhani", "Kadai Paneer",
                     "Paneer Butter Masala", "Rogan Josh", "Chole Bhature", "Veg Thali (Coastal)"],
                    "Curries & Mains"),
    **dict.fromkeys(["Egg Biryani", "Hyderabadi Chicken Biryani", "Mutton Biryani", "Paneer Biryani",
                     "Veg Dum Biryani", "Jeera Rice", "Lemon Rice", "Millet Khichdi"], "Rice & Biryani"),
    **dict.fromkeys(["Chilli Paneer", "Egg Fried Rice", "Kung Pao Chicken", "Schezwan Fried Rice",
                     "Veg Hakka Noodles", "Veg Manchurian"], "Indo-Chinese"),
    **dict.fromkeys(["Crab Masala", "Fish Fry", "Prawn Curry"], "Seafood"),
    **dict.fromkeys(["Grilled Chicken Bowl", "Paneer Tikka Salad", "Quinoa Salad"], "Bowls & Salads"),
    **dict.fromkeys(["Chocolate Brownie", "Fruit Custard", "Gulab Jamun", "Peanut Chikki", "Rasmalai"],
                    "Desserts"),
}
CATEGORY_ORDER = ["Breakfast & Tiffin", "Street Food & Snacks", "Curries & Mains", "Rice & Biryani",
                  "Indo-Chinese", "Seafood", "Bowls & Salads", "Desserts", "Other"]

# Comfort food for rainy_day mode.
COMFORT = frozenset({
    "Pav Bhaji", "Vada Pav", "Masala Dosa", "Medu Vada", "Idli Sambar", "Millet Khichdi", "Dal Makhani",
    "Chole Bhature", "Aloo Paratha", "Hyderabadi Chicken Biryani", "Mutton Biryani", "Veg Dum Biryani",
    "Egg Biryani", "Gulab Jamun", "Butter Chicken", "Veg Hakka Noodles",
})


def split_name(name: str) -> tuple[str, str | None]:
    """'Masala Dosa (Large)' -> ('Masala Dosa', 'Large'); 'Veg Thali (Coastal)' -> (itself, None)."""
    m = _VARIANT_RE.search(name)
    if not m:
        return name, None
    return name[: m.start()], m.group(1)


def category_of(base_name: str) -> str:
    return CATEGORY.get(base_name, "Other")
