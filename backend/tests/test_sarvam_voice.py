import pytest
from app.services.sarvam_voice_service import (
    generate_compact_content,
    get_voice_summary,
    SUPPORTED_LANGUAGES,
)


def test_supported_languages_list():
    assert len(SUPPORTED_LANGUAGES) >= 11
    codes = [l["code"] for l in SUPPORTED_LANGUAGES]
    assert "kn-IN" in codes
    assert "hi-IN" in codes
    assert "ta-IN" in codes
    assert "te-IN" in codes
    assert "en-IN" in codes


def test_generate_compact_content_kannada():
    screening = {
        "person_name": "Ramesh Gowda",
        "eye": "right",
        "severity": "high",
        "encroachment_mm": 3.2,
    }
    content = generate_compact_content(screening, "kn-IN")
    assert "Ramesh Gowda" in content["condition"]
    assert "ಬಲ" in content["condition"]
    assert "3.2" in content["condition"]
    assert "ಸನ್ ಗ್ಲಾಸ್" in content["remedies"]
    assert "2 ವಾರಗಳಲ್ಲಿ" in content["next_stage"]
    assert len(content["full_script"]) > 50


def test_generate_compact_content_hindi():
    screening = {
        "person_name": "Lakshmi",
        "eye": "left",
        "severity": "moderate",
        "encroachment_mm": 1.8,
    }
    content = generate_compact_content(screening, "hi-IN")
    assert "Lakshmi" in content["condition"]
    assert "बाएँ" in content["condition"]
    assert "चश्मा" in content["remedies"]
    assert "1 से 2 महीने" in content["next_stage"]


def test_get_voice_summary_structure():
    screening = {
        "id": "test-screening-1",
        "person_name": "Suresh",
        "eye": "right",
        "severity": "low",
        "encroachment_mm": 0.8,
    }
    summary = get_voice_summary(screening, "te-IN")
    assert summary["screening_id"] == "test-screening-1"
    assert summary["language_code"] == "te-IN"
    assert summary["language_name"] == "Telugu"
    assert "condition" in summary
    assert "remedies" in summary
    assert "next_stage" in summary
    assert summary["has_sarvam_key"] is True
