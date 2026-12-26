"""Which languages the user speaks to P-Dive. It only helps the ears: any language can be typed or spoken with "Auto" too."""
import ctypes

# What the user sees -> codes for the speech model, the likeliest first.
SPOKEN = {
    "Hindi + English (Hinglish)": ("hi-IN", "en-IN"), "English": ("en-US",), "العربية (Arabic)": ("ar-EG",), "বাংলা (Bengali)": ("bn-IN", "en-IN"),
    "Deutsch (German)": ("de-DE",), "Español (Spanish)": ("es-ES",), "Français (French)": ("fr-FR",), "ગુજરાતી (Gujarati)": ("gu-IN", "en-IN"),
    "Bahasa Indonesia": ("id-ID",), "Italiano (Italian)": ("it-IT",), "日本語 (Japanese)": ("ja-JP",), "ಕನ್ನಡ (Kannada)": ("kn-IN", "en-IN"),
    "한국어 (Korean)": ("ko-KR",), "മലയാളം (Malayalam)": ("ml-IN", "en-IN"), "मराठी (Marathi)": ("mr-IN", "en-IN"), "Nederlands (Dutch)": ("nl-NL",),
    "ਪੰਜਾਬੀ (Punjabi)": ("pa-IN", "en-IN"), "Polski (Polish)": ("pl-PL",), "Português (Portuguese)": ("pt-BR",), "Русский (Russian)": ("ru-RU",),
    "தமிழ் (Tamil)": ("ta-IN", "en-IN"), "తెలుగు (Telugu)": ("te-IN", "en-IN"), "ไทย (Thai)": ("th-TH",), "Türkçe (Turkish)": ("tr-TR",),
    "Українська (Ukrainian)": ("uk-UA",), "اردو (Urdu)": ("ur-IN", "en-IN"), "Tiếng Việt (Vietnamese)": ("vi-VN",), "中文 (Chinese)": ("cmn-CN",)}
AUTO = "Language: Auto detect"


def region():
    """The language and country set in Windows, such as en-IN."""
    name = ctypes.create_unicode_buffer(85)
    return name.value if ctypes.windll.kernel32.GetUserDefaultLocaleName(name, 85) else ""


def codes(choice="", home=None):
    """Hints for the speech model. With Auto they come from Windows, and an unknown language gives none: then the model finds out itself."""
    if choice in SPOKEN:
        return SPOKEN[choice]
    speech, _, country = (region() if home is None else home).partition("-")
    if speech in {"en", "hi"} and country == "IN":
        return SPOKEN["Hindi + English (Hinglish)"]
    found = next((row for row in SPOKEN.values() if row[0].split("-")[0] == {"zh": "cmn"}.get(speech, speech)), ())
    return (*found, "en-US") if len(found) == 1 and speech != "en" else found


def short(hints):
    """hi-IN, en-IN -> hi, en"""
    return tuple(dict.fromkeys({"cmn": "zh"}.get(c.split("-")[0], c.split("-")[0]) for c in hints))


def names(choice, hints):
    """For the text that the models get."""
    return choice if choice in SPOKEN else "Hindi, Hinglish or English" if "hi-IN" in hints else "any language"
