"""
routers/settings.py
런타임 설정 조회/변경 API.

현재 항목:
  silence_sec — 마지막 움직임 이후 이 시간(초) 동안 정지가 이어지면 녹화 종료.
  max_session_sec — 움직임이 이어져도 세션 시작 후 이 시간(초)이 지나면 녹화를 끊어
                 로그를 만든다. 움직임이 계속되면 곧바로 새 세션이 시작된다.
  두 항목 모두 변경 즉시 반영 (서버 재시작 불필요).
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from camera import (
    camera_manager, MIN_SILENCE_SEC, MAX_SILENCE_SEC,
    MIN_MAX_SESSION_SEC, MAX_MAX_SESSION_SEC,
)

router = APIRouter(prefix="/api/settings")


class SettingsUpdate(BaseModel):
    silence_sec: float | None = Field(
        default=None,
        description=f"녹화 종료까지 무동작 대기 시간(초). {MIN_SILENCE_SEC}~{MAX_SILENCE_SEC}",
    )
    max_session_sec: float | None = Field(
        default=None,
        description=f"세션 최대 길이(초). {MIN_MAX_SESSION_SEC}~{MAX_MAX_SESSION_SEC}",
    )


def _current() -> dict:
    return {
        "silence_sec": camera_manager.silence_sec,
        "silence_sec_min": MIN_SILENCE_SEC,
        "silence_sec_max": MAX_SILENCE_SEC,
        "max_session_sec": camera_manager.max_session_sec,
        "max_session_sec_min": MIN_MAX_SESSION_SEC,
        "max_session_sec_max": MAX_MAX_SESSION_SEC,
    }


@router.get("")
def get_settings():
    return _current()


@router.put("")
def update_settings(payload: SettingsUpdate):
    if payload.silence_sec is not None:
        try:
            camera_manager.set_silence_sec(payload.silence_sec)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="silence_sec 값이 올바르지 않습니다.")
    if payload.max_session_sec is not None:
        try:
            camera_manager.set_max_session_sec(payload.max_session_sec)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="max_session_sec 값이 올바르지 않습니다.")
    return _current()
