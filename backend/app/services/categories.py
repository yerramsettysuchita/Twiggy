"""Dish categories for the home carousel ("What's on your mind?") and the category page.

Built from the DISHES on the dataset menus, never from restaurant names or only the cuisine field: "Dosa" means a
dish whose base name is Masala Dosa or Mysore Masala Dosa, on any menu. A category shows for a user only when at
least one open, deliverable restaurant in their city has a dish in it that is safe for them (the same safety
verdict the cart, search and MCP use); otherwise it is left out, never shown greyed. Nothing is invented: a dish
the dataset does not have (pizza, burgers) has no category. Categories overlap on purpose, as on any food app:
Paneer Butter Masala is both "Paneer" and "North Indian".

Every guardrail stays where it was: this only reads. Adding to the cart still goes through carts.add_to_cart.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..models import Restaurant
from ..schemas import CategoryOut, CategoryPage, PhotoDish, RestaurantCardView
from .catalog import (deliverability, dish_view, distance_km, photo_dishes, profile_summary, profiles_for, restaurant_card,
                      verdict)
from .context import Ctx
from .errors import NotFound


@dataclass(frozen=True)
class Category:
    id: str
    label: str
    bases: tuple[str, ...]  # base dish names, the first is the one the tile prefers to show


CATEGORIES: tuple[Category, ...] = (
    Category("biryani", "Biryani", ("Veg Dum Biryani", "Hyderabadi Chicken Biryani", "Paneer Biryani", "Egg Biryani", "Mutton Biryani")),
    Category("dosa", "Dosa", ("Masala Dosa", "Mysore Masala Dosa")),
    Category("north-indian", "North Indian", ("Butter Chicken", "Paneer Butter Masala", "Dal Makhani", "Kadai Paneer",
                                              "Chole Bhature", "Aloo Paratha", "Rogan Josh", "Jeera Rice")),
    Category("chinese", "Chinese", ("Chilli Paneer", "Kung Pao Chicken", "Veg Manchurian", "Veg Hakka Noodles",
                                    "Schezwan Fried Rice", "Egg Fried Rice")),
    Category("idli", "Idli", ("Idli Sambar",)),
    Category("paneer", "Paneer", ("Kadai Paneer", "Paneer Butter Masala", "Chilli Paneer", "Paneer Tikka Salad", "Paneer Biryani")),
    Category("chaat", "Chaat", ("Bhel Puri", "Pani Puri", "Sprouts Chaat")),
    Category("thali", "Thali", ("Veg Thali (Coastal)",)),
    Category("paratha", "Paratha", ("Aloo Paratha",)),
    Category("noodles", "Noodles", ("Veg Hakka Noodles",)),
    Category("fried-rice", "Fried rice", ("Schezwan Fried Rice", "Egg Fried Rice")),
    Category("chole-bhature", "Chole bhature", ("Chole Bhature",)),
    Category("vada", "Vada", ("Medu Vada",)),
    Category("pav-bhaji", "Pav bhaji", ("Pav Bhaji",)),
    Category("street-food", "Street food", ("Vada Pav", "Dabeli", "Pav Bhaji", "Pani Puri", "Bhel Puri", "Chicken Kathi Roll")),
    Category("south-indian", "South Indian", ("Mysore Masala Dosa", "Medu Vada", "Idli Sambar", "Rava Upma", "Lemon Rice",
                                              "Masala Dosa", "Chettinad Chicken")),
    Category("rolls", "Rolls", ("Chicken Kathi Roll",)),
    Category("chicken", "Chicken", ("Butter Chicken", "Chettinad Chicken", "Hyderabadi Chicken Biryani", "Kung Pao Chicken",
                                    "Chicken Kathi Roll", "Grilled Chicken Bowl")),
    Category("mutton", "Mutton", ("Rogan Josh", "Mutton Biryani")),
    Category("seafood", "Fish & seafood", ("Prawn Curry", "Fish Fry", "Crab Masala")),
    Category("egg", "Egg", ("Egg Fried Rice", "Egg Biryani")),
    Category("dal", "Dal", ("Dal Makhani",)),
    Category("rice", "Rice", ("Lemon Rice", "Jeera Rice")),
    Category("upma", "Upma", ("Rava Upma",)),
    Category("khichdi", "Khichdi", ("Millet Khichdi",)),
    Category("salads", "Salads", ("Quinoa Salad", "Paneer Tikka Salad")),
    Category("healthy", "Healthy", ("Quinoa Salad", "Grilled Chicken Bowl", "Sprouts Chaat", "Millet Khichdi", "Paneer Tikka Salad")),
    Category("desserts", "Desserts", ("Chocolate Brownie", "Gulab Jamun", "Rasmalai", "Fruit Custard", "Peanut Chikki")),
    Category("gulab-jamun", "Gulab jamun", ("Gulab Jamun",)),
    Category("rasmalai", "Rasmalai", ("Rasmalai",)),
    Category("brownies", "Brownies", ("Chocolate Brownie",)),
    Category("indian-sweets", "Indian sweets", ("Rasmalai", "Gulab Jamun", "Peanut Chikki")),
)
BY_ID = {c.id: c for c in CATEGORIES}


def _orderable(ctx: Ctx):
    """Open restaurants in the user's city that deliver to them, with their dishes loaded."""
    rows = ctx.db.scalars(select(Restaurant).where(Restaurant.city == ctx.user.city)
                          .options(selectinload(Restaurant.dishes))).all()
    return [r for r in rows if r.is_open and deliverability(ctx, r)[0]]


def city_categories(ctx: Ctx) -> list[CategoryOut]:
    """The categories this user can order from now, in the carousel's order. `bases`: the category's base dishes
    that have a safe, orderable dish, in the category's own order (the tile shows a photo of one of them)."""
    profiles = profiles_for(ctx)
    safe_by_base: dict[str, set[str]] = {}  # base dish -> restaurant ids with a safe dish of it
    dishes_by_base: dict[str, int] = {}
    for r in _orderable(ctx):
        for d in r.dishes:
            if verdict(profiles, d).safe:
                safe_by_base.setdefault(d.base_name, set()).add(r.id)
                dishes_by_base[d.base_name] = dishes_by_base.get(d.base_name, 0) + 1
    out = []
    for c in CATEGORIES:
        bases = [b for b in c.bases if b in safe_by_base]
        if not bases:
            continue
        places = set().union(*(safe_by_base[b] for b in bases))
        out.append(CategoryOut(id=c.id, label=c.label, bases=bases, restaurant_count=len(places),
                               dish_count=sum(dishes_by_base[b] for b in bases)))
    return out


def category_page(ctx: Ctx, category_id: str) -> CategoryPage:
    """One category: the matching dishes that are safe for this user at open restaurants that deliver to them,
    best rated first, and those restaurants as cards (each card's dish options are its matching safe dishes).
    Unsafe and closed ones are counted, never listed: the page answers "what can I order", nothing else."""
    c = BY_ID.get(category_id)
    if c is None:
        raise NotFound("CATEGORY_NOT_FOUND", f"No category {category_id!r}.", next_step="GET /api/categories lists them.")
    profiles = profiles_for(ctx)
    bases = set(c.bases)
    cards, dishes = [], []
    unsafe = 0
    for r in _orderable(ctx):
        match = [d for d in r.dishes if d.base_name in bases]
        safe = [d for d in match if verdict(profiles, d).safe]
        unsafe += len(match) - len(safe)
        if not safe:
            continue
        km = distance_km(ctx, r)
        card = restaurant_card(ctx, r, profiles, candidates=safe, matched=sorted({d.base_name for d in safe}))
        # the card's photo shows the category's dish: one safe dish per base, best rated first
        best: dict[str, object] = {}
        for d in sorted(safe, key=lambda d: (-d.rating, d.price, d.id)):
            best.setdefault(d.base_name, d)
        # then the restaurant's other safe dishes: the page prefers the category's dish (matched_dishes), and uses
        # another only to avoid showing one photo on neighbouring cards
        mine = [PhotoDish(id=d.id, name=d.name, price=d.price) for d in best.values()]
        extra = [p for p in photo_dishes(r, profiles) if p.id not in {m.id for m in mine}]
        cards.append(RestaurantCardView(**card.model_dump(), photo_dishes=mine + extra))
        dishes.extend(dish_view(d, km, profiles, raining=ctx.raining) for d in safe)
    cards.sort(key=lambda k: (-k.rating, k.eta.low_min, k.id))
    dishes.sort(key=lambda v: (-v.rating, v.total_if_ordered_alone, v.id))
    return CategoryPage(id=c.id, label=c.label, city=ctx.user.city, profile=profile_summary(ctx, profiles),
                        restaurants=cards, dishes=dishes, hidden_unsafe_dishes=unsafe)
