import json

from app.services import result_files


def _analysis():
    return {
        "ok": True, "retake": False, "verdict": {"code": "pterygium", "label": "Pterygium detected"},
        "pterygium_probability": 0.909, "p_calibrated": 0.8425, "flag_threshold": 0.05,
        "probabilities": {"other": 0.04, "pinguecula": 0.05, "pterygium": 0.909},
        "grading": {"grade": 2, "encroachment_mm": 2.56, "fraction_to_pupil": 0.67, "side": "right of image"},
        "limbus_scan": {"clock_position": 2.9, "side": "nasal", "angular_extent_deg": 80, "overlay_png": "data:image/png;base64,AAAA"},
        "images": {"photo": "data:image/jpeg;base64,AAAA"},
        "tier": "refer", "tier_label": "Refer to eye doctor", "reasons": ["Growth 2.6 mm"], "next_visit": "Within 4 weeks",
        "deployment_mode": "assisted", "mm": 2.56, "mm_borderline": True, "trust": {"passed": True, "reasons": []},
    }


def test_numbered_files_hold_scores_and_no_images(tmp_path, monkeypatch):
    monkeypatch.setattr(result_files, "RESULTS_DIR", tmp_path)
    screening = {
        "id": "s1", "person_name": "Private Name", "person_phone": "999", "severity": "moderate", "recommendation": "Refer soon",
        "pterygium_probability": 0.909, "grade": 2, "encroachment_mm": 2.56, "image_result": {"threshold": 0.05},
        "risk_result": {"available": True, "band": "high", "relative_risk": 2.1, "probability": 0.2, "baseline": 0.1,
                        "contributions": [{"label": "Outdoor work", "contribution": 0.4}]},
        "guidance": {"follow_up": "In 3 months"}, "referrals": [{"doctor_name": "Dr A"}],
        "images": {"photo": "data:image/jpeg;base64,AAAA"},
    }
    assert result_files.write(source="demo", image_bytes=b"jpg", analysis=_analysis()) == "res1"
    assert result_files.write(source="asha_screening", image_bytes=b"jpg", analysis=_analysis(), screening=screening) == "res2"
    assert (tmp_path / "res2.jpg").read_bytes() == b"jpg"

    text = (tmp_path / "res2.json").read_text()
    assert "base64" not in text and "Private Name" not in text and "999" not in text
    doc = json.loads(text)
    shows = doc["website_shows"]
    assert shows["ai_decision"] == "Refer to eye doctor" and shows["looks_like_pterygium"] == "91%"
    assert shows["growth_onto_cornea_mm"] == 2.56 and shows["next_check"] == "In 3 months" and shows["referred_to"] == "Dr A"
    assert shows["questionnaire_risk"]["band"] == "high" and shows["limbus_scan"] == "3 o'clock nasal"
    assert doc["model_scores"]["classifier"]["class_probabilities"]["pterygium"] == 0.909
    assert doc["model_scores"]["segmenter_grading"]["grade"] == 2
