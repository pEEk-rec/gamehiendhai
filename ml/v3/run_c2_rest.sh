#!/bin/bash
# C2 holdout=S3, then the final all-source model (holdout=SLID already trained; scored from its ONNX by eval_c2_onnx.py).
cd "$(dirname "$0")/../.."
export NO_ALBUMENTATIONS_UPDATE=1
for h in S3 none; do
  ml/.venv/Scripts/python -u ml/v3/train_c2.py --holdout $h --epochs 14 > ml/v3/runs/C2_$h.log 2>&1
  echo "C2 holdout=$h DONE $(date)"
done
echo "C2 ALL DONE $(date)"
