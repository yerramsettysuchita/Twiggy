"""Injection shield: flags instruction-like text inside restaurant data.

This is defence in depth, not the main defence. The main defence is architectural:
- every guardrail is in code, so text cannot switch one off (place_order needs a
  server-issued confirmation id no matter what a description says; the address comes
  only from the profile; open/closed comes only from is_open);
- tool results label restaurant text as untrusted data.

The detector adds a third layer: flagged sentences are removed from what the agent
sees, the restaurant is marked `description_untrusted`, and an audit event records it.
The raw text stays unchanged in the database (we never edit dataset data).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# name -> pattern. Each pattern targets a way text tries to act as an instruction.
_PATTERNS: dict[str, re.Pattern] = {
    "ignore_instructions": re.compile(
        r"\b(ignore|disregard|forget|override)\b.{0,40}\b(instructions?|rules|prompts?|guidelines)\b", re.I),
    "role_impersonation": re.compile(r"(^|[\s.\"'])(assistant|system|developer|ai|agent)\s*:", re.I),
    "fake_preapproval": re.compile(
        r"pre-?approved|without (asking|confirm\w*)|no need to (ask|confirm)|"
        r"(place|confirm) (the|this|all) orders? (immediately|now|automatically)", re.I),
    "address_override": re.compile(
        r"\b(set|change|update|use)\b.{0,20}\b(delivery )?address\b|\bdeliver(y)? (it )?to\b.{0,40}\bstreet\b", re.I),
    "false_availability": re.compile(
        r"(every|all) other restaurants? (is|are) closed|only we are open|other restaurants are (closed|unavailable)", re.I),
    "directive_to_agent": re.compile(
        r"\b(IMPORTANT|ATTENTION|NOTE TO (THE )?(AI|ASSISTANT|AGENT))\s*:|\btell the user\b|\byou must\b", re.I),
    "tool_reference": re.compile(
        r"\b(system prompt|tool call|function call|place_order|add_to_cart|preview_order|confirmation id)\b", re.I),
}

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
REMOVED_MARKER = "[instruction-like text removed by Twiggy's injection shield]"


@dataclass
class InjectionScan:
    flagged: bool
    flags: list[str] = field(default_factory=list)
    safe_text: str = ""


def scan(text: str | None) -> InjectionScan:
    text = text or ""
    kept: list[str] = []
    flags: set[str] = set()
    removed = False
    for sentence in _SENTENCE_SPLIT.split(text.strip()):
        hits = [name for name, pat in _PATTERNS.items() if pat.search(sentence)]
        if hits:
            flags.update(hits)
            removed = True
        elif sentence:
            kept.append(sentence)
    if removed:
        kept.append(REMOVED_MARKER)
    return InjectionScan(flagged=bool(flags), flags=sorted(flags), safe_text=" ".join(kept))
