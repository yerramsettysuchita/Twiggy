"""D1 mood to meal: "I feel like ..." -> 3 safe picks, each with its reasons.

A mood is a name for one of the existing discovery modes (catalog.search_restaurants `mode=`), so it adds no new
ranking and no new safety logic:
- every pick comes from a search that already applies the user's diet and allergens (check_dish in the commerce
  layer), only from open restaurants that deliver to the user, and each pick is from a different restaurant;
- each pick shows its final total (food + delivery + GST, the honest bill) and its delivery time;
- the reasons are the mode's own note for that dish plus the dish's own "why" lines; nutrition words stay
  "Estimated"/"Approximate" (decision 4) and never decide safety.
When fewer than 3 picks exist, it says so honestly instead of relaxing anything. When none exist because no
restaurant keeps the mood's hours (late night where nothing is open past midnight), it lists the 3 safe
restaurants that open earliest, with their hours, instead of an empty answer.
The user's own limits (max_total, max_eta: Genie passes them) narrow the search; they are never widened.
"""

from __future__ import annotations

from ..models import Dish
from ..schemas import MoodOpening, MoodOut, MoodPick, SearchIn
from . import catalog
from .context import Ctx
from .errors import InvalidInput

# mood -> (label, existing discovery mode, the line that explains the mood)
MOODS: dict[str, tuple[str, str, str]] = {
    "comfort": ("Comfort food", "rainy_day", "Warm, familiar food"),
    "light": ("Something light", "calorie_smart", "Lighter on calories (estimated)"),
    "protein": ("Protein, please", "protein_forward", "More protein (estimated)"),
    "hurry": ("In a hurry", "fastest", "Among the quickest to reach you"),
    "budget": ("Easy on the wallet", "best_value", "Good rating for the price"),
    "late": ("Late-night hunger", "late_night", "Open late"),
}
PICKS = 3


def mood_to_meal(ctx: Ctx, mood: str, max_total: int | None = None, max_eta: int | None = None) -> MoodOut:
    if mood not in MOODS:
        raise InvalidInput("UNKNOWN_MOOD", f"Unknown mood {mood!r}. Try one of: {', '.join(MOODS)}.")
    label, mode, line = MOODS[mood]
    found = catalog.search_restaurants(ctx, SearchIn(mode=mode, limit=20, max_total=max_total, max_eta=max_eta))
    profiles = catalog.profiles_for(ctx)
    # one pick per restaurant; prefer different dishes (three Fruit Custards is not a choice), then fill if needed
    candidates: list[tuple] = []
    for card in found.restaurants:
        dish_id = card.lead_dish_id or (card.dish_options[0].id if card.dish_options else None)
        if not card.can_order or not dish_id:
            continue
        d = ctx.db.get(Dish, dish_id)
        if d is None:
            continue
        v = catalog.dish_view(d, card.distance_km, profiles, raining=ctx.raining)
        if v.safe and _within(v, max_total, max_eta):  # the search already did both; checked again here, cheaply
            candidates.append((card, d, v))
    chosen = []
    for distinct in (True, False):
        for c in candidates:
            if len(chosen) == PICKS:
                break
            if c in chosen or (distinct and c[1].base_name in {x[1].base_name for x in chosen}):
                continue
            chosen.append(c)
    picks: list[MoodPick] = []
    for card, d, v in chosen:
        reasons = [line] + ([card.mode_note] if card.mode_note else []) + [w for w in v.why if w not in (line, card.mode_note)]
        picks.append(MoodPick(
            dish_id=d.id, dish_name=d.name, restaurant_id=card.id, restaurant_name=card.name, cuisine=card.cuisine,
            price=d.price, total_if_ordered_alone=v.total_if_ordered_alone, eta=v.eta, veg_type=d.veg_type,
            rating=d.rating, reasons=reasons[:3],
        ))
    note = None
    opens: list[MoodOpening] = []
    if not picks:
        hours = mood == "late" and not found.restaurants  # the only mood that depends on opening hours
        why = " (no restaurant here is open past midnight)" if hours else ""
        note = f"No safe picks for this mood in {ctx.user.city} right now{why}; nothing was relaxed to fill the list."
        if hours:
            opens = _opens_earliest(ctx, profiles, max_total, max_eta)
            if opens:
                note += " These safe places open earliest."
    elif len(picks) < PICKS:
        note = (f"Only {len(picks)} safe pick{'' if len(picks) == 1 else 's'} for this mood in {ctx.user.city} "
                "right now; nothing was relaxed to fill the list.")
    diet = {"veg": "vegetarian diet", "eggetarian": "eggetarian diet", "jain": "Jain diet"}.get(ctx.user.diet, "diet")
    return MoodOut(mood=mood, label=label, mode=mode, picks=picks, note=note, opens_earliest=opens,
                   safety=f"Every pick is checked against your {diet} and allergies, in code.")


def _opens_earliest(ctx: Ctx, profiles, max_total: int | None, max_eta: int | None) -> list[MoodOpening]:
    """The 3 restaurants with the earliest opening time (open_hours start, then rating), each with one dish that
    is safe for the user. open_hours is display data (ARCHITECTURE.md, trade-offs), so this only informs; it never refuses."""
    found = catalog.search_restaurants(ctx, SearchIn(limit=50, include_closed=False, max_total=max_total,
                                                     max_eta=max_eta))
    rows = []
    for card in found.restaurants:
        dish_id = card.lead_dish_id or (card.dish_options[0].id if card.dish_options else None)
        d = ctx.db.get(Dish, dish_id) if card.can_order and dish_id else None
        if d is None:
            continue
        v = catalog.dish_view(d, card.distance_km, profiles, raining=ctx.raining)
        if v.safe and _within(v, max_total, max_eta):
            rows.append((card, d, v))
    rows.sort(key=lambda x: (_start(x[0].open_hours), -x[0].rating, x[0].id))
    return [MoodOpening(restaurant_id=c.id, restaurant_name=c.name, cuisine=c.cuisine, open_hours=c.open_hours,
                        opens_at=_start(c.open_hours), dish_name=d.name, total_if_ordered_alone=v.total_if_ordered_alone)
            for c, d, v in rows[:PICKS]]


def _within(v, max_total: int | None, max_eta: int | None) -> bool:
    """The user's limits: the final total, and the TOP of the ETA range (decisions 1 and 3)."""
    return (max_total is None or v.total_if_ordered_alone <= max_total) and (max_eta is None or v.eta.high_min <= max_eta)


def _start(open_hours: str | None) -> str:
    return (open_hours or "").split("-")[0].strip() or "99:99"
