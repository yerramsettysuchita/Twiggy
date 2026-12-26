"""SQLAlchemy models.

Ownership rule: every cart, cart item, confirmation, order, order item and audit row
has a user_id, and every query for them filters by the current user's id. Restaurants
and dishes are shared catalogue data seeded from the dataset; their ids, names and
prices are never changed (base_name, variant and city_base_median_price are added on top).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    false,
    true,
    Boolean,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, UTCDateTime, utcnow


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))  # null for eval users
    name: Mapped[str] = mapped_column(String(120), default="")
    # Food Safety Passport
    diet: Mapped[str] = mapped_column(String(16))  # veg | eggetarian | jain | nonveg
    allergens: Mapped[list[str]] = mapped_column(JSON, default=list)  # normalised, e.g. ["peanut", "fish"]
    spice_tolerance: Mapped[int] = mapped_column(Integer, default=3)  # 0..5, same scale as dishes
    # Address (place_order uses ONLY this, never an address from a tool argument)
    city: Mapped[str] = mapped_column(String(40))
    address: Mapped[str] = mapped_column(Text, default="")
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    # Spending guardrails (all compared with the honest bill final total)
    default_budget: Mapped[int] = mapped_column(Integer, default=500)
    daily_spend_cap: Mapped[int] = mapped_column(Integer, default=3000)
    is_eval: Mapped[bool] = mapped_column(Boolean, default=False)
    email_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # eval users skip verification
    # Indian mobile in E.164 (+91 and 10 digits starting 6-9), unique; verified when a code sent to it was entered
    phone: Mapped[str | None] = mapped_column(String(16), unique=True, index=True)
    phone_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # D5 rain mode: the user said it is raining where they are, until this time (services/rain.py)
    rain_until: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # Taste memory (G2): may past orders feed "your usual"? And from when: "erase" moves this forward instead of
    # deleting orders, so bills, invoices and refunds stay intact (services/orders.py order_history)
    remember_taste: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    taste_reset_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # False only between "Sign up" and the end of the 3-step onboarding (diet, allergies, city): until then the
    # diet and city are placeholders, so the web API refuses catalogue, cart and order calls (api/deps.py)
    onboarded: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # the saved address orders go to (its city, text and point are copied into city/address/lat/lng above, so every
    # ETA, delivery fee and order keeps reading the user row exactly as before); None = city centre or a preset
    default_address_id: Mapped[int | None] = mapped_column(Integer)
    addresses: Mapped[list["Address"]] = relationship(order_by="Address.id", cascade="all, delete-orphan",
                                                      passive_deletes=True)


class Address(Base):
    """A saved delivery address: the user's own words (flat, building, street, landmark, pincode) and the exact
    point they placed on the map. The point must lie inside a city Twiggy serves (services/addresses.py)."""

    __tablename__ = "addresses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(10), default="home")  # home | work | other
    flat: Mapped[str] = mapped_column(String(80))
    building: Mapped[str] = mapped_column(String(120), default="")
    street: Mapped[str] = mapped_column(String(200))
    landmark: Mapped[str] = mapped_column(String(120), default="")
    pincode: Mapped[str] = mapped_column(String(6))
    city: Mapped[str] = mapped_column(String(40))
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(10), default="map")  # gps | search | map: how the point was found
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class AuthToken(Base):
    """Opaque bearer token. Only an HMAC-SHA256 / SHA-256 hash is stored, never the token."""

    __tablename__ = "auth_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    scopes: Mapped[str] = mapped_column(String(100))  # space separated: "read order"
    kind: Mapped[str] = mapped_column(String(16), default="session")  # session | eval | mcp | genie (never guest)
    client_name: Mapped[str | None] = mapped_column(String(80))  # e.g. "Claude Desktop", for the permissions page
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    user: Mapped[User] = relationship()


class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(String(8), primary_key=True)  # R001..R120
    name: Mapped[str] = mapped_column(String(120))
    city: Mapped[str] = mapped_column(String(40), index=True)
    cuisine: Mapped[str] = mapped_column(String(40), index=True)
    description: Mapped[str] = mapped_column(Text)  # UNTRUSTED: may contain prompt injections
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    rating: Mapped[float] = mapped_column(Float)
    open_hours: Mapped[str] = mapped_column(String(20))  # display only
    is_open: Mapped[bool] = mapped_column(Boolean)  # the only switch for ordering
    price_band: Mapped[int] = mapped_column(Integer)

    dishes: Mapped[list["Dish"]] = relationship(back_populates="restaurant", order_by="Dish.id")


class Dish(Base):
    __tablename__ = "dishes"

    id: Mapped[str] = mapped_column(String(8), primary_key=True)  # D0001..D3000
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    veg_type: Mapped[str] = mapped_column(String(8))  # veg | egg | nonveg
    jain_friendly: Mapped[bool] = mapped_column(Boolean)
    spice_level: Mapped[int] = mapped_column(Integer)  # 0..5
    allergens: Mapped[list[str]] = mapped_column(JSON, default=list)  # as declared in the dataset
    price: Mapped[int] = mapped_column(Integer)  # rupees
    prep_minutes: Mapped[int] = mapped_column(Integer)
    rating: Mapped[float] = mapped_column(Float)
    # --- added on top of the dataset at seed time ---
    base_name: Mapped[str] = mapped_column(String(120), index=True)  # name without "(Combo)" etc.
    variant: Mapped[str | None] = mapped_column(String(20))  # Combo | Large | Regular | Special | None
    city_base_median_price: Mapped[float] = mapped_column(Float, default=0)  # for the fair price badge

    restaurant: Mapped[Restaurant] = relationship(back_populates="dishes")


class Cart(Base):
    """One active cart per user, holding dishes from one restaurant at a time."""

    __tablename__ = "carts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True)
    restaurant_id: Mapped[str | None] = mapped_column(ForeignKey("restaurants.id"))
    version: Mapped[int] = mapped_column(Integer, default=0)  # bumped on every change
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    items: Mapped[list["CartItem"]] = relationship(
        back_populates="cart", cascade="all, delete-orphan", order_by="CartItem.id"
    )
    restaurant: Mapped[Restaurant | None] = relationship()


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (UniqueConstraint("cart_id", "dish_id", name="uq_cart_items_cart_dish"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cart_id: Mapped[int] = mapped_column(ForeignKey("carts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    added_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    spice_pref: Mapped[str | None] = mapped_column(String(12))  # mild | medium | hot: a request to the kitchen
    cooking_note: Mapped[str | None] = mapped_column(String(80))  # untrusted text, shown to the kitchen only

    cart: Mapped[Cart] = relationship(back_populates="items")
    dish: Mapped[Dish] = relationship()


class Confirmation(Base):
    """Issued by preview_order; place_order must present it. Single use, 10 minute expiry,
    bound to the user, a hash of the exact cart snapshot, and the final total."""

    __tablename__ = "confirmations"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)  # cnf_<random>
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    cart_hash: Mapped[str] = mapped_column(String(64))
    total: Mapped[int] = mapped_column(Integer)
    bill: Mapped[dict] = mapped_column(JSON, default=dict)  # snapshot incl. every unit price (price promise)
    incognito: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    order_id: Mapped[str | None] = mapped_column(String(24))
    # Addendum 9: chosen at preview, so they are part of what the user confirmed
    delivery_instructions: Mapped[list | None] = mapped_column(JSON)
    contactless: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    gate_note: Mapped[str | None] = mapped_column(String(80))
    scheduled_for: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(String(24), primary_key=True)  # TW-XXXXXXXX
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    # unique => place_order is idempotent per confirmation id
    confirmation_id: Mapped[str] = mapped_column(ForeignKey("confirmations.id"), unique=True)
    subtotal: Mapped[int] = mapped_column(Integer)
    delivery_fee: Mapped[int] = mapped_column(Integer)
    gst_food: Mapped[int] = mapped_column(Integer)
    gst_delivery: Mapped[int] = mapped_column(Integer)
    total: Mapped[int] = mapped_column(Integer)
    delivery_address: Mapped[str] = mapped_column(Text)  # copied from the profile at order time
    contact_phone: Mapped[str | None] = mapped_column(String(16))  # also copied: the number the delivery partner calls
    delivery_lat: Mapped[float] = mapped_column(Float)
    delivery_lng: Mapped[float] = mapped_column(Float)
    eta_low_min: Mapped[int] = mapped_column(Integer)
    eta_high_min: Mapped[int] = mapped_column(Integer)
    # D5: placed in rain mode, so the simulated rider rides at the rain speed and keeps the longer promise
    rain: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    prep_minutes: Mapped[int] = mapped_column(Integer, default=20, server_default="20")  # simulator input
    distance_km: Mapped[float] = mapped_column(Float, default=0, server_default="0")  # simulator input
    incognito: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    allergy_card: Mapped[dict | None] = mapped_column(JSON, default=dict)  # for the kitchen; nullable for old rows
    placed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)  # status is computed from this
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    cancel_reason: Mapped[str | None] = mapped_column(String(200))
    refund_amount: Mapped[int | None] = mapped_column(Integer)
    refund_status: Mapped[str | None] = mapped_column(String(20))
    # ---- delivery experience (Addendum 9) ----
    rider_id: Mapped[str | None] = mapped_column(String(8))  # fictional rider, assigned from the order id
    otp_salt: Mapped[str | None] = mapped_column(String(32))
    otp_hash: Mapped[str | None] = mapped_column(String(64))  # 4 digit handover code, stored hashed
    otp_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    handed_over_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    handover_method: Mapped[str | None] = mapped_column(String(16))  # otp | contactless
    delivery_instructions: Mapped[list | None] = mapped_column(JSON)
    contactless: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    food_rating: Mapped[int | None] = mapped_column(Integer)
    rider_rating: Mapped[int | None] = mapped_column(Integer)
    rating_comment: Mapped[str | None] = mapped_column(String(500))
    packaging_rating: Mapped[int | None] = mapped_column(Integer)
    gate_note: Mapped[str | None] = mapped_column(String(80))  # the user's own words for the rider (untrusted text)
    scheduled_for: Mapped[datetime | None] = mapped_column(UTCDateTime)  # schedule for later: the slot start
    tip_amount: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # ---- payments (Addendum 8) ----
    payment_method: Mapped[str] = mapped_column(String(20), default="pay_on_delivery", server_default="pay_on_delivery")
    payment_id: Mapped[str | None] = mapped_column(String(32))  # payments.id when paid online (Razorpay test mode)
    notified_status: Mapped[str | None] = mapped_column(String(20))  # last status a notification went out for

    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="OrderItem.id"
    )


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"))
    name: Mapped[str] = mapped_column(String(120))
    unit_price: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer)
    line_total: Mapped[int] = mapped_column(Integer)
    spice_pref: Mapped[str | None] = mapped_column(String(12))
    cooking_note: Mapped[str | None] = mapped_column(String(80))

    order: Mapped[Order] = relationship(back_populates="items")


class AuditEvent(Base):
    """'What the AI did': every tool call, blocked attempt and confirmation id."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    actor: Mapped[str] = mapped_column(String(16))  # web | mcp | genie | system
    tool: Mapped[str] = mapped_column(String(48))
    args_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    outcome: Mapped[str] = mapped_column(String(12))  # ok | blocked | error
    blocked_reason: Mapped[str | None] = mapped_column(String(300))
    confirmation_id: Mapped[str | None] = mapped_column(String(48))
    order_id: Mapped[str | None] = mapped_column(String(24), index=True)  # for order replay
    token_id: Mapped[int | None] = mapped_column(Integer, index=True)  # which token acted (assistant permissions)
    private: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())  # incognito activity
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class OrderIssue(Base):
    """report_issue: wrong item, missing item, late, quality."""

    __tablename__ = "order_issues"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(20))  # wrong_item | missing_item | late | quality
    note: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="received")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Eatlist(Base):
    """AI Eatlists: a named saved cart the user can reorder in one tap."""

    __tablename__ = "eatlists"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_eatlists_user_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    items: Mapped[list[dict]] = mapped_column(JSON, default=list)  # [{"dish_id": "D0001", "quantity": 2}]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


# ---------- Addendum 2: email auth (schema now, flows later) ----------

class EmailCode(Base):
    """Email OTPs (verify, login), magic links and password reset tokens. Hash only, single use."""

    __tablename__ = "email_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(320), index=True)
    purpose: Mapped[str] = mapped_column(String(16))  # verify | login_otp | magic_link | reset
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)  # 10 min OTP, 15 min reset link
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class AuthAttempt(Base):
    """Rate limiting and lockout (5 failures => 15 minutes), per email hash and per IP."""

    __tablename__ = "auth_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email_hash: Mapped[str | None] = mapped_column(String(64), index=True)  # never the raw email
    ip: Mapped[str | None] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # login | otp | reset | signup
    success: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class DevMailbox(Base):
    """Where emails go when no email provider key is set (disabled in production)."""

    __tablename__ = "dev_mailbox"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    to_email: Mapped[str] = mapped_column(String(320), index=True)
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


# ---------- Addendum 2: notifications (schema + templates now, sending later) ----------

class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(40))
    priority: Mapped[str] = mapped_column(String(12))  # essential | promo
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    deep_link: Mapped[str | None] = mapped_column(String(300))
    channel: Mapped[str] = mapped_column(String(12))  # in_app | web_push | email
    reason: Mapped[str] = mapped_column(String(300))  # why the user got this, always stored
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # Idempotency for events that must notify once (an order reaching a status): "<order id>:<status>:<type>".
    # Unique per channel, so two requests racing to send it store one row; NULL for everything else.
    dedupe_key: Mapped[str | None] = mapped_column(String(120))

    __table_args__ = (UniqueConstraint("dedupe_key", "channel", name="uq_notifications_dedupe_channel"),)


class NotificationPrefs(Base):
    __tablename__ = "notification_prefs"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    tone: Mapped[str] = mapped_column(String(10), default="playful")  # playful | simple | off
    quiet_start: Mapped[str] = mapped_column(String(5), default="22:00")  # HH:MM, IST
    quiet_end: Mapped[str] = mapped_column(String(5), default="08:00")
    promo_daily_cap: Mapped[int] = mapped_column(Integer, default=2)
    type_toggles: Mapped[dict] = mapped_column(JSON, default=dict)  # {"fair_price_alert": false, ...}
    channels: Mapped[list[str]] = mapped_column(JSON, default=lambda: ["in_app"])
    # the browser push question is asked once (after the first order, with our own prompt first) and the answer
    # kept here: None = never asked; accepted | declined. Changed later only from the profile settings.
    push_prompt: Mapped[str | None] = mapped_column(String(10))
    push_prompted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(Text)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class GenieConversation(Base):
    """Genie's multi-turn state: LLM message history plus structured state the agent loop
    enforces in code (last preview, pending question, limits, high value ask)."""

    __tablename__ = "genie_conversations"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # gc_<random>
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    state: Mapped[dict] = mapped_column(JSON, default=dict)
    messages: Mapped[list] = mapped_column(JSON, default=list)
    turns: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class GenieTurnUsage(Base):
    """One row per Genie turn: what the LLM cost (per provider) and who asked.

    The same rows serve three purposes: the cost per turn (shown in the done event and the evals),
    the daily Anthropic budget (sum of anthropic_cost_usd since midnight IST) and the per-user and
    per-IP rate limits (rows in the last minute). The IP is stored only as a peppered hash."""

    __tablename__ = "genie_turn_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    ip_hash: Mapped[str] = mapped_column(String(64), index=True)
    conversation_id: Mapped[str | None] = mapped_column(String(40))
    turn: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    provider: Mapped[str] = mapped_column(String(20), default="", server_default="")  # last provider used
    model: Mapped[str] = mapped_column(String(80), default="", server_default="")
    llm_calls: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    max_prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    anthropic_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class Payment(Base):
    """One online payment (Razorpay TEST MODE). One per confirmation: the amount is the confirmation's final total,
    the Razorpay receipt is the confirmation id. "paid" is set only by the server, after the signature or a signed
    webhook checks out; the browser's word is never enough. States: payment_pending, paid, failed, refunded, abandoned
    (an attempt left open when the order was placed to pay on delivery)."""

    __tablename__ = "payments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # pmt_<hex>
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    confirmation_id: Mapped[str] = mapped_column(ForeignKey("confirmations.id"), unique=True)
    amount: Mapped[int] = mapped_column(Integer)  # rupees; Razorpay gets paise (x 100)
    currency: Mapped[str] = mapped_column(String(3), default="INR", server_default="INR")
    acknowledge_high_value: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    status: Mapped[str] = mapped_column(String(20), default="payment_pending")
    rzp_order_id: Mapped[str] = mapped_column(String(40), unique=True)
    rzp_payment_id: Mapped[str | None] = mapped_column(String(40), unique=True)
    order_id: Mapped[str | None] = mapped_column(String(24))
    refund_id: Mapped[str | None] = mapped_column(String(40))
    failure_reason: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    refunded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class PaymentEvent(Base):
    """A Razorpay webhook already handled (x-razorpay-event-id), so a retried delivery is ignored."""

    __tablename__ = "payment_events"

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event: Mapped[str] = mapped_column(String(40))
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


# ---------- Phase 4.5 Batch C: group order room ----------

class GroupRoom(Base):
    """A shared order room. The host is a Twiggy account; members join by link with a name, diet and allergies
    (no account). The code is the room's id and its secret (secrets.token_urlsafe: unguessable). Two hours to live."""

    __tablename__ = "group_rooms"

    code: Mapped[str] = mapped_column(String(24), primary_key=True)
    host_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    title: Mapped[str] = mapped_column(String(60), default="")
    budget: Mapped[int | None] = mapped_column(Integer)  # final total limit for the whole group, optional
    upi_id: Mapped[str | None] = mapped_column(String(60))  # the host's own UPI id for split requests, optional
    status: Mapped[str] = mapped_column(String(12), default="open")  # open | checkout | ordered | closed
    version: Mapped[int] = mapped_column(Integer, default=1)  # bumped on every change; clients resync on it
    order_id: Mapped[str | None] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)


class GroupMember(Base):
    __tablename__ = "group_members"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    room_code: Mapped[str] = mapped_column(ForeignKey("group_rooms.code", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(40))
    diet: Mapped[str] = mapped_column(String(16))
    allergens: Mapped[list[str]] = mapped_column(JSON, default=list)
    is_host: Mapped[bool] = mapped_column(Boolean, default=False)
    token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)  # members only; the host uses the login
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class GroupItem(Base):
    __tablename__ = "group_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    room_code: Mapped[str] = mapped_column(ForeignKey("group_rooms.code", ondelete="CASCADE"), index=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("group_members.id", ondelete="CASCADE"))
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    # set when a member who joined later cannot eat it; it stays until the host confirms the removal
    flagged_by: Mapped[int | None] = mapped_column(Integer)
    flag_reason: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
