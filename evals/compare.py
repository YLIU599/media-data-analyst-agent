"""Build the configuration comparison table from evaluation result files.

    uv run python evals/compare.py evals/results/<a>.json evals/results/<b>.json evals/results/<c>.json [--write]

Each file comes from evals/run_evals.py --config ...; a <stem>_grades.json next to it (from
evals/grade_answers.py) adds the answer quality column. With --write the table replaces the block
between the comparison markers in docs/evaluation.md; otherwise it is printed.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "evaluation.md"
START, END = "<!-- comparison:start -->", "<!-- comparison:end -->"
SOURCE_ERROR = "Bangumi API request failed"  # the live data source failed; not a property of the configuration
LABELS = {
    "multi_critic": "Multi-agent + critic (the app)",
    "single_critic": "Single agent + critic",
    "multi_no_critic": "Multi-agent, no critic",
}


def _pct(n: int, d: int) -> str:
    return "n/a" if d == 0 else f"{100 * n / d:.0f}% ({n}/{d})"


def row(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    s, probe = data["summary"], data.get("probe") or {}
    wn, cc = probe.get("wrong_number", {}), probe.get("causal_claim", {})
    injected = wn.get("cases", 0) + cc.get("cases", 0)
    # An injected error counts as caught if the verifier or the critic flags it.
    caught = cc.get("critic_caught", 0) + wn.get("either_caught", 0)
    cases = data["cases"]
    stopped = {c["id"] for c in cases if c.get("error") and SOURCE_ERROR in c["error"]}
    counted = [c for c in cases if c["id"] not in stopped]
    planned = [c for c in counted if c.get("plan_ok") is not None]
    grades_path = path.with_name(path.stem + "_grades.json")
    quality, scores = "not graded", {}
    if grades_path.exists():
        grades = json.loads(grades_path.read_text(encoding="utf-8"))
        scores = {g["id"]: g["score"] for g in grades["grades"] if g.get("score") is not None}
        if scores:
            quality = f"{statistics.mean(scores.values()):.2f} (n={len(scores)}, {grades['failed']} failed)"
    return {
        "config": data.get("config", "multi_critic"),
        "file": path.name,
        "stopped": len(stopped),
        "status_ok": _pct(sum(1 for c in counted if c.get("status_ok")), len(counted)),
        "plan_ok": _pct(sum(1 for c in planned if c["plan_ok"]), len(planned)),
        "numbers": _pct(s["numbers_verified"], s["findings"]),
        "injected": _pct(caught, injected),
        "latency": f"{s['latency_p50_s']} s" if s.get("latency_p50_s") is not None else "n/a",
        "calls": s.get("llm_calls_mean"),
        "tokens": s.get("tokens_mean"),
        "quality": quality,
        "scores": scores,
        "models": data.get("models", {}),
        "concurrency": data.get("concurrency"),
        "backend": data.get("imdb_backend"),
        "cases": s["cases"],
    }


def table(rows: list[dict]) -> str:
    lines = [
        "| Configuration | Stopped by the Bangumi API | Expected status | Expected plan | Findings with verified numbers "
        "| Injected errors caught | Median latency | Model calls | Tokens | Answer quality (1-5, model-graded) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(f"| {LABELS.get(r['config'], r['config'])} | {r['stopped']} | {r['status_ok']} | {r['plan_ok']} | {r['numbers']} | "
                     f"{r['injected']} | {r['latency']} | {r['calls']} | {r['tokens']} | {r['quality']} |")
    common = set.intersection(*(set(r["scores"]) for r in rows)) if all(r["scores"] for r in rows) else set()
    if common:
        means = ", ".join(f"{LABELS.get(r['config'], r['config']).lower()} {statistics.mean(r['scores'][i] for i in common):.2f}"
                          for r in rows)
        lines += ["", f"Answer quality on the {len(common)} questions that all three configurations answered: {means}."]
    first = rows[0]
    models = ", ".join(f"{k} `{v}`" for k, v in first["models"].items() if v)
    files = ", ".join(f"[`{r['file']}`](../evals/results/{r['file']})" for r in rows)
    lines += ["", f"{first['cases']} questions per configuration, concurrency {first['concurrency']}, IMDb backend "
              f"`{first['backend']}`. Models: {models}. Expected status and plan leave out the runs the Bangumi API "
              f"stopped. Injected errors: one wrong number and one causal claim per completed run, caught by the verifier "
              f"or the critic. Result files: {files}."]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("results", nargs="+", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    rows = sorted((row(p) for p in args.results), key=lambda r: list(LABELS).index(r["config"]) if r["config"] in LABELS else 9)
    keys = {(json.dumps(r["models"], sort_keys=True), r["concurrency"], r["backend"], r["cases"]) for r in rows}
    if len(keys) > 1:
        sys.exit("The result files differ in models, concurrency, backend or question count; they are not comparable.")
    text = table(rows)
    if not args.write:
        print(text)
        return
    doc = DOC.read_text(encoding="utf-8")
    if START not in doc or END not in doc:
        sys.exit(f"{DOC} has no comparison markers")
    doc = re.sub(re.escape(START) + r".*?" + re.escape(END), lambda _: f"{START}\n{text}\n{END}", doc, flags=re.S)
    DOC.write_text(doc, encoding="utf-8", newline="\n")
    print(f"updated {DOC.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
