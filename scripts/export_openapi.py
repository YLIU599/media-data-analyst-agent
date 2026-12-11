"""Write the API's OpenAPI document; the frontend generates its TypeScript types from it.

    uv run python scripts/export_openapi.py frontend/openapi.json
    (cd frontend && npm run gen:api)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.sources.registry import SourceRegistry  # noqa: E402


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("frontend/openapi.json")
    app = create_app(settings=Settings(_env_file=None), registry=SourceRegistry({}))
    out.write_text(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
