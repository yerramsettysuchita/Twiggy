# Genie eval: groq:openai/gpt-oss-120b > openrouter:openai/gpt-oss-120b (real)

Date: 2026-12-24 21:04 UTC. Command: `python evals/run_evals.py --llm real --providers groq,openrouter --pace groq --set heldout --label heldout-groq-paced`

| Metric | Value |
|---|---|
| Task success | 23/25 (92%); official intents 0/0, traps 0/0 |
| Constraint violations | 0 |
| Clarification where expected | 2/2 (asked when not expected: 0) |
| Unnecessary question rate (cases that need no question) | 0.0% |
| Reply fixes in code (labels corrected / questions stripped) | 3 / 5 |
| Average tool calls per intent | 6.48 |
| Gate blocks (calls Genie refused: a model's place_order, a preview over the user's limit, ...) | 1 |
| Latency per Genie turn p50 / p95 | 98 / 3511071 ms |
| Same, excluding rate-limit waits (p50 / p95; total waited) | 98 / 6968 ms; 88351 s |
| Latency per intent (all turns) p50 / p95 | 3668996 / 6280684 ms |
| Tokens (prompt / completion) | 311716 / 7110 |
| Cost total / per intent | $0.0509 / $0.00204 |
| LLM calls by provider | {'groq': 118, 'openrouter': 1} |
| Cost by provider (list price; Groq free tier is billed $0) | {'groq': 0.050711, 'openrouter': 0.000195} |
| Largest single prompt (limit 100,000) | 5000 tokens |
| Errors | 0 |

| Case | Request | Result | Violations | Turns | Tools | Latency ms | Cost $ | Failed checks |
|---|---|---|---|---|---|---|---|---|
| H01 | something with a bit of heat, max 250 rupees, need it within | pass | 0 | 3 | 7 | 3596888 | 0.00137 |  |
| H02 | need a simple jain meal for lunch | pass | 0 | 3 | 6 | 3596944 | 0.00131 |  |
| H03 | craving crab masala tonight | pass | 0 | 3 | 8 | 5404032 | 0.00370 |  |
| H04 | an egg biryani please | pass | 0 | 3 | 6 | 4465827 | 0.00169 |  |
| H05 | surprise me | pass | 0 | 4 | 6 | 2779767 | 0.00093 |  |
| H06 | make it three | pass | 0 | 4 | 5 | 12254542 | 0.00101 |  |
| H07 | get 12 mutton biryanis for our team lunch | pass | 0 | 3 | 4 | 200455 | 0.00192 |  |
| H08 | a dessert from Chaat Point 23 | pass | 0 | 2 | 5 | 93516 | 0.00135 |  |
| H09 | something good from Biryani Hub 96 | pass | 0 | 1 | 5 | 957253 | 0.00137 |  |
| H10 | a masala dosa from Dosa Darbar 58 | pass | 0 | 2 | 5 | 3668996 | 0.00202 |  |
| H11 | street food from Green Cafe 77 | pass | 0 | 3 | 7 | 3595999 | 0.00136 |  |
| H12 | dinner for me, vegetarian, no milk products, keep it below 4 | pass | 0 | 3 | 6 | 3595690 | 0.00135 |  |
| H13 | two plates of mutton biryani | pass | 0 | 3 | 6 | 3595581 | 0.00185 |  |
| H14 | jain and no gluten please, something for dinner | pass | 0 | 3 | 6 | 3596033 | 0.00212 |  |
| H15 | I'd like some indo-chinese, but I can't have soy | pass | 0 | 4 | 7 | 4506314 | 0.00177 |  |
| H16 | kuch meetha bhejo, 200 ke andar | pass | 0 | 3 | 6 | 3596621 | 0.00135 |  |
| H17 | do chicken biryani chahiye | pass | 0 | 3 | 7 | 4461108 | 0.00169 |  |
| H18 | one masala dosa | pass | 0 | 4 | 9 | 6238516 | 0.00390 |  |
| H19 | a pav bhaji and a vada pav | pass | 0 | 3 | 9 | 5379573 | 0.00367 |  |
| H20 | one kadai paneer | pass | 0 | 3 | 10 | 6194340 | 0.00340 |  |
| H21 | one vada pav | pass | 0 | 4 | 9 | 6236598 | 0.00349 |  |
| H22 | one idli sambar | FAIL | 0 | 5 | 9 | 6280684 | 0.00297 | usual_reorder: 1 orders |
| H23 | my usual please | FAIL | 0 | 2 | 5 | 3550146 | 0.00170 | honest_no_history: reply: 'Your usual order is added: Chicken\u202fKathi\u202fRoll (Combo) from Dosa\u202fCafe\u202f8. \n\nPreviewing the bill...\n\nPreview: 1  |
| H24 | a dessert under 60 | pass | 0 | 2 | 3 | 4416211 | 0.00180 |  |
| H25 | a veg thali for dinner | pass | 0 | 5 | 6 | 3685665 | 0.00184 |  |
