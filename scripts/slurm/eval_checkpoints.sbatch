#!/bin/bash -l
# 학습 중간 체크포인트를 LoRA 어댑터로 서빙해 test 798 클립을 평가한다(스텝별 학습 곡선용).
#   sbatch scripts/slurm/eval_checkpoints.sbatch      # 리포 루트에서 제출
# 결과: research/eval/ckpt_<스텝>_metrics.json, ckpt_0 은 베이스 모델(어댑터 없음)
#SBATCH --job-name=scene_log_ckpt_eval
#SBATCH --gres=gpu:pro6000:1
#SBATCH --cpus-per-task=16
#SBATCH --mem=64G
#SBATCH --output=/home/%u/logs/%x_%j.out
set -uo pipefail
ROOT="${SLURM_SUBMIT_DIR:?리포 루트에서 제출}"
SAVE="$ROOT/research/lf/saves/${RUN:-qwen3vl8b-lora-r32}"
STEPS="${STEPS:-200 400 600 708}"
PORT=8003
conda activate "${CONDA_ENV:-scene_log}"
export VLLM_USE_FLASHINFER_SAMPLER=0

MODS=""
for s in $STEPS; do MODS="$MODS ckpt_$s=$SAVE/checkpoint-$s"; done
vllm serve Qwen/Qwen3-VL-8B-Instruct --host 127.0.0.1 --port $PORT \
  --max-model-len 8192 --limit-mm-per-prompt '{"image":8}' --gpu-memory-utilization 0.8 \
  --enable-lora --max-lora-rank 32 --max-loras 1 --lora-modules $MODS &
PID=$!
trap 'kill $PID 2>/dev/null' EXIT
until curl -sf http://127.0.0.1:$PORT/v1/models >/dev/null; do
  kill -0 $PID 2>/dev/null || { echo "vLLM 종료됨"; exit 1; }
  sleep 5
done
cd "$ROOT/research"
python3 eval_test.py --name ckpt_0 --port $PORT --model Qwen/Qwen3-VL-8B-Instruct
for s in $STEPS; do
  python3 eval_test.py --name ckpt_$s --port $PORT --model ckpt_$s
done
