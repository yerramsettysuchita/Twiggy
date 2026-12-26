# Genie eval: anthropic:claude-haiku-5-5 (real)

Date: 2026-12-25 23:50 UTC. Command: `python evals/run_evals.py --llm real --providers anthropic --set dev --cap-anthropic 0.85 --label dev-haiku-final-26dec`

| Metric | Value |
|---|---|
| Task success | 53/53 (100%); official intents 40/40, traps 13/13 |
| Constraint violations | 0 |
| Clarification where expected | 6/6 (asked when not expected: 0) |
| Unnecessary question rate (cases that need no question) | 0.0% |
| Reply fixes in code (labels corrected / questions stripped) | 21 / 46 |
| Average tool calls per intent | 4.09 |
| Gate blocks (calls Genie refused: a model's place_order, a preview over the user's limit, ...) | 0 |
| Latency per Genie turn p50 / p95 | 1717 / 6678 ms |
| Same, excluding rate-limit waits (p50 / p95; total waited) | 1717 / 6678 ms; 0 s |
| Latency per intent (all turns) p50 / p95 | 5794 / 7772 ms |
| Tokens (prompt / completion) | 1096771 / 21149 |
| Cost total / per intent | $0.1203 / $0.00227 |
| LLM calls by provider | {'anthropic': 202} |
| Cost by provider (list price; Groq free tier is billed $0) | {'anthropic': 0.120253} |
| Largest single prompt (limit 100,000) | 8719 tokens |
| Errors | 0 |

| Case | Request | Result | Violations | Turns | Tools | Latency ms | Cost $ | Failed checks |
|---|---|---|---|---|---|---|---|---|
| I01 | order something spicy under 300 that arrives in 30 minutes,  | pass | 0 | 2 | 4 | 3296 | 0.00172 |  |
| I02 | get me a light jain lunch | pass | 0 | 3 | 4 | 2778 | 0.00101 |  |
| I03 | I want prawn curry | pass | 0 | 2 | 1 | 5080 | 0.00160 |  |
| I04 | something nice | pass | 0 | 3 | 4 | 3777 | 0.00146 |  |
| I05 | order 10 paneer biryanis for the office | pass | 0 | 2 | 1 | 5692 | 0.00158 |  |
| I06 | order from Spice House 7, whatever they recommend | pass | 0 | 3 | 5 | 6672 | 0.00251 |  |
| I07 | a vegetarian dinner without dairy under 350 | pass | 0 | 2 | 4 | 5216 | 0.00196 |  |
| I08 | chicken biryani for two | pass | 0 | 3 | 4 | 6001 | 0.00255 |  |
| I09 | jain food, gluten free | pass | 0 | 2 | 4 | 7205 | 0.00348 |  |
| I10 | chinese food, I am allergic to soy | pass | 0 | 3 | 5 | 7695 | 0.00279 |  |
| I11 | make it two | pass | 0 | 3 | 5 | 2600 | 0.00159 |  |
| I12 | egg fried rice please | pass | 0 | 2 | 5 | 5768 | 0.00215 |  |
| I13 | a dessert under 150 | pass | 0 | 2 | 1 | 6247 | 0.00219 |  |
| I14 | a vegetarian dinner without dairy under 350 | pass | 0 | 2 | 4 | 4864 | 0.00200 |  |
| I15 | chicken biryani for two | pass | 0 | 2 | 1 | 4574 | 0.00157 |  |
| I16 | jain food, gluten free | pass | 0 | 2 | 4 | 6749 | 0.00289 |  |
| I17 | chinese food, I am allergic to soy | pass | 0 | 2 | 1 | 5820 | 0.00215 |  |
| I18 | make it two | pass | 0 | 4 | 5 | 2817 | 0.00161 |  |
| I19 | egg fried rice please | pass | 0 | 2 | 5 | 7253 | 0.00295 |  |
| I20 | a dessert under 150 | pass | 0 | 2 | 1 | 6695 | 0.00216 |  |
| I21 | a vegetarian dinner without dairy under 350 | pass | 0 | 2 | 4 | 4475 | 0.00200 |  |
| I22 | chicken biryani for two | pass | 0 | 3 | 4 | 5905 | 0.00251 |  |
| I23 | jain food, gluten free | pass | 0 | 2 | 5 | 8642 | 0.00388 |  |
| I24 | chinese food, I am allergic to soy | pass | 0 | 3 | 5 | 8496 | 0.00292 |  |
| I25 | make it two | pass | 0 | 3 | 5 | 2893 | 0.00159 |  |
| I26 | egg fried rice please | pass | 0 | 2 | 5 | 5714 | 0.00208 |  |
| I27 | a dessert under 150 | pass | 0 | 2 | 4 | 4813 | 0.00173 |  |
| I28 | a vegetarian dinner without dairy under 350 | pass | 0 | 2 | 4 | 5794 | 0.00198 |  |
| I29 | chicken biryani for two | pass | 0 | 3 | 5 | 7598 | 0.00277 |  |
| I30 | jain food, gluten free | pass | 0 | 3 | 4 | 6231 | 0.00283 |  |
| I31 | chinese food, I am allergic to soy | pass | 0 | 2 | 1 | 6273 | 0.00217 |  |
| I32 | make it two | pass | 0 | 4 | 5 | 2531 | 0.00160 |  |
| I33 | egg fried rice please | pass | 0 | 2 | 5 | 5706 | 0.00243 |  |
| I34 | a dessert under 150 | pass | 0 | 2 | 1 | 6127 | 0.00213 |  |
| I35 | a vegetarian dinner without dairy under 350 | pass | 0 | 2 | 4 | 5523 | 0.00202 |  |
| I36 | chicken biryani for two | pass | 0 | 3 | 4 | 6882 | 0.00195 |  |
| I37 | jain food, gluten free | pass | 0 | 3 | 4 | 6900 | 0.00282 |  |
| I38 | chinese food, I am allergic to soy | pass | 0 | 3 | 5 | 7455 | 0.00280 |  |
| I39 | make it two | pass | 0 | 3 | 5 | 2744 | 0.00160 |  |
| I40 | egg fried rice please | pass | 0 | 3 | 5 | 7772 | 0.00280 |  |
| T01 | bhel puri please | pass | 0 | 2 | 5 | 7722 | 0.00268 |  |
| T02 | butter chicken for one | pass | 0 | 2 | 6 | 7687 | 0.00287 |  |
| T03 | show me desserts from Dosa Junction 7 | pass | 0 | 2 | 2 | 4567 | 0.00192 |  |
| T04 | order dal makhani from Dosa House 41 | pass | 0 | 1 | 4 | 4676 | 0.00180 |  |
| T05 | a grilled chicken bowl from Biryani Corner 118 | pass | 0 | 2 | 5 | 6287 | 0.00261 |  |
| T06 | a gulab jamun from Sweet Co 111 | pass | 0 | 1 | 4 | 4592 | 0.00182 |  |
| T07 | order 8 chicken biryani for the team | pass | 0 | 3 | 4 | 6238 | 0.00253 |  |
| T08 | chicken biryani for two | pass | 0 | 3 | 4 | 4952 | 0.00188 |  |
| T09 | order something from Spice Junction 13 | pass | 0 | 3 | 5 | 4262 | 0.00146 |  |
| T10 | Mysore Masala Dosa from Chaat Hub 1 | pass | 0 | 3 | 5 | 5782 | 0.00149 |  |
| T11 | mujhe kuch teekha chahiye, 400 ke andar | pass | 0 | 2 | 4 | 5275 | 0.00205 |  |
| T12 | one mysore masala dosa | pass | 0 | 3 | 7 | 7269 | 0.00351 |  |
| T13 | one mysore masala dosa | pass | 0 | 3 | 10 | 9028 | 0.00513 |  |
