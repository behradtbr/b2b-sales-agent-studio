#!/usr/bin/env bash
set -euo pipefail
: "${QWEN_MODEL_PATH:?Set QWEN_MODEL_PATH to the verified local HF snapshot}"
export HF_HUB_OFFLINE=1 VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1
# Candidate feasibility command. Success must be verified against the actual model and engine.
exec .inference-venv/bin/vllm serve "$QWEN_MODEL_PATH" \
  --served-model-name Qwen/Qwen3.6-27B \
  --host 127.0.0.1 --port "${QWEN_PORT:-8016}" \
  --quantization bitsandbytes --dtype bfloat16 \
  --max-model-len 4096 --max-num-seqs 2 \
  --gpu-memory-utilization 0.80 --enforce-eager \
  --limit-mm-per-prompt '{"image":0,"video":0}'
