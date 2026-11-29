from __future__ import annotations

"""
Sarvam AI voice agent service for ASHA eye screening reports.

Generates compact, high-clarity voice briefings for ASHA workers in all major
Indian state languages (Hindi, Kannada, Tamil, Telugu, Marathi, Bengali, Gujarati,
Malayalam, Punjabi, Odia, English).

Provides 3 clear pillars in a compact format:
1. Result & Eye Condition
2. Remedies & Protection
3. Next Stage & Action Plan

Integrates with Sarvam AI's Text-to-Speech API (Bulbul v3/v4-flash) with graceful
fallback for offline / demo environments without API keys.
"""

import logging
from typing import Any
import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

# Supported Indian state languages + English
SUPPORTED_LANGUAGES = [
    {"code": "kn-IN", "name": "Kannada", "native": "ಕನ್ನಡ", "state": "Karnataka"},
    {"code": "hi-IN", "name": "Hindi", "native": "हिंदी", "state": "North / Central India"},
    {"code": "ta-IN", "name": "Tamil", "native": "தமிழ்", "state": "Tamil Nadu"},
    {"code": "te-IN", "name": "Telugu", "native": "తెలుగు", "state": "Andhra Pradesh / Telangana"},
    {"code": "mr-IN", "name": "Marathi", "native": "मराठी", "state": "Maharashtra"},
    {"code": "bn-IN", "name": "Bengali", "native": "বাংলা", "state": "West Bengal"},
    {"code": "gu-IN", "name": "Gujarati", "native": "ગુજરાતી", "state": "Gujarat"},
    {"code": "ml-IN", "name": "Malayalam", "native": "മലയാളം", "state": "Kerala"},
    {"code": "pa-IN", "name": "Punjabi", "native": "ਪੰਜਾਬੀ", "state": "Punjab"},
    {"code": "od-IN", "name": "Odia", "native": "ଓଡ଼ିଆ", "state": "Odisha"},
    {"code": "en-IN", "name": "English", "native": "English", "state": "Pan-India"},
]

EYE_NAMES: dict[str, dict[str, str]] = {
    "kn-IN": {"left": "ಎಡ", "right": "ಬಲ", "unknown": ""},
    "hi-IN": {"left": "बाएँ", "right": "दाएँ", "unknown": ""},
    "ta-IN": {"left": "இடது", "right": "வலது", "unknown": ""},
    "te-IN": {"left": "ఎడమ", "right": "కుడి", "unknown": ""},
    "mr-IN": {"left": "डाव्या", "right": "उजव्या", "unknown": ""},
    "bn-IN": {"left": "বাম", "right": "ডান", "unknown": ""},
    "gu-IN": {"left": "ડાબી", "right": "જમણી", "unknown": ""},
    "ml-IN": {"left": "ഇടത്", "right": "വലത്", "unknown": ""},
    "pa-IN": {"left": "ਖੱਬੀ", "right": "ਸੱਜੀ", "unknown": ""},
    "od-IN": {"left": "ବାମ", "right": "ଡାହାଣ", "unknown": ""},
    "en-IN": {"left": "left", "right": "right", "unknown": ""},
}


def _eye_label(lang: str, eye: str | None) -> str:
    mapping = EYE_NAMES.get(lang, EYE_NAMES["en-IN"])
    return mapping.get((eye or "").lower(), "")


def generate_compact_content(screening: dict[str, Any], lang: str) -> dict[str, str]:
    """
    Builds the 3 compact sections (Condition, Remedies, Next Stage) tailored
    to the screening results and targeted state language.
    """
    severity = str(screening.get("severity") or "low").lower()
    name = str(screening.get("person_name") or "Patient").strip()
    raw_eye = str(screening.get("eye") or "right").lower()
    eye = _eye_label(lang, raw_eye)
    mm = screening.get("encroachment_mm")
    mm_str = f"{float(mm):.1f}" if mm is not None else "2.0"
    grade = screening.get("grade") or (3 if severity == "high" else 2 if severity == "moderate" else 1)

    # 1. Kannada (Karnataka)
    if lang == "kn-IN":
        if severity == "high":
            condition = f"ತುರ್ತು ವರದಿ: {name} ಅವರ {eye} ಕಣ್ಣಿನಲ್ಲಿ ತೀವ್ರವಾದ ಟೆರಿಜಿಯಮ್ (ಕಣ್ಣಿನ ಮಾಂಸದ ಪೊರೆ) ಕಂಡುಬಂದಿದೆ. ಕಾರ್ನಿಯಾದ ಮೇಲೆ {mm_str} ಮಿಲಿಮೀಟರ್ ಬೆಳವಣಿಗೆಯಾಗಿದೆ."
            remedies = "ಬಿಸಿಲಿನಲ್ಲಿ ಕಪ್ಪು ಸನ್ ಗ್ಲಾಸ್ ಮತ್ತು ಅಗಲವಾದ ಟೋಪಿ ಧರಿಸಿ. ಕಣ್ಣಿನ ಉರಿ ಮತ್ತು ಒಣಗುವಿಕೆಗೆ ಲ್ಯೂಬ್ರಿಕೇಟಿಂಗ್ ಐ ಡ್ರಾಪ್ಸ್ ಬಳಸಿ. ಕಣ್ಣನ್ನು ಉಜ್ಜಬೇಡಿ, ಧೂಳು ಮತ್ತು ಹೊಗೆಯಿಂದ ರಕ್ಷಿಸಿ."
            next_stage = "ಮುಂದಿನ ಹಂತ: ಮುಂದಿನ 2 ವಾರಗಳಲ್ಲಿ ನೇತ್ರತಜ್ಞರನ್ನು (ಕಣ್ಣಿನ ವೈದ್ಯರನ್ನು) ಭೇಟಿ ಮಾಡುವುದು ಅತ್ಯಗತ್ಯ. ತಪಾಸಣಾ ವರದಿಯನ್ನು ತಕ್ಷಣ ಹತ್ತಿರದ ವೈದ್ಯರಿಗೆ ರವಾನಿಸಲಾಗಿದೆ."
        elif severity == "moderate":
            condition = f"ಮಧ್ಯಮ ಹಂತ: {name} ಅವರ {eye} ಕಣ್ಣಿನಲ್ಲಿ ಟೆರಿಜಿಯಮ್ ಬೆಳವಣಿಗೆ {mm_str} ಮಿಲಿಮೀಟರ್ ದಾಖಲಾಗಿದೆ."
            remedies = "ಹೊರಾಂಗಣ ಕೆಲಸದ ವೇಳೆ ಸೂರ್ಯನ ಕನ್ನಡಕ ಮತ್ತು ಟೋಪಿ ತಪ್ಪದೇ ಬಳಸಿ. ಕಣ್ಣಿನ ಕೆಂಪಾಗುವಿಕೆಗೆ ವೈದ್ಯರು ಸೂಚಿಸಿದ ಡ್ರಾಪ್ಸ್ ಹಾಕಿ, ಧೂಳಿನಿಂದ ರಕ್ಷಿಸಿ."
            next_stage = "ಮುಂದಿನ ಹಂತ: 1 ರಿಂದ 2 ತಿಂಗಳಲ್ಲಿ ಕಣ್ಣಿನ ತಜ್ಞರನ್ನು ಭೇಟಿ ಮಾಡಿ. 3 ತಿಂಗಳ ನಂತರ ಮರು-ಪರೀಕ್ಷೆ ಮಾಡಿಸಿ."
        elif severity == "low":
            condition = f"ಆರಂಭಿಕ ಹಂತ: {name} ಅವರ {eye} ಕಣ್ಣಿನಲ್ಲಿ ಆರಂಭಿಕ ಸಣ್ಣ ಪ್ರಮಾಣದ ಟೆರಿಜಿಯಮ್ ಲಕ್ಷಣಗಳು ಕಂಡುಬಂದಿವೆ."
            remedies = "ಕಣ್ಣಿಗೆ ನೇರ ಸೂರ್ಯನ ಕಿರಣ ಬೀಳದಂತೆ ಸನ್ ಗ್ಲಾಸ್ ಧರಿಸಿ. ಧೂಳು ಮತ್ತು ಒಣ ಹವೆಯಿಂದ ಕಣ್ಣುಗಳನ್ನು ರಕ್ಷಿಸಿ."
            next_stage = "ಮುಂದಿನ ಹಂತ: ಈಗ ವೈದ್ಯರ ಭೇಟಿ ತಕ್ಷಣ ಬೇಕಾಗಿಲ್ಲ. 6 ತಿಂಗಳ ನಂತರ ಮರು-ಪರೀಕ್ಷೆ ಮಾಡಿಸಿ."
        elif severity == "retake":
            condition = f"ಫೋಟೋ ಸ್ಪಷ್ಟವಾಗಿಲ್ಲ: {name} ಅವರ ಕಣ್ಣಿನ ಫೋಟೋ ಗುಣಮಟ್ಟ ಪರೀಕ್ಷೆಗೆ ಸಾಲುತ್ತಿಲ್ಲ."
            remedies = "ಉತ್ತಮ ಬೆಳಕಿನಲ್ಲಿ ಕಣ್ಣನ್ನು ಅಗಲವಾಗಿ ತೆರೆದು, ನೇರವಾಗಿ ನೋಡುವಂತೆ ಸೂಚಿಸಿ."
            next_stage = "ಮುಂದಿನ ಹಂತ: ದಯವಿಟ್ಟು 15 ಸೆಂ.ಮೀ ದೂರದಿಂದ ಮತ್ತೊಮ್ಮೆ ಸ್ಪಷ್ಟವಾದ ಫೋಟೋ ತೆಗೆಯಿರಿ."
        else:  # none
            condition = f"ಸಾಮಾನ್ಯ ವರದಿ: {name} ಅವರ {eye} ಕಣ್ಣಿನಲ್ಲಿ ಯಾವುದೇ ಟೆರಿಜಿಯಮ್ ಪೊರೆ ಕಂಡುಬಂದಿಲ್ಲ. ಕಣ್ಣುಗಳು ಆರೋಗ್ಯವಾಗಿವೆ."
            remedies = "ಮುಂದೆಯೂ ಕಣ್ಣಿನ ರಕ್ಷಣೆಗೆ ಹೊರಾಂಗಣದಲ್ಲಿ ಸೂರ್ಯನ ಕನ್ನಡಕ ಧರಿಸಲು ಸಲಹೆ ನೀಡಿ."
            next_stage = "ಮುಂದಿನ ಹಂತ: ಮುಂದಿನ ವಾರ್ಷಿಕ ಆರೋಗ್ಯ ಶಿಬಿರದಲ್ಲಿ ನಿಯಮಿತವಾಗಿ ಕಣ್ಣಿನ ತಪಾಸಣೆ ಮಾಡಿಸಿ."

    # 2. Hindi (North & Central India)
    elif lang == "hi-IN":
        if severity == "high":
            condition = f"अति आवश्यक: {name} की {eye} आँख में गंभीर टेरिजियम (नाखूना) पाया गया है। पुतली की ओर {mm_str} मिलीमीटर फैलाव है जिससे दृष्टि पर असर पड़ सकता है।"
            remedies = "धूप में यूवी चश्मा और चौड़ी टोपी पहनें। जलन और सूखापन कम करने के लिए लुब्रिकेटिंग आई ड्रॉप्स डालें। आँखें न मलें, धूल और चूल्हे के धुएँ से बचाव करें।"
            next_stage = "अगला कदम: 2 हफ़्तों के भीतर नज़दीकी नेत्र विशेषज्ञ को दिखाना अनिवार्य है। रिपोर्ट तुरंत आँख के डॉक्टर को भेज दी गई है।"
        elif severity == "moderate":
            condition = f"मध्यम स्थिति: {name} की {eye} आँख में {mm_str} मिलीमीटर का टेरिजियम फैलाव देखा गया है।"
            remedies = "धूप में निकलते समय चश्मा और टोपी पहनें। जलन होने पर आई ड्रॉप्स का उपयोग करें और धूल से आँखों की सुरक्षा करें।"
            next_stage = "अगला कदम: 1 से 2 महीने में नेत्र विशेषज्ञ से परामर्श लें और 3 महीने बाद दोबारा स्क्रीनिंग कराएँ।"
        elif severity == "low":
            condition = f"प्रारंभिक स्थिति: {name} की {eye} आँख में शुरुआती टेरिजियम के हल्के लक्षण हैं।"
            remedies = "धूप और धूल से बचाव के लिए चश्मा पहनें। आँख में सूखापन महसूस होने पर पानी से न धोएँ, ड्रॉप्स डालें।"
            next_stage = "अगला कदम: अभी अस्पताल जाने की आवश्यकता नहीं है। 6 महीने बाद दोबारा जाँच कराएँ।"
        elif severity == "retake":
            condition = f"फोटो अस्पष्ट है: {name} की आँख की फोटो जाँच के लिए पर्याप्त साफ़ नहीं है।"
            remedies = "अच्छी रोशनी में आँख को पूरी तरह खोलकर सीधा देखने को कहें।"
            next_stage = "अगला कदम: कृपया 15 सेंटीमीटर की दूरी से तुरंत दोबारा साफ़ फोटो लें।"
        else:
            condition = f"सामान्य परिणाम: {name} की {eye} आँख में कोई टेरिजियम नहीं पाया गया है। आँख स्वस्थ है।"
            remedies = "धूप और धूल से बचाव जारी रखें। बाहर काम करते समय चश्मा पहनें।"
            next_stage = "अगला कदम: अगले वार्षिक स्वास्थ्य शिविर में नियमित जाँच कराएँ।"

    # 3. Tamil (Tamil Nadu)
    elif lang == "ta-IN":
        if severity == "high":
            condition = f"அவசரக் கவனிப்பு: {name}-ன் {eye} கண்ணில் தீவிர டெரிஜியம் (சதை வளர்ச்சி) கண்டறியப்பட்டுள்ளது. விழிவெண்படலத்தில் {mm_str} மிமீ வளர்ச்சி உள்ளது."
            remedies = "வெளியில் செல்லும்போது புறஊதாக் கதிர் தடுப்பு சன்கிளாஸ் மற்றும் தொப்பி அணியவும். கண் எரிச்சலுக்கு மருத்துவர் பரிந்துரைக்கும் சொட்டு மருந்து பயன்படுத்தவும். கண்களை கசக்க வேண்டாம்."
            next_stage = "அடுத்த கட்டம்: அடுத்த 2 வாரங்களுக்குள் கண் மருத்துவரை நேரில் அணுகவும். பரிசோதனை அறிக்கை கண் மருத்துவருக்கு உடனடியாக அனுப்பப்பட்டுள்ளது."
        elif severity == "moderate":
            condition = f"நடுத்தர நிலை: {name}-ன் {eye} கண்ணில் {mm_str} மிமீ அளவுக்கு டெரிஜியம் சதை வளர்ச்சி உள்ளது."
            remedies = "வெயிலில் செல்லும்போது கருப்புக் கண்ணாடி அணியவும். தூசி மற்றும் புகையிலிருந்து கண்களைப் பாதுகாக்கவும்."
            next_stage = "அடுத்த கட்டம்: 1 முதல் 2 மாதங்களுக்குள் கண் மருத்துவரிடம் ஆலோசனை பெறவும்."
        elif severity == "low":
            condition = f"ஆரம்ப நிலை: {name}-ன் {eye} கண்ணில் ஆரம்பக்கட்ட லேசான சதை வளர்ச்சி மட்டுமே உள்ளது."
            remedies = "சூரிய ஒளி தாக்காமல் இருக்க சன்கிளாஸ் அணியவும். கண்களை சுத்தமாக வைத்திருக்கவும்."
            next_stage = "அடுத்த கட்டம்: இப்போது மருத்துவமனை செல்ல தேவையில்லை. 6 மாதங்களுக்குப் பிறகு மறு பரிசோதனை செய்யவும்."
        elif severity == "retake":
            condition = f"படம் தெளிவாக இல்லை: {name}-ன் கண் புகைப்படம் பரிசோதனைக்கு போதுமானதாக இல்லை."
            remedies = "நல்ல வெளிச்சத்தில் கண்களை அகலமாக திறந்து நேராகப் பார்க்கச் சொல்லவும்."
            next_stage = "அடுத்த கட்டம்: மீண்டும் ஒரு தெளிவான புகைப்படத்தை எடுக்கவும்."
        else:
            condition = f"இயல்பான முடிவு: {name}-ன் {eye} கண்ணில் எந்த சதை வளர்ச்சியும் இல்லை. கண் ஆரோக்கியமாக உள்ளது."
            remedies = "தொடர்ந்து வெயிலில் செல்லும்போது பாதுகாப்பு கண்ணாடியை அணியவும்."
            next_stage = "அடுத்த கட்டம்: அடுத்த வருடாந்திர முகாமில் வழக்கமான பரிசோதனை செய்து கொள்ளவும்."

    # 4. Telugu (Andhra Pradesh & Telangana)
    elif lang == "te-IN":
        if severity == "high":
            condition = f"అత్యవసరం: {name} గారి {eye} కంటిలో తీవ్రమైన టెరీజియం (మాంసపు పొర) ఉన్నట్లు గుర్తించబడింది. కార్నియాపై {mm_str} మి.మీ పెరుగుదల ఉంది."
            remedies = "ఎండలో తిరిగేటప్పుడు యూవీ రక్షణ అద్దాలు మరియు టోపీ ధరించండి. కళ్ల మంట మరియు పొడిబారడానికి లూబ్రికేటింగ్ ఐ డ్రాప్స్ వాడండి. కళ్లను నలపకండి."
            next_stage = "తదుపరి దశ: 2 వారాల్లోగా నేత్ర వైద్యుడిని సంప్రదించండి. నివేదిక సమీప కంటి ఆసుపత్రికి పంపబడింది."
        elif severity == "moderate":
            condition = f"మధ్యస్థ స్థాయి: {name} గారి {eye} కంటిలో {mm_str} మి.మీ టెరీజియం పెరుగుదల నమోదైంది."
            remedies = "ఎండలో పనిచేసేటప్పుడు కళ్లద్దాలు వాడండి. దుమ్ము మరియు పొగ నుండి కళ్లను రక్షించండి."
            next_stage = "తదుపరి దశ: 1 నుండి 2 నెలల్లో కంటి వైద్యుడిని సంప్రదించి, 3 నెలల తర్వాత మళ్లీ పరీక్ష చేయించండి."
        elif severity == "low":
            condition = f"ప్రారంభ దశ: {name} గారి {eye} కంటిలో స్వల్ప ప్రారంభ టెరీజియం లక్షణాలు ఉన్నాయి."
            remedies = "ఎండ తీవ్రత నుండి రక్షణకు సన్ గ్లాసెస్ ధరించండి."
            next_stage = "తదుపరి దశ: ప్రస్తుతం వైద్యుడి అవసరం లేదు. 6 నెలల తర్వాత మళ్లీ స్క్రీనింగ్ చేయించండి."
        elif severity == "retake":
            condition = f"ఫోటో స్పష్టంగా లేదు: {name} గారి కంటి ఫోటో తగినంత స్పష్టంగా రాలేదు."
            remedies = "మంచి వెలుతురులో కన్ను పెద్దగా తెరిచి నేరుగా చూసేలా చూడండి."
            next_stage = "తదుపరి దశ: దయచేసి వెంటనే మరోసారి స్పష్టమైన ఫోటో తీయండి."
        else:
            condition = f"సాధారణ ఫలితం: {name} గారి {eye} కంటిలో ఎలాంటి టెరీజియం లేదు. కన్ను ఆరోగ్యంగా ఉంది."
            remedies = "బయట పనిచేసేటప్పుడు కంటి రక్షణకు అద్దాలు వాడటం కొనసాగించండి."
            next_stage = "తదుపరి దశ: వచ్చే వార్షిక ఆరోగ్య శిబిరంలో సాధారణ పరీక్ష చేయించుకోండి."

    # 5. Marathi (Maharashtra)
    elif lang == "mr-IN":
        if severity == "high":
            condition = f"अति तात्काळ: {name} यांच्या {eye} डोळ्यात गंभीर टेरिजियम (मांसाची वाढ) आढळली आहे. बुबुळावर {mm_str} मिमी वाढ झाली आहे."
            remedies = "उन्हात सनग्लासेस आणि मोठी टोपी वापरा. डोळ्यांची जळजळ आणि कोरडेपणासाठी लुब्रिकेटिंग आय ड्रॉप्स वापरा. डोळे चोळू नका, धूळ व धुरापासून बचाव करा."
            next_stage = "पुढील पायरी: पुढील २ आठवड्यांत डोळ्यांच्या तज्ज्ञ डॉक्टरांना दाखवणे आवश्यक आहे. अहवाल जवळच्या डॉक्टरांना पाठवला आहे."
        elif severity == "moderate":
            condition = f"मध्यम स्थिती: {name} यांच्या {eye} डोळ्यात {mm_str} मिमी टेरिजियम वाढ दिसून आली आहे."
            remedies = "उन्हात काम करताना गॉगल वापरा आणि धुरापासून डोळ्यांचे संरक्षण करा."
            next_stage = "पुढील पायरी: १ ते २ महिन्यांत नेत्रतज्ज्ञांचा सल्ला घ्या."
        elif severity == "low":
            condition = f"सुरुवातीचा टप्पा: {name} यांच्या {eye} डोळ्यात सुरुवातीची सौम्य वाढ आहे."
            remedies = "उन्हापासून बचावासाठी चष्मा वापरा."
            next_stage = "पुढील पायरी: आत्ता तात्काळ गरज नाही, ६ महिन्यांनी पुन्हा तपासणी करा."
        elif severity == "retake":
            condition = f"फोटो अस्पष्ट: {name} यांच्या डोळ्याचा फोटो तपासणीसाठी पुरेसा स्पष्ट नाही."
            remedies = "चांगल्या प्रकाशात डोळा पूर्ण उघडून थेट कॅमेऱ्याकडे पाहण्यास सांगा."
            next_stage = "पुढील पायरी: कृपया पुन्हा एकदा स्पष्ट फोटो घ्या."
        else:
            condition = f"सामान्य: {name} यांच्या {eye} डोळ्यात टेरिजियमची कोणतीही वाढ नाही. डोळा निरोगी आहे."
            remedies = "उन्हात काम करताना डोळ्यांची काळजी घेणे चालू ठेवा."
            next_stage = "पुढील पायरी: पुढील वार्षिक तपासणी शिबिरात नियमित तपासणी करून घ्या."

    # 6. Bengali (West Bengal)
    elif lang == "bn-IN":
        if severity == "high":
            condition = f"জরুরি: {name}-এর {eye} চোখে গুরুতর টেরিজিয়াম (চোখের মাংস বৃদ্ধি) সনাক্ত হয়েছে। কর্নিয়ায় {mm_str} মিমি বৃদ্ধি দেখা গেছে।"
            remedies = "রোদে সানগ্লাস এবং টুপি ব্যবহার করুন। চোখের খসখস ভাব ও জ্বালা কমাতে আই ড্রপ ব্যবহার করুন। চোখ ঘষবেন না, ধুলো ও ধোঁয়া থেকে দূরে থাকুন।"
            next_stage = "পরবর্তী পদক্ষেপ: আগামী ২ সপ্তাহের মধ্যে চোখের ডাক্তার দেখান। রিপোর্ট নিকটস্থ চক্ষু চিকিৎসকের কাছে পাঠানো হয়েছে।"
        elif severity == "moderate":
            condition = f"মাঝারি মাত্রা: {name}-এর {eye} চোখে {mm_str} মিমি টেরিজিয়াম বৃদ্ধি পাওয়া গেছে।"
            remedies = "বাইরে কাজ করার সময় রোদচশমা ব্যবহার করুন এবং ধুলোবালি এড়িয়ে চলুন।"
            next_stage = "পরবর্তী পদক্ষেপ: ১ থেকে ২ মাসের মধ্যে চক্ষু চিকিৎসকের পরামর্শ নিন।"
        elif severity == "low":
            condition = f"প্রাথমিক পর্যায়: {name}-এর {eye} চোখে সামান্য প্রাথমিক বৃদ্ধি রয়েছে।"
            remedies = "রোদে সুরক্ষা হিসেবে সানগ্লাস ব্যবহার করুন।"
            next_stage = "পরবর্তী পদক্ষেপ: ৬ মাস পর আবার চোখের পরীক্ষা করান।"
        elif severity == "retake":
            condition = f"ছবি অস্পষ্ট: {name}-এর চোখের ছবিটি পরীক্ষার জন্য স্পষ্ট নয়।"
            remedies = "ভালো আলোতে চোখ বড় করে সোজা তাকাতে বলুন।"
            next_stage = "পরবর্তী পদক্ষেপ: অনুগ্রহ করে আবার পরিষ্কার ছবি তুলুন।"
        else:
            condition = f"স্বাভাবিক: {name}-এর {eye} চোখে কোনও টেরিজিয়াম নেই। চোখ সুস্থ আছে।"
            remedies = "চোখের যত্নে রোদে সানগ্লাস ব্যবহার চালিয়ে যান।"
            next_stage = "পরবর্তী পদক্ষেপ: আগামী স্বাস্থ্য শিবিরে আবার পরীক্ষা করান।"

    # 7. Gujarati (Gujarat)
    elif lang == "gu-IN":
        if severity == "high":
            condition = f"તાત્કાલિક: {name} ની {eye} આંખમાં ગંભીર ટેરિજિયમ (વેલ/માંસની વૃદ્ધિ) જણાયું છે. કીકી પર {mm_str} મીમી સુધી વધારો થયો છે."
            remedies = "તડકામાં સનગ્લાસ અને ટોપી પહેરો. આંખની બળતરા અને ડ્રાયનેસ માટે લુબ્રિકેટિંગ આઈ ડ્રોપ્સ વાપરો. આંખો ચોળવી નહીં, ધૂળ અને ધુમાડાથી બચવું."
            next_stage = "આગળનું પગલું: ૨ અઠવાડિયામાં આંખના સર્જન પાસે જવું જરૂરી છે. રિપોર્ટ ડૉક્ટરને મોકલી દેવાયો છે."
        elif severity == "moderate":
            condition = f"મધ્યમ સ્થિતિ: {name} ની {eye} આંખમાં {mm_str} મીમી ટેરિજિયમ જોવા મળ્યું છે."
            remedies = "તડકામાં ચશ્મા પહેરો અને ધૂળથી આંખોનું રક્ષણ કરો."
            next_stage = "આગળનું પગલું: ૧-૨ મહિનામાં આંખના ડૉક્ટરની સલાહ લો."
        elif severity == "low":
            condition = f"પ્રારંભિક તબક્કો: {name} ની {eye} આંખમાં પ્રારંભિક હળવા લક્ષણો છે."
            remedies = "તડકામાં આંખોના રક્ષણ માટે સનગ્લાસ વાપરો."
            next_stage = "આગળનું પગલું: હાલ ડૉક્ટરની જરૂર નથી, ૬ મહિના પછી ફરીથી તપાસ કરાવો."
        elif severity == "retake":
            condition = f"ફોટો અસ્પષ્ટ છે: {name} ની આંખનો ફોટો તપાસ માટે પૂરતો નથી."
            remedies = "સારા પ્રકાશમાં આંખ ખુલ્લી રાખીને સીધું જોવા કહો."
            next_stage = "આગળનું પગલું: મહેરબાની કરીને ફરીથી સ્પષ્ટ ફોટો લો."
        else:
            condition = f"સામાન્ય: {name} ની {eye} આંખમાં કોઈ ટેરિજિયમ નથી. આંખો સ્વસ્થ છે."
            remedies = "તડકામાં આંખની સુરક્ષા જાળવી રાખો."
            next_stage = "આગળનું પગલું: વાર્ષિક શિબિરમાં નિયમિત તપાસ કરાવો."

    # 8. Malayalam (Kerala)
    elif lang == "ml-IN":
        if severity == "high":
            condition = f"അടിയന്തിരം: {name}-ന്റെ {eye} കണ്ണിൽ ഗുരുതരമായ ടെറിജിയം (മാംസ വളർച്ച) കണ്ടെത്തി. കോർണിയയിലേക്ക് {mm_str} മി.മീ വളർച്ചയുണ്ട്."
            remedies = "വെയിലത്ത് സൺഗ്ലാസും തൊപ്പിയും ധരിക്കുക. കണ്ണ് പുകച്ചിലിന് ലൂബ്രിക്കേറ്റിംഗ് ഐ ഡ്രോപ്പുകൾ ഉപയോഗിക്കുക. കണ്ണ് തിരുമ്മരുത്, പൊടിയും പുകയും ഒഴിവാക്കുക."
            next_stage = "അടുത്ത ഘട്ടം: 2 ആഴ്ചയ്ക്കകം നേത്രരോഗ വിദഗ്ദ്ധനെ കാണുക. റിപ്പോർട്ട് അടുത്തുള്ള ഡോക്ടർക്ക് അയച്ചിട്ടുണ്ട്."
        elif severity == "moderate":
            condition = f"ഇടത്തരം നില: {name}-ന്റെ {eye} കണ്ണിൽ {mm_str} മി.മീ ടെറിജിയം വളർച്ച രേഖപ്പെടുത്തിയിട്ടുണ്ട്."
            remedies = "വെയിലത്ത് ജോലി ചെയ്യുമ്പോൾ സംരക്ഷണ ഗ്ലാസുകൾ ധരിക്കുക."
            next_stage = "അടുത്ത ഘട്ടം: 1-2 മാസത്തിനുള്ളിൽ കണ്ണ് ഡോക്ടറെ സന്ദർശിക്കുക."
        elif severity == "low":
            condition = f"പ്രാരംഭ ഘട്ടം: {name}-ന്റെ {eye} കണ്ണിൽ ചെറിയ തോതിലുള്ള പ്രാരംഭ വളർച്ച കാണുന്നു."
            remedies = "വെയിൽ നേരിട്ട് ഏൽക്കാതിരിക്കാൻ സൺഗ്ലാസ് ധരിക്കുക."
            next_stage = "അടുത്ത ഘട്ടം: 6 മാസത്തിന് ശേഷം വീണ്ടും പരിശോധന നടത്തുക."
        elif severity == "retake":
            condition = f"ഫോട്ടോ വ്യക്തമല്ല: {name}-ന്റെ കണ്ണിന്റെ ഫോട്ടോ പരിശോധനയ്ക്ക് പര്യാപ്തമല്ല."
            remedies = "നല്ല വെളിച്ചത്തിൽ കണ്ണ് പൂർണ്ണമായി തുറന്ന് നേരെ നോക്കാൻ പറയുക."
            next_stage = "അടുത്ത ഘട്ടം: ദയവായി വ്യക്തമായ ഒരു ഫോട്ടോ വീണ്ടും എടുക്കുക."
        else:
            condition = f"സാധാരണ ഫലം: {name}-ന്റെ {eye} കണ്ണിൽ ടെറിജിയം കണ്ടെത്തിയില്ല. കണ്ണ് ആരോഗ്യകരമാണ്."
            remedies = "കണ്ണിന്റെ സംരക്ഷണത്തിനായി സൺഗ്ലാസ് ഉപയോഗിക്കുന്നത് തുടരുക."
            next_stage = "അടുത്ത ഘട്ടം: അടുത്ത വാർഷിക മെഡിക്കൽ ക്യാമ്പിൽ പതിവ് പരിശോധന നടത്തുക."

    # 9. Punjabi (Punjab)
    elif lang == "pa-IN":
        if severity == "high":
            condition = f"ਜ਼ਰੂਰੀ: {name} ਦੀ {eye} ਅੱਖ ਵਿੱਚ ਗੰਭੀਰ ਟੈਰੀਜ਼ੀਅਮ (ਮਾਸ ਦਾ ਵਧਣਾ) ਪਾਇਆ ਗਿਆ ਹੈ। ਪੁਤਲੀ ਵੱਲ {mm_str} ਮਿਲੀਮੀਟਰ ਵਾਧਾ ਹੈ।"
            remedies = "ਧੁੱਪ ਵਿੱਚ ਨਿਕਲਣ ਵੇਲੇ ਕਾਲੀਆਂ ਐਨਕਾਂ ਅਤੇ ਟੋਪੀ ਪਹਿਨੋ। ਜਲਣ ਅਤੇ ਸੁੱਕੇਪਣ ਲਈ ਆਈ ਡ੍ਰੌਪਸ ਵਰਤੋ। ਅੱਖਾਂ ਨਾ ਮਲੋ, ਧੂੜ ਅਤੇ ਧੂੰਏਂ ਤੋਂ ਬਚੋ।"
            next_stage = "ਅਗਲਾ ਕਦਮ: 2 ਹਫ਼ਤਿਆਂ ਦੇ ਅੰਦਰ ਅੱਖਾਂ ਦੇ ਮਾਹਰ ਡਾਕਟਰ ਨੂੰ ਦਿਖਾਉਣਾ ਬਹੁਤ ਜ਼ਰੂਰੀ ਹੈ। ਰਿਪੋਰਟ ਡਾਕਟਰ ਨੂੰ ਭੇਜ ਦਿੱਤੀ ਗਈ ਹੈ।"
        elif severity == "moderate":
            condition = f"ਦਰਮਿਆਨਾ ਪੱਧਰ: {name} ਦੀ {eye} ਅੱਖ ਵਿੱਚ {mm_str} ਮਿਲੀਮੀਟਰ ਟੈਰੀਜ਼ੀਅਮ ਵਾਧਾ ਦਰਜ ਹੋਇਆ ਹੈ।"
            remedies = "ਧੁੱਪ ਵਿੱਚ ਕੰਮ ਕਰਦੇ ਸਮੇਂ ਐਨਕਾਂ ਪਹਿਨੋ ਅਤੇ ਧੂੜ ਤੋਂ ਅੱਖਾਂ ਦਾ ਬਚਾਅ ਕਰੋ।"
            next_stage = "ਅਗਲਾ ਕਦਮ: 1 ਤੋਂ 2 ਮਹੀਨਿਆਂ ਵਿੱਚ ਡਾਕਟਰ ਦੀ ਸਲਾਹ ਲਓ।"
        elif severity == "low":
            condition = f"ਸ਼ੁਰੂਆਤੀ ਪੜਾਅ: {name} ਦੀ {eye} ਅੱਖ ਵਿੱਚ ਸ਼ੁਰੂਆਤੀ ਹਲਕੇ ਲੱਛਣ ਹਨ।"
            remedies = "ਧੁੱਪ ਤੋਂ ਬਚਾਅ ਲਈ ਕਾਲੀ ਐਨਕ ਲਗਾਓ।"
            next_stage = "ਅਗਲਾ ਕਦਮ: 6 ਮਹੀਨਿਆਂ ਬਾਅਦ ਦੁਬਾਰਾ ਜਾਂਚ ਕਰਵਾਓ।"
        elif severity == "retake":
            condition = f"ਫ਼ੋਟੋ ਸਾਫ਼ ਨਹੀਂ ਹੈ: {name} ਦੀ ਅੱਖ ਦੀ ਫ਼ੋਟੋ ਜਾਂਚ ਲਈ ਸਾਫ਼ ਨਹੀਂ ਆਈ।"
            remedies = "ਚੰਗੀ ਰੌਸ਼ਨੀ ਵਿੱਚ ਅੱਖ ਖੋਲ੍ਹ ਕੇ ਸਿੱਧਾ ਦੇਖਣ ਲਈ ਕਹੋ।"
            next_stage = "ਅਗਲਾ ਕਦਮ: ਕਿਰਪਾ ਕਰਕੇ ਦੁਬਾਰਾ ਸਾਫ਼ ਫ਼ੋਟੋ ਖਿੱਚੋ।"
        else:
            condition = f"ਸਧਾਰਨ: {name} ਦੀ {eye} ਅੱਖ ਵਿੱਚ ਕੋਈ ਟੈਰੀਜ਼ੀਅਮ ਨਹੀਂ ਹੈ। ਅੱਖ ਤੰਦਰੁਸਤ ਹੈ।"
            remedies = "ਧੁੱਪ ਤੋਂ ਬਚਾਅ ਲਈ ਐਨਕਾਂ ਵਰਤਣਾ ਜਾਰੀ ਰੱਖੋ।"
            next_stage = "ਅਗਲਾ ਕਦਮ: ਅਗਲੇ ਸਾਲਾਨਾ ਕੈਂਪ ਵਿੱਚ ਰੁਟੀਨ ਜਾਂਚ ਕਰਵਾਓ।"

    # 10. Odia (Odisha)
    elif lang == "od-IN":
        if severity == "high":
            condition = f"ଜରୁରୀ: {name} ଙ୍କ {eye} ଆଖିରେ ଗୁରୁତର ଟେରିଜିୟମ (ମାଂସ ବୃଦ୍ଧି) ଚିହ୍ନଟ ହୋଇଛି। କର୍ନିଆ ଉପରେ {mm_str} ମିଲିମିଟର ବୃଦ୍ଧି ହୋଇଛି।"
            remedies = "ଖରାରେ ଚଷମା ଏବଂ ଟୋପି ବ୍ୟବହାର କରନ୍ତୁ। ଆଖି ଜଳାପୋଡ଼ା ପାଇଁ ଲୁବ୍ରିକେଟିଂ ଆଇ ଡ୍ରପ୍ସ ପକାନ୍ତୁ। ଆଖି ମଳନ୍ତୁ ନାହିଁ, ଧୂଳି ଓ ଧୂଆଁରୁ ଦୂରେଇ ରୁହନ୍ତୁ।"
            next_stage = "ପରବର୍ତ୍ତୀ ପଦକ୍ଷେପ: ଆଗାମୀ ୨ ସପ୍ତାହ ମଧ୍ୟରେ ଚକ୍ଷୁ ବିଶେଷଜ୍ଞଙ୍କ ପରାମର୍ଶ ନିଅନ୍ତୁ। ରିପୋର୍ଟ ଡାକ୍ତରଙ୍କୁ ପଠାଯାଇଛି।"
        elif severity == "moderate":
            condition = f"ମଧ୍ୟମ ସ୍ଥିତି: {name} ଙ୍କ {eye} ଆଖିରେ {mm_str} ମିଲିମିଟର ଟେରିଜିୟମ ବୃଦ୍ଧି ରେକର୍ଡ ହୋଇଛି।"
            remedies = "ବାହାରେ କାମ କଲାବେଳେ ଚଷମା ପିନ୍ଧନ୍ତୁ ଏବଂ ଧୂଳିରୁ ଆଖିକୁ ରକ୍ଷା କରନ୍ତୁ।"
            next_stage = "ପରବର୍ତ୍ତୀ ପଦକ୍ଷେପ: ୧ ରୁ ୨ ମାସ ମଧ୍ୟରେ ଡାକ୍ତରଙ୍କୁ ଦେଖାନ୍ତୁ।"
        elif severity == "low":
            condition = f"ପ୍ରାରମ୍ଭିକ ପର୍ଯ୍ୟାୟ: {name} ଙ୍କ {eye} ଆଖିରେ ପ୍ରାରମ୍ଭିକ ସାମାନ୍ୟ ବୃଦ୍ଧି ଅଛି।"
            remedies = "ଖରାରୁ ରକ୍ଷା ପାଇବା ପାଇଁ ସନଗ୍ଲାସ ବ୍ୟବହାର କରନ୍ତୁ।"
            next_stage = "ପରବର୍ତ୍ତୀ ପଦକ୍ଷେପ: ୬ ମାସ ପରେ ପୁନର୍ବାର ଯାଞ୍ଚ କରନ୍ତୁ।"
        elif severity == "retake":
            condition = f"ଫଟୋ ଅସ୍ପଷ୍ଟ: {name} ଙ୍କ ଆଖି ଫଟୋ ପରୀକ୍ଷା ପାଇଁ ସ୍ପଷ୍ଟ ନୁହେଁ।"
            remedies = "ଭଲ ଆଲୋକରେ ଆଖି ସମ୍ପୂର୍ଣ୍ଣ ଖୋଲି ସିଧା ଦେଖିବାକୁ କୁହନ୍ତୁ।"
            next_stage = "ପରବର୍ତ୍ତୀ ପଦକ୍ଷେପ: ଦୟାକରି ଆଉ ଏକ ସ୍ପଷ୍ଟ ଫଟୋ ଉଠାନ୍ତୁ।"
        else:
            condition = f"ସାଧାରଣ: {name} ଙ୍କ {eye} ଆଖିରେ କୌଣସି ଟେରିଜିୟମ ନାହିଁ। ଆଖି ସୁସ୍ଥ ଅଛି।"
            remedies = "ଆଖିର ଯତ୍ନ ପାଇଁ ଖରାରେ ଚଷମା ବ୍ୟବହାର ଜାରି ରଖନ୍ତୁ।"
            next_stage = "ପରବର୍ତ୍ତୀ ପଦକ୍ଷେପ: ପରବର୍ତ୍ତୀ ବାର୍ଷିକ ଶିବିରରେ ନିୟମିତ ଯାଞ୍ଚ କରାନ୍ତୁ।"

    # 11. Default: English (en-IN)
    else:
        if severity == "high":
            condition = f"Urgent screening result for {name}: Advanced Pterygium detected in the {eye} eye. Corneal encroachment is approximately {mm_str} millimeters, posing a direct threat to vision."
            remedies = "Advise the patient to wear UV-blocking sunglasses and a wide-brim hat outdoors. Use lubricating artificial tears for grittiness and redness. Never rub the eye, and avoid direct kitchen smoke or construction dust."
            next_stage = "Next action: Immediate ophthalmologist referral required within 2 weeks. The screening report has been automatically dispatched to the nearest eye doctor."
        elif severity == "moderate":
            condition = f"Moderate screening result for {name}: Pterygium detected in the {eye} eye with {mm_str} millimeters of corneal growth."
            remedies = "Wear protective eyewear and a hat during outdoor work. Apply lubricating eye drops when dryness occurs, and shield eyes from dust and wind."
            next_stage = "Next action: Refer to an ophthalmologist within 1 to 2 months. Schedule a follow-up re-screening in 3 months to monitor for progression."
        elif severity == "low":
            condition = f"Early screening result for {name}: Early-stage pterygium detected in the {eye} eye with minimal outer cornea growth."
            remedies = "Advise sun protection: sunglasses and a cap during sunny hours. Lubricating drops if dry."
            next_stage = "Next action: No urgent doctor referral needed now. Re-screen in 6 months to ensure no advancement."
        elif severity == "retake":
            condition = f"Insufficient image quality for {name}: Photo checks failed due to exposure or focus."
            remedies = "Ensure bright diffuse light, hold camera 15 centimeters from the face, with the eye wide open looking straight ahead."
            next_stage = "Next action: Tap 'Retake photo' to capture a new photo immediately."
        else:
            condition = f"Normal screening result: No pterygium detected in the {eye} eye for {name}. The cornea is clear."
            remedies = "Encourage continued UV protection: sunglasses and hats during outdoor farming or fishing."
            next_stage = "Next action: Re-screen at the next annual community health camp."

    full_script = f"{condition} {remedies} {next_stage}".strip()
    return {
        "condition": condition,
        "remedies": remedies,
        "next_stage": next_stage,
        "full_script": full_script,
    }


def synthesize_sarvam_speech(text: str, target_language_code: str, custom_api_key: str | None = None) -> tuple[str | None, str]:
    """
    Calls Sarvam AI Text-to-Speech API.
    Returns (audio_base64_data_uri, provider_status).
    """
    api_key = (custom_api_key or settings.sarvam_api_key or "").strip()
    if not api_key:
        return None, "no_sarvam_key"

    url = "https://api.sarvam.ai/text-to-speech"
    headers = {
        "api-subscription-key": api_key,
        "Content-Type": "application/json",
    }
    payload = {
        "text": text,
        "target_language_code": target_language_code,
        "model": settings.sarvam_tts_model or "bulbul:v3",
        "speaker": settings.sarvam_speaker or "kavitha",
    }

    try:
        with httpx.Client(timeout=20.0) as client:
            resp = client.post(url, json=payload, headers=headers)
            if resp.status_code == 200:
                data = resp.json()
                audios = data.get("audios") or []
                if audios and isinstance(audios, list) and audios[0]:
                    audio_b64 = audios[0]
                    # Sarvam AI returns raw base64 WAV
                    data_uri = f"data:audio/wav;base64,{audio_b64}"
                    return data_uri, "sarvam_ai"
                logger.warning("Sarvam AI returned 200 but no audio tracks in payload: %s", data)
                return None, "empty_audio"
            else:
                logger.warning("Sarvam AI TTS returned HTTP %s: %s", resp.status_code, resp.text)
                return None, f"sarvam_http_{resp.status_code}"
    except Exception as exc:
        logger.warning("Failed to connect to Sarvam AI TTS: %s", exc)
        return None, f"sarvam_error_{type(exc).__name__}"


def get_voice_summary(
    screening: dict[str, Any],
    language_code: str = "hi-IN",
    custom_api_key: str | None = None,
) -> dict[str, Any]:
    """
    Main entry point: returns compact structured voice summary + optional Sarvam AI audio.
    """
    # Normalize language code
    matched_lang = next((l for l in SUPPORTED_LANGUAGES if l["code"] == language_code), None)
    if not matched_lang:
        # Fallback to Hindi or English if unsupported code
        matched_lang = SUPPORTED_LANGUAGES[0]
        language_code = matched_lang["code"]

    content = generate_compact_content(screening, language_code)
    audio_base64, status = synthesize_sarvam_speech(content["full_script"], language_code, custom_api_key)

    return {
        "screening_id": str(screening.get("id")),
        "person_name": screening.get("person_name"),
        "severity": screening.get("severity"),
        "language_code": language_code,
        "language_name": matched_lang["name"],
        "language_native": matched_lang["native"],
        "state_region": matched_lang["state"],
        "supported_languages": SUPPORTED_LANGUAGES,
        "condition": content["condition"],
        "remedies": content["remedies"],
        "next_stage": content["next_stage"],
        "full_script": content["full_script"],
        "audio_base64": audio_base64,
        "provider": "sarvam_ai" if audio_base64 else "browser_speech_fallback",
        "sarvam_status": status,
        "has_sarvam_key": bool(custom_api_key or settings.sarvam_api_key),
    }
