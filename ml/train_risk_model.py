"""
Train the pterygium risk model on the ICMR-EYE SEE study data.

Data: Tandon et al., PLoS ONE 2022, "SURE RISK for pterygium" (ICMR-EYE SEE, 3rd report).
      figshare doi:10.6084/m9.figshare.19626003.v1  (CC BY 4.0)
      9,869 examined rural adults aged 40+ across plains, hilly and coastal India.

Only features an ASHA worker can collect in the field (no slit lamp, no lab) are used.
The deployed model is a logistic regression so every prediction can be explained exactly
as a sum of per-feature contributions. Its weights are exported to JSON and the backend
scores with plain Python (no scikit-learn at runtime).

Usage:
    ml/.venv/bin/python ml/train_risk_model.py --csv ../data/icmr/ICMR_Pterygium_Study_Data.csv
"""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

AGE_MIDPOINT = {"40-49 years": 45, "50-59 years": 55, "60-69 years": 65, "70+ years": 75}
REGION = {"1": "plains", "2": "hilly", "3": "coastal"}  # matches the paper's prevalences
SYMPTOM_ANY = {"Some of the time", "Half of the time", "Most of the time", "All of the time"}

# name -> (label shown to health workers, unit/explanation)
FEATURES: dict[str, str] = {
    "age_years": "Age (years)",
    "male": "Male",
    "coastal": "Lives in a coastal area",
    "hilly": "Lives in a hilly area",
    "illiterate": "Cannot read or write",
    "outdoor_work": "Works mainly outdoors",
    "outdoor_years": "Years of outdoor work",
    "outdoor_hours_day": "Hours outdoors per day",
    "bmi_25_plus": "BMI 25 or more",
    "smoker": "Smokes",
    "kitchen_smoke": "Cooks with wood/biomass smoke",
    "gritty_eyes": "Gritty / sandy feeling in eyes",
    "blurred_vision": "Blurred vision",
}


def load(csv_path: Path) -> tuple[pd.DataFrame, pd.Series, dict]:
    raw = pd.read_csv(csv_path, dtype=str, encoding="utf-8-sig").fillna("")
    examined = raw[raw["f2_pterygium_re"].isin(["1", "2"]) | raw["f2_pterygium_le"].isin(["1", "2"])].copy()
    examined = examined[examined["agecat"].isin(AGE_MIDPOINT)]
    y = ((examined["f2_pterygium_re"] == "1") | (examined["f2_pterygium_le"] == "1")).astype(int)

    num = lambda col: pd.to_numeric(examined[col], errors="coerce")
    weight, height = num("weight"), num("height")
    bmi = weight / (height / 100) ** 2

    X = pd.DataFrame(
        {
            "age_years": examined["agecat"].map(AGE_MIDPOINT).astype(float),
            "male": (examined["gender"] == "Male").astype(float),
            "coastal": (examined["study_location"] == "3").astype(float),
            "hilly": (examined["study_location"] == "2").astype(float),
            "illiterate": (examined["educat3"] == "Illiterate").astype(float),
            "outdoor_work": (examined["outdoor1_type_work1"] == "1").astype(float),
            "outdoor_years": num("outdoor2_yrs").clip(0, 70),
            "outdoor_hours_day": num("outdoor3_hours").clip(0, 16),
            "bmi_25_plus": (bmi >= 25).astype(float),
            "smoker": (examined["smoke20"] == "Yes").astype(float),
            "kitchen_smoke": (examined["indoor16_kitchen"] == "Yes").astype(float),
            "gritty_eyes": examined["osdi2_gritty"].isin(SYMPTOM_ANY).astype(float),
            "blurred_vision": examined["osdi4_blurred"].isin(SYMPTOM_ANY).astype(float),
        },
        index=examined.index,
    )

    quality = {
        "rows_in_file": int(len(raw)),
        "rows_examined_40_plus": int(len(examined)),
        "missing_rate": {c: round(float(X[c].isna().mean()), 4) for c in X.columns},
        "prevalence": round(float(y.mean()), 4),
        "prevalence_by_region": {
            REGION[k]: round(float(y[examined["study_location"] == k].mean()), 4) for k in REGION
        },
    }
    medians = X.median()
    X = X.fillna(medians)
    quality["imputation_medians"] = {c: float(v) for c, v in medians.items()}
    return X, y, quality


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "backend/app/ml_models/pterygium_risk_model.json",
    )
    args = parser.parse_args()

    X, y, quality = load(args.csv)
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)

    lr = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, C=1.0))
    gb = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, random_state=42)

    p_lr = cross_val_predict(lr, X, y, cv=cv, method="predict_proba")[:, 1]
    p_gb = cross_val_predict(gb, X, y, cv=cv, method="predict_proba")[:, 1]

    def summary(p: np.ndarray) -> dict:
        # Operating point used by the app: "high risk" = top 20% of scores.
        cut = float(np.quantile(p, 0.80))
        flagged = p >= cut
        tp = int((flagged & (y == 1)).sum())
        return {
            "auc": round(float(roc_auc_score(y, p)), 4),
            "brier": round(float(brier_score_loss(y, p)), 4),
            "top20_threshold": round(cut, 4),
            "top20_sensitivity": round(tp / int(y.sum()), 4),
            "top20_ppv": round(tp / int(flagged.sum()), 4),
        }

    metrics = {"logistic_regression_cv": summary(p_lr), "gradient_boosting_cv": summary(p_gb)}
    print(json.dumps(quality, indent=2))
    print(json.dumps(metrics, indent=2))

    lr.fit(X, y)
    scaler: StandardScaler = lr.named_steps["standardscaler"]
    model: LogisticRegression = lr.named_steps["logisticregression"]

    # Population risk bands from cross-validated probabilities.
    bands = {
        "moderate": round(float(np.quantile(p_lr, 0.60)), 4),
        "high": round(float(np.quantile(p_lr, 0.80)), 4),
    }

    export = {
        "model": "logistic_regression",
        "trained_on": "ICMR-EYE SEE pterygium study (Tandon et al., PLoS ONE 2022), figshare 10.6084/m9.figshare.19626003.v1, CC BY 4.0",
        "trained_at": date.today().isoformat(),
        "n_train": int(len(X)),
        "features": [
            {
                "name": name,
                "label": FEATURES[name],
                "mean": float(scaler.mean_[i]),
                "scale": float(scaler.scale_[i]),
                "coef": float(model.coef_[0][i]),
                "odds_ratio_per_sd": float(np.exp(model.coef_[0][i])),
                "default": quality["imputation_medians"][name],
            }
            for i, name in enumerate(X.columns)
        ],
        "intercept": float(model.intercept_[0]),
        "baseline_prevalence": quality["prevalence"],
        "risk_bands": bands,
        "metrics": metrics,
        "data_quality": quality,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(export, indent=2))
    print(f"wrote {args.out}")
    for f in sorted(export["features"], key=lambda f: -abs(f["coef"])):
        print(f"  {f['name']:<18} coef={f['coef']:+.3f}  OR/SD={f['odds_ratio_per_sd']:.2f}")


if __name__ == "__main__":
    main()
