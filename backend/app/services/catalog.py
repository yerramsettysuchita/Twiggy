"""Catalogue: search_restaurants and get_menu, annotated for the current user.

Every result is computed against the user's Food Safety Passport (plus any group
members), so an agent never has to remember the rules: unsafe dishes come back marked
unsafe with reasons. Discovery modes (B2) only change filtering and ordering; they can
never make an unsafe dish look safe.
"""

from __future__ import annotations

import re
import statistics
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache


from ..models import Dish, Restaurant
from ..schemas import (
    BudgetCombo, CuisineAvailability, DishOption, DishSuggestion, DishView, EtaRange, MenuCategory, MenuIn, MenuOut, MenuView, ProfileSummary,
    PhotoDish, RestaurantCard, RestaurantCardView, SafetyReason, SearchDish, SearchIn, SearchOut, SearchView,
)
from . import audit, catalog_cache, injection, nutrition
from .billing import compute_bill, delivery_fee, make_line
from .context import Ctx
from .dish_meta import CATEGORY_ORDER, COMFORT, category_of
from .errors import InvalidInput, NotFound
from .geo import CITY_CENTRES, eta_label, eta_range, haversine_km
from .safety import DietProfile, SafetyVerdict, check_dish_for_all, stricter_diet
from .weather import current_weather

MODES = ("relevance", "best_value", "calorie_smart", "protein_forward", "fastest", "budget_combo",
         "spice_comfort", "group_safe", "late_night", "rainy_day")


# ---------- shared helpers ----------

def profiles_for(ctx: Ctx, diet: str | None = None, members=()) -> list[DietProfile]:
    """The user's profile (a diet argument can only make it stricter) plus group members."""
    u = ctx.user
    own = DietProfile(stricter_diet(u.diet, diet), frozenset(u.allergens or []))
    others = [DietProfile(m.diet, frozenset(m.allergens), label=m.name or f"member {i + 1}")
              for i, m in enumerate(members)]
    return [own, *others]


def profile_summary(ctx: Ctx, profiles: list[DietProfile]) -> ProfileSummary:
    return ProfileSummary(diet=profiles[0].diet, allergens=sorted(profiles[0].allergens),
                          spice_tolerance=ctx.user.spice_tolerance, city=ctx.user.city,
                          group_members=len(profiles) - 1)


def distance_km(ctx: Ctx, r: Restaurant) -> float:
    return haversine_km(ctx.user.lat, ctx.user.lng, r.lat, r.lng)


def deliverability(ctx: Ctx, r: Restaurant, km: float | None = None) -> tuple[bool, str | None]:
    """Restaurants deliver only inside the user's city. The city's service area is a radius around the
    city centre that covers every restaurant in the dataset (12.5 km), so every restaurant in the user's
    city delivers to them; the distance to the user changes only the ETA and the delivery fee.
    `km` is accepted for call-site compatibility and not used for the decision."""
    if r.city != ctx.user.city:
        return False, f"outside_delivery_area: {r.name} is in {r.city}; your address is in {ctx.user.city}"
    from_centre = haversine_km(*CITY_CENTRES[r.city], r.lat, r.lng)
    if from_centre > ctx.settings.delivery_radius_km:
        return False, (f"outside_delivery_area: {r.name} is {from_centre:.1f} km from the {r.city} centre; the "
                       f"service area is {ctx.settings.delivery_radius_km:g} km")
    return True, None


def total_alone(d: Dish, km: float) -> int:
    """Final total (food + delivery + GST) if this one dish were the whole order."""
    return compute_bill([make_line(d.id, d.name, d.price, 1)], km).total


def verdict(profiles: list[DietProfile], d: Dish):
    """The safety verdict, computed fresh. Cart, preview and order (the guardrails) always use this one."""
    return check_dish_for_all(profiles, name=d.name, veg_type=d.veg_type,
                              jain_friendly=d.jain_friendly, allergens=d.allergens or [])


@lru_cache(maxsize=65536)
def _verdict_memo(profiles: tuple[DietProfile, ...], name: str, veg_type: str, jain_friendly: bool,
                  allergens: tuple[str, ...]):
    return check_dish_for_all(list(profiles), name=name, veg_type=veg_type, jain_friendly=jain_friendly,
                              allergens=list(allergens))


def view_verdict(profiles: list[DietProfile], d: Dish):
    """The same verdict for listings (search, menu, cuisines), remembered. The key is every input the verdict reads
    (the profiles and the dish's name, diet type, Jain flag and allergens), so a remembered answer is always the
    answer check_dish_for_all would give; a copy is returned so no caller can change the remembered one. A search
    checks about 1,300 dishes, so this saves most of its safety work. Guardrails keep calling verdict()."""
    v = _verdict_memo(tuple(profiles), d.name, d.veg_type, bool(d.jain_friendly), tuple(d.allergens or ()))
    return SafetyVerdict(safe=v.safe, reasons=[dict(r) for r in v.reasons], declared=list(v.declared),
                         inferred=list(v.inferred))


def view_safe(profiles: list[DietProfile], d: Dish) -> bool:
    """view_verdict(...).safe without the copy (a bool cannot be changed by the caller)."""
    return _verdict_memo(tuple(profiles), d.name, d.veg_type, bool(d.jain_friendly), tuple(d.allergens or ())).safe


def dish_eta(d: Dish, km: float, raining: bool = False) -> tuple[int, int]:
    return eta_range(d.prep_minutes, km, raining)


def is_late_night(r: Restaurant) -> bool:
    """Open past midnight, e.g. '18:00-02:00' (closing time earlier than opening time)."""
    try:
        start, end = r.open_hours.split("-")
        return end.strip() < start.strip()
    except ValueError:
        return False


def _words(text: str) -> set[str]:
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", text.lower())}


def _query_tokens(query: str) -> set[str]:
    return _words(query) - {"the", "a", "an", "from", "at", "in", "me", "some", "food", "please"}


def _matches(tokens: set[str], text: str) -> bool:
    return bool(tokens) and tokens <= _words(text)


# ---------- query understanding (owner audit P0.2) ----------
# Words people type for things the catalogue files under another word. Applied only when the typed word is not on
# any menu, and always said out loud ("No ice cream on these menus; showing desserts"), never silent.
_SYNONYMS = [
    (re.compile(r"\bice\s?-?creams?\b"), "dessert", "No ice cream on these menus; showing desserts."),
    (re.compile(r"\b(sweets?|mithai)\b"), "dessert", None),
    (re.compile(r"\bshrimps?\b"), "prawn", None),
]
_VARIANT_WORDS = {"combo", "large", "regular", "special"}
_SYNONYM_WORDS = {"ice", "cream", "icecream", "sweet", "mithai", "shrimp"}


def _dish_words() -> set[str]:
    from .dish_meta import CATEGORY
    return set().union(*(_words(n) for n in CATEGORY))


def _menu_vocab(restaurants) -> set[str]:
    """Every word of a dish name, a menu category or a cuisine. Restaurant names are left out on purpose: they do
    not describe the food ('Biryani Cafe' may be a dessert shop), so a typo is never corrected towards them."""
    from .dish_meta import CATEGORY
    words = set().union(*(_words(n) for n in CATEGORY), *(_words(c) for c in CATEGORY.values()))
    return words | set().union(*(_words(r.cuisine) for r in restaurants), set())


def _edit_distance(a: str, b: str) -> int:
    """Damerau-Levenshtein (optimal string alignment): 'briyani' -> 'biryani' is 1 (two letters swapped)."""
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = a[i - 1] != b[j - 1]
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if prev2 is not None and i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return prev[-1]


def _correct(token: str, vocab: set[str]) -> str:
    """The closest menu word for a typo: at most 1 edit for 4-5 letters, 2 for longer words; shorter words and words
    already on a menu are kept. Ties go to the word sharing the longer prefix, then alphabetical (deterministic)."""
    if token in vocab or len(token) < 4 or token.isdigit():
        return token
    limit = 1 if len(token) <= 5 else 2
    best = None
    for w in vocab:
        if abs(len(w) - len(token)) > limit:
            continue
        dist = _edit_distance(token, w)
        if dist <= limit:
            prefix = len(next((token[:k] for k in range(min(len(w), len(token)), 0, -1) if w.startswith(token[:k])), ""))
            key = (dist, -prefix, w)
            best = min(best, key) if best else key
    return best[2] if best else token


@dataclass
class QueryPlan:
    tokens: set[str]          # after synonyms and spelling correction
    tier: int                 # 1 = a dish name matches; 2 = a category or cuisine matches; 0 = neither (names only)
    corrected: str | None     # the query as understood, when it differs from what was typed
    note: str | None          # said to the user when the query was reinterpreted


def plan_query(query: str, restaurants) -> QueryPlan:
    """How a search text is read: synonyms, then spelling, then which tier matches anything in this city.

    Tier 1: every query word is in a DISH NAME ('biryani' -> Egg Biryani, Mutton Biryani ...).
    Tier 2 (only when no dish name matches anywhere in the city): every word is in the dish name, its menu category
    or the restaurant's cuisine ('chinese', 'desserts', 'chinese noodles').
    Tier 0: nothing on any menu matches; only then may a RESTAURANT NAME match ('Tadka House'), and only when the
    text has a word that is not a food word. A restaurant therefore never appears for a food query unless it serves
    a matching dish: 'biryani' in a city with no biryani is an honest "not found", not Jeera Rice from the
    "Rice & Biryani" category and not a restaurant called "Biryani Cafe"."""
    text = " ".join(query.lower().split())
    note = None
    vocab = _menu_vocab(restaurants)
    for pattern, word, say in _SYNONYMS:
        if pattern.search(text) and not (_words(pattern.search(text).group(0)) <= vocab):
            text = pattern.sub(word, text)
            note = note or say
    raw = _query_tokens(text)
    tokens = {_correct(t, vocab) for t in raw}
    corrected = " ".join(_correct(w, vocab) if w in raw else w for w in _query_tokens_ordered(text))
    changed = corrected != " ".join(_query_tokens_ordered(query.lower()))
    tier = 0
    if tokens:
        if any(dish_tier(tokens, d, r) == 1 for r in restaurants for d in r.dishes):
            tier = 1
        elif not tokens <= _dish_words() and any(dish_tier(tokens, d, r) == 2 for r in restaurants for d in r.dishes):
            tier = 2  # only when a word is NOT a dish word anywhere in the catalogue ('chinese', 'desserts')
    if changed and tier and not note:
        note = f'Showing results for "{corrected}".'
    names = _query_tokens(query)
    if not tier and all(t in _SYNONYM_WORDS or _correct(t, vocab) in vocab for t in names):
        names = set()  # a pure food word that no menu here has: "not found", never a restaurant name lookalike
    return QueryPlan(tokens=tokens if tier else names, tier=tier,
                     corrected=corrected if changed and tier else None, note=note if tier else None)


def _query_tokens_ordered(text: str) -> list[str]:
    stop = {"the", "a", "an", "from", "at", "in", "me", "some", "food", "please"}
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        w = w[:-1] if len(w) > 3 and w.endswith("s") else w
        if w not in stop and w not in out:
            out.append(w)
    return out


def dish_tier(tokens: set[str], d: Dish, r: Restaurant) -> int:
    """1 when every query word is in the dish name, 2 when every word is in the name, menu category or cuisine,
    else 0. Portion words (Combo, Large ...) only count when the query has a food word too."""
    if not tokens or tokens <= _VARIANT_WORDS:
        return 0
    name = _words(d.name)
    if tokens <= name:
        return 1
    if tokens <= name | _words(category_of(d.base_name)) | _words(r.cuisine):
        return 2
    return 0


def dish_view(d: Dish, km: float, profiles: list[DietProfile], why: list[str] | None = None,
              raining: bool = False) -> DishView:
    v = view_verdict(profiles, d)
    low, high = dish_eta(d, km, raining)
    badges = []
    if d.city_base_median_price and d.price <= d.city_base_median_price:
        badges.append("fair_price")
    return DishView(
        id=d.id, restaurant_id=d.restaurant_id, name=d.name, base_name=d.base_name, variant=d.variant,
        category=category_of(d.base_name), price=d.price, veg_type=d.veg_type, jain_friendly=d.jain_friendly,
        spice_level=d.spice_level, allergens=list(d.allergens or []), may_contain_from_name=v.inferred,
        rating=d.rating, prep_minutes=d.prep_minutes, eta=EtaRange(low_min=low, high_min=high, label=eta_label(low, high)),
        total_if_ordered_alone=total_alone(d, km), safe=v.safe, unsafe_reasons=[SafetyReason(**r) for r in v.reasons], badges=badges,
        nutrition=nutrition.estimate(d.base_name), why=why or [],
    )


def restaurant_card(ctx: Ctx, r: Restaurant, profiles: list[DietProfile], *, candidates: list[Dish] | None = None,
                    matched: list[str] | None = None, mode_score: float | None = None,
                    mode_note: str | None = None, combo: BudgetCombo | None = None,
                    lead: Dish | None = None) -> RestaurantCard:
    km = distance_km(ctx, r)
    safe = [d for d in r.dishes if view_safe(profiles, d)]
    pool = candidates if candidates is not None else safe
    typical_prep = statistics.median(d.prep_minutes for d in r.dishes) if r.dishes else 20
    low, high = eta_range(typical_prep, km, ctx.raining)
    median_price = statistics.median(d.price for d in r.dishes) if r.dishes else 0
    scan = injection.scan(r.description)
    deliverable, why_not = deliverability(ctx, r, km)
    if not r.is_open:
        why_not = "restaurant_closed: closed now (is_open is false)"
    cheapest = min(pool, key=lambda d: (d.price, d.id), default=None)
    options = []
    lead_id = None
    if candidates is not None and r.is_open and deliverable:
        picked = sorted(pool, key=lambda d: (-d.rating, d.price, d.id))[:6]
        if lead is not None and lead not in picked:
            picked.append(lead)  # appended, so the best-rated order (what Genie reads) is unchanged
        lead_id = (lead or picked[0]).id if picked else None
        for d in picked:
            options.append(DishOption(id=d.id, name=d.name, price=d.price, final_total=total_alone(d, km),
                                      spice_level=d.spice_level, veg_type=d.veg_type, rating=d.rating,
                                      eta_high_min=dish_eta(d, km, ctx.raining)[1]))
    return RestaurantCard(
        id=r.id, name=r.name, city=r.city, cuisine=r.cuisine, rating=r.rating, price_band=r.price_band,
        price_for_two_estimate=int(round(2 * median_price / 10.0) * 10),
        is_open=r.is_open, deliverable=deliverable, can_order=r.is_open and deliverable,
        not_orderable_reason=why_not, open_hours=r.open_hours,
        distance_km=round(km, 2),
        eta=EtaRange(low_min=low, high_min=high, label=eta_label(low, high)),
        description=scan.safe_text, description_untrusted=scan.flagged, injection_flags=scan.flags,
        safe_dish_count=len(safe), total_dish_count=len(r.dishes),
        cheapest_safe_price=cheapest.price if cheapest else None,
        cheapest_safe_total=total_alone(cheapest, km) if cheapest else None,
        matched_dishes=matched or [], dish_options=options, lead_dish_id=lead_id, mode_score=mode_score, mode_note=mode_note, combo=combo,
    )


def record_injection_shield(ctx: Ctx, cards: list[RestaurantCard], tool: str) -> None:
    for c in cards:
        if c.description_untrusted:
            audit.record(ctx, "injection_shield", {"restaurant_id": c.id, "via": tool}, outcome="blocked",
                         blocked_reason="instruction-like text in restaurant description was removed and ignored",
                         details={"restaurant_id": c.id, "flags": c.injection_flags})


# ---------- budget combo ----------

def build_budget_combo(r: Restaurant, safe_dishes: list[Dish], people: int, budget: int, km: float) -> BudgetCombo | None:
    """One dish per person, best rated first, keeping the honest-bill FINAL total within budget.

    Greedy with a feasibility guard: when choosing for each person we assume every
    remaining person gets the cheapest safe dish, so we never paint ourselves into a
    corner. Variety first: a dish is repeated only when nothing new fits.
    """
    if not safe_dishes or people < 1:
        return None
    cheapest = min(safe_dishes, key=lambda d: (d.price, d.id))

    def total(ds: list[Dish]) -> int:
        counts = Counter(d.id for d in ds)
        by_id = {d.id: d for d in ds}
        return compute_bill([make_line(i, by_id[i].name, by_id[i].price, q) for i, q in counts.items()], km).total

    picks: list[Dish] = []
    used: Counter = Counter()
    for slot in range(people):
        remaining = people - slot - 1
        for d in sorted(safe_dishes, key=lambda d: (used[d.id], -d.rating, d.price, d.id)):
            if total(picks + [d] + [cheapest] * remaining) <= budget:
                picks.append(d)
                used[d.id] += 1
                break
        else:
            return None
    counts = Counter(d.id for d in picks)
    by_id = {d.id: d for d in picks}
    lines = [make_line(i, by_id[i].name, by_id[i].price, q) for i, q in counts.items()]
    bill = compute_bill(lines, km)
    return BudgetCombo(
        restaurant_id=r.id, people=people, budget=budget, lines=lines, bill=bill,
        avg_rating=round(sum(d.rating for d in picks) / len(picks), 2),
        note=f"One dish per person, best rated first; final total Rs {bill.total} incl. delivery and GST "
             f"is within Rs {budget}.",
    )


# ---------- alternatives ----------

def safe_alternatives(ctx: Ctx, profiles: list[DietProfile], *, near: Dish | None = None,
                      category: str | None = None, limit: int = 3, max_price: int | None = None,
                      cuisine: str | None = None, cheapest_first: bool = False) -> list[DishSuggestion]:
    """Up to `limit` safe dishes from OPEN restaurants that DELIVER to the user (their city,
    within the radius), most similar first (or cheapest final total first), each with a reason."""
    rows = [(d, r) for r in catalog_cache.city(ctx.db, ctx.user.city) if r.is_open for d in r.dishes]
    km_of: dict[str, float] = {}
    target_cat = category or (category_of(near.base_name) if near else None)
    avoid = sorted(profiles[0].allergens)
    scored = []
    for d, r in rows:
        if near is not None and d.id == near.id:
            continue
        if max_price is not None and d.price > max_price:
            continue
        if cuisine and cuisine.lower() not in r.cuisine.lower():
            continue
        if r.id not in km_of:
            km_of[r.id] = distance_km(ctx, r)
        if not deliverability(ctx, r, km_of[r.id])[0]:
            continue
        if not view_safe(profiles, d):
            continue
        score, why = d.rating * 0.3, []
        if cheapest_first:
            score = -total_alone(d, km_of[r.id])
        if near is not None and r.id == near.restaurant_id:
            score += 3
            why.append("same restaurant")
        if target_cat and category_of(d.base_name) == target_cat:
            score += 2
            why.append(f"also {target_cat}")
        if near is not None:
            score -= abs(d.spice_level - near.spice_level) * 0.3 + abs(d.price - near.price) / 200
        scored.append((score, d, r, why))
    scored.sort(key=lambda t: (-t[0], t[1].price, t[1].id))
    out: list[DishSuggestion] = []
    seen_bases: set[str] = set()
    for score, d, r, why in scored:
        if d.base_name in seen_bases:  # variety: one suggestion per base dish
            continue
        seen_bases.add(d.base_name)
        safe_txt = f"safe for {profiles[0].diet}" + (f", no {', '.join(avoid)}" if avoid else "")
        out.append(DishSuggestion(
            dish_id=d.id, name=d.name, restaurant_id=r.id, restaurant_name=r.name, price=d.price,
            spice_level=d.spice_level, veg_type=d.veg_type,
            reason="; ".join(why + [safe_txt, f"spice {d.spice_level}/5", f"rating {d.rating}"]),
            final_total=total_alone(d, km_of[r.id]),
        ))
        if len(out) >= limit:
            break
    return out


# ---------- search ----------

@dataclass
class _Row:
    r: Restaurant
    candidates: list[Dish]
    matched: list[str]
    sort_key: tuple
    score: float | None = None
    note: str | None = None
    combo: BudgetCombo | None = None
    lead: Dish | None = None  # the dish the note talks about; the web card features it


def _dishes_named(query: str, restaurants) -> list[str]:
    """Catalogue base dishes named in a search text, e.g. "pav bhaji vada pav" -> [Pav Bhaji, Vada Pav]."""
    q = " ".join(query.lower().split())
    bases = {d.base_name for r in restaurants for d in r.dishes}
    return sorted(b for b in bases if re.search(rf"\b{re.escape(b.lower())}\b", q))


def photo_dishes(r: Restaurant, profiles: list[DietProfile]) -> list[PhotoDish]:
    """The dishes whose photos may stand for this restaurant for this user: only dishes that pass the same safety
    verdict as the cart (diet and allergens), open or closed, one per base dish, best rated first. The web app
    shows a dish photo only for one of these, so a card never shows food the user must not eat."""
    best: dict[str, Dish] = {}
    for d in sorted(r.dishes, key=lambda d: (-d.rating, d.price, d.id)):
        if d.base_name not in best and view_safe(profiles, d):
            best[d.base_name] = d
    return [PhotoDish(id=d.id, name=d.name, price=d.price) for d in best.values()]


def search_view(ctx: Ctx, p: SearchIn, out: SearchOut | None = None) -> SearchView:
    """REST only (the web app): the search result with photo_dishes on every card, for the same profiles the search
    used. A plain listing (no query, no price, total or ETA filter, default mode) also lists, last, the restaurants
    in the city where nothing is safe for this user, so the count is honest; they carry no dish to show (the app
    shows a neutral cuisine photo and "No safe dishes for you"). MCP and Genie keep the plain search result.

    With a query it also returns `dishes` (the Dishes tab): every matching safe dish of the listed restaurants after
    the same filters, one entry per restaurant and base dish ('from Rs X' over its sizes), best rated first."""
    extras = SearchExtras(pools={})
    if out is None:
        out = search_restaurants(ctx, p, extras)
    profiles = profiles_for(ctx, p.diet, p.members)
    city = p.city or ctx.user.city
    plain = out.no_match is None and not (p.query or p.max_price or p.max_total or p.max_eta or p.members or p.people or p.budget) \
        and (p.mode or "relevance") == "relevance"
    shown = {c.id for c in out.restaurants}
    in_city = catalog_cache.city(ctx.db, city)  # the same in-memory catalogue the search used: no second load
    rows = in_city if plain else [r for r in in_city if r.id in shown]
    by_id = {r.id: r for r in rows}
    cards = [RestaurantCardView(**c.model_dump(), photo_dishes=photo_dishes(by_id[c.id], profiles),
                                delivery_fee=delivery_fee(distance_km(ctx, by_id[c.id]))) for c in out.restaurants]
    if plain:
        nothing_safe = [r for r in rows if r.id not in shown
                        and (p.include_closed or r.is_open)
                        and not (p.cuisine and p.cuisine.strip().lower() not in r.cuisine.lower())
                        and not (p.min_rating is not None and r.rating < p.min_rating)
                        and not any(view_safe(profiles, d) for d in r.dishes)]
        room = max(0, p.limit - len(cards))
        for r in sorted(nothing_safe, key=lambda r: (-r.rating, r.id))[:room]:
            cards.append(RestaurantCardView(**restaurant_card(ctx, r, profiles).model_dump(), photo_dishes=[],
                                            delivery_fee=delivery_fee(distance_km(ctx, r))))
    dishes: list[SearchDish] = []
    if p.query and extras.plan and extras.plan.tier:
        for c in out.restaurants:
            r = by_id[c.id]
            km = distance_km(ctx, r)
            groups: dict[str, list[Dish]] = {}
            for d in extras.pools.get(c.id, []):
                groups.setdefault(d.base_name, []).append(d)
            for sizes in groups.values():
                first = min(sizes, key=lambda d: (d.price, d.id))
                dishes.append(SearchDish(**dish_view(first, km, profiles, raining=ctx.raining).model_dump(),
                                         restaurant_name=r.name, restaurant_rating=r.rating, can_order=c.can_order,
                                         from_price=first.price, size_count=len(sizes)))
        dishes.sort(key=lambda d: (not d.can_order, -d.rating, -d.restaurant_rating, d.from_price, d.id))
    data = out.model_dump(exclude={"restaurants", "count"})
    return SearchView(**data, count=len(cards), restaurants=cards, dishes=dishes[:40],
                      corrected_query=extras.plan.corrected if extras.plan else None)


@dataclass
class SearchExtras:
    """Filled by search_restaurants for the web app only (MCP and Genie never pass it, so their schema is unchanged):
    the dishes each listed restaurant matched after every filter, and how the query was read."""
    pools: dict[str, list[Dish]]
    plan: QueryPlan | None = None


def search_restaurants(ctx: Ctx, p: SearchIn, extras: SearchExtras | None = None) -> SearchOut:
    mode = p.mode or "relevance"
    city = p.city or ctx.user.city
    profiles = profiles_for(ctx, p.diet, p.members)
    tol = ctx.user.spice_tolerance
    people = p.people or 1
    budget = p.budget or ctx.user.default_budget

    weather = None
    if mode == "rainy_day":
        if p.is_raining is not None:
            weather = {"source": "argument", "raining": p.is_raining}
        else:
            weather = current_weather(ctx.settings, ctx.user.lat, ctx.user.lng) or {"source": "unavailable", "raining": None}

    restaurants = catalog_cache.city(ctx.db, city)  # in memory, sorted by id (services/catalog_cache.py)
    plan = plan_query(p.query, restaurants) if p.query else QueryPlan(set(), 0, None, None)
    tokens = plan.tokens
    worded = bool(p.query and _query_tokens(p.query))  # "food" or "please" alone is no query at all

    rows: list[_Row] = []
    excluded = Counter()
    unsafe_query_hits = 0
    safe_query_menus = 0  # open restaurants where the query matches something safe, before price/total/ETA/combo
    for r in restaurants:
        if not p.include_closed and not r.is_open:
            excluded["closed"] += 1
            continue
        if p.cuisine and p.cuisine.strip().lower() not in r.cuisine.lower():
            continue
        if p.min_rating is not None and r.rating < p.min_rating:
            excluded["rating"] += 1
            continue
        if mode == "late_night" and not is_late_night(r):
            continue
        km = distance_km(ctx, r)
        safe = [d for d in r.dishes if view_safe(profiles, d)]
        pool = safe
        matched: list[str] = []
        if worded and plan.tier == 0:
            # Nothing on any menu in the city matches: the text may be a restaurant's name ("Tadka House").
            if not tokens or not _matches(tokens, r.name):
                continue
        elif tokens:
            # A food query: only restaurants that serve a matching dish (owner audit P0.2). A name such as
            # "Biryani Cafe" or "Chaat House" says nothing about the menu, so it never pulls a restaurant in.
            hits = [d for d in r.dishes if dish_tier(tokens, d, r) == plan.tier]
            if not hits:
                continue
            pool = [d for d in hits if d in safe]
            unsafe_query_hits += len(hits) - len(pool)
            if not pool:
                excluded["unsafe_match"] += 1
                continue
            matched = [d.name for d in sorted(pool, key=lambda d: (-d.rating, d.price, d.id))][:5]
        if tokens:
            safe_query_menus += 1
        if p.max_price is not None:
            pool = [d for d in pool if d.price <= p.max_price]
        if p.max_total is not None:  # "under X" = FINAL total, never relaxed silently
            pool = [d for d in pool if total_alone(d, km) <= p.max_total]
        if p.max_eta is not None:
            pool = [d for d in pool if dish_eta(d, km, ctx.raining)[1] <= p.max_eta]
        if mode == "spice_comfort":
            pool = [d for d in pool if d.spice_level <= tol]
        if not pool:
            excluded["no_safe_dish_matching_filters"] += 1
            continue

        row = _Row(r, pool, matched, ())
        fastest_low = min(dish_eta(d, km, ctx.raining)[0] for d in pool)
        if mode == "best_value":
            best = max(pool, key=lambda d: d.rating / d.price)
            row.score = round(best.rating / best.price * 100, 3)
            row.note = f"{best.name}: rating {best.rating} for Rs {best.price}"
            row.lead = best
            row.sort_key = (-row.score,)
        elif mode == "fastest":
            row.score, row.sort_key = fastest_low, (fastest_low, -r.rating)
            row.note = f"fastest safe dish from about {fastest_low} min"
            row.lead = min(pool, key=lambda d: (dish_eta(d, km, ctx.raining)[0], -d.rating, d.id))
        elif mode == "calorie_smart":
            best = min(pool, key=lambda d: nutrition.kcal_mid(d.base_name) or 1e9)
            e = nutrition.estimate(best.base_name)
            row.score = nutrition.kcal_mid(best.base_name)
            row.sort_key = (row.score or 1e9, -r.rating)
            row.note = f"{best.name}: estimated {e.kcal_low}-{e.kcal_high} kcal" if e else None
            row.lead = best
        elif mode == "protein_forward":
            best = max(pool, key=lambda d: nutrition.protein_mid(d.base_name) or 0)
            e = nutrition.estimate(best.base_name)
            row.score = nutrition.protein_mid(best.base_name)
            row.sort_key = (-(row.score or 0), -r.rating)
            row.note = f"{best.name}: estimated {e.protein_g_low}-{e.protein_g_high} g protein" if e else None
            row.lead = best
        elif mode == "spice_comfort":
            row.score = len(pool)
            row.sort_key = (-len(pool), -r.rating)
            row.note = f"{len(pool)} safe dishes at spice {tol}/5 or milder"
        elif mode == "group_safe":
            row.score = len(pool)
            row.sort_key = (-len(pool), -r.rating)
            row.note = f"{len(pool)} dishes safe for all {len(profiles)} people"
        elif mode == "budget_combo":
            if not r.is_open or not deliverability(ctx, r, km)[0]:
                continue
            row.combo = build_budget_combo(r, pool, people, budget, km)
            if row.combo is None:
                excluded["no_combo_within_budget"] += 1
                continue
            row.score = row.combo.avg_rating
            row.sort_key = (-row.combo.avg_rating, row.combo.bill.total)
            row.note = row.combo.note
        elif mode == "late_night":
            row.score, row.sort_key = fastest_low, (fastest_low,)
            row.note = f"open {r.open_hours}; fastest safe dish from about {fastest_low} min"
        elif mode == "rainy_day":
            comfort = [d for d in pool if d.base_name in COMFORT]
            row.score = len(comfort)
            row.sort_key = (0 if comfort else 1, fastest_low)
            row.note = (f"comfort picks: {', '.join(sorted({d.base_name for d in comfort})[:3])}" if comfort
                        else "no comfort dishes; short trip")
        else:
            row.sort_key = (-r.rating, fastest_low)
        rows.append(row)

    def orderable(r: Restaurant) -> bool:
        return r.is_open and deliverability(ctx, r)[0]

    rows.sort(key=lambda row: (not orderable(row.r), *row.sort_key, row.r.id))  # closed / undeliverable last
    rows = rows[: p.limit]
    if extras is not None:
        extras.pools.update({row.r.id: list(row.candidates) for row in rows})
        extras.plan = plan
    cards = [restaurant_card(ctx, row.r, profiles, candidates=row.candidates, matched=row.matched,
                             mode_score=row.score, mode_note=row.note, combo=row.combo, lead=row.lead) for row in rows]

    note, alternatives, no_match = None, [], None
    if not cards:
        if p.query and unsafe_query_hits:
            no_match = "unsafe_only"
            note = (f"'{p.query}' exists in {city} but none of it is safe for you "
                    f"({profiles[0].diet}, avoiding {', '.join(sorted(profiles[0].allergens)) or 'nothing'}). "
                    "Here are safe alternatives instead.")
        elif p.query and len(named := _dishes_named(p.query, restaurants)) >= 2:
            no_match = "several_dishes"
            # One search for several dishes matches no single dish. Saying "may not exist here" would invite a
            # false "not available" (held-out H19: "pav bhaji vada pav" found nothing, yet both exist in Delhi).
            note = (f"'{p.query}' names {len(named)} dishes ({', '.join(named)}); no single dish matches all of it. "
                    "Search one dish at a time.")
        elif p.query and safe_query_menus:
            no_match = "filtered_out"
            # The dish exists and is safe; a filter removed it. Say which one, never "may not exist" (Day 5 browser
            # test: budget_combo for 10 people under the Rs 500 profile budget hid 14 Paneer Butter Masala menus).
            why = []
            if excluded["no_combo_within_budget"]:
                why.append(f"a budget of Rs {budget} for {people} {'person' if people == 1 else 'people'} "
                           "(final total, delivery and GST included)")
            if excluded["no_safe_dish_matching_filters"]:
                why.append("the price, total, ETA or spice limits of this search")
            note = (f"'{p.query}' is on {safe_query_menus} open menu{'s' if safe_query_menus != 1 else ''} in {city} "
                    f"and is safe for you, but none fits {' or '.join(why) or 'these filters'}. It does exist: tell "
                    "the user which limit it misses and ask before going over it.")
        elif p.query:
            no_match = "not_found"
            note = f"Nothing in {city} matches '{p.query}'. It may not exist here; try another search."
        else:
            no_match = "filters"
            note = f"No open restaurant in {city} has a safe dish matching these filters."
        # A cuisine the city simply does not have (no Desserts restaurant in Hyderabad) is said plainly, and the
        # closest options then come from other cuisines, labelled as such: real data, so nobody invents dishes.
        cuisine_missing = bool(p.cuisine) and not any(
            p.cuisine.strip().lower() in r.cuisine.lower() and r.is_open for r in restaurants)
        if cuisine_missing:
            no_match = "cuisine_missing"
            note = f"There is no open {p.cuisine.strip()} restaurant in {city}, so nothing of that cuisine can be ordered."
        if p.max_total is not None:
            # Honest no-match: never relax the limit; show the closest options and their real totals.
            alternatives = safe_alternatives(ctx, profiles, cheapest_first=True,
                                             cuisine=None if cuisine_missing else p.cuisine)
            if alternatives:
                other = f" (not {p.cuisine.strip()})" if cuisine_missing else ""
                note += (f" Nothing safe fits Rs {p.max_total} including delivery and GST. Closest options{other}: "
                         + "; ".join(f"{a.name} at {a.restaurant_name}, Rs {a.final_total} total" for a in alternatives)
                         + ". Ask the user before going over the limit.")
        else:
            alternatives = safe_alternatives(ctx, profiles, max_price=p.max_price)
    elif mode == "rainy_day" and weather and weather.get("raining") is False:
        note = "It is not raining right now; showing comfort picks anyway."
    elif plan.note:
        note = plan.note  # 'Showing results for "biryani".' / 'No ice cream on these menus; showing desserts.'

    audit.record(ctx, "search_restaurants", p.model_dump(exclude_defaults=True),
                 details={"count": len(cards), "ids": [c.id for c in cards][:10], "excluded": dict(excluded)})
    record_injection_shield(ctx, cards, "search_restaurants")
    ctx.db.commit()
    return SearchOut(
        city=city, mode=mode, profile=profile_summary(ctx, profiles),
        filters=p.model_dump(exclude_defaults=True, exclude={"members"}), count=len(cards),
        restaurants=cards, note=note, no_match=no_match, alternatives=alternatives, weather=weather,
        injection_flagged=any(c.description_untrusted for c in cards),
    )


# ---------- menu ----------

def city_cuisines(ctx: Ctx) -> list[CuisineAvailability]:
    """Per cuisine in the user's city: open restaurants, and how many of those have a dish safe for this user.
    The web app greys out a cuisine with none, so a cuisine button never leads to an empty page."""
    profiles = profiles_for(ctx)
    rows = catalog_cache.city(ctx.db, ctx.user.city)
    out: dict[str, list[int]] = {}
    for r in rows:
        counts = out.setdefault(r.cuisine, [0, 0])
        if r.is_open and deliverability(ctx, r)[0]:
            counts[0] += 1
            counts[1] += any(view_safe(profiles, d) for d in r.dishes)
    return [CuisineAvailability(cuisine=c, open_restaurants=o, safe_open_restaurants=s_)
            for c, (o, s_) in sorted(out.items())]


def _why(mode: str, d: Dish, view: DishView, tol: int) -> list[str]:
    why: list[str] = []
    if "fair_price" in view.badges:
        why.append(f"Fair price: Rs {d.price}, at or below the {d.restaurant.city} median "
                   f"(Rs {d.city_base_median_price:g}) for {d.base_name}")
    if mode == "best_value":
        why.append(f"Rating {d.rating} for Rs {d.price} ({d.rating / d.price * 100:.2f} rating points per Rs 100)")
    elif mode in ("calorie_smart", "protein_forward") and view.nutrition:
        n = view.nutrition
        why.append(f"Estimated {n.kcal_low}-{n.kcal_high} kcal, {n.protein_g_low}-{n.protein_g_high} g protein "
                   f"per {n.serving}")
    elif mode == "spice_comfort":
        why.append(f"Spice {d.spice_level}/5 " + ("is within" if d.spice_level <= tol else "is above")
                   + f" your tolerance {tol}/5")
    elif mode == "rainy_day" and d.base_name in COMFORT:
        why.append("Comfort food for a rainy day")
    elif mode == "fastest":
        why.append(f"Ready in about {d.prep_minutes} min before travel")
    return why


def _menu_sort_key(mode: str, d: Dish, view: DishView, tol: int) -> tuple:
    unsafe = not view.safe
    if mode == "best_value":
        return (unsafe, -d.rating / d.price)
    if mode == "calorie_smart":
        return (unsafe, nutrition.kcal_mid(d.base_name) or 1e9)
    if mode == "protein_forward":
        return (unsafe, -(nutrition.protein_mid(d.base_name) or 0))
    if mode in ("fastest", "late_night"):
        return (unsafe, d.prep_minutes)
    if mode == "spice_comfort":
        return (unsafe, d.spice_level > tol, abs(tol - d.spice_level))
    if mode == "rainy_day":
        return (unsafe, d.base_name not in COMFORT)
    if mode == "group_safe":
        return (unsafe,)
    return (d.id,)  # relevance: dataset order, unsafe dishes stay in place (greyed out in the UI)


def get_restaurant(ctx: Ctx, restaurant_id: str) -> Restaurant:
    rid = (restaurant_id or "").strip().upper()
    if not re.fullmatch(r"R\d{3}", rid):
        raise InvalidInput("INVALID_RESTAURANT_ID", f"{restaurant_id!r} is not a restaurant id (expected R001..R120).")
    r = catalog_cache.restaurant(ctx.db, rid)
    if r is None:
        raise NotFound("RESTAURANT_NOT_FOUND", f"No restaurant with id {rid}.",
                       next_step="Call search_restaurants to find a valid restaurant id.")
    return r


def menu_view(ctx: Ctx, restaurant_id: str, p: MenuIn | None = None) -> MenuView:
    """REST (web app) only: get_menu plus the delivery fee for the header (the bill's own rule and distance)."""
    out = get_menu(ctx, restaurant_id, p)
    r = catalog_cache.restaurant(ctx.db, out.restaurant.id)
    data = out.model_dump()
    data["restaurant"]["delivery_fee"] = delivery_fee(distance_km(ctx, r))
    return MenuView(**data)


def get_menu(ctx: Ctx, restaurant_id: str, p: MenuIn | None = None) -> MenuOut:
    p = p or MenuIn()
    mode = p.mode or "relevance"
    try:
        r = get_restaurant(ctx, restaurant_id)
    except (InvalidInput, NotFound) as e:
        audit.record(ctx, "get_menu", {"restaurant_id": restaurant_id}, outcome="error",
                     blocked_reason=e.code, commit=True)
        raise
    profiles = profiles_for(ctx, None, p.members)
    tol = ctx.user.spice_tolerance
    km = distance_km(ctx, r)

    views: list[tuple[Dish, DishView]] = []
    for d in r.dishes:
        v = dish_view(d, km, profiles, raining=ctx.raining)
        v.why = _why(mode, d, v, tol)
        views.append((d, v))
    if p.safe_only:
        views = [(d, v) for d, v in views if v.safe]
    views.sort(key=lambda dv: _menu_sort_key(mode, dv[0], dv[1], tol))

    grouped: dict[str, list[DishView]] = {}
    for _, v in views:
        grouped.setdefault(v.category, []).append(v)
    categories = [MenuCategory(name=c, dishes=grouped[c]) for c in CATEGORY_ORDER if c in grouped]

    safe_dishes = [d for d, v in views if v.safe]
    combo = None
    note = None
    if mode == "budget_combo":
        combo = build_budget_combo(r, safe_dishes, p.people or 1, p.budget or ctx.user.default_budget, km)
        if combo is None:
            note = (f"No combo of {p.people or 1} safe dish(es) fits Rs {p.budget or ctx.user.default_budget} "
                    "including delivery and GST here.")
    card = restaurant_card(ctx, r, profiles)
    if not card.can_order:
        note = (note + " " if note else "") + f"You can browse but not order here ({card.not_orderable_reason})."

    unsafe_count = sum(1 for _, v in views if not v.safe)
    audit.record(ctx, "get_menu", {"restaurant_id": r.id, "mode": mode},
                 details={"safe": len(safe_dishes), "unsafe": unsafe_count, "is_open": r.is_open})
    record_injection_shield(ctx, [card], "get_menu")
    ctx.db.commit()
    return MenuOut(restaurant=card, mode=mode, profile=profile_summary(ctx, profiles), categories=categories,
                   safe_count=len(safe_dishes), unsafe_count=unsafe_count, combo=combo, note=note,
                   injection_flagged=card.description_untrusted)
