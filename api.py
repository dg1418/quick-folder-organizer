"""설정된 폴더에서 읽기 전용 정리 제안을 제공하는 FastAPI."""
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException

from organizer import build_plan, repository_categories


app = FastAPI(title="빠른폴더정리")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/suggestions")
def suggestions():
    source = Path(os.environ.get("ORGANIZER_INBOX", "/data/inbox")).resolve()
    root = Path(os.environ.get("ORGANIZER_REPOSITORY", "/data/repository")).resolve()
    model = os.environ.get("ORGANIZER_MODEL") or None
    if (not source.is_dir() or not root.is_dir() or source.is_relative_to(root)
            or root.is_relative_to(source)):
        raise HTTPException(status_code=503, detail="시연 폴더 설정을 확인하세요.")
    try:
        plan = build_plan(source, root, repository_categories(root), model, limit=5)
    except (OSError, ValueError, KeyError) as error:
        raise HTTPException(status_code=503, detail=f"정리 제안 실패 ({error})") from error
    return {
        "message": f"정리 제안 {len(plan)}개 · 실제 이동은 CLI에서 승인하세요.",
        "count": len(plan),
        "suggestions": [
            {"file": file.name, "destination": str(target.relative_to(root))}
            for file, target in plan.items()
        ],
    }
