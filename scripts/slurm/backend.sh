#!/usr/bin/env bash
# 실행 중인 scene_log_serve 작업의 노드에서 클라이언트 백엔드(:8800)를 실행한다.
# 로그인 노드에서 실행하며, Ctrl+C 로 백엔드만 끝난다(모델 서버는 유지).
#
#   scripts/slurm/backend.sh                       # 카메라 소스 없이(로그·재생 화면만)
#   scripts/slurm/backend.sh research/demo/ucf_demo.mp4   # 영상을 카메라 대신 한 번 재생
#
# 실시간 화면이 끊기면(집에서 SSH 터널로 볼 때 등) 전송량을 줄인다. 녹화·분석에는 영향이 없다.
#   STREAM_FPS=12 STREAM_WIDTH=854 STREAM_QUALITY=60 scripts/slurm/backend.sh research/demo/ucf_demo.mp4
#
# 영상 경로를 주면 실행하는 순간 재생이 시작되고, 끝나면 마지막 프레임에서 멈춘다(CAMERA_LOOP=0).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ENV_BIN="/opt/conda/envs/${CONDA_ENV:-scene_log}/bin"
SRC="${1:-}"
[ -n "$SRC" ] && SRC="$(realpath "$SRC")"

JID="$(squeue -h -u "$USER" -n scene_log_serve -t R -o %i | head -1)"
[ -n "$JID" ] || { echo "실행 중인 scene_log_serve 작업이 없습니다. 먼저 sbatch scripts/slurm/serve.sbatch"; exit 1; }

# 백엔드는 ffmpeg(libx264)를 PATH 에서 찾으므로 conda 환경의 bin 을 앞에 둔다.
# 계산 노드의 시계는 UTC 다. 녹화·로그 시각이 브라우저(한국 시간)의 날짜와 어긋나면
# 재생 페이지의 날짜별 목록이 비어 보이므로 TZ 를 지정한다(기본 Asia/Seoul).
exec srun --jobid="$JID" --overlap --pty bash -c "
  cd '$ROOT/client/backend' &&
  TZ='${TZ:-Asia/Seoul}' PATH='$ENV_BIN':\$PATH VLM_SERVER_URL=http://localhost:8010 \
  CAMERA_SOURCE='$SRC' CAMERA_LOOP=0 \
  STREAM_FPS='${STREAM_FPS:-}' STREAM_WIDTH='${STREAM_WIDTH:-}' STREAM_QUALITY='${STREAM_QUALITY:-}' \
  exec ./venv/bin/uvicorn main:app --host 0.0.0.0 --port 8800"
