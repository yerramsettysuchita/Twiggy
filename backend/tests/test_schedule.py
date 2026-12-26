"""Owner audit P2.19: schedule for later.

Slots sit inside the restaurant's hours, at least 45 minutes ahead; the bill is the same as ordering now (the honest
bill has no time-of-day fee); the tracking clock starts so the order reaches the door at the slot; MCP cannot
schedule and its preview_order result keeps its exact shape."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.services import schedule
from app.services.orders import simulate

from .test_orders import _add, _place, _preview, _user

IST = schedule.IST


def _at(day: int, hh: int, mm: int) -> datetime:
    return datetime(2026, 12, day, hh, mm, tzinfo=IST).astimezone(timezone.utc)


def _r(hours="10:00-23:00", is_open=True):
    return SimpleNamespace(id="R001", name="Test Kitchen", open_hours=hours, is_open=is_open)


def test_slots_start_45_minutes_ahead_on_the_half_hour_inside_the_hours():
    s = schedule.slots(_r(), _at(26, 12, 10))
    assert s[0] == _at(26, 13, 0)  # 12:10 + 45 min = 12:55, rounded up to 13:00
    assert all(t.astimezone(IST).minute in (0, 30) for t in s)
    assert max(t.astimezone(IST) for t in s if t.astimezone(IST).day == 26).strftime("%H:%M") == "23:00"
    assert _at(26, 23, 30) not in s and _at(27, 9, 30) not in s and _at(27, 10, 0) in s
    assert s[-1] <= _at(26, 12, 10) + timedelta(hours=24)
    assert schedule.slots(_r(), _at(26, 12, 15))[0] == _at(26, 13, 0)  # 13:00 exactly 45 min ahead is allowed
    assert schedule.slots(_r(), _at(26, 12, 16))[0] == _at(26, 13, 30)


def test_overnight_hours_and_closed_restaurants():
    s = schedule.slots(_r("18:00-02:00"), _at(26, 20, 0))
    labels = [t.astimezone(IST).strftime("%H:%M") for t in s]
    assert labels[0] == "21:00" and "01:30" in labels and "02:00" in labels and "02:30" not in labels
    assert "12:00" not in labels and "18:00" in labels  # tomorrow evening's slots follow
    assert schedule.slots(_r(is_open=False), _at(26, 12, 0)) == []


def test_check_slot_reasons():
    now = _at(26, 12, 0)
    assert schedule.check_slot(_r(), _at(26, 13, 0), now) is None
    assert "45 minutes" in schedule.check_slot(_r(), _at(26, 12, 30), now)
    assert "hour or half hour" in schedule.check_slot(_r(), _at(26, 13, 10), now)
    assert "not open" in schedule.check_slot(_r(), _at(26, 23, 30), now)
    assert "24 hours" in schedule.check_slot(_r(), _at(27, 13, 0), now)


def test_the_clock_starts_so_the_order_reaches_the_door_at_the_slot():
    placed = _at(26, 12, 0)
    slot = _at(26, 14, 0)
    order = SimpleNamespace(prep_minutes=15, distance_km=5.0, rain=False, contactless=False, placed_at=placed,
                            scheduled_for=slot, handed_over_at=None, cancelled_at=None)
    waiting = simulate(order, placed + timedelta(minutes=10), 1.0)
    assert waiting.waiting and waiting.status == "PLACED" and waiting.elapsed == 0
    at_door = waiting.stages["AT_DOOR"]
    assert abs((slot - waiting.start).total_seconds() / 60 - at_door) < 1e-6
    after_accept = waiting.start + timedelta(minutes=waiting.ms["ACCEPTED"] + 0.5)
    assert simulate(order, after_accept, 1.0).status == "ACCEPTED"  # once the clock starts, the stages run as usual
    assert simulate(order, slot, 1.0).stage == "AT_DOOR"  # at the slot the rider is at the door
    now_order = SimpleNamespace(**{**vars(order), "scheduled_for": None})
    assert simulate(now_order, placed, 1.0).start == placed  # an order for now starts at once, as before


def test_a_scheduled_order_end_to_end(client, new_user):
    h = _user(new_user)
    _add(client, h, "D0001", replace=True)
    now_total = _preview(client, h)["bill"]["total"]
    got = client.get("/api/restaurants/R001/slots", headers=h).json()
    assert got["slots"] and "Same bill" in got["note"]
    slot = got["slots"][min(2, len(got["slots"]) - 1)]
    p = _preview(client, h, scheduled_for=slot["at"])
    assert p["bill"]["total"] == now_total  # same bill as ordering now
    assert p["scheduled_label"] == slot["label"] and p["eta"]["label"].startswith("arrives about ")
    o = _place(client, h, p["confirmation_id"]).json()
    assert datetime.fromisoformat(o["scheduled_for"]) == datetime.fromisoformat(slot["at"])
    track = client.get(f"/api/orders/{o['order_id']}", headers=h).json()
    assert track["status"] == "PLACED" and track["can_cancel"]
    assert track["delivery"]["stage_label"].startswith("Scheduled for ")
    assert track["eta"]["label"].startswith("arrives about ") and track["eta"]["low_min"] >= 45


def test_slots_that_cannot_be_honoured_are_refused(client, new_user):
    h = _user(new_user)
    _add(client, h, "D0001", replace=True)
    soon = (datetime.now(timezone.utc) + timedelta(minutes=20)).isoformat()
    r = client.post("/api/orders/preview", headers=h, json={"scheduled_for": soon})
    assert r.status_code in (409, 422) and r.json()["error"]["code"] == "SLOT_UNAVAILABLE", r.text
    assert "45 minutes" in r.json()["error"]["message"]


def test_mcp_preview_cannot_schedule_and_keeps_its_shape():
    from app.schemas import PreviewOut, PreviewView
    assert "scheduled_for" not in PreviewOut.model_fields and "scheduled_for" in PreviewView.model_fields
