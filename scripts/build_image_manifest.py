"""Build the food image manifest: real photos for every dish and restaurant.

The dataset has no images. This script:
1. derives the base dishes by stripping portion suffixes (46 base dishes);
2. plans 3 photos per base dish, 3 covers per cuisine and 20 restaurant interiors;
3. if PIXABAY_API_KEY (primary), PEXELS_API_KEY or UNSPLASH_ACCESS_KEY (last fallback) is set, fetches them:
   - Pixabay and Pexels: download once, centre-crop to 1.618:1, save WebP + JPG to frontend/public/food/
     (both licences allow commercial use; Pixabay's API terms ask for images to be stored on your own server
     instead of hotlinked). A file that already exists is never downloaded again;
   - Unsplash: stores the hotlink URL and calls the photo's download endpoint, because the
     Unsplash API guidelines require hotlinking and download tracking (no re-hosting);
4. assigns photos deterministically: index = sha256(dish_id or restaurant_id) mod N, so a
   dish always gets the same photo on every build and every machine;
5. writes images/manifest.json and CREDITS.md (photographer, source URL, licence);
6. verifies every one of the 3000 dishes and 120 restaurants resolves to an image slot.

Without keys it writes the full plan (images/IMAGE_PLAN.md + images/manifest.json with
status "planned"), downloads nothing, and says so. The frontend then shows its styled
placeholder for any slot without a file, so no image is ever broken.

Search results are cached in images/search_cache.json (Pixabay asks for 24 h caching; we keep them), so a
rerun calls no search API for a group it already has. Unsplash is used only for groups the other sources
cannot fill, and at most UNSPLASH_MAX_REQUESTS calls per run (their demo limit is 50 per hour).

Usage: python scripts/build_image_manifest.py [--force]
Keys are read from the environment / repo .env and are never printed.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "backend" / "data" / "twiggy_genie_v1"
OUT_DIR = ROOT / "frontend" / "public" / "food"
IMAGES_DIR = ROOT / "images"
MANIFEST = IMAGES_DIR / "manifest.json"
SEARCH_CACHE = IMAGES_DIR / "search_cache.json"
CURATION = IMAGES_DIR / "curation.json"  # photos rejected after a visual review, and better queries
UNSPLASH_MAX_REQUESTS = 38  # under 40 per ROLLING hour across runs, as agreed (logged in search_cache.json)
PLAN_MD = IMAGES_DIR / "IMAGE_PLAN.md"
CREDITS = ROOT / "CREDITS.md"
CREDITS_OTHER = ROOT / "docs" / "credits_other.md"

PHOTOS_PER_DISH = 3
COVERS_PER_CUISINE = 3
INTERIORS = 20
GOLDEN = 1.618
WIDTH = 800  # px; height = 800 / 1.618 = 494

_VARIANT_RE = re.compile(r"\s\((Combo|Large|Regular|Special)\)$")

# Search terms that find the right food photo more reliably than the bare dish name.
DISH_QUERIES = {
    "Aloo Paratha": "aloo paratha", "Bhel Puri": "bhel puri", "Butter Chicken": "butter chicken curry",
    "Chettinad Chicken": "chicken curry south indian", "Chicken Kathi Roll": "kathi roll",
    "Chilli Paneer": "chilli paneer", "Chocolate Brownie": "chocolate brownie", "Chole Bhature": "chole bhature",
    "Crab Masala": "crab curry", "Dabeli": "dabeli indian street food", "Dal Makhani": "dal makhani",
    "Egg Biryani": "egg biryani", "Egg Fried Rice": "egg fried rice", "Fish Fry": "fried fish indian",
    "Fruit Custard": "fruit custard", "Grilled Chicken Bowl": "grilled chicken bowl", "Gulab Jamun": "gulab jamun",
    "Hyderabadi Chicken Biryani": "chicken biryani", "Idli Sambar": "idli sambar", "Jeera Rice": "jeera rice",
    "Kadai Paneer": "kadai paneer", "Kung Pao Chicken": "kung pao chicken", "Lemon Rice": "lemon rice",
    "Masala Dosa": "masala dosa", "Medu Vada": "medu vada", "Millet Khichdi": "khichdi",
    "Mutton Biryani": "mutton biryani", "Mysore Masala Dosa": "dosa chutney", "Paneer Biryani": "paneer biryani",
    "Paneer Butter Masala": "paneer butter masala", "Paneer Tikka Salad": "paneer tikka salad",
    "Pani Puri": "pani puri", "Pav Bhaji": "pav bhaji", "Peanut Chikki": "peanut brittle",
    "Prawn Curry": "prawn curry", "Quinoa Salad": "quinoa salad", "Rasmalai": "rasmalai", "Rava Upma": "upma",
    "Rogan Josh": "lamb curry", "Schezwan Fried Rice": "schezwan fried rice", "Sprouts Chaat": "sprouts salad",
    "Vada Pav": "vada pav", "Veg Dum Biryani": "vegetable biryani", "Veg Hakka Noodles": "hakka noodles",
    "Veg Manchurian": "veg manchurian", "Veg Thali (Coastal)": "south indian thali",
}
CUISINE_QUERIES = {
    "Biryani": "biryani pot", "Chinese": "indo chinese food", "Desserts": "indian sweets",
    "Healthy": "healthy salad bowl", "North Indian": "north indian food", "Seafood": "seafood curry",
    "South Indian": "south indian breakfast", "Street Food": "indian street food",
}
INTERIOR_QUERY = "indian restaurant interior"
# Extra neutral photos for Jain users (owner, 25 Dec 2026), only for cuisines whose existing photos all show onion,
# garlic, potato or another root vegetable. Plain rice is honest for both and has none of them. Each photo is
# looked at by eye before it can be served (images/jain_review.json, scripts/check_photos.py rule 9).
JAIN_QUERIES = {"Chinese": "rice bowl chopsticks", "Seafood": "rice banana leaf"}
JAIN_PHOTOS = 3

LICENCES = {
    "pixabay": ("Pixabay Content License (free for commercial use, no attribution required)",
                "https://pixabay.com/service/license-summary/"),
    "pexels": ("Pexels License (free for commercial use, attribution appreciated)", "https://www.pexels.com/license/"),
    "unsplash": ("Unsplash License (free for commercial use)", "https://unsplash.com/license"),
}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def pick(item_id: str, n: int) -> int:
    """Deterministic photo index for an id: same id, same photo, everywhere."""
    return int(hashlib.sha256(item_id.encode()).hexdigest(), 16) % n


def read_env(key: str) -> str:
    if os.environ.get(key) is not None:
        return os.environ[key].strip()
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith(f"{key}="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def load_dataset() -> tuple[list[dict], list[dict]]:
    restaurants = json.loads((DATASET / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((DATASET / "dishes.json").read_text(encoding="utf-8"))
    return restaurants, dishes


def base_of(name: str) -> str:
    return _VARIANT_RE.sub("", name)


def plan(restaurants: list[dict], dishes: list[dict]) -> dict:
    bases = sorted({base_of(d["name"]) for d in dishes})
    cuisines = sorted({r["cuisine"] for r in restaurants})
    missing = [b for b in bases if b not in DISH_QUERIES] + [c for c in cuisines if c not in CUISINE_QUERIES]
    if missing:
        raise SystemExit(f"no search query for: {missing}")
    groups = {f"dish/{slug(b)}": {"query": DISH_QUERIES[b], "count": PHOTOS_PER_DISH, "label": b} for b in bases}
    groups |= {f"cuisine/{slug(c)}": {"query": CUISINE_QUERIES[c], "count": COVERS_PER_CUISINE, "label": c}
               for c in cuisines}
    groups["interior"] = {"query": INTERIOR_QUERY, "count": INTERIORS, "label": "Restaurant interiors"}
    groups |= {f"jain/{slug(c)}": {"query": q, "count": JAIN_PHOTOS, "label": f"{c} (Jain neutral)"}
               for c, q in JAIN_QUERIES.items()}
    return {"bases": bases, "cuisines": cuisines, "groups": groups}


def assignments(restaurants, dishes, groups_photos: dict[str, list]) -> dict:
    """Map every dish and restaurant to (group, index). Works for planned and fetched photos."""
    def idx(group: str, item_id: str) -> int:
        # Fetched photos if we have them, otherwise the planned count, so the mapping is stable.
        n = len(groups_photos.get(group) or []) or PLANNED_COUNTS[group]
        return pick(item_id, n)

    dish_map = {d["id"]: {"group": f"dish/{slug(base_of(d['name']))}",
                          "index": idx(f"dish/{slug(base_of(d['name']))}", d["id"])} for d in dishes}
    rest_map = {r["id"]: {"cover": {"group": f"cuisine/{slug(r['cuisine'])}",
                                    "index": idx(f"cuisine/{slug(r['cuisine'])}", r["id"])},
                          "interior": {"group": "interior", "index": idx("interior", r["id"] + ":interior")}}
                for r in restaurants}
    return {"dishes": dish_map, "restaurants": rest_map}


PLANNED_COUNTS: dict[str, int] = {}


# ---------- fetching (only with keys) ----------

def _http():
    import httpx  # imported lazily so the no-key path needs no network library
    return httpx.Client(timeout=20.0, headers={"User-Agent": "TwiggyImageManifest/0.1"})


def search_pexels(client, key: str, query: str, n: int) -> list[dict]:
    r = client.get("https://api.pexels.com/v1/search", headers={"Authorization": key},
                   params={"query": query, "per_page": max(15, n * 3), "orientation": "landscape"})
    r.raise_for_status()
    out = []
    for p in r.json().get("photos", []):
        out.append({"source": "pexels", "id": str(p["id"]), "page_url": p["url"], "photographer": p["photographer"],
                    "photographer_url": p["photographer_url"], "download_url": p["src"]["large"],
                    "alt": p.get("alt") or query})
        if len(out) == n:
            break
    return out


def search_pixabay(client, key: str, query: str, n: int, food: bool, skip: set[str] = frozenset()) -> list[dict]:
    params = {"key": key, "q": query, "image_type": "photo", "orientation": "horizontal", "safesearch": "true",
              "per_page": 30, "min_width": WIDTH}
    if food:
        params["category"] = "food"
    r = client.get("https://pixabay.com/api/", params=params)
    r.raise_for_status()
    out = []
    for h in r.json().get("hits", []):
        if f"pixabay:{h['id']}" in skip:
            continue
        out.append({"source": "pixabay", "id": str(h["id"]), "page_url": h["pageURL"], "photographer": h["user"],
                    "photographer_url": f"https://pixabay.com/users/{h['user']}-{h['user_id']}/",
                    "download_url": h["largeImageURL"], "alt": h.get("tags") or query})
        if len(out) == n:
            break
    return out


def search_unsplash(client, key: str, query: str, n: int, skip: set[str] = frozenset()) -> list[dict]:
    r = client.get("https://api.unsplash.com/search/photos",
                   headers={"Authorization": f"Client-ID {key}", "Accept-Version": "v1"},
                   params={"query": query, "per_page": 20, "orientation": "landscape",
                           "content_filter": "high"})
    r.raise_for_status()
    out = []
    utm = "?utm_source=twiggy_genie&utm_medium=referral"
    for p in r.json().get("results", []):
        if f"unsplash:{p['id']}" in skip:
            continue
        out.append({"source": "unsplash", "id": p["id"], "page_url": p["links"]["html"] + utm,
                    "photographer": p["user"]["name"], "photographer_url": p["user"]["links"]["html"] + utm,
                    "hotlink_url": p["urls"]["raw"] + f"&w={WIDTH}&h={round(WIDTH / GOLDEN)}&fit=crop&fm=webp",
                    "download_location": p["links"]["download_location"],
                    "alt": p.get("alt_description") or query})
        if len(out) == n:
            break
    return out


def save_resized(client, url: str, dest_stem: Path) -> list[str]:
    from PIL import Image
    data = client.get(url).content
    img = Image.open(io.BytesIO(data)).convert("RGB")
    w, h = img.size
    target = GOLDEN
    if w / h > target:  # too wide: crop sides
        nw = int(h * target)
        img = img.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    else:  # too tall: crop top/bottom
        nh = int(w / target)
        img = img.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
    img = img.resize((WIDTH, round(WIDTH / GOLDEN)), Image.LANCZOS)
    dest_stem.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest_stem.with_suffix(".webp"), "WEBP", quality=80)
    img.save(dest_stem.with_suffix(".jpg"), "JPEG", quality=82, optimize=True, progressive=True)
    rel = lambda p: "/" + p.relative_to(ROOT / "frontend" / "public").as_posix()  # noqa: E731
    return [rel(dest_stem.with_suffix(".webp")), rel(dest_stem.with_suffix(".jpg"))]


def fetch_all(p: dict, pixabay: str, pexels: str, unsplash: str, force: bool) -> dict[str, list]:
    photos: dict[str, list] = {}
    cache = json.loads(SEARCH_CACHE.read_text(encoding="utf-8")) if SEARCH_CACHE.exists() else {}
    curation = json.loads(CURATION.read_text(encoding="utf-8")) if CURATION.exists() else {}
    # every Unsplash request is logged with its time; the cap counts the last hour across ALL runs
    hour_ago = time.time() - 3600
    log = [t for t in cache.get("_unsplash_log", []) if t > hour_ago]
    cache["_unsplash_log"] = log
    unsplash_calls = 0

    def unsplash_room(n: int) -> bool:
        return len(log) + n <= UNSPLASH_MAX_REQUESTS
    with _http() as client:
        for group, g in p["groups"].items():
            rejected = set((curation.get("rejected") or {}).get(group, {}))
            query = (curation.get("queries") or {}).get(group, g["query"])
            cached = cache.get(group, [])
            found = [dict(ph) for ph in cached if f"{ph['source']}:{ph['id']}" not in rejected][: g["count"]]
            skip = rejected | {f"{ph['source']}:{ph['id']}" for ph in found}
            # search Pixabay again only if it has not been searched with this query since the last review
            searched = (cache.get("_searched") or {}).get(group, [])
            if len(found) < g["count"] and pixabay and f"pixabay:{query}" not in searched:
                try:
                    found += search_pixabay(client, pixabay, query, g["count"] - len(found),
                                            food=not group.startswith("interior"), skip=skip)
                    cache.setdefault("_searched", {}).setdefault(group, []).append(f"pixabay:{query}")
                except Exception as e:  # noqa: BLE001  (report and fall back, never print keys)
                    print(f"  pixabay failed for {group}: {type(e).__name__}")
                time.sleep(0.7)  # Pixabay allows 100 requests per minute
            if len(found) < g["count"] and pexels:
                try:  # only fills the gap: reviewed photos already found are never replaced
                    found += [ph for ph in search_pexels(client, pexels, query, g["count"])
                              if f"pexels:{ph['id']}" not in skip][: g["count"] - len(found)]
                except Exception as e:  # noqa: BLE001  (report and fall back, never print keys)
                    print(f"  pexels failed for {group}: {type(e).__name__}")
            need = g["count"] - len(found)
            # one search + one download registration per photo; stay under the per-run cap
            if need > 0 and unsplash and f"unsplash:{query}" in searched:
                pass  # already tried this query on Unsplash: the slot keeps the placeholder
            elif need > 0 and unsplash and unsplash_room(1 + need):
                try:
                    unsplash_calls += 1
                    log.append(time.time())
                    found += search_unsplash(client, unsplash, query, need,
                                             skip=rejected | {f"{ph['source']}:{ph['id']}" for ph in found})
                    cache.setdefault("_searched", {}).setdefault(group, []).append(f"unsplash:{query}")
                except Exception as e:  # noqa: BLE001
                    print(f"  unsplash failed for {group}: {type(e).__name__}")
            elif need > 0 and unsplash:
                print(f"  {group}: Unsplash cap reached ({len(log)} calls in the last hour); rerun later to fill it")
            for ph in found:
                stem = OUT_DIR / group / f"{ph['source']}-{ph['id']}"  # named by photo id: stable across reviews
                if ph.get("files") and ph["source"] in ("pixabay", "pexels"):
                    ph["files"] = _move_to(stem, ph["files"])  # cached download: rename if needed, never refetch
                elif ph.get("files") is not None and ph.get("hotlink_url") and not ph.get("download_location"):
                    pass  # unsplash, already registered
                elif ph["source"] in ("pixabay", "pexels"):
                    if force or not stem.with_suffix(".webp").exists():
                        ph["files"] = save_resized(client, ph.pop("download_url"), stem)
                    else:  # already downloaded earlier: keep the existing files
                        ph.pop("download_url")
                        ph["files"] = ["/" + stem.with_suffix(ext).relative_to(ROOT / "frontend" / "public").as_posix()
                                       for ext in (".webp", ".jpg")]
                else:  # unsplash: hotlink only, and register the download as their guidelines require
                    unsplash_calls += 1
                    log.append(time.time())
                    client.get(ph.pop("download_location"), headers={"Authorization": f"Client-ID {unsplash}"})
                    ph["files"] = []
                name, url = LICENCES[ph["source"]]
                ph["licence"], ph["licence_url"] = name, url
            photos[group] = found
            cache[group] = found
            SEARCH_CACHE.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")
            print(f"  {group}: {len(found)}/{g['count']} ({', '.join(sorted({ph['source'] for ph in found})) or '-'})")
    print(f"unsplash requests this run: {unsplash_calls}; in the last hour: {len(log)} (cap {UNSPLASH_MAX_REQUESTS})")
    return photos


def _move_to(stem: Path, files: list[str]) -> list[str]:
    """Older runs named files 1, 2, 3 by position; move them to the photo-id name (no download)."""
    public = ROOT / "frontend" / "public"
    out = []
    for f in files:
        src = public / f.lstrip("/")
        dest = stem.with_suffix(src.suffix)
        if src != dest and src.exists() and not dest.exists():
            src.rename(dest)
        out.append("/" + dest.relative_to(public).as_posix())
    return out


FRONTEND_MAP = ROOT / "frontend" / "src" / "lib" / "photos.json"


def write_frontend_map(manifest: dict) -> None:
    """A compact copy for the frontend bundle: group -> [[src, credit], ...], dish id -> "group:index",
    restaurant id -> ["cover group:index", "interior group:index"]."""
    groups = {}
    for g, info in manifest["groups"].items():
        groups[g] = [[(ph.get("files") or [ph.get("hotlink_url", "")])[0],
                      f"{ph['photographer']} on {ph['source'].title()}"] for ph in info["photos"]]
    a = manifest["assignments"]
    data = {"groups": groups,
            "dishes": {d: f"{v['group']}:{v['index']}" for d, v in a["dishes"].items()},
            "restaurants": {r: [f"{v['cover']['group']}:{v['cover']['index']}",
                                f"{v['interior']['group']}:{v['interior']['index']}"] for r, v in a["restaurants"].items()}}
    FRONTEND_MAP.parent.mkdir(parents=True, exist_ok=True)
    FRONTEND_MAP.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {FRONTEND_MAP.relative_to(ROOT)} ({FRONTEND_MAP.stat().st_size // 1024} KB)")
    # Some searches matched several dishes with one photo; give each photo to the one dish it shows (offline).
    import dedupe_photos  # scripts/dedupe_photos.py, same folder
    if dedupe_photos.main() != 0:
        raise SystemExit("dedupe_photos found a new shared photo: review it and add it to OWNER")
    # Covers are chosen after dedupe (which can empty slots): a photo of each restaurant's signature dish.
    import restaurant_covers  # scripts/restaurant_covers.py
    for rid, s in restaurant_covers.main().items():
        group, index = s["cover"].rsplit(":", 1)
        a["restaurants"][rid]["cover"] = {"group": group, "index": int(index)}
        a["restaurants"][rid]["signature_dish_base"] = s["base"]  # generated field: the dataset is never edited
        a["restaurants"][rid]["signature_reason"] = s["reason"]


def write_credits(photos: dict[str, list]) -> None:
    lines = ["# Image credits", "",
             "Food and restaurant photos used by the Twiggy frontend. Generated by "
             "`scripts/build_image_manifest.py`; do not edit by hand.", "",
             "After generation, `scripts/dedupe_photos.py` (offline) keeps each photo on the one dish it shows: some "
             "search results matched several dishes (for example one biryani photo for mutton, paneer and veg biryani). "
             "A photo listed below may therefore serve fewer dishes than its group name suggests; a dish with no "
             "matching photo shows a labelled placeholder.", ""]
    for group, items in sorted(photos.items()):
        for ph in items:
            lines.append(f"- `{group}` - photo by [{ph['photographer']}]({ph['photographer_url']}) on "
                         f"[{ph['source'].title()}]({ph['page_url']}), {ph['licence']} ({ph['licence_url']})")
    # Fonts, code and design assets are credited by hand in docs/credits_other.md and kept on every regeneration.
    if CREDITS_OTHER.exists():
        lines += ["", CREDITS_OTHER.read_text(encoding="utf-8").rstrip()]
    CREDITS.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_plan_md(p: dict, restaurants, dishes) -> None:
    total = sum(g["count"] for g in p["groups"].values())
    lines = [
        "# Image plan", "",
        f"Status: planned only (no PEXELS_API_KEY or UNSPLASH_ACCESS_KEY set on "
        f"{datetime.now(timezone.utc):%Y-%m-%d}). Nothing was downloaded. The frontend shows a styled placeholder "
        "for every slot until `python scripts/build_image_manifest.py` runs with a key.", "",
        f"- {len(p['bases'])} base dishes x {PHOTOS_PER_DISH} photos = {len(p['bases']) * PHOTOS_PER_DISH}",
        f"- {len(p['cuisines'])} cuisines x {COVERS_PER_CUISINE} covers = {len(p['cuisines']) * COVERS_PER_CUISINE}",
        f"- {INTERIORS} restaurant interiors",
        f"- total {total} photos, each saved as WebP + JPG at {WIDTH}x{round(WIDTH / GOLDEN)} (1.618:1)", "",
        "Sources: Pexels API first (download + resize, commercial use allowed), Unsplash API fallback "
        "(hotlinked per Unsplash API guidelines). No Kaggle or scraped image sets.", "",
        "Assignment: photo index = sha256(dish_id) mod N within the dish's base group; restaurant cover = "
        "sha256(restaurant_id) mod N within its cuisine group; interior = sha256(restaurant_id + ':interior') mod 20.",
        "", "## Base dishes and search queries", "", "| base dish | query | dishes in dataset |", "|---|---|---|",
    ]
    counts = {}
    for d in dishes:
        counts[base_of(d["name"])] = counts.get(base_of(d["name"]), 0) + 1
    for b in p["bases"]:
        lines.append(f"| {b} | {DISH_QUERIES[b]} | {counts[b]} |")
    lines += ["", "## Cuisine covers", "", "| cuisine | query |", "|---|---|"]
    lines += [f"| {c} | {CUISINE_QUERIES[c]} |" for c in p["cuisines"]]
    PLAN_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def verify(manifest: dict, restaurants, dishes) -> list[str]:
    problems = []
    groups = manifest["groups"]
    for d in dishes:
        a = manifest["assignments"]["dishes"].get(d["id"])
        if a is None or a["group"] not in groups or a["index"] >= max(1, groups[a["group"]]["count"]):
            problems.append(f"dish {d['id']} has no image slot")
    for r in restaurants:
        a = manifest["assignments"]["restaurants"].get(r["id"])
        if a is None or a["cover"]["group"] not in groups or a["interior"]["group"] not in groups:
            problems.append(f"restaurant {r['id']} has no image slot")
    if manifest["status"] == "fetched":  # every dish and restaurant must resolve to a reviewed, existing photo
        public = ROOT / "frontend" / "public"

        def real(group: str, index: int) -> bool:
            photos = groups[group]["photos"]
            if index >= len(photos):
                return False
            ph = photos[index]
            return bool(ph.get("hotlink_url")) or all((public / f.lstrip("/")).exists() for f in ph.get("files") or [""])
        placeholder = set()
        for d in dishes:
            a = manifest["assignments"]["dishes"][d["id"]]
            if not groups[a["group"]]["photos"]:
                placeholder.add(a["group"])  # nothing accurate found yet: the app shows the labelled placeholder
            elif not real(a["group"], a["index"]):
                problems.append(f"dish {d['id']} has no photo")
        if placeholder:  # allowed: an honest placeholder beats a photo of a different dish
            print("dishes shown with the labelled placeholder (no accurate photo yet):", ", ".join(sorted(placeholder)))
        for r in restaurants:
            a = manifest["assignments"]["restaurants"][r["id"]]
            for slot in ("cover", "interior"):
                if not real(a[slot]["group"], a[slot]["index"]):
                    problems.append(f"restaurant {r['id']} has no {slot} photo")
        short = [f"{g} {len(i['photos'])}/{i['count']}" for g, i in groups.items() if len(i["photos"]) < i["count"]]
        if short:  # fewer than planned is fine: rejected photos are not replaced by wrong ones
            print("fewer photos than planned (after review):", ", ".join(short))
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="re-download files that already exist")
    args = ap.parse_args()

    restaurants, dishes = load_dataset()
    p = plan(restaurants, dishes)
    PLANNED_COUNTS.update({g: info["count"] for g, info in p["groups"].items()})
    IMAGES_DIR.mkdir(exist_ok=True)
    pixabay, pexels, unsplash = read_env("PIXABAY_API_KEY"), read_env("PEXELS_API_KEY"), read_env("UNSPLASH_ACCESS_KEY")

    print(f"base dishes: {len(p['bases'])}  cuisines: {len(p['cuisines'])}  "
          f"photos planned: {sum(g['count'] for g in p['groups'].values())}")
    if pixabay or pexels or unsplash:
        print("fetching (" + ", ".join(f"{n} key: {'set' if k else 'missing'}" for n, k in
                                       (("pixabay", pixabay), ("pexels", pexels), ("unsplash", unsplash))) + ")")
        photos = fetch_all(p, pixabay, pexels, unsplash, args.force)
        status = "fetched"
        write_credits(photos)
        keep = {f for items in photos.values() for ph in items for f in ph.get("files") or []}
        pruned = [f for f in OUT_DIR.rglob("*.*")
                  if "/" + f.relative_to(ROOT / "frontend" / "public").as_posix() not in keep]
        for f in pruned:  # files of rejected photos (or old positional names) are deleted, never served
            f.unlink()
        print(f"pruned {len(pruned)} unused image files")
    else:
        print("PIXABAY_API_KEY, PEXELS_API_KEY and UNSPLASH_ACCESS_KEY are all missing: writing the plan only.")
        photos = {}
        status = "planned"
        write_plan_md(p, restaurants, dishes)

    manifest = {
        "status": status,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "aspect_ratio": GOLDEN,
        "placeholder": "Frontend renders a styled placeholder for any slot without files.",
        "groups": {g: {**info, "photos": photos.get(g, [])} for g, info in p["groups"].items()},
        "assignments": assignments(restaurants, dishes, photos),
    }
    problems = verify(manifest, restaurants, dishes)
    if status == "fetched":
        write_frontend_map(manifest)
    MANIFEST.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if status == "fetched":  # the photo relevance guard runs after dedupe and covers; a failure fails the build
        import check_photos  # scripts/check_photos.py
        if check_photos.main([]) != 0:
            problems.append("photo relevance guard failed (scripts/check_photos.py): fix or review the photos above")
    print(f"wrote {MANIFEST.relative_to(ROOT)} ({status})" + ("" if status == "fetched" else f" and {PLAN_MD.relative_to(ROOT)}"))
    print(f"verify: {len(dishes)} dishes and {len(restaurants)} restaurants -> "
          + (("every one has a reviewed photo or the labelled placeholder" if status == "fetched" else "every one has an image slot")
             if not problems else f"{len(problems)} problem(s)"))
    for msg in problems[:20]:
        print("  -", msg)
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
