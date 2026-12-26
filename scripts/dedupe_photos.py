"""Give every food photo to exactly one dish (offline: edits frontend/src/lib/photos.json, calls nothing).

Pixabay searches for similar dishes returned the same image, so one photo served several dishes: a mutton
biryani image was also "Veg Dum Biryani", a fried-rice-with-egg image was also "Schezwan Fried Rice" (shown to
vegetarians), one paneer curry stood for four dishes. Each shared image was looked at (24 Dec 2026, contact
sheet in the walkthrough notes) and kept only for the dish it actually shows, in OWNER below.

After that, a dish whose slot lost its photo moves to another photo of the same dish (deterministic: sha256 of
the dish id); a dish with no photo left gets the styled placeholder in the app. Masala dosa and Mysore masala
dosa keep sharing their two dosa photos: same dish family, and the app never shows one photo twice in a rail.

Run after scripts/build_image_manifest.py:  python scripts/dedupe_photos.py
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

PHOTOS = Path(__file__).resolve().parents[1] / "frontend" / "src" / "lib" / "photos.json"

# image id -> the one dish group it shows (reviewed by eye)
OWNER = {
    "pixabay-8991043": "dish/paneer-butter-masala",    # paneer in a red butter gravy
    "pixabay-6964062": "dish/veg-dum-biryani",         # vegetable biryani with raita, no meat
    "pixabay-6950994": "dish/paneer-biryani",          # vegetable biryani (vegetarian; better than a meat photo)
    "pixabay-8326234": "dish/hyderabadi-chicken-biryani",  # chicken leg on biryani
    "pixabay-10548776": "dish/mutton-biryani",         # meat biryani in a clay pot
    "pixabay-7176341": "dish/rogan-josh",              # meat curry spread
    "pixabay-6056720": "dish/veg-thali-coastal",       # thali
    "pixabay-7279394": "dish/paneer-tikka-salad",      # paneer tikka pieces
    "pixabay-4929034": "dish/paneer-tikka-salad",      # paneer tikka skewers
    "pixabay-241051": "dish/egg-fried-rice",           # fried rice topped with a fried egg
    "pixabay-1762493": "dish/egg-fried-rice",          # egg fried rice
    # photo relevance audit, 24 Dec 2026 (the photo audit)
    "photo-1603894584373-5ac82b2ae398": "dish/paneer-butter-masala",  # creamy paneer curry, not Chettinad chicken
    "pixabay-7043099": "dish/paneer-butter-masala",    # paneer in butter gravy, not kadai paneer
    "pixabay-5668724": "dish/veg-dum-biryani",         # vegetable rice, no paneer visible
    "pixabay-74974": "dish/pani-puri",                 # pani puri, not bhel puri
    "pixabay-2408818": "dish/idli-sambar",             # idli, not lemon rice
    "pixabay-1141444": "cuisine/biryani",              # biryani rice, no meat visible: neither chicken nor mutton,
                                                       # so it stays only as a cuisine-circle photo
}
SHARED_OK = {"dish/masala-dosa", "dish/mysore-masala-dosa"}


def image_id(src: str) -> str | None:
    m = re.search(r"pixabay-\d+|photo-[\w-]+", src)
    return m.group(0) if m else None


def main() -> int:
    data = json.loads(PHOTOS.read_text(encoding="utf-8"))
    groups: dict[str, list[list[str]]] = data["groups"]
    removed = 0
    for g, slots in groups.items():
        if not g.startswith("dish/"):
            continue  # cuisine circles and interiors are not dish claims; leave them alone
        for slot in slots:
            iid = image_id(slot[0]) if slot[0] else None
            if iid in OWNER and OWNER[iid] != g:
                slot[0], slot[1] = "", ""
                removed += 1

    # any image still on two different dish groups (other than the dosa family) is a new case to review
    seen: dict[str, set[str]] = {}
    for g, slots in groups.items():
        if g.startswith("dish/"):
            for s in slots:
                if s[0]:
                    seen.setdefault(image_id(s[0]), set()).add(g)
    unresolved = {i: gs for i, gs in seen.items() if len(gs) > 1 and not gs <= SHARED_OK}

    moved = placeholder = 0
    for dish_id, slot in data["dishes"].items():
        g, idx = slot.split(":")
        slots = groups.get(g, [])
        if int(idx) < len(slots) and slots[int(idx)][0]:  # a group with no reviewed photo left is empty
            continue
        live = [i for i, s in enumerate(slots) if s[0]]
        if live:
            pick = live[int(hashlib.sha256(dish_id.encode()).hexdigest(), 16) % len(live)]
            data["dishes"][dish_id] = f"{g}:{pick}"
            moved += 1
        else:
            placeholder += 1

    PHOTOS.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"slots cleared: {removed}; dishes moved to another photo of the same dish: {moved}; "
          f"dishes left with the placeholder: {placeholder}")
    if unresolved:
        print("STILL SHARED, review:", {k: sorted(v) for k, v in unresolved.items()})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
