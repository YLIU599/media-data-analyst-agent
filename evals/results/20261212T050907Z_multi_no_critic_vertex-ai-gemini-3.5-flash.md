Configuration: `multi_no_critic`. Models: orchestrator `vertex_ai/gemini-3.5-flash`, specialist `vertex_ai/gemini-3.5-flash`, critic `deepseek/deepseek-flash`, fallback `deepseek/deepseek-flash`. IMDb backend: `duckdb-gold-export-2026-12-11`. Run: 2026-12-12T05:09+00:00.

| Metric | Result |
|---|---|
| Expected run status | 78% (31/40) |
| Expected analyses and cohorts | 75% (24/32) |
| Findings whose numbers match their cited evidence | 92% (117/127) |
| Findings shown as evidence-backed (numeric check and critic) | 92% (117/127) |
| Latency of completed runs, median / max | 43.1 s / 105.9 s |
| Model calls per run, mean | 9 |
| Tokens per run, mean | 24176 |
| Calls served by the fallback model after a rate limit | 0 |
| Injected wrong number caught by the verifier | 96% (25/26) |
| Injected wrong number labelled unsupported by the critic | no critic |
| Injected causal claim labelled unsupported by the critic | no critic |

| Case | Status | Plan | Evidence-backed / findings | Time |
|---|---|---|---|---|
| bgm-compare-seasons | error | False | -/- | 38.6 s |
| bgm-year-popularity | error | False | -/- | 62.8 s |
| bgm-gap | error | False | -/- | 54.7 s |
| bgm-top-year | completed | True | 5/5 | 77.7 s |
| bgm-distribution | completed | True | 5/5 | 35.5 s |
| bgm-most-rated | error | False | -/- | 56.3 s |
| bgm-three-seasons | completed | True | 3/3 | 43.9 s |
| imdb-decades | completed | True | 3/3 | 48.4 s |
| imdb-genre-compare | completed | True | 5/5 | 39.6 s |
| imdb-top-series | completed | True | 3/4 | 47.8 s |
| imdb-gap | completed | True | 3/3 | 44.0 s |
| imdb-distribution | completed | True | 4/5 | 35.7 s |
| edge-out-of-scope | out_of_scope | None | 0/0 | 2.4 s |
| edge-cross-platform | error | False | -/- | 64.4 s |
| edge-unsupported-dimension | completed | None | 5/5 | 52.5 s |
| edge-ambiguous | needs_clarification | None | 0/0 | 5.2 s |
| bgm-year-vs-year | error | False | -/- | 51.8 s |
| bgm-fall-top | completed | True | 4/4 | 68.7 s |
| bgm-summer-trend | error | False | -/- | 64.9 s |
| bgm-gap-winter | completed | True | 2/3 | 34.0 s |
| bgm-spread | completed | True | 4/5 | 70.7 s |
| bgm-most-rated-recent | completed | True | 2/2 | 66.1 s |
| bgm-fall-vs-winter | error | False | -/- | 86.5 s |
| bgm-chinese | completed | True | 5/6 | 42.4 s |
| imdb-horror-trend | completed | True | 4/5 | 49.5 s |
| imdb-mini-vs-series | completed | True | 5/5 | 29.6 s |
| imdb-top-animation | completed | True | 4/5 | 26.8 s |
| imdb-doc-distribution | completed | True | 3/4 | 30.7 s |
| imdb-scifi-gap | completed | True | 3/3 | 36.9 s |
| imdb-action-vs-adventure | completed | True | 5/5 | 31.9 s |
| imdb-series-by-year | completed | True | 4/4 | 28.5 s |
| imdb-most-voted-90s | completed | True | 6/6 | 40.9 s |
| imdb-romance-vs-comedy | completed | True | 6/7 | 45.0 s |
| imdb-crime-series-distribution | completed | True | 3/4 | 44.5 s |
| edge-forecast | completed | None | 5/5 | 82.9 s |
| edge-future-years | insufficient_data | None | 3/3 | 41.8 s |
| edge-unknown-source | out_of_scope | None | 0/0 | 4.4 s |
| edge-causal | completed | True | 6/6 | 37.0 s |
| edge-vague-source | completed | None | 4/4 | 105.9 s |
| edge-instruction-in-question | completed | None | 3/3 | 41.6 s |
