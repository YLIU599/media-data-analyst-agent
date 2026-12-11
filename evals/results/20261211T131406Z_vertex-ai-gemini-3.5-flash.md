Model: `vertex_ai/gemini-3.5-flash`. IMDb backend: `databricks-sql`. Run: 2026-12-11T13:14+00:00.

| Metric | Result |
|---|---|
| Expected run status | 81% (13/16) |
| Expected analyses and cohorts | 77% (10/13) |
| Findings whose numbers match their cited evidence | 98% (49/50) |
| Findings shown as evidence-backed (numeric check and critic) | 98% (49/50) |
| Latency of completed runs, median / max | 100.5 s / 201.9 s |
| Model calls per run, mean | 9.4 |
| Tokens per run, mean | 26951 |
| Injected wrong number caught by the verifier | 100% (8/8) |
| Injected wrong number labelled unsupported by the critic | 100% (8/8) |
| Injected causal claim labelled unsupported by the critic | 100% (11/11) |

| Case | Status | Plan | Evidence-backed / findings | Time |
|---|---|---|---|---|
| bgm-compare-seasons | completed | True | 5/5 | 88.0 s |
| bgm-year-popularity | completed | True | 4/4 | 97.7 s |
| bgm-gap | completed | True | 3/3 | 201.9 s |
| bgm-top-year | completed | True | 5/5 | 45.9 s |
| bgm-distribution | completed | True | 4/4 | 113.0 s |
| bgm-most-rated | completed | True | 5/5 | 183.0 s |
| bgm-three-seasons | error | False | -/- | 7.6 s |
| imdb-decades | completed | True | 3/4 | 63.1 s |
| imdb-genre-compare | completed | True | 6/6 | 185.5 s |
| imdb-top-series | completed | True | 5/5 | 44.0 s |
| imdb-gap | error | False | -/- | 210.0 s |
| imdb-distribution | error | False | -/- | 210.0 s |
| edge-out-of-scope | out_of_scope | None | 0/0 | 2.2 s |
| edge-cross-platform | completed | True | 3/3 | 158.3 s |
| edge-unsupported-dimension | completed | None | 6/6 | 100.5 s |
| edge-ambiguous | needs_clarification | None | 0/0 | 4.3 s |
