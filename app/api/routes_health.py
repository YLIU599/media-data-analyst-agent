from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    # Not /healthz: Cloud Run reserves paths ending in "z" and never forwards them.
    return {"status": "ok"}
