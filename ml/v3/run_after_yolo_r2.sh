#!/bin/bash
# Waits for YOLO round 2, then: evaluate -> ONNX export at 320 + parity (frontend capture assist) -> eye crops (r2 weights; pool without stock normals and
# without provenance-flagged images) -> C2 leave-one-source-out (SLID, S3, POOL) -> final all-source C2. No other training.
cd "$(dirname "$0")/../.."
export NO_ALBUMENTATIONS_UPDATE=1
PY=ml/.venv/Scripts/python
until tr '\r' '\n' < ml/v3/runs/YOLO/r2.log | grep -aq "25 epochs completed"; do sleep 20; done
sleep 25
echo "[1] YOLO r2 training finished $(date)"
$PY -I ml/v3/eval_yolo.py --weights ml/v3/runs/YOLO/r2/weights/best.pt --name r2 > ml/v3/yolo_eval_r2.log 2>&1
echo "YOLO R2 EVAL DONE $(date)"
$PY -I ml/v3/export_yolo_onnx.py --weights ml/v3/runs/YOLO/r2/weights/best.pt > ml/v3/onnx_export.log 2>&1
echo "ONNX EXPORT DONE $(date)"
$PY -I ml/v3/make_eye_crops.py > ml/v3/crops.log 2>&1
echo "CROPS DONE $(date)"
for h in SLID S3 POOL none; do
  $PY -u ml/v3/train_c2.py --holdout $h --epochs 14 > ml/v3/runs/C2_$h.log 2>&1
  echo "C2 holdout=$h DONE $(date)"
done
echo "PIPELINE DONE $(date)"
