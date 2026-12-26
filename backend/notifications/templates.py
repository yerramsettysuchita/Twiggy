"""Notification copy: every type in three tones.

- playful: warm, light Indian and Hinglish flavour. Kind, never manipulative: no fake
  urgency, no guilt, no false scarcity (a test scans for those patterns).
- simple: plain and friendly.
- off: the bare facts. With tone "off", promo types are not sent at all (see rules.py);
  essentials still arrive, in this minimal wording.

Every type also has a `reason` template: each stored notification says why it was sent.
"""

from __future__ import annotations

from dataclasses import dataclass

TONES = ("playful", "simple", "off")
ESSENTIAL = "essential"
PROMO = "promo"


@dataclass(frozen=True)
class Template:
    priority: str  # essential | promo
    reason: str
    copy: dict[str, tuple[str, str]]  # tone -> (title, body)
    deep_link: str = ""


TEMPLATES: dict[str, Template] = {
    # ---- order lifecycle (essential) ----
    "order_placed": Template(ESSENTIAL, "Your order {order_id} was placed.", {
        "playful": ("Order placed, ho gaya!", "{restaurant} has your order {order_id}. Total Rs {total}, exactly what you approved."),
        "simple": ("Order placed", "{restaurant} received order {order_id}. Total Rs {total}."),
        "off": ("Order {order_id} placed", "Total Rs {total}."),
    }, "/orders/{order_id}"),
    "order_accepted": Template(ESSENTIAL, "Your order {order_id} changed status.", {
        "playful": ("Kitchen said yes", "{restaurant} accepted order {order_id}. Pans are warming up."),
        "simple": ("Order accepted", "{restaurant} accepted order {order_id}."),
        "off": ("Order {order_id} accepted", "Accepted by {restaurant}."),
    }, "/orders/{order_id}"),
    "order_preparing": Template(ESSENTIAL, "Your order {order_id} changed status.", {
        "playful": ("Tadka time", "{restaurant} is cooking order {order_id}. Expected in {eta}."),
        "simple": ("Being prepared", "{restaurant} is preparing order {order_id}. Expected in {eta}."),
        "off": ("Order {order_id} preparing", "ETA {eta}."),
    }, "/orders/{order_id}"),
    "order_out_for_delivery": Template(ESSENTIAL, "Your order {order_id} changed status.", {
        "playful": ("On the way, bas thoda sa wait", "Your rider has order {order_id}. Arriving in {eta}."),
        "simple": ("Out for delivery", "Order {order_id} is on its way. Arriving in {eta}."),
        "off": ("Order {order_id} out for delivery", "ETA {eta}."),
    }, "/orders/{order_id}"),
    "order_delivered": Template(ESSENTIAL, "Your order {order_id} changed status.", {
        "playful": ("Delivered. Khana enjoy karo!", "Order {order_id} is at your door. Something off? Report it in one tap."),
        "simple": ("Delivered", "Order {order_id} was delivered. You can report an issue from the order page."),
        "off": ("Order {order_id} delivered", "Delivered."),
    }, "/orders/{order_id}"),
    "order_cancelled": Template(ESSENTIAL, "Your order {order_id} was cancelled.", {
        "playful": ("Cancelled, no stress", "Order {order_id} is cancelled. Rs {refund} refund is on its way back to you."),
        "simple": ("Order cancelled", "Order {order_id} was cancelled. Refund of Rs {refund} initiated."),
        "off": ("Order {order_id} cancelled", "Refund Rs {refund}."),
    }, "/orders/{order_id}"),
    "order_delayed": Template(ESSENTIAL, "Your order {order_id} is running late and we want you to know why.", {
        "playful": ("Thoda late, sorry", "Order {order_id} is about {minutes} min behind: {delay_reason}. New ETA {eta}. No extra charge, ever."),
        "simple": ("Running late", "Order {order_id} is about {minutes} min late because {delay_reason}. New ETA {eta}."),
        "off": ("Order {order_id} delayed", "{minutes} min late: {delay_reason}. ETA {eta}."),
    }, "/orders/{order_id}"),
    # ---- trust (essential) ----
    # ---- account (essential, once per account: notify.welcome uses a dedupe key) ----
    "welcome": Template(ESSENTIAL, "Your Twiggy account was created and your email confirmed.", {
        "playful": ("Welcome to Twiggy, {name}!", "Your Food Safety Passport is ready. Every menu is checked against it, and Genie orders only after your yes."),
        "simple": ("Welcome to Twiggy", "Your account is ready. Every menu is checked against your Food Safety Passport."),
        "off": ("Account ready", "Your Twiggy account is ready."),
    }, "/profile"),
    "ai_action_receipt": Template(ESSENTIAL, "An assistant acted on your account; you always get a receipt.", {
        "playful": ("Receipt from your AI helper", "{client} ran {tool} at {time}. Confirmation {confirmation_id}. All of it is in 'What the AI did'."),
        "simple": ("AI action receipt", "{client} used {tool} at {time} (confirmation {confirmation_id})."),
        "off": ("AI action: {tool}", "{client}, {time}, {confirmation_id}."),
    }, "/profile?section=activity"),
    "security_alert": Template(ESSENTIAL, "A new token or MCP client was connected to your account.", {
        "playful": ("New connection, was this you?", "{client} connected with {scopes} access at {time}. Not you? Revoke it in one tap."),
        "simple": ("New connection", "{client} connected with {scopes} access at {time}. If this wasn't you, revoke it."),
        "off": ("New connection: {client}", "Scopes {scopes}, {time}."),
    }, "/profile?section=assistants"),
    "safety_alert": Template(ESSENTIAL, "A dish you order often is no longer safe for your Food Safety Passport.", {
        "playful": ("Heads up about {dish}", "{dish} from your usual now {problem}. We've taken it out of suggestions. Here are safe swaps."),
        "simple": ("Safety update: {dish}", "{dish} now {problem}, so it no longer matches your Food Safety Passport."),
        "off": ("{dish}: no longer safe", "{problem}."),
    }, "/profile?section=passport"),
    # ---- helpful extras (promo: quiet hours, daily cap, toggles apply) ----
    "fair_price_alert": Template(PROMO, "You turned on fair price alerts.", {
        "playful": ("Achha deal nearby", "{dish} at {restaurant} is Rs {price}, at or below the usual price in {city}. Just so you know."),
        "simple": ("Fair price", "{dish} at {restaurant} is Rs {price}, at or below the {city} median."),
        "off": ("Fair price: {dish}", "Rs {price} at {restaurant}."),
    }, "/restaurants/{restaurant_id}"),
    "rain_heads_up": Template(PROMO, "It's raining near your address and you turned on weather tips.", {
        "playful": ("Baarish aa gayi", "Rain near you. Deliveries may take a little longer; the fee stays the same, no rain fee. Chai and pakode, maybe?"),
        "simple": ("Rain near you", "Deliveries may be slower. We never add a rain fee."),
        "off": ("Rain near you", "Possible delays. No rain fee."),
    }, "/restaurants?mode=rainy_day"),
    "budget_nudge": Template(PROMO, "You set a daily spend cap.", {
        "playful": ("Budget check-in", "You've spent Rs {spent} of your Rs {cap} daily cap. Totally your call, just keeping you posted."),
        "simple": ("Daily spend", "Rs {spent} of your Rs {cap} daily cap used today."),
        "off": ("Daily spend", "Rs {spent} / Rs {cap}."),
    }, "/profile?section=passport"),
    "group_order_activity": Template(PROMO, "You're part of the group order '{group}'.", {
        "playful": ("Group order update", "{member} added {dish} to '{group}'. Safety checks passed for everyone."),
        "simple": ("Group order", "{member} added {dish} to '{group}'."),
        "off": ("{group}", "{member} added {dish}."),
    }, "/group/{group_id}"),
    "weekly_summary": Template(PROMO, "You turned on the weekly summary.", {
        "playful": ("Your honest week", "{orders} orders this week. Fees charged: only delivery and GST, Rs {fees}. We blocked {blocked} unsafe items for you."),
        "simple": ("Weekly summary", "{orders} orders. Fees: delivery + GST only, Rs {fees}. Unsafe items blocked: {blocked}."),
        "off": ("Weekly summary", "{orders} orders, Rs {fees} fees, {blocked} blocked."),
    }, "/notifications"),
}

# Example parameters for every type: used by tests (and later by the notification preview UI).
SAMPLE_PARAMS: dict[str, dict] = {
    "order_placed": {"order_id": "TW-1A2B3C4D", "restaurant": "Chaat Hub 1", "total": 412},
    "order_accepted": {"order_id": "TW-1A2B3C4D", "restaurant": "Chaat Hub 1"},
    "order_preparing": {"order_id": "TW-1A2B3C4D", "restaurant": "Chaat Hub 1", "eta": "25-34 min"},
    "order_out_for_delivery": {"order_id": "TW-1A2B3C4D", "eta": "12-17 min"},
    "order_delivered": {"order_id": "TW-1A2B3C4D"},
    "order_cancelled": {"order_id": "TW-1A2B3C4D", "refund": 412},
    "order_delayed": {"order_id": "TW-1A2B3C4D", "minutes": 10, "delay_reason": "heavy traffic on the route",
                      "eta": "15-20 min"},
    "welcome": {"name": "Asha"},
    "ai_action_receipt": {"client": "Claude Desktop", "tool": "place_order", "time": "19:42",
                          "confirmation_id": "cnf_abc"},
    "security_alert": {"client": "Cursor", "scopes": "read + order", "time": "19:40"},
    "safety_alert": {"dish": "Rava Upma", "problem": "contains tree_nut"},
    "fair_price_alert": {"dish": "Masala Dosa", "restaurant": "Dosa House 41", "price": 220, "city": "Pune",
                         "restaurant_id": "R041"},
    "rain_heads_up": {},
    "budget_nudge": {"spent": 1200, "cap": 3000},
    "group_order_activity": {"member": "Ravi", "dish": "Idli Sambar", "group": "Office lunch", "group_id": "g1"},
    "weekly_summary": {"orders": 3, "fees": 142, "blocked": 2},
}


def render(type_: str, tone: str, **params) -> dict:
    """Return title, body, reason, deep_link and priority for one notification."""
    t = TEMPLATES[type_]
    title, body = t.copy[tone if tone in TONES else "simple"]
    return {
        "type": type_, "priority": t.priority, "title": title.format(**params), "body": body.format(**params),
        "reason": t.reason.format(**params), "deep_link": t.deep_link.format(**params) if t.deep_link else None,
    }
