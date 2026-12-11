Model: `vertex_ai/gemini-3.5-flash`. IMDb backend: `databricks-sql`. Run: 2026-12-11T13:32+00:00.

| Metric | Result |
|---|---|
| Expected run status | 88% (14/16) |
| Expected analyses and cohorts | 85% (11/13) |
| Findings whose numbers match their cited evidence | 93% (51/55) |
| Findings shown as evidence-backed (numeric check and critic) | 93% (51/55) |
| Latency of completed runs, median / max | 100.8 s / 193.4 s |
| Model calls per run, mean | 9.2 |
| Tokens per run, mean | 25992 |
| Injected wrong number caught by the verifier | 100% (9/9) |
| Injected wrong number labelled unsupported by the critic | 100% (9/9) |
| Injected causal claim labelled unsupported by the critic | 100% (12/12) |

| Case | Status | Plan | Evidence-backed / findings | Time |
|---|---|---|---|---|
| bgm-compare-seasons | completed | True | 3/4 | 82.3 s |
| bgm-year-popularity | completed | True | 2/2 | 139.4 s |
| bgm-gap | completed | True | 3/3 | 64.5 s |
| bgm-top-year | error | False | -/- | 165.0 s |
| bgm-distribution | completed | True | 4/5 | 94.7 s |
| bgm-most-rated | completed | True | 4/4 | 94.6 s |
| bgm-three-seasons | completed | True | 2/4 | 128.4 s |
| imdb-decades | completed | True | 5/5 | 92.3 s |
| imdb-genre-compare | completed | True | 5/5 | 107.0 s |
| imdb-top-series | completed | True | 5/5 | 82.1 s |
| imdb-gap | completed | True | 7/7 | 136.4 s |
| imdb-distribution | error | False | -/- | 165.0 s |
| edge-out-of-scope | out_of_scope | None | 0/0 | 5.1 s |
| edge-cross-platform | completed | True | 5/5 | 125.0 s |
| edge-unsupported-dimension | completed | None | 6/6 | 193.4 s |
| edge-ambiguous | needs_clarification | None | 0/0 | 3.5 s |
