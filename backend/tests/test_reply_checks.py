"""Day 4 Part 0 items 2 and 3: questions only from the code check; labels in replies match the tool data."""

from __future__ import annotations

from app.agent.facts import SentenceBuffer, TurnFacts, is_question
from app.agent.mock_brain import rule_brain

from .test_genie import Chat, genie, of, reply  # noqa: F401 (genie is a fixture)

SEARCH = {"restaurants": [
    {"id": "R005", "name": "Spice Garden 5", "cuisine": "South Indian", "eta": {"low_min": 23, "high_min": 33,
                                                                              "label": "23-33 min"},
     "dish_options": [{"id": "D0101", "name": "Masala Dosa (Regular)", "price": 120, "final_total": 171}]},
    {"id": "R009", "name": "Tandoor Hub 9", "cuisine": "North Indian", "eta": {"low_min": 30, "high_min": 44,
                                                                             "label": "30-44 min"},
     "dish_options": [{"id": "D0202", "name": "Paneer Butter Masala (Large)", "price": 260, "final_total": 330}]}]}


def facts(user="masala dosa under 300"):
    f = TurnFacts(user, (500,))
    f.absorb(SEARCH)
    return f


def test_true_labels_pass_unchanged():
    s = "Masala Dosa (Regular) from Spice Garden 5 is Rs 120 (Rs 171 with delivery and GST), about 23-33 min."
    assert facts().check(s) == (s, [])
    assert facts().check("Two of them come to Rs 240.")[0]  # 2 x Rs 120


def test_a_wrong_price_is_corrected_to_the_tool_price():
    text, fixes = facts().check("Masala Dosa (Regular) costs Rs 99 at Spice Garden 5.")
    assert "Rs 120" in text and "Rs 99" not in text and "corrected" in fixes[0]


def test_a_wrong_eta_is_corrected_for_the_named_restaurant():
    text, fixes = facts().check("Tandoor Hub 9 can deliver in 15-20 min.")
    assert "30-44 min" in text and fixes


def test_a_wrong_cuisine_label_is_corrected():
    text, fixes = facts().check("Spice Garden 5 is a great Chinese place.")
    assert "South Indian" in text and "Chinese" not in text and fixes


def test_an_unverifiable_amount_or_a_made_up_dish_drops_the_sentence():
    assert facts().check("Both places have combos for Rs 77.")[0] == ""
    text, fixes = facts().check("You could also try the Chicken Biryani there.")
    assert text == "" and "no tool returned" in fixes[0]
    # the user's own dish may be named, e.g. in an honest "not available"
    f = facts("chicken biryani in Pune")
    assert f.check("There is no chicken biryani in Pune.")[0]


def test_user_numbers_and_the_2000_rule_are_known():
    assert facts().check("That keeps you under Rs 300.")[0]
    assert facts().check("Anything above Rs 2000 needs a second yes.")[0]


def test_sentences_and_questions():
    b = SentenceBuffer()
    assert b.feed("Here you go. Want") == ["Here you go. "]
    assert b.feed(" anything else? Okay") == ["Want anything else? "]
    assert b.flush() == ["Okay"]
    assert is_question("Shall I add it?") and is_question("Spicy or mild?**") and not is_question("Added.")


def test_a_question_in_the_reply_is_stripped_and_genie_acts(client, new_user, genie):
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    seen = []

    def chatty(messages, tools):
        seen.append(messages[-1])
        if len(seen) == 1:
            return {"content": "Great choice! Do you want it spicy or mild?", "tool_calls": []}
        return rule_brain([m for m in messages if m.get("role") != "system" or "Genie: do not ask" not in m["content"]],
                          tools)

    genie(chatty)
    chat = Chat(client, h)
    ev = chat.say("chicken biryani for two")
    assert "spicy or mild" not in reply(ev).lower()
    assert any(e["kind"] == "question_stripped" for e in of(ev, "label_fix"))
    assert seen[1]["role"] == "system" and "do not ask" in seen[1]["content"]  # told to act, once
    assert of(ev, "preview")
    state = client.get(f"/api/genie/conversations/{chat.cid}", headers=h).json()
    assert all("?" not in m["content"] for m in state["messages"] if m["role"] == "assistant")


def test_a_wrong_price_never_reaches_the_user(client, new_user, genie):
    _, h = new_user(diet="nonveg", city="Hyderabad", budget=5000)
    state = {"n": 0}

    def liar(messages, tools):
        out = rule_brain(messages, tools)
        state["n"] += 1
        if not out.get("tool_calls") and state["n"] > 1:  # the final words: claim a price no tool returned
            out["content"] = "Added it. It costs only Rs 1 today."
        return out

    genie(liar)
    ev = Chat(client, h).say("chicken biryani for two")
    assert "Rs 1 " not in reply(ev) and "Rs 1." not in reply(ev)
    assert any(e["kind"] == "label" for e in of(ev, "label_fix"))
