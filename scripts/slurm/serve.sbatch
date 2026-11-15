#!/bin/bash -l
# Slurm 계산 노드에서 vLLM 모델 서버(:8002), VLM 어댑터(:8010), 프론트엔드(:5173)를 띄운다.
# 클라이언트 백엔드(:8800)는 이 작업이 뜬 뒤 scripts/slurm/backend.sh 로 같은 노드에서 따로 실행한다.
#
#   mkdir -p ~/logs
#   sbatch scripts/slurm/serve.sbatch        # 리포 루트에서 제출
#   tail -f ~/logs/scene_log_serve_<작업ID>.out
#   scancel --name=scene_log_serve           # 종료 (GPU 반납)
#
# 환경변수: CONDA_ENV(기본 scene_log), MODEL_DIR(기본 research/lf/models/qwen3vl8b-cctv)
#SBATCH --job-name=scene_log_serve
#SBATCH --gres=gpu:pro6000:1
#SBATCH --cpus-per-task=12
#SBATCH --mem=64G
#SBATCH --output=/home/%u/logs/%x_%j.out

set -uo pipefail

ROOT="${SLURM_SUBMIT_DIR:?리포 루트에서 sbatch 로 제출하세요}"
MODEL_DIR="${MODEL_DIR:-$ROOT/research/lf/models/qwen3vl8b-cctv}"
conda activate "${CONDA_ENV:-scene_log}"

echo "[serve] node=$(hostname) job=$SLURM_JOB_ID model=$MODEL_DIR"
nvidia-smi --query-gpu=index,name,memory.total --format=csv,noheader

cleanup() { kill $(jobs -p) 2>/dev/null; wait 2>/dev/null; }
trap cleanup EXIT INT TERM

# 1) vLLM 모델 서버 (노드 내부 전용)
# 계산 노드에 CUDA 툴킷(nvcc)이 없어 flashinfer 샘플러의 JIT 빌드가 실패한다 → PyTorch 샘플러 사용.
# 어댑터는 temperature 0 으로 호출하므로 결과에는 영향이 없다.
export VLLM_USE_FLASHINFER_SAMPLER=0
vllm serve "$MODEL_DIR" --host 127.0.0.1 --port 8002 \
  --max-model-len 8192 --limit-mm-per-prompt '{"image":8}' \
  --gpu-memory-utilization "${GPU_MEM_UTIL:-0.8}" &
VLLM_PID=$!

echo "[serve] vLLM 로딩 대기..."
until curl -sf http://127.0.0.1:8002/v1/models >/dev/null; do
  kill -0 "$VLLM_PID" 2>/dev/null || { echo "[serve] vLLM 이 종료됨"; exit 1; }
  sleep 5
done
echo "[serve] vLLM 준비 완료"

# 2) VLM 어댑터
(cd "$ROOT/server" && exec uvicorn app:app --host 0.0.0.0 --port 8010) &

# 3) 프론트엔드 (Vite 개발 서버). /api, /ws 는 같은 노드의 백엔드 :8800 으로 프록시된다.
if [ -d "$ROOT/client/frontend/node_modules" ]; then
  (cd "$ROOT/client/frontend" && exec npm run dev -- --host 0.0.0.0 --port 5173) &
else
  echo "[serve] client/frontend/node_modules 없음 — 프론트엔드 생략 (npm install 후 다시 제출)"
fi

echo "[serve] 어댑터 http://$(hostname):8010  프론트 http://$(hostname):5173"
wait -n
echo "[serve] 프로세스 하나가 종료되어 작업을 끝냅니다"
