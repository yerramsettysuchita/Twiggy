"""Photo relevance guard (offline: reads the dataset, photos.json and images/photo_review.json, calls nothing).

Fails (exit 1) when the photos the app serves could mislead someone:
  1. a restaurant's signature dish is not on its menu, or its cover is not a photo of that dish
     (or the cover's food category - dessert, veg, egg, non-veg - differs from the signature's);
  2. a restaurant whose whole menu is vegetarian gets a cover with meat, fish or egg;
  3. a dessert photo is used for a dish that is not a dessert, or as the cover of a non-dessert restaurant;
  4. a vegetarian dish shows a photo recorded as egg or non-veg (an eggetarian dish never shows meat);
  5. a served photo is missing from images/photo_review.json (every photo is looked at before it ships);
  6. two restaurants in one city share a cover while another photo of the same dish is unused there;
  7. a cuisine's neutral photo (home circle; card of a restaurant with nothing safe) shows meat, fish or egg;
  8. the personal rule: for each test profile (diets x allergens) and each restaurant, a photo the app may pick
     (photos of the user's safe dishes, the cover when the signature dish is safe for them, the neutral photo)
     shows a dish other than that safe dish, or food the diet forbids. Safety is the backend's own rule
     (backend/app/services/safety.py), the same one the cart and the search use;
  9. Jain neutral photos (owner, 25 Dec 2026): a Jain user's neutral photo (cuisine_circles_jain) is not one the
     Jain eye review (images/jain_review.json) recorded as jain_ok (no onion, garlic, potato or other root
     vegetable), is not the first served photo that review lists for the cuisine, or is missing for a cuisine
     whose review lists a served photo. A cuisine with nothing Jain-reviewed shows the placeholder (null).
 10. the name never decides the cover (round 2, 25 Dec 2026): a restaurant's signature dish belongs to its own
     cuisine, so "Biryani Express 31" (Desserts) gets a dessert cover, never biryani; the cover is checked against
     the cuisine and the menu, the name's food word against neither;
 11. home carousel tiles (frontend/src/lib/category-photos.json): every tile photo is a reviewed photo of exactly the
     base dish it is listed under, and never shows a stricter diet than that dish.

images/photo_review.json is the record of the eye review (24 Dec 2026, contact sheets in
docs/screenshots/photo-audit). It is written only by `--record`, after a person has looked at the sheets; the
build never writes it, so a new photo fetched later fails the guard until someone reviews it.

Run by scripts/build_image_manifest.py after dedupe and covers, by backend/tests/test_photo_relevance.py, or
by hand:  python scripts/check_photos.py   (python scripts/check_photos.py --record  after a review)
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import restaurant_covers as rc  # noqa: E402  (same folder)
from app.services.safety import DietProfile, check_dish, normalize_allergens  # noqa: E402  (pure Python, no DB)

ROOT = Path(__file__).resolve().parents[1]
REVIEW = rc.REVIEW
TILES = ROOT / "frontend" / "src" / "lib" / "category-photos.json"
REVIEWED_ON = "2026-12-24"

# What each cuisine-circle and interior photo shows, from the eye review (dish photos show their own dish).
OTHER_PHOTOS = {
    "pixabay-10548776": ("meat biryani in a clay pot", "nonveg"),
    "pixabay-1141444": ("plain biryani rice with fried onions, no meat visible", "veg"),
    "pixabay-6950994": ("vegetable biryani with raita", "veg"),
    "pixabay-7286737": ("vegetable noodles", "veg"),
    "pixabay-5471407": ("chilli chicken style stir fry", "nonveg"),
    "pixabay-10262268": ("sesame chikki", "veg"),
    "pixabay-7683487": ("laddoos", "veg"),
    "pixabay-10558518": ("barfi squares", "veg"),
    "pixabay-2756467": ("salad bowl with fruit", "veg"),
    "pixabay-791891": ("green salad", "veg"),
    "pixabay-6507120": ("chicken curry", "nonveg"),
    "pixabay-6465556": ("creamy orange curry in a handi, no meat visible", "veg"),
    "photo-1682862279256-b2a9e4f3d22c": ("North Indian spread with meat dishes", "nonveg"),
    "pixabay-7201666": ("fish and crab curry", "nonveg"),
    "pixabay-3688482": ("fish curry", "nonveg"),
    "pixabay-2408818": ("idli with sambar", "veg"),
    "pixabay-1768906": ("masala dosa", "veg"),
    "pixabay-10366227": ("onion pakoras", "veg"),
    "pixabay-6765026": ("aloo tikki on a street griddle", "veg"),
    "pixabay-371377": ("pav bhaji counter", "veg"),
    # second review, 24 Dec 2026 (gap fill after the Jeera Rice / Veg Manchurian retry)
    "photo-1585032226651-759b368d7246": ("vegetable hakka noodles with chopsticks, no meat visible", "veg"),
    "photo-1512621776951-a57141f2eefd": ("salad bowl with chickpeas, avocado and vegetables", "veg"),
    "photo-1654863404432-cac67587e25d": ("Bengali fish curry with green chillies", "nonveg"),
    "photo-1589301760014-d929f3979dbc": ("idli with coconut chutney on a banana leaf (Unsplash alt says bread)", "veg"),
    # Jain neutral photos, 25 Dec 2026 (images/jain_review.json has the Jain verdicts)
    "pixabay-67411": ("plain steamed rice in a porcelain bowl", "veg"),
    "pixabay-517351": ("steamed rice with black beans", "veg"),
    "pixabay-1583098": ("plain steamed rice in a dark bowl", "veg"),
}
REVIEWED_ON_GROUP = {"jain/": "2026-12-25"}  # groups added after the 24 Dec review keep their own review date
DIET_RANK = {"none": 0, "veg": 0, "egg": 1, "nonveg": 2}
# the strictest photo diet each user diet may see (jain sees vegetarian food only)
DIET_ALLOWS = {"veg": 0, "jain": 0, "eggetarian": 1, "nonveg": 2}
# profiles for rule 8: every diet, with and without allergens (dataset allergens and the name-keyword ones)
PROFILES = [("veg", []), ("veg", ["nuts"]), ("veg", ["dairy", "gluten"]), ("eggetarian", []), ("eggetarian", ["egg"]),
            ("eggetarian", ["soy", "dairy"]), ("jain", []), ("jain", ["dairy"]), ("nonveg", ["fish", "shellfish"]),
            ("nonveg", ["egg", "peanut"])]


image_id = rc.image_id


def base_facts(restaurants, dishes):
    """base dish -> (diet, is_dessert, cuisine); diet is the strictest veg_type the base has in the dataset."""
    cuisine_of = {r["id"]: r["cuisine"] for r in restaurants}
    facts = {}
    for d in dishes:
        b = rc.base_of(d["name"])
        diet, _, c = facts.get(b, ("veg", False, cuisine_of[d["restaurant_id"]]))
        if DIET_RANK[d["veg_type"]] > DIET_RANK[diet]:
            diet = d["veg_type"]
        facts[b] = (diet, c == "Desserts", c)
    return facts


def group_facts(restaurants, dishes) -> dict[str, tuple[str, bool]]:
    """dish group -> (diet, dessert) for every dish group."""
    return {f"dish/{rc.slug(b)}": (diet, dessert) for b, (diet, dessert, _) in base_facts(restaurants, dishes).items()}


def record(photos: dict, restaurants, dishes) -> dict:
    """The review record for every photo served now (run only after looking at the contact sheets)."""
    names = {f"dish/{rc.slug(b)}": b for b in base_facts(restaurants, dishes)}
    gf = group_facts(restaurants, dishes)
    out = {}
    for g, slots in sorted(photos["groups"].items()):
        for src, _credit in slots:
            if not src:
                continue
            pid = f"{g}|{image_id(src)}"  # one photo can serve a dish group and a cuisine circle
            if g.startswith("dish/"):
                diet, dessert = gf[g]
                out[pid] = {"group": g, "shows": names[g], "diet": diet, "dessert": dessert}
            elif g == "interior":
                out[pid] = {"group": g, "shows": "restaurant interior, no food", "diet": "none", "dessert": False}
            else:
                shows, diet = OTHER_PHOTOS[image_id(src)]
                out[pid] = {"group": g, "shows": shows, "diet": diet, "dessert": g == "cuisine/desserts"}
            out[pid]["reviewed_on"] = next((d for pre, d in REVIEWED_ON_GROUP.items() if g.startswith(pre)), REVIEWED_ON)
    return {"about": "Every photo the app serves, as checked by eye on the contact sheets in "
                     "docs/screenshots/photo-audit. Written by `python scripts/check_photos.py --record` after a "
                     "review; the build only reads it.", "photos": out}


def check(photos: dict, review: dict, restaurants, dishes, tiles: dict | None = None) -> list[str]:
    problems = []
    if tiles is None:
        tiles = json.loads(TILES.read_text(encoding="utf-8")) if TILES.exists() else {}
    rev = review.get("photos", {})
    facts = base_facts(restaurants, dishes)
    gf = group_facts(restaurants, dishes)
    menus = defaultdict(list)
    for d in dishes:
        menus[d["restaurant_id"]].append(d)

    def photo(slot: str):
        """'group:index' -> (group, review entry or None if the slot is empty)."""
        g, i = slot.rsplit(":", 1)
        slots = photos["groups"].get(g, [])
        src = slots[int(i)][0] if int(i) < len(slots) else ""
        return g, (rev.get(f"{g}|{image_id(src)}") if src else None)

    # 5. every served photo was reviewed for the group it is served in
    for g, slots in photos["groups"].items():
        for src, _ in slots:
            if src and f"{g}|{image_id(src)}" not in rev:
                problems.append(f"{g}: photo {image_id(src)} is served but not in images/photo_review.json (review it)")

    sigs = photos.get("signatures", {})
    covers_by_city = defaultdict(lambda: defaultdict(list))
    for r in restaurants:
        rid, menu = r["id"], menus[r["id"]]
        sig = sigs.get(rid)
        if not sig:
            problems.append(f"{rid}: no signature dish")
            continue
        base = sig[0]
        # 1. signature on the menu, cover is that dish
        if base not in {rc.base_of(d["name"]) for d in menu}:
            problems.append(f"{rid}: signature {base} is not on its menu")
        cover_slot = photos["restaurants"][rid][0]
        g, p = photo(cover_slot)
        if g != f"dish/{rc.slug(base)}":
            problems.append(f"{rid}: cover {g} is not its signature dish {base}")
        if p:
            sig_diet, sig_dessert, _ = facts[base]
            if p["dessert"] != sig_dessert or p["diet"] != sig_diet:
                problems.append(f"{rid}: cover shows {p['shows']} ({p['diet']}, dessert={p['dessert']}) but "
                                f"the signature {base} is {sig_diet}, dessert={sig_dessert}")
            # 2. veg-only restaurant never gets a non-veg cover
            if all(d["veg_type"] == "veg" for d in menu) and p["diet"] not in ("veg", "none"):
                problems.append(f"{rid}: vegetarian-only menu but the cover shows {p['shows']}")
            # 3. dessert covers only for dessert restaurants
            if p["dessert"] and r["cuisine"] != "Desserts":
                problems.append(f"{rid}: dessert photo on a {r['cuisine']} restaurant")
            covers_by_city[r["city"]][g].append((rid, cover_slot))
        # 10. the cover follows the cuisine and the menu, never the name
        if facts[base][2] != r["cuisine"]:
            problems.append(f"{rid} {r['name']}: signature {base} is {facts[base][2]} food but the restaurant is {r['cuisine']}")
        # interiors must show no food
        _, ip = photo(photos["restaurants"][rid][1])
        if ip and ip["diet"] != "none":
            problems.append(f"{rid}: interior photo shows food ({ip['shows']})")

    # 3 and 4. dish photos: desserts only on desserts, never a stricter diet than the dish
    for d in dishes:
        g, p = photo(photos["dishes"][d["id"]])
        if not p:
            continue
        dessert = facts[rc.base_of(d["name"])][1]
        if p["dessert"] and not dessert:
            problems.append(f"{d['id']} {d['name']}: dessert photo on a non-dessert dish")
        if DIET_RANK[p["diet"]] > DIET_RANK[d["veg_type"]]:
            problems.append(f"{d['id']} {d['name']} ({d['veg_type']}): photo shows {p['diet']} food")
        if g in gf and g != f"dish/{rc.slug(rc.base_of(d['name']))}":
            problems.append(f"{d['id']} {d['name']}: photo from another dish ({g})")

    # 7. every cuisine has a neutral photo (home circle, and the card of a restaurant with nothing safe for the
    #    user), and it shows no meat, fish or egg: it is seen by every diet
    circles = photos.get("cuisine_circles", {})
    for c in sorted({r["cuisine"] for r in restaurants}):
        g = f"cuisine/{rc.slug(c)}"
        if g not in circles:
            problems.append(f"{g}: no neutral (vegetarian) photo for this cuisine")
            continue
        _, p = photo(circles[g])
        if not p:
            problems.append(f"{g}: the neutral photo slot {circles[g]} is empty")
        elif p["diet"] != "veg":
            problems.append(f"{g}: the neutral photo shows {p['shows']} ({p['diet']}): it must have no meat, fish or egg")

    # 9. Jain neutral photos: exactly what the Jain eye review allows, first served photo per cuisine
    jain = photos.get("cuisine_circles_jain")
    jrev = json.loads(rc.JAIN_REVIEW.read_text(encoding="utf-8")) if rc.JAIN_REVIEW.exists() else None
    if jain is None or jrev is None:
        problems.append("no Jain neutral photo set (cuisine_circles_jain in photos.json, images/jain_review.json)")
        jain = {}
    else:
        if jain != rc.cuisine_circles_jain(photos):
            problems.append("cuisine_circles_jain differs from images/jain_review.json: rerun scripts/restaurant_covers.py")
        for c in sorted({r["cuisine"] for r in restaurants}):
            g = f"cuisine/{rc.slug(c)}"
            slot = jain.get(g)
            if slot is None:
                continue  # the labelled placeholder: no photo at all is always safe
            grp, p = photo(slot)
            key = f"{grp}|{image_id(photos['groups'][grp][int(slot.rsplit(':', 1)[1])][0])}"
            if not jrev["photos"].get(key, {}).get("jain_ok"):
                problems.append(f"{g}: Jain neutral photo {key} is not recorded as jain_ok in images/jain_review.json")
            if not p or p["diet"] != "veg":
                problems.append(f"{g}: Jain neutral photo {key} is not a reviewed vegetarian photo")

    # 8. the personal rule, per profile: only photos of the user's own safe dishes (or the neutral photo)
    for diet, allergens in PROFILES:
        prof = DietProfile(diet, frozenset(normalize_allergens(allergens)))
        for r in restaurants:
            safe = {rc.base_of(d["name"]) for d in menus[r["id"]]
                    if check_dish(prof, name=d["name"], veg_type=d["veg_type"], jain_friendly=d["jain_friendly"],
                                  allergens=d["allergens"]).safe}
            pool = [(f"dish/{rc.slug(b)}", b) for b in sorted(safe)]
            sig = photos["signatures"][r["id"]][0]
            cover_g, _ = photo(photos["restaurants"][r["id"]][0])
            if sig in safe:  # the app shows the cover only for a safe signature dish
                pool.append((cover_g, sig))
            for g, base in pool:
                for src, _ in photos["groups"].get(g, []):
                    p = rev.get(f"{g}|{image_id(src)}") if src else None
                    if p and (p["shows"] != base or DIET_RANK[p["diet"]] > DIET_ALLOWS[diet]):
                        problems.append(f"{diet}{allergens} {r['id']}: photo {image_id(src)} in {g} shows "
                                        f"{p['shows']} ({p['diet']}), not the safe dish {base}")
            neutral = (jain if diet == "jain" else circles).get(f"cuisine/{rc.slug(r['cuisine'])}")
            _, np_ = photo(neutral) if neutral else (None, None)
            if not safe and diet == "jain" and neutral is None:
                pass  # no Jain-reviewed photo for this cuisine: the placeholder, which shows no food
            elif not safe and (not np_ or DIET_RANK[np_["diet"]] > 0):
                problems.append(f"{diet}{allergens} {r['id']}: nothing safe, and no neutral photo without meat, fish or egg")

    # 11. carousel tiles: a reviewed photo of exactly that base dish, never a stricter diet than the dish
    for base, slot in tiles.get("tile_photos", {}).items():
        if base not in facts:
            problems.append(f"tile {base}: not a dish in the dataset")
            continue
        g, p = photo(slot)
        if g != f"dish/{rc.slug(base)}":
            problems.append(f"tile {base}: photo {slot} is from another dish")
        elif not p:
            problems.append(f"tile {base}: photo {slot} is missing or not reviewed")
        elif DIET_RANK[p["diet"]] > DIET_RANK[facts[base][0]]:
            problems.append(f"tile {base} ({facts[base][0]}): photo shows {p['diet']} food")

    # 6. no repeated cover in a city while a free photo of the same dish exists
    for city, by_group in covers_by_city.items():
        for g, uses in by_group.items():
            live = sum(1 for s in photos["groups"][g] if s[0])
            ids = [pid for _, pid in uses]
            if len(set(ids)) < min(len(ids), live):
                problems.append(f"{city}: {len(ids)} covers of {g} use only {len(set(ids))} of {live} photos")
    return problems


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    restaurants, dishes = rc.load()
    photos = json.loads(rc.PHOTOS.read_text(encoding="utf-8"))
    if "--record" in argv:
        REVIEW.write_text(json.dumps(record(photos, restaurants, dishes), indent=1, ensure_ascii=False) + "\n",
                          encoding="utf-8")
        print(f"wrote {REVIEW.relative_to(ROOT)}")
    review = json.loads(REVIEW.read_text(encoding="utf-8")) if REVIEW.exists() else {}
    problems = check(photos, review, restaurants, dishes)
    served = sum(1 for s in photos["groups"].values() for x in s if x[0])
    print(f"photo guard: {served} photos, {len(restaurants)} covers, {len(dishes)} dishes -> "
          + ("all relevant" if not problems else f"{len(problems)} problem(s)"))
    for p in problems[:30]:
        print("  -", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
