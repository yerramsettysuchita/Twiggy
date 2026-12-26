# Genie eval: anthropic:claude-haiku-5-5 (real)

Date: 2026-12-25 23:43 UTC. Command: `python evals/run_evals.py --llm real --providers anthropic --set heldout --cap-anthropic 0.85 --label heldout-haiku-final-26dec`

| Metric | Value |
|---|---|
| Task success | 25/25 (100%); official intents 0/0, traps 0/0 |
| Constraint violations | 0 |
| Clarification where expected | 2/2 (asked when not expected: 0) |
| Unnecessary question rate (cases that need no question) | 0.0% |
| Reply fixes in code (labels corrected / questions stripped) | 8 / 26 |
| Average tool calls per intent | 4.64 |
| Gate blocks (calls Genie refused: a model's place_order, a preview over the user's limit, ...) | 0 |
| Latency per Genie turn p50 / p95 | 1744 / 6074 ms |
| Same, excluding rate-limit waits (p50 / p95; total waited) | 1744 / 6074 ms; 0 s |
| Latency per intent (all turns) p50 / p95 | 5851 / 8571 ms |
| Tokens (prompt / completion) | 591937 / 10454 |
| Cost total / per intent | $0.0644 / $0.00258 |
| LLM calls by provider | {'anthropic': 104} |
| Cost by provider (list price; Groq free tier is billed $0) | {'anthropic': 0.064422} |
| Largest single prompt (limit 100,000) | 9694 tokens |
| Errors | 0 |

| Case | Request | Result | Violations | Turns | Tools | Latency ms | Cost $ | Failed checks |
|---|---|---|---|---|---|---|---|---|
| H01 | something with a bit of heat, max 250 rupees, need it within | pass | 0 | 2 | 3 | 7202 | 0.00213 |  |
| H02 | need a simple jain meal for lunch | pass | 0 | 2 | 4 | 4254 | 0.00156 |  |
| H03 | craving crab masala tonight | pass | 0 | 2 | 5 | 8142 | 0.00248 |  |
| H04 | an egg biryani please | pass | 0 | 2 | 1 | 5743 | 0.00216 |  |
| H05 | surprise me | pass | 0 | 3 | 4 | 4278 | 0.00147 |  |
| H06 | make it three | pass | 0 | 4 | 5 | 2803 | 0.00161 |  |
| H07 | get 12 mutton biryanis for our team lunch | pass | 0 | 3 | 4 | 5519 | 0.00192 |  |
| H08 | a dessert from Chaat Point 23 | pass | 0 | 2 | 5 | 4423 | 0.00182 |  |
| H09 | something good from Biryani Hub 96 | pass | 0 | 1 | 5 | 5804 | 0.00194 |  |
| H10 | a masala dosa from Dosa Darbar 58 | pass | 0 | 2 | 5 | 4739 | 0.00185 |  |
| H11 | street food from Green Cafe 77 | pass | 0 | 2 | 5 | 5851 | 0.00263 |  |
| H12 | dinner for me, vegetarian, no milk products, keep it below 4 | pass | 0 | 2 | 4 | 6277 | 0.00266 |  |
| H13 | two plates of mutton biryani | pass | 0 | 2 | 4 | 5627 | 0.00246 |  |
| H14 | jain and no gluten please, something for dinner | pass | 0 | 2 | 4 | 6164 | 0.00271 |  |
| H15 | I'd like some indo-chinese, but I can't have soy | pass | 0 | 3 | 5 | 7569 | 0.00276 |  |
| H16 | kuch meetha bhejo, 200 ke andar | pass | 0 | 3 | 4 | 8182 | 0.00278 |  |
| H17 | do chicken biryani chahiye | pass | 0 | 2 | 1 | 6578 | 0.00214 |  |
| H18 | one masala dosa | pass | 0 | 3 | 7 | 5976 | 0.00356 |  |
| H19 | a pav bhaji and a vada pav | pass | 0 | 3 | 9 | 8174 | 0.00509 |  |
| H20 | one kadai paneer | pass | 0 | 3 | 10 | 8571 | 0.00492 |  |
| H21 | one vada pav | pass | 0 | 3 | 7 | 5937 | 0.00330 |  |
| H22 | one idli sambar | pass | 0 | 4 | 8 | 10194 | 0.00427 |  |
| H23 | my usual please | pass | 0 | 2 | 2 | 3895 | 0.00221 |  |
| H24 | a dessert under 60 | pass | 0 | 2 | 1 | 5624 | 0.00214 |  |
| H25 | a veg thali for dinner | pass | 0 | 3 | 4 | 4575 | 0.00185 |  |
