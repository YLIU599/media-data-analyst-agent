"""Ask the analyst a question from the command line (agent mode) and print the result.

    uv run python scripts/ask.py "Compare 2025 spring and summer anime on Bangumi"
    uv run python scripts/ask.py --json out.json "How have IMDb movie ratings changed by decade?"
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.contracts.report import AnalyzeRequest  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.service import analyze  # noqa: E402
from app.sources.registry import build_registry  # noqa: E402


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("question")
    parser.add_argument("--source", choices=["bangumi", "imdb"], default=None)
    parser.add_argument("--json", type=Path, default=None, help="Write the full AnalysisRun JSON here.")
    args = parser.parse_args()

    settings = get_settings()
    run = await analyze(AnalyzeRequest(mode="agent", question=args.question, source=args.source),
                        registry=build_registry(settings), settings=settings)
    print(f"status: {run.status}  source: {run.source}  backend: {run.backend}  data as of: {run.data_as_of}")
    print(f"answer: {run.answer}\n")
    for f in run.findings:
        print(f"[{f.finding_id}] {f.statement}  (numeric {f.numeric_check}, critic {f.critic_support}, evidence {f.evidence_ids})")
    for f in run.flagged_findings:
        print(f"FLAGGED [{f.finding_id}] {f.statement}  ({f.numeric_check}; {f.numeric_detail or f.critic_reason})")
    for h in run.hypotheses:
        print(f"[{h.hypothesis_id}] ({h.status}, {h.critic_label}) {h.statement}\n    test: {h.test_suggestion}")
    if run.critic:
        print(f"\ncritic: {run.critic.verdict} - {run.critic.summary}")
    for c in run.caveats:
        print(f"caveat: {c}")
    print(f"\n{run.usage.llm_calls} LLM calls, {run.usage.input_tokens} in / {run.usage.output_tokens} out tokens, "
          f"{run.usage.total_ms / 1000:.1f}s, models {run.usage.models}")
    print("steps:", " -> ".join(f"{s.name}({s.duration_ms}ms)" for s in run.steps))
    if args.json:
        args.json.write_text(run.model_dump_json(indent=2), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
