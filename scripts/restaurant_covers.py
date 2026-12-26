"""Signature dish and cover photo for every restaurant (offline: reads the dataset and photos.json, calls nothing).

The dataset gives each restaurant a name, a cuisine and a 25-dish menu, but no "what is this place about". This
module decides it from real data only, in this order (owner's rule, 24 Dec 2026, with the owner's decision that
covers follow the MENU):

1. a food word in the restaurant name (Biryani, Dosa, Chaat, Sweet, Tiffin, Coastal, Dragon, Grill ...), but only
   when the menu really has that food. Menus follow the cuisine field, never the name: "Biryani Express 31" is a
   Desserts restaurant that sells no biryani, so a biryani cover would advertise a dish it cannot sell;
2. otherwise its cuisine: the dish that appears most on its menu (portion variants counted), which always belongs
   to the restaurant's cuisine (every base dish belongs to exactly one cuisine in this dataset);
3. ties: a vegetarian dish first (a cover is seen by every diet), then the best rated, then the name.

A signature dish with no reviewed photo yet (e.g. Veg Manchurian) falls to the next candidate in the same order,
so every restaurant shows real food it sells. The competition dataset is never edited: the result is written as
generated fields (signature_dish_base, signature_reason) into images/manifest.json and photos.json.

Cover = a photo of the signature dish. Within one city two restaurants never share a cover photo while another
photo of the same dish is free.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "backend" / "data" / "twiggy_genie_v1"
PHOTOS = ROOT / "frontend" / "src" / "lib" / "photos.json"
REVIEW = ROOT / "images" / "photo_review.json"
JAIN_REVIEW = ROOT / "images" / "jain_review.json"  # the Jain eye review of neutral photos (written by hand)

_VARIANT_RE = re.compile(r"\s\((Combo|Large|Regular|Special)\)$")
DESSERTS = r"gulab jamun|rasmalai|fruit custard|chocolate brownie|peanut chikki"
# food words that can appear in a restaurant name -> the dishes that word promises
NAME_FOODS = {
    "Biryani": r"biryani",
    "Dosa": r"dosa",
    "Chaat": r"chaat|pani puri|bhel puri|dabeli|pav bhaji|vada pav",
    "Sweet": DESSERTS,
    "Tiffin": r"idli|dosa|medu vada|upma",
    "Coastal": r"fish|prawn|crab|coastal",
    "Dragon": r"noodles|manchurian|schezwan|kung pao|chilli paneer|fried rice",
    "Grill": r"grilled|tikka|kathi",
    "Momos": r"momo",
    "Pizza": r"pizza",
}


def base_of(name: str) -> str:
    return _VARIANT_RE.sub("", name)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def image_id(src: str) -> str:
    """'/food/dish/x/pixabay-123.webp' -> 'pixabay-123'; an Unsplash URL -> 'photo-...'."""
    m = re.search(r"(photo-[0-9a-f-]+|pixabay-\d+|pexels-\d+)", src)
    return m.group(1) if m else src


def cuisine_circles(photos: dict, restaurants: list[dict], dishes: list[dict]) -> dict[str, str]:
    """cuisine group -> its neutral photo: the home-screen circle, and the card photo of a restaurant with nothing
    safe for the user. Always food without meat, fish or egg (every diet sees it): the first reviewed vegetarian
    photo of the cuisine, else (Seafood has only fish photos) a photo of the vegetarian dish that kitchens of that
    cuisine serve most often, a dish whose every variant in the dataset is vegetarian."""
    review = json.loads(REVIEW.read_text(encoding="utf-8")).get("photos", {}) if REVIEW.exists() else {}
    cuisine_of = {r["id"]: r["cuisine"] for r in restaurants}
    rank = {"veg": 0, "egg": 1, "nonveg": 2}
    strictest: dict[str, str] = {}
    served = defaultdict(Counter)  # cuisine slug -> base dish -> menu items
    for d in dishes:
        b = base_of(d["name"])
        if rank[d["veg_type"]] > rank.get(strictest.get(b, "veg"), 0):
            strictest[b] = d["veg_type"]
        strictest.setdefault(b, d["veg_type"])
        served[slug(cuisine_of[d["restaurant_id"]])][b] += 1
    out = {}
    for g, slots in photos["groups"].items():
        if not g.startswith("cuisine/"):
            continue
        live = [i for i, s in enumerate(slots) if s[0]]
        veg = [i for i in live if review.get(f"{g}|{image_id(slots[i][0])}", {}).get("diet") == "veg"]
        if veg:
            out[g] = f"{g}:{veg[0]}"
            continue
        for b, _n in sorted(served[g.split("/", 1)[1]].items(), key=lambda kv: (-kv[1], kv[0])):
            dg = f"dish/{slug(b)}"
            first = next((i for i, x in enumerate(photos["groups"].get(dg, [])) if x[0]), None)
            if strictest[b] == "veg" and first is not None:
                out[g] = f"{dg}:{first}"
                break
    return out


def cuisine_circles_jain(photos: dict) -> dict[str, str | None]:
    """cuisine group -> a Jain user's neutral photo: the first photo images/jain_review.json lists for the cuisine
    that is still served and recorded there as jain_ok (no onion, garlic, potato or other root vegetable, besides
    no meat, fish or egg). None when there is none: the app then shows the labelled placeholder."""
    review = json.loads(JAIN_REVIEW.read_text(encoding="utf-8")) if JAIN_REVIEW.exists() else {}
    ok = {k for k, v in review.get("photos", {}).items() if v.get("jain_ok") is True}
    out: dict[str, str | None] = {}
    for g in sorted(k for k in photos["groups"] if k.startswith("cuisine/")):
        out[g] = None
        for key in review.get("neutral", {}).get(g, []):
            group, pid = key.split("|", 1)
            i = next((i for i, x in enumerate(photos["groups"].get(group, [])) if x[0] and image_id(x[0]) == pid), None)
            if key in ok and i is not None:
                out[g] = f"{group}:{i}"
                break
    return out


def load() -> tuple[list[dict], list[dict]]:
    r = json.loads((DATASET / "restaurants.json").read_text(encoding="utf-8"))
    d = json.loads((DATASET / "dishes.json").read_text(encoding="utf-8"))
    return r, d


def name_word(name: str) -> str | None:
    return next((w for w in NAME_FOODS if re.search(rf"\b{w}\b", name)), None)


def candidates(restaurant: dict, menu: list[dict]) -> tuple[list[str], str, str | None]:
    """Base dishes in signature order, the rule that ordered them, and the name word (if the name has one)."""
    count = Counter(base_of(d["name"]) for d in menu)
    best = defaultdict(float)
    veg = {}
    for d in menu:
        b = base_of(d["name"])
        best[b] = max(best[b], d["rating"])
        veg[b] = veg.get(b, True) and d["veg_type"] == "veg"

    def order(bases):
        return sorted(bases, key=lambda b: (-count[b], not veg[b], -best[b], b))

    word = name_word(restaurant["name"])
    by_name = [b for b in count if word and re.search(NAME_FOODS[word], b, re.I)]
    if by_name:
        rest = [b for b in order(count) if b not in by_name]
        return order(by_name) + rest, "name", word
    return order(count), "menu", word


def signatures(restaurants, dishes, live: set[str]) -> dict[str, dict]:
    """restaurant id -> {base, reason, rule, name_word, name_food_on_menu}. `live` = dish groups with a photo."""
    menus = defaultdict(list)
    for d in dishes:
        menus[d["restaurant_id"]].append(d)
    out = {}
    for r in restaurants:
        menu = menus[r["id"]]
        order, rule, word = candidates(r, menu)
        count = Counter(base_of(d["name"]) for d in menu)
        pick = next((b for b in order if f"dish/{slug(b)}" in live), order[0])
        skipped = [b for b in order[: order.index(pick)]]
        if rule == "name":
            why = f'name says "{word}" and the menu has it: {pick} ({count[pick]} of {len(menu)} menu items)'
        else:
            why = f"{r['cuisine']}: the dish that appears most on its menu, {pick} ({count[pick]} of {len(menu)} items)"
            if word:
                why += f'; the name says "{word}" but the menu has no such dish (name/menu mismatch, data not changed)'
        if skipped:
            why += f"; {', '.join(skipped)} has no reviewed photo yet"
        out[r["id"]] = {"base": pick, "reason": why, "rule": rule, "name_word": word,
                        "name_food_on_menu": rule == "name" if word else None}
    return out


def assign_covers(photos: dict, restaurants, sig: dict[str, dict]) -> dict[str, str]:
    """restaurant id -> "dish/<base>:<index>": a photo of its signature dish, not repeated in a city when avoidable."""
    groups = photos["groups"]
    used: dict[tuple[str, str], Counter] = defaultdict(Counter)  # (city, group) -> photo index -> uses
    covers = {}
    for r in sorted(restaurants, key=lambda r: (r["city"], r["id"])):
        g = f"dish/{slug(sig[r['id']]['base'])}"
        live = [i for i, s in enumerate(groups.get(g, [])) if s[0]]
        if not live:
            covers[r["id"]] = f"{g}:0"  # no photo anywhere: the app shows the labelled placeholder
            continue
        start = int(hashlib.sha256(r["id"].encode()).hexdigest(), 16) % len(live)
        ring = live[start:] + live[:start]  # deterministic preference, then the least used in this city
        pick = min(ring, key=lambda i: used[(r["city"], g)][i])
        used[(r["city"], g)][pick] += 1
        covers[r["id"]] = f"{g}:{pick}"
    return covers


def main() -> dict[str, dict]:
    """Write signatures and covers into photos.json; return {id: {...signature, cover}} for the manifest."""
    restaurants, dishes = load()
    photos = json.loads(PHOTOS.read_text(encoding="utf-8"))
    live = {g for g, s in photos["groups"].items() if any(x[0] for x in s)}
    sig = signatures(restaurants, dishes, live)
    covers = assign_covers(photos, restaurants, sig)
    for rid, slot in covers.items():
        photos["restaurants"][rid][0] = slot
    photos["signatures"] = {rid: [s["base"], s["reason"]] for rid, s in sig.items()}
    photos["cuisine_circles"] = cuisine_circles(photos, restaurants, dishes)
    photos["cuisine_circles_jain"] = cuisine_circles_jain(photos)
    PHOTOS.write_text(json.dumps(photos, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    by_rule = Counter(s["rule"] for s in sig.values())
    mismatch = sum(1 for s in sig.values() if s["name_word"] and not s["name_food_on_menu"])
    print(f"signature dishes: {by_rule['name']} from the name, {by_rule['menu']} from the menu; "
          f"{mismatch} names promise a food their menu does not have (covers follow the menu)")
    return {rid: {**s, "cover": covers[rid]} for rid, s in sig.items()}


if __name__ == "__main__":
    main()
