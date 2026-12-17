from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.paths import TOOL_LOGIC_ROOT

router = APIRouter(prefix="/branding", tags=["branding"])


@router.get("/yardi-logo-white")
def yardi_logo_white() -> FileResponse:
    for rel in (
        Path("assets") / "yardi_logo_white.png",
        Path("YArdilogo.png"),
        Path("rd_income_tool") / "yardi_logo_white.png",
    ):
        path = TOOL_LOGIC_ROOT / rel
        if path.is_file():
            return FileResponse(path, media_type="image/png", filename="yardi_logo_white.png")
    raise HTTPException(status_code=404, detail="Yardi logo file not found under backend/tool_logic")
