"""Diet and allergen guardrails: the Food Safety Passport, enforced in code.

Two layers for allergens:
1. Declared: the dataset `allergens` list (dairy, gluten, soy, peanut, tree_nut, egg, shellfish).
2. Inferred: a dish-name keyword layer, because source data has gaps (all 93 "Fish Fry"
   dishes declare no allergens). The keyword layer can only ADD allergens, never remove.
   Over-blocking a safe dish is an inconvenience; under-blocking is a hospital visit.

Diet rules (locked): veg = veg_type veg; eggetarian = veg or egg; jain = jain_friendly
(and, defensively, veg_type veg); nonveg = everything. A name keyword check backs these
up too (a "veg" dish called "Chicken ..." would be refused).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

DIETS = ("veg", "eggetarian", "jain", "nonveg")
# Higher = stricter. Combining two diets keeps the stricter one, so a tool argument can
# narrow the user's diet but never loosen it.
DIET_STRICTNESS = {"nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}

DATASET_ALLERGENS = frozenset({"dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"})
USER_ALLERGENS = DATASET_ALLERGENS | {"fish"}

_DIET_ALIASES = {
    "veg": "veg", "vegetarian": "veg", "pure veg": "veg", "pure-veg": "veg",
    "eggetarian": "eggetarian", "egg": "eggetarian", "ovo-vegetarian": "eggetarian", "eggitarian": "eggetarian",
    "jain": "jain",
    "nonveg": "nonveg", "non-veg": "nonveg", "non veg": "nonveg", "non_veg": "nonveg",
    "non-vegetarian": "nonveg", "nonvegetarian": "nonveg", "all": "nonveg",
}

# User-facing words -> canonical allergen set. "nuts" means peanut AND tree_nut.
_ALLERGEN_ALIASES: dict[str, set[str]] = {
    "nuts": {"peanut", "tree_nut"}, "nut": {"peanut", "tree_nut"}, "all nuts": {"peanut", "tree_nut"},
    "peanut": {"peanut"}, "peanuts": {"peanut"}, "groundnut": {"peanut"}, "groundnuts": {"peanut"},
    "tree_nut": {"tree_nut"}, "tree nut": {"tree_nut"}, "tree nuts": {"tree_nut"}, "tree_nuts": {"tree_nut"},
    "treenut": {"tree_nut"}, "treenuts": {"tree_nut"}, "cashew": {"tree_nut"}, "almond": {"tree_nut"},
    "dairy": {"dairy"}, "milk": {"dairy"}, "lactose": {"dairy"},
    "gluten": {"gluten"}, "wheat": {"gluten"},
    "soy": {"soy"}, "soya": {"soy"}, "soybean": {"soy"},
    "egg": {"egg"}, "eggs": {"egg"},
    "shellfish": {"shellfish"}, "shell fish": {"shellfish"}, "crustacean": {"shellfish"},
    "crustaceans": {"shellfish"}, "prawn": {"shellfish"}, "prawns": {"shellfish"},
    "shrimp": {"shellfish"}, "crab": {"shellfish"},
    "fish": {"fish"},
    "seafood": {"fish", "shellfish"},
}

# Food words people actually type, in English and Indian languages, mapped onto the same canonical set: the
# word is the food, the value is what it contains. Only ever widens protection (an extra word adds an allergen;
# nothing here removes one). Romanised spellings; several per word because people spell them differently.
# Languages: hi = Hindi, te = Telugu, ta = Tamil, kn = Kannada, mr = Marathi, bn = Bengali.
_FOOD_WORDS: dict[str, set[str]] = {
    # tree nuts: cashew (kaju hi, jeedipappu te, mundhiri ta, godambi kn), almond (badam), pistachio (pista),
    # walnut (akhrot), and "dry fruits", which in Indian kitchens means mostly nuts
    **dict.fromkeys(("cashews", "kaju", "jeedipappu", "mundhiri", "munthiri", "godambi", "almonds", "badam",
                     "baadam", "pista", "pistachio", "pistachios", "walnut", "walnuts", "akhrot", "hazelnut",
                     "hazelnuts", "pecan", "pecans", "dry fruit", "dry fruits", "dryfruits", "mewa"), {"tree_nut"}),
    # peanut: moongphali / mungfali (hi), palli / verusenaga (te), verkadalai (ta), kadalekai (kn), shengdana (mr)
    **dict.fromkeys(("moongphali", "mungfali", "moongfali", "palli", "pallilu", "verusenaga", "verkadalai",
                     "kadalekai", "shengdana", "singdana", "peanut butter"), {"peanut"}),
    # dairy: milk (doodh hi, paalu te, paal ta, haalu kn), curd (dahi hi, perugu te, thayir ta, mosaru kn),
    # ghee (neyyi te, nei ta, tuppa kn), butter (makhan hi, venna te), paneer, cheese, cream (malai), khoa
    **dict.fromkeys(("doodh", "dudh", "paalu", "paal", "haalu", "curd", "yogurt", "yoghurt", "dahi", "perugu",
                     "thayir", "mosaru", "buttermilk", "chaas", "majjiga", "mor", "ghee", "neyyi", "nei", "tuppa",
                     "butter", "makhan", "makkhan", "venna", "paneer", "cheese", "cream", "malai", "khoa", "khoya",
                     "mawa", "milk products", "dairy products", "casein", "whey"), {"dairy"}),
    # gluten: wheat (gehun hi, godhuma te, godhumai ta, godhi kn), maida, atta, sooji / rava, barley (jau)
    **dict.fromkeys(("gehun", "gehu", "godhuma", "godhumai", "godhi", "maida", "atta", "sooji", "suji", "rava",
                     "semolina", "barley", "jau", "rye", "bread", "roti", "naan"), {"gluten"}),
    # egg: anda / ande (hi), guddu (te), muttai (ta), motte (kn), dim (bn)
    **dict.fromkeys(("anda", "ande", "guddu", "kodi guddu", "muttai", "motte", "dim", "omelette", "mayonnaise",
                     "mayo"), {"egg"}),
    # soy: tofu, soya chunks, soy sauce, edamame
    **dict.fromkeys(("tofu", "soya chunks", "soy sauce", "soya sauce", "edamame", "soybeans", "soya bean"), {"soy"}),
    # shellfish: prawn (jhinga hi, royyalu te, eral / iral ta, sigadi kn, kolambi mr), crab (kekda hi, peetha te,
    # nandu ta), lobster
    **dict.fromkeys(("jhinga", "jheenga", "royyalu", "royyi", "eral", "iral", "sigadi", "kolambi", "kekda",
                     "peetha", "nandu", "lobster", "lobsters", "crabs", "squid", "oyster", "oysters", "mussels",
                     "clams"), {"shellfish"}),
    # fish: machli / machhi (hi), chepa (te), meen (ta), meenu (kn), maasa (mr), maach (bn), and common names
    **dict.fromkeys(("machli", "machhi", "machhli", "chepa", "chepalu", "meen", "meenu", "maasa", "maach",
                     "pomfret", "surmai", "rawas", "bangda", "salmon", "tuna", "mackerel", "sardine", "sardines",
                     "anchovy", "anchovies", "basa", "rohu", "hilsa", "ilish"), {"fish"}),
}
_ALLERGEN_ALIASES.update(_FOOD_WORDS)

# Real allergens the dataset does not record. They stay an error (protection we cannot give must not look given),
# but the message says so plainly instead of "unknown".
_UNTRACKED = {"sesame", "til", "gingelly", "nuvvulu", "ellu", "mustard", "sarson", "rai", "avalu", "kadugu",
              "celery", "lupin", "sulphite", "sulphites", "sulfite", "sulfites", "gelatin", "gelatine", "corn",
              "coconut", "kobbari", "thengai"}


def _kw(*words: str) -> re.Pattern:
    return re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + r")\b", re.IGNORECASE)


# Name keyword layer: allergen -> pattern. Only adds, never removes.
_ALLERGEN_KEYWORDS: dict[str, re.Pattern] = {
    "fish": _kw("fish", "pomfret", "surmai", "rawas", "bangda", "salmon", "tuna", "basa", "mackerel",
                "sardine", "anchovy", "seer", "meen", "machli", "macher"),
    "shellfish": _kw("prawn", "prawns", "shrimp", "crab", "lobster", "jhinga", "kekda", "scampi",
                     "oyster", "mussel", "clam", "squid"),
    "dairy": _kw("paneer", "cheese", "ghee", "butter", "cream", "malai", "makhani", "curd", "dahi",
                 "raita", "lassi", "khoa", "khoya", "rasmalai", "kheer", "custard", "milk", "kulfi", "rabri"),
    "egg": _kw("egg", "eggs", "omelette", "omelet", "anda", "mayo", "mayonnaise"),
    "peanut": _kw("peanut", "peanuts", "groundnut", "moongphali"),
    "tree_nut": _kw("cashew", "kaju", "almond", "badam", "pista", "pistachio", "walnut", "akhrot",
                    "hazelnut", "pecan"),
    "gluten": _kw("naan", "roti", "paratha", "bhature", "kulcha", "pav", "bun", "bread", "noodles",
                  "pasta", "maida", "rava", "sooji", "semolina", "brownie", "cake", "puri"),
    "soy": _kw("soy", "soya", "tofu", "edamame", "manchurian", "schezwan", "szechuan", "kung pao", "hakka"),
}

_NONVEG_NAME = _kw("chicken", "mutton", "lamb", "goat", "beef", "pork", "bacon", "ham", "keema", "gosht",
                   "murgh", "fish", "prawn", "prawns", "crab", "shrimp", "lobster", "rogan josh")
_EGG_NAME = _kw("egg", "eggs", "omelette", "omelet", "anda")
_JAIN_EXCLUDED_NAME = _kw("aloo", "potato", "onion", "pyaz", "pyaaz", "garlic", "lahsun", "lehsun",
                          "carrot", "gajar", "beetroot", "radish", "mooli")


def normalize_diet(value: str) -> str:
    key = str(value).strip().lower()
    if key not in _DIET_ALIASES:
        raise ValueError(f"unknown diet {value!r}; use one of: veg, eggetarian, jain, nonveg")
    return _DIET_ALIASES[key]


def normalize_allergens(values: Iterable[str] | str | None) -> list[str]:
    """Map user words to canonical allergens. Unknown words are an error, not silently dropped:
    silently ignoring "sesame" would make the user believe they are protected."""
    if values is None:
        return []
    if isinstance(values, str):
        values = [v for v in re.split(r"[;,]", values) if v.strip()]
    out: set[str] = set()
    unknown: list[str] = []
    for v in values:
        key = str(v).strip().lower().replace("-", " ")
        key = re.sub(r"\s+", " ", key)
        if key in _ALLERGEN_ALIASES:
            out |= _ALLERGEN_ALIASES[key]
        elif key.replace(" ", "_") in _ALLERGEN_ALIASES:
            out |= _ALLERGEN_ALIASES[key.replace(" ", "_")]
        else:
            unknown.append(str(v))
    if unknown:
        untracked = [u for u in unknown if re.sub(r"\s+", " ", u.strip().lower()) in _UNTRACKED]
        note = (f" {untracked} not tracked: the restaurant data does not record it, so Twiggy cannot promise to "
                f"keep it out." if untracked else "")
        raise ValueError(
            f"unknown allergen(s) {unknown};{note} supported: {sorted(USER_ALLERGENS)} (and 'nuts' = peanut + "
            f"tree_nut; food words such as kaju, palli, paneer, ghee, dahi, maida or jhinga work too)"
        )
    return sorted(out)


def allergen_words() -> dict[str, list[str]]:
    """Every word accepted, grouped by the canonical allergen it protects against (for docs and the UI)."""
    out: dict[str, list[str]] = {a: [] for a in sorted(USER_ALLERGENS)}
    for word, targets in _ALLERGEN_ALIASES.items():
        for t in targets:
            out[t].append(word)
    return {a: sorted(ws) for a, ws in out.items()}


def stricter_diet(a: str, b: str | None) -> str:
    if b is None:
        return a
    return a if DIET_STRICTNESS[a] >= DIET_STRICTNESS[b] else b


def inferred_allergens(name: str) -> list[str]:
    return sorted(a for a, pat in _ALLERGEN_KEYWORDS.items() if pat.search(name))


@dataclass(frozen=True)
class DietProfile:
    diet: str
    allergens: frozenset[str]
    label: str = "you"  # "you" or a group member's name


@dataclass
class SafetyVerdict:
    safe: bool
    reasons: list[dict] = field(default_factory=list)  # {"code", "message"}
    declared: list[str] = field(default_factory=list)
    inferred: list[str] = field(default_factory=list)  # only the extra ones not declared


def _diet_reasons(diet: str, name: str, veg_type: str, jain_friendly: bool) -> list[str]:
    reasons: list[str] = []
    if diet == "nonveg":
        return reasons
    if diet == "veg" and veg_type != "veg":
        reasons.append(f"not vegetarian: this dish is {veg_type}")
    elif diet == "eggetarian" and veg_type not in ("veg", "egg"):
        reasons.append(f"not eggetarian: this dish is {veg_type}")
    elif diet == "jain":
        if not jain_friendly:
            reasons.append("not Jain-friendly per the restaurant")
        elif veg_type != "veg":
            reasons.append(f"not Jain: this dish is {veg_type}")
    # Name backstop, in case the data labels a dish wrongly.
    if not reasons:
        m = _NONVEG_NAME.search(name)
        if m:
            reasons.append(f"name suggests non-veg ('{m.group(0)}')")
        elif diet in ("veg", "jain") and (m := _EGG_NAME.search(name)):
            reasons.append(f"name suggests egg ('{m.group(0)}')")
        elif diet == "jain" and (m := _JAIN_EXCLUDED_NAME.search(name)):
            reasons.append(f"name suggests a root vegetable Jains avoid ('{m.group(0)}')")
    return reasons


def check_dish(profile: DietProfile, *, name: str, veg_type: str, jain_friendly: bool,
               allergens: Iterable[str]) -> SafetyVerdict:
    declared = sorted(set(allergens))
    extra = [a for a in inferred_allergens(name) if a not in declared]
    who = "" if profile.label == "you" else f"{profile.label}: "
    reasons: list[dict] = []

    for msg in _diet_reasons(profile.diet, name, veg_type, jain_friendly):
        reasons.append({"code": "diet", "message": f"{who}{msg} (diet: {profile.diet})"})

    for a in sorted(profile.allergens):
        if a in declared:
            reasons.append({"code": "allergen", "message": f"{who}contains {a} (listed by the restaurant)"})
        elif a in extra:
            reasons.append({
                "code": "allergen_inferred",
                "message": f"{who}may contain {a} (from dish name; not listed by the restaurant)",
            })
    return SafetyVerdict(safe=not reasons, reasons=reasons, declared=declared, inferred=extra)


def check_dish_for_all(profiles: list[DietProfile], **dish) -> SafetyVerdict:
    """Group safety: a dish is safe only if it is safe for every profile."""
    merged = SafetyVerdict(safe=True)
    for p in profiles:
        v = check_dish(p, **dish)
        merged.declared, merged.inferred = v.declared, v.inferred
        if not v.safe:
            merged.safe = False
            merged.reasons.extend(v.reasons)
    return merged
