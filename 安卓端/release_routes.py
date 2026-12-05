"""FinLend APK distribution routes, included before the Web SPA fallback."""

import re
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter(include_in_schema=False)
releases = Path(__file__).resolve().parents[1] / "android"


def public_file(name, media_type, download=False):
    path = releases / name
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(
        path,
        media_type=media_type,
        filename=name if download else None,
        headers={"Cache-Control": "no-store"},
    )


@router.get("/android")
@router.get("/android/")
def download_page():
    return public_file("index.html", "text/html")


@router.get("/android/latest.json")
def latest_release():
    return public_file("latest.json", "application/json")


@router.get("/android/download-qr.png")
def release_qr():
    return public_file("download-qr.png", "image/png")


@router.get("/android/{filename}")
def download_apk(filename: str):
    if not re.fullmatch(r"FinLend-[0-9]+\.[0-9]+\.[0-9]+\.apk", filename):
        raise HTTPException(404)
    return public_file(filename, "application/vnd.android.package-archive", download=True)
