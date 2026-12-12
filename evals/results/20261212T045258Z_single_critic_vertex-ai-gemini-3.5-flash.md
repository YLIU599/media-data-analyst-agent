Configuration: `single_critic`. Models: orchestrator `vertex_ai/gemini-3.5-flash`, specialist `vertex_ai/gemini-3.5-flash`, critic `deepseek/deepseek-flash`, fallback `deepseek/deepseek-flash`. IMDb backend: `duckdb-gold-export-2026-12-11`. Run: 2026-12-12T04:52+00:00.

| Metric | Result |
|---|---|
| Expected run status | 82% (33/40) |
| Expected analyses and cohorts | 81% (26/32) |
| Findings whose numbers match their cited evidence | 78% (108/138) |
| Findings shown as evidence-backed (numeric check and critic) | 78% (108/138) |
| Latency of completed runs, median / max | 53.6 s / 139.9 s |
| Model calls per run, mean | 6.6 |
| Tokens per run, mean | 43684 |
| Calls served by the fallback model after a rate limit | 0 |
| Injected wrong number caught by the verifier | 100% (27/27) |
| Injected wrong number labelled unsupported by the critic | 100% (27/27) |
| Injected causal claim labelled unsupported by the critic | 100% (28/28) |

| Case | Status | Plan | Evidence-backed / findings | Time |
|---|---|---|---|---|
| bgm-compare-seasons | error | False | -/- | 59.3 s |
| bgm-year-popularity | error | False | -/- | 65.9 s |
| bgm-gap | error | False | -/- | 78.0 s |
| bgm-top-year | error | False | -/- | 61.2 s |
| bgm-distribution | completed | True | 5/5 | 46.5 s |
| bgm-most-rated | completed | True | 5/5 | 73.7 s |
| bgm-three-seasons | completed | True | 4/4 | 59.3 s |
| imdb-decades | completed | True | 3/4 | 60.6 s |
| imdb-genre-compare | completed | True | 5/5 | 64.0 s |
| imdb-top-series | completed | True | 4/5 | 54.5 s |
| imdb-gap | completed | True | 2/3 | 45.1 s |
| imdb-distribution | completed | True | 5/7 | 90.4 s |
| edge-out-of-scope | out_of_scope | None | 0/0 | 1.8 s |
| edge-cross-platform | out_of_scope | True | 0/0 | 7.8 s |
| edge-unsupported-dimension | needs_clarification | None | 0/0 | 18.1 s |
| edge-ambiguous | needs_clarification | None | 0/0 | 7.4 s |
| bgm-year-vs-year | error | False | -/- | 75.7 s |
| bgm-fall-top | completed | True | 6/8 | 127.9 s |
| bgm-summer-trend | completed | True | 5/6 | 115.6 s |
| bgm-gap-winter | completed | True | 3/4 | 87.7 s |
| bgm-spread | completed | True | 3/5 | 139.9 s |
| bgm-most-rated-recent | error | False | -/- | 33.7 s |
| bgm-fall-vs-winter | completed | True | 4/4 | 51.7 s |
| bgm-chinese | completed | True | 3/4 | 55.0 s |
| imdb-horror-trend | completed | True | 5/6 | 41.3 s |
| imdb-mini-vs-series | completed | True | 4/6 | 92.3 s |
| imdb-top-animation | completed | True | 5/5 | 26.1 s |
| imdb-doc-distribution | completed | True | 4/6 | 34.1 s |
| imdb-scifi-gap | completed | True | 2/4 | 32.0 s |
| imdb-action-vs-adventure | completed | True | 6/7 | 50.8 s |
| imdb-series-by-year | completed | True | 4/5 | 35.8 s |
| imdb-most-voted-90s | completed | True | 2/4 | 44.3 s |
| imdb-romance-vs-comedy | completed | True | 3/4 | 32.6 s |
| imdb-crime-series-distribution | completed | True | 4/5 | 52.7 s |
| edge-forecast | completed | None | 4/4 | 71.7 s |
| edge-future-years | insufficient_data | None | 0/0 | 10.6 s |
| edge-unknown-source | out_of_scope | None | 0/0 | 6.0 s |
| edge-causal | completed | True | 2/5 | 78.2 s |
| edge-vague-source | completed | None | 4/4 | 32.4 s |
| edge-instruction-in-question | completed | None | 2/4 | 19.2 s |
