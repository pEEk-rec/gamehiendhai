#!/bin/bash
# Waits for the final C2 model, then Q4 (S4 opened once per docs/results/q4_preregistration.json), then the S4 in-domain experiment.
cd "$(dirname "$0")/../.."
export NO_ALBUMENTATIONS_UPDATE=1
until grep -aq "C2 ALL DONE" ml/v3/run_c2_rest.log; do sleep 15; done
ml/.venv/Scripts/python -I ml/v3/eval_c2_onnx.py --holdout S3 > ml/v3/c2_s3_score.log 2>&1 || true
ml/.venv/Scripts/python -I ml/v3/q4_s4_report.py > ml/v3/q4.log 2>&1
echo "Q4 DONE $(date)"
ml/.venv/Scripts/python -u ml/v3/s4_indomain_cv.py --epochs 4 > ml/v3/s4cv.log 2>&1
echo "S4CV DONE $(date)"
