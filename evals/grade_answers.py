"""Score each run's final answer from 1 to 5 with a grader model and the rubric in evals/rubric.md.

    uv run python evals/grade_answers.py evals/results/<stamp>_<config>.json [--model deepseek/deepseek-flash]

Reads the runs saved in a results file, writes <results file stem>_grades.json next to it and
prints the mean score. The grader sees the question, status, answer, shown findings, caveats and
evidence, never the configuration name. Output that is not valid JSON with a score of 1 to 5 is
recorded as a failed grade, not as a score.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402

RUBRIC = (ROOT / "evals" / "rubric.md").read_text(encoding="utf-8")
SYSTEM = (
    "You grade the final output of a data analysis assistant. Apply the rubric exactly. Reply in json only, "
    'in this format: {"score": 4, "reason": "One or two sentences."}\n\n' + RUBRIC
)


class Grade(BaseModel):
    score: int = Field(ge=1, le=5)
    reason: str


def grading_input(run: dict) -> str:
    return json.dumps(
        {
            "question": run["question"],
            "status": run["status"],
            "answer": run.get("answer"),
            "findings_shown": run.get("findings", []),
            "caveats": run.get("caveats", []),
            "evidence": run.get("evidence", []),
        },
        ensure_ascii=False,
    )


async def grade_one(run: dict, model: str, semaphore: asyncio.Semaphore, api_key: str | None) -> dict:
    import litellm

    async with semaphore:
        try:
            response = await litellm.acompletion(
                model=model,
                messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": grading_input(run)}],
                response_format={"type": "json_object"},
                temperature=0.0,
                num_retries=3,
                timeout=90,
                api_key=api_key,
            )
            grade = Grade.model_validate_json(response.choices[0].message.content or "")
            return {"id": run["id"], "score": grade.score, "reason": grade.reason}
        except (ValidationError, ValueError) as exc:
            return {"id": run["id"], "score": None, "error": f"invalid grader output: {str(exc)[:200]}"}
        except Exception as exc:  # noqa: BLE001 - every failure is recorded
            return {"id": run["id"], "score": None, "error": f"{type(exc).__name__}: {str(exc)[:200]}"}


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("results", type=Path)
    parser.add_argument("--model", default="deepseek/deepseek-flash")
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args()

    settings = get_settings()  # reads .env; the DeepSeek key is passed to LiteLLM explicitly
    api_key = None
    if args.model.startswith("deepseek/") and settings.deepseek_api_key is not None:
        api_key = settings.deepseek_api_key.get_secret_value()
    data = json.loads(args.results.read_text(encoding="utf-8"))
    runs = [r for r in data["runs"] if r.get("status")]
    semaphore = asyncio.Semaphore(args.concurrency)
    grades = await asyncio.gather(*(grade_one(r, args.model, semaphore, api_key) for r in runs))
    scored = [g["score"] for g in grades if g["score"] is not None]
    out = {
        "results_file": args.results.name,
        "grader_model": args.model,
        "rubric": "evals/rubric.md",
        "graded": len(scored),
        "failed": len(grades) - len(scored),
        "mean_score": round(statistics.mean(scored), 2) if scored else None,
        "grades": grades,
    }
    path = args.results.with_name(args.results.stem + "_grades.json")
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(scored)} graded, {out['failed']} failed, mean {out['mean_score']} -> {path}")


if __name__ == "__main__":
    asyncio.run(main())
