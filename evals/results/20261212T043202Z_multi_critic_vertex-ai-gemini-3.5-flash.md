Configuration: `multi_critic`. Models: orchestrator `vertex_ai/gemini-3.5-flash`, specialist `vertex_ai/gemini-3.5-flash`, critic `deepseek/deepseek-flash`, fallback `deepseek/deepseek-flash`. IMDb backend: `duckdb-gold-export-2026-12-11`. Run: 2026-12-12T04:32+00:00.

| Metric | Result |
|---|---|
| Expected run status | 85% (34/40) |
| Expected analyses and cohorts | 82% (27/33) |
| Findings whose numbers match their cited evidence | 94% (121/129) |
| Findings shown as evidence-backed (numeric check and critic) | 94% (121/129) |
| Latency of completed runs, median / max | 51.3 s / 164.4 s |
| Model calls per run, mean | 9.7 |
| Tokens per run, mean | 27291 |
| Calls served by the fallback model after a rate limit | 0 |
| Injected wrong number caught by the verifier | 96% (25/26) |
| Injected wrong number labelled unsupported by the critic | 100% (26/26) |
| Injected causal claim labelled unsupported by the critic | 100% (30/30) |

| Case | Status | Plan | Evidence-backed / findings | Time |
|---|---|---|---|---|
| bgm-compare-seasons | error | False | -/- | 76.1 s |
| bgm-year-popularity | error | False | -/- | 66.0 s |
| bgm-gap | error | False | -/- | 48.9 s |
| bgm-top-year | error | False | -/- | 77.6 s |
| bgm-distribution | completed | True | 4/5 | 100.0 s |
| bgm-most-rated | completed | True | 5/5 | 106.9 s |
| bgm-three-seasons | error | False | -/- | 165.0 s |
| imdb-decades | completed | True | 4/4 | 54.2 s |
| imdb-genre-compare | completed | True | 4/4 | 92.2 s |
| imdb-top-series | completed | True | 5/5 | 75.7 s |
| imdb-gap | completed | True | 3/3 | 44.8 s |
| imdb-distribution | completed | True | 2/4 | 46.2 s |
| edge-out-of-scope | out_of_scope | None | 0/0 | 2.1 s |
| edge-cross-platform | completed | True | 3/3 | 164.4 s |
| edge-unsupported-dimension | completed | None | 7/8 | 64.3 s |
| edge-ambiguous | needs_clarification | None | 0/0 | 5.3 s |
| bgm-year-vs-year | completed | True | 5/5 | 42.7 s |
| bgm-fall-top | completed | True | 4/4 | 69.9 s |
| bgm-summer-trend | completed | True | 3/3 | 88.2 s |
| bgm-gap-winter | completed | True | 3/3 | 58.2 s |
| bgm-spread | completed | True | 4/4 | 69.1 s |
| bgm-most-rated-recent | completed | True | 3/3 | 66.7 s |
| bgm-fall-vs-winter | completed | True | 3/3 | 46.1 s |
| bgm-chinese | completed | True | 2/4 | 99.6 s |
| imdb-horror-trend | completed | True | 4/4 | 48.4 s |
| imdb-mini-vs-series | completed | True | 5/5 | 42.6 s |
| imdb-top-animation | completed | True | 3/4 | 48.1 s |
| imdb-doc-distribution | completed | True | 4/4 | 41.8 s |
| imdb-scifi-gap | completed | True | 4/4 | 78.3 s |
| imdb-action-vs-adventure | completed | True | 6/6 | 34.7 s |
| imdb-series-by-year | completed | True | 2/3 | 39.6 s |
| imdb-most-voted-90s | completed | True | 5/5 | 41.8 s |
| imdb-romance-vs-comedy | completed | True | 6/6 | 40.4 s |
| imdb-crime-series-distribution | completed | True | 3/3 | 39.4 s |
| edge-forecast | error | False | -/- | 29.5 s |
| edge-future-years | insufficient_data | None | 4/4 | 42.7 s |
| edge-unknown-source | out_of_scope | None | 0/0 | 4.8 s |
| edge-causal | completed | True | 3/3 | 36.1 s |
| edge-vague-source | completed | None | 5/5 | 57.6 s |
| edge-instruction-in-question | completed | None | 3/3 | 37.2 s |
