#!/bin/bash
# Regenerate every per-image predictions file the figures need (CPU). Order = how soon the figures need them.
cd "$(dirname "$0")/../.."
export NO_ALBUMENTATIONS_UPDATE=1
echo "[1/4] calibration preds"; ml/.venv_mp/Scripts/python -I ml/v3/calibrate_prod.py > ml/v3/preds_calib.log 2>&1
echo "[2/4] stats-only probe per source"; ml/.venv/Scripts/python -I ml/v3/probe_sources.py > ml/v3/preds_probe.log 2>&1
echo "[3/4] 120-photo pipeline run"; (cd backend && FOLLOW_UP_CRON_ENABLED=false .venv/Scripts/python ../ml/v3/run_testset.py validated) > ml/v3/preds_testset.log 2>&1
echo "[4/4] model A vs G2 on S4/S3/SLID/S2"; ml/.venv_mp/Scripts/python -I ml/v3/eval_models.py --models A=backend/app/ml_models/pterygium_classifier.onnx G2=ml/v3/runs/G2/classifier.onnx > ml/v3/preds_eval.log 2>&1
echo "ALL PREDS DONE $(date)"
