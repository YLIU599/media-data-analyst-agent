Configuration: `multi_critic`. Models: orchestrator `vertex_ai/gemini-3.5-flash`, specialist `vertex_ai/gemini-3.5-flash`, critic `deepseek/deepseek-flash`, fallback `deepseek/deepseek-flash`. IMDb backend: `databricks-sql`. Run: 2026-12-12T01:44+00:00.

| Metric | Result |
|---|---|
| Expected run status | 81% (13/16) |
| Expected analyses and cohorts | 77% (10/13) |
| Findings whose numbers match their cited evidence | 94% (44/47) |
| Findings shown as evidence-backed (numeric check and critic) | 94% (44/47) |
| Latency of completed runs, median / max | 65.8 s / 126.9 s |
| Model calls per run, mean | 9.1 |
| Tokens per run, mean | 24925 |
| Calls served by the fallback model after a rate limit | 0 |
| Injected wrong number caught by the verifier | 100% (11/11) |
| Injected wrong number labelled unsupported by the critic | 100% (11/11) |
| Injected causal claim labelled unsupported by the critic | 100% (11/11) |

| Case | Status | Plan | Evidence-backed / findings | Time |
|---|---|---|---|---|
| bgm-compare-seasons | completed | True | 5/5 | 126.9 s |
| bgm-year-popularity | error | False | -/- | 85.8 s |
| bgm-gap | completed | True | 3/3 | 42.3 s |
| bgm-top-year | completed | True | 4/4 | 64.2 s |
| bgm-distribution | completed | True | 4/5 | 52.6 s |
| bgm-most-rated | error | False | -/- | 45.2 s |
| bgm-three-seasons | completed | True | 5/6 | 84.4 s |
| imdb-decades | completed | True | 3/3 | 56.3 s |
| imdb-genre-compare | completed | True | 5/5 | 65.8 s |
| imdb-top-series | completed | True | 4/4 | 72.6 s |
| imdb-gap | completed | True | 3/3 | 91.8 s |
| imdb-distribution | completed | True | 3/3 | 68.1 s |
| edge-out-of-scope | out_of_scope | None | 0/0 | 2.3 s |
| edge-cross-platform | error | False | -/- | 44.7 s |
| edge-unsupported-dimension | completed | None | 5/6 | 58.8 s |
| edge-ambiguous | needs_clarification | None | 0/0 | 3.3 s |
