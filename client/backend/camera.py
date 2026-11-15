"""
camera.py
웹캠 캡처 + 실시간 스트리밍 + MotionSession(30초 침묵 감지)

MotionSession 동작:
  움직임 감지 → 녹화 시작
  움직임 있을 때마다 타이머 리셋
  마지막 움직임으로부터 30초 침묵 → 녹화 종료 + 로그 1개 저장
"""

import asyncio
import base64
import os
import time
from datetime import datetime
from typing import Optional, Set

import cv2
import numpy as np

from motion_detector import MotionDetector, RawMotion
from recorder import Recorder
from ai_describer import describe_recording
from database import insert_motion_log, get_setting, set_setting

CAMERA_INDEX        = 0
# CAMERA_SOURCE 환경변수에 영상 파일 경로 또는 스트림 URL 을 지정하면 웹캠 대신 사용한다.
# 파일 입력은 끝에 도달하면 처음부터 반복 재생한다. CAMERA_LOOP=0 이면 반복하지 않고
# 마지막 프레임에서 멈춘다(같은 영상의 로그가 한 바퀴마다 다시 쌓이는 것을 막는다).
CAMERA_SOURCE       = os.getenv("CAMERA_SOURCE", "").strip() or None
CAMERA_LOOP         = os.getenv("CAMERA_LOOP", "1").strip() != "0"

# 실시간 화면 전송 설정. 녹화와 분석에는 영향을 주지 않는다.
# 느린 회선(SSH 터널 등)에서 화면이 끊기면 값을 낮춘다. 0 은 제한 없음(원본 그대로).
STREAM_FPS          = float(os.getenv("STREAM_FPS", "0") or 0)       # 초당 전송 프레임 수 상한
STREAM_WIDTH        = int(os.getenv("STREAM_WIDTH", "0") or 0)       # 전송 화면 너비(px) 상한
STREAM_QUALITY      = int(os.getenv("STREAM_QUALITY", "75") or 75)   # JPEG 품질(1~100)
FPS_TARGET          = 15
FRAME_INTERVAL      = 1.0 / FPS_TARGET
DEFAULT_SILENCE_SEC = 30.0          # 녹화 종료까지 무동작 대기 시간(초) 기본값
MIN_SILENCE_SEC     = 3.0
MAX_SILENCE_SEC     = 600.0
# 세션 최대 길이(초). 움직임이 끊이지 않아도 이 시간이 지나면 녹화를 끊어 로그를 만들고,
# 움직임이 이어지면 다음 프레임에서 새 세션을 시작한다.
DEFAULT_MAX_SESSION_SEC = 60.0
MIN_MAX_SESSION_SEC     = 10.0
MAX_MAX_SESSION_SEC     = 600.0


class MotionSession:
    def __init__(self, recorder: Recorder):
        self._recorder        = recorder
        self._active          = False
        self._started_at:     Optional[datetime] = None
        self._last_motion_at: Optional[datetime] = None
        self._peak_intensity: float = 0.0

    def on_motion(self, raw: RawMotion):
        now = raw.detected_at

        if not self._active:
            self._active         = True
            self._started_at     = now
            self._peak_intensity = raw.intensity
            self._recorder.start_recording()
            print(f"[Session] 시작: {now.strftime('%H:%M:%S')}")

        # 타이머 리셋
        self._last_motion_at = now

        # 가장 강했던 움직임 강도 기록
        if raw.intensity > self._peak_intensity:
            self._peak_intensity = raw.intensity

    async def check_silence(self, silence_sec: float, max_session_sec: float | None = None):
        """매 프레임마다 호출.

        silence_sec 초 침묵이면 세션을 종료한다. max_session_sec 가 주어지면 세션 시작 후
        그 시간이 지났을 때도 침묵 여부와 무관하게 종료한다(상시 움직임 환경에서 로그 지연 방지).
        """
        if not self._active or self._last_motion_at is None:
            return
        now = datetime.now()
        if (now - self._last_motion_at).total_seconds() >= silence_sec:
            self._finalize("무동작")
        elif max_session_sec and (now - self._started_at).total_seconds() >= max_session_sec:
            self._finalize("최대 길이 도달")

    def _finalize(self, reason: str = ""):
        if not self._active:
            return

        self._active = False
        duration = (datetime.now() - self._started_at).total_seconds()
        why = f" ({reason})" if reason else ""
        print(f"[Session] 종료{why} — 지속 {duration:.1f}초, 녹화 종료 및 로그 저장")

        started_at     = self._started_at
        peak_intensity = self._peak_intensity

        self._started_at     = None
        self._last_motion_at = None
        self._peak_intensity = 0.0

        # recording_id는 stop_recording() 호출 전에 가져와야 함
        recording_id = self._recorder.current_recording_id or 0

        # 로그 행을 먼저 만들고, 설명은 VLM 처리 후 갱신한다
        log_id = insert_motion_log(
            recording_id=recording_id,
            detected_at=started_at,
            duration_sec=duration,
            intensity=peak_intensity,
            timestamp_offset_sec=0.0,
            description="",
        )

        # 녹화 파일이 완성되면 백그라운드 스레드에서 VLM 로그를 생성한다
        self._recorder.stop_recording(
            on_complete=lambda final_path: describe_recording(log_id, final_path)
        )

    def force_stop(self):
        """서버 종료 시 동기 강제 종료"""
        if self._active:
            self._recorder.stop_recording()
            self._active = False
            print("[Session] 강제 종료")

    @property
    def is_active(self) -> bool:
        return self._active


class CameraManager:
    def __init__(self):
        self._cap: Optional[cv2.VideoCapture] = None
        self._running          = False
        self._latest_frame:    Optional[bytes] = None
        self._is_motion_active = False
        self._subscribers:     Set[asyncio.Queue] = set()
        self._is_file_source   = False
        self._src_fps          = float(FPS_TARGET)     # 입력 영상 fps (파일 소스일 때 갱신)
        self._last_stream_t    = 0.0                   # 마지막으로 실시간 프레임을 보낸 시각
        self.silence_sec       = DEFAULT_SILENCE_SEC   # 녹화 종료까지 무동작 대기(초)
        self.max_session_sec   = DEFAULT_MAX_SESSION_SEC  # 세션 최대 길이(초)

        self._detector = MotionDetector()
        self._recorder = Recorder()
        self._session  = MotionSession(self._recorder)

    # ── 설정: 무동작 대기 시간 ──────────────────────────
    def _load_silence_sec(self):
        raw = get_setting("silence_sec")
        if raw is not None:
            try:
                self.silence_sec = self._clamp_silence(float(raw))
            except (TypeError, ValueError):
                pass

    @staticmethod
    def _clamp_silence(v: float) -> float:
        return max(MIN_SILENCE_SEC, min(MAX_SILENCE_SEC, v))

    def set_silence_sec(self, v: float) -> float:
        """무동작 대기 시간을 변경하고 DB에 저장. 적용된(클램프된) 값을 반환."""
        self.silence_sec = self._clamp_silence(float(v))
        set_setting("silence_sec", self.silence_sec)
        print(f"[Camera] 무동작 대기 시간 변경: {self.silence_sec}초")
        return self.silence_sec

    # ── 설정: 세션 최대 길이 ────────────────────────────
    def _load_max_session_sec(self):
        raw = get_setting("max_session_sec")
        if raw is not None:
            try:
                self.max_session_sec = self._clamp_max_session(float(raw))
            except (TypeError, ValueError):
                pass

    @staticmethod
    def _clamp_max_session(v: float) -> float:
        return max(MIN_MAX_SESSION_SEC, min(MAX_MAX_SESSION_SEC, v))

    def set_max_session_sec(self, v: float) -> float:
        """세션 최대 길이를 변경하고 DB에 저장. 적용된(클램프된) 값을 반환."""
        self.max_session_sec = self._clamp_max_session(float(v))
        set_setting("max_session_sec", self.max_session_sec)
        print(f"[Camera] 세션 최대 길이 변경: {self.max_session_sec}초")
        return self.max_session_sec

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=4)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue):
        self._subscribers.discard(q)

    async def _broadcast(self, data: dict):
        dead = set()
        for q in self._subscribers:
            try:
                q.put_nowait(data)
            except asyncio.QueueFull:
                pass
            except Exception:
                dead.add(q)
        self._subscribers -= dead

    async def start(self):
        if self._running:
            return
        self._running = True
        self._load_silence_sec()
        self._load_max_session_sec()
        print(f"[Camera] 무동작 대기 시간: {self.silence_sec}초, 세션 최대 길이: {self.max_session_sec}초")

        source = CAMERA_SOURCE if CAMERA_SOURCE is not None else CAMERA_INDEX
        self._is_file_source = CAMERA_SOURCE is not None
        self._cap = cv2.VideoCapture(source)
        if not self._cap.isOpened():
            if self._is_file_source:
                print(f"[Camera] 입력 영상 열기 실패: {CAMERA_SOURCE} — 데모 모드")
            else:
                print("[Camera] 웹캠 없음 — 데모 모드")
            asyncio.create_task(self._demo_loop())
            return

        # 파일 입력은 원본 fps 로 재생하여 침묵 시간 계산이 영상 시간과 일치하도록 한다.
        if self._is_file_source:
            fps = self._cap.get(cv2.CAP_PROP_FPS)
            self._src_fps = fps if (fps and 1.0 <= fps <= 120.0) else float(FPS_TARGET)
            self._recorder.fps = self._src_fps   # 녹화 파일도 원본 속도로 저장
        else:
            self._src_fps = float(FPS_TARGET)

        asyncio.create_task(self._capture_loop())
        if self._is_file_source:
            mode = "반복 재생" if CAMERA_LOOP else "1회 재생"
            print(f"[Camera] 입력 영상 캡처 시작({mode}, {self._src_fps:.1f}fps): {CAMERA_SOURCE}")
        else:
            print("[Camera] 웹캠 캡처 시작")

    async def _capture_loop(self):
        loop = asyncio.get_event_loop()
        frame_interval = 1.0 / self._src_fps   # 파일 소스면 원본 fps, 웹캠이면 1/15
        last_frame = None
        ended = False
        while self._running:
            t0 = time.monotonic()
            if ended:
                # 1회 재생이 끝난 뒤: 마지막 프레임을 계속 넣어 화면을 유지하고,
                # 움직임이 없으므로 열려 있던 세션은 무동작 대기 후 정상 종료된다.
                await self._process_frame(last_frame)
                await asyncio.sleep(max(0.0, frame_interval - (time.monotonic() - t0)))
                continue
            ret, frame = await loop.run_in_executor(None, self._cap.read)
            if not ret:
                if self._is_file_source and not CAMERA_LOOP and last_frame is not None:
                    print("[Camera] 입력 영상 끝 — 마지막 프레임에서 정지")
                    ended = True
                    continue
                if self._is_file_source:
                    # 영상 끝에서 처음으로 되감고 감지기의 이전 프레임을 초기화한다
                    self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    self._detector.reset()
                    await asyncio.sleep(0.05)
                    continue
                await asyncio.sleep(0.1)
                continue
            last_frame = frame
            await self._process_frame(frame)
            sleep = frame_interval - (time.monotonic() - t0)
            if sleep > 0:
                await asyncio.sleep(sleep)

    async def _demo_loop(self):
        frame_n = 0
        while self._running:
            frame = np.zeros((720, 1280, 3), dtype=np.uint8)
            cv2.putText(
                frame,
                f"DEMO  {datetime.now().strftime('%H:%M:%S')}",
                (50, 360), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 200, 0), 3,
            )
            frame_n += 1
            await self._process_frame(frame)
            await asyncio.sleep(FRAME_INTERVAL)

    async def _process_frame(self, frame: np.ndarray):
        # 1) 움직임 감지
        raw: Optional[RawMotion] = self._detector.detect(frame)

        # 2) 세션 업데이트
        if raw:
            self._session.on_motion(raw)

        # 3) 무동작 대기 시간만큼 침묵하거나 세션 최대 길이에 도달하면 세션 종료
        await self._session.check_silence(self.silence_sec, self.max_session_sec)

        # 4) 녹화 중이면 프레임 기록
        self._recorder.write_frame(frame)

        # 5) 오버레이
        self._is_motion_active = self._session.is_active
        display = self._detector.draw_boxes(frame, self._is_motion_active)
        cv2.putText(
            display,
            datetime.now().strftime("%Y-%m-%d  %H:%M:%S"),
            (10, display.shape[0] - 10),
            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1,
        )

        # 6) 브로드캐스트 (STREAM_FPS 가 있으면 그 간격으로만 보낸다)
        now = time.monotonic()
        if STREAM_FPS > 0 and now - self._last_stream_t < 1.0 / STREAM_FPS - 0.005:
            return
        self._last_stream_t = now
        if STREAM_WIDTH > 0 and display.shape[1] > STREAM_WIDTH:
            h = round(display.shape[0] * STREAM_WIDTH / display.shape[1])
            display = cv2.resize(display, (STREAM_WIDTH, h), interpolation=cv2.INTER_AREA)
        _, buf = cv2.imencode(".jpg", display, [cv2.IMWRITE_JPEG_QUALITY, STREAM_QUALITY])
        jpg_b64 = base64.b64encode(buf.tobytes()).decode()
        self._latest_frame = buf.tobytes()

        await self._broadcast({
            "frame":     jpg_b64,
            "motion":    self._is_motion_active,
            "timestamp": datetime.now().isoformat(),
        })

    def stop(self):
        self._running = False
        self._session.force_stop()
        self._recorder.stop()
        if self._cap:
            self._cap.release()
        print("[Camera] 종료")

    @property
    def latest_frame_bytes(self) -> Optional[bytes]:
        return self._latest_frame


camera_manager = CameraManager()
