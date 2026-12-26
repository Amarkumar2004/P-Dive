"""Deterministic Hindi, Hinglish and English goal reading. Only the user's words come here."""
import re
import unicodedata

from core.contracts import Goal, Intent
from engines.apps import APPS

# Also the vowel signs of the Indian scripts, Thai and Arabic, which \w leaves out.
TOKEN = re.compile(r"[\w\u0900-\u0963\u0966-\u0dff\u0e00-\u0e7f\u064b-\u0655]+")


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"['’\u093c\u200c\u200d]", "", text)      # apostrophes, nukta, joiners
    return text.replace("\u0901", "\u0902")                 # chandrabindu to anusvara


HARD = tuple((re.compile(old), new) for old, new in (("c(?=[eiy])", "s"), ("ch(?=[rl])|c(?!h)", "k"), ("\u094dय(?=[ुू])", ""),
                                                     ("\u0902(?=[पफबभम])", "m"), ("\u0902(?=[क-ह])", "n")))
BONES = dict(zip("कखगघचछजझटठडढतथदधनणङञपफबभमयरलवशषसह", "kkggccjjttddttddnnnnppbbmyrlvsssh"))


def bones(text):
    """Only the consonants, alike for Hindi and Latin letters: "नेक्स्ट बटन" and "next button" become the same."""
    text = unicodedata.normalize("NFD", text.casefold()).replace("\u0901", "\u0902")
    for old, new in HARD:                    # "कैंसल" is cancel, "यूट्यूब" is YouTube, and "सेटिंग्स" is settings
        text = old.sub(new, text)
    text = "".join(BONES.get(c, c) for c in text)
    for old, new in (("x", "ks"), ("ch", "c"), ("sh", "s"), ("ph", "p"), ("q", "k"), ("w", "v"), ("z", "j"), ("f", "p"), ("h", "")):
        text = text.replace(old, new)
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[^b-df-hj-np-tv-z]", "", text))


MIC = {"microphone", "microphones", "mic", "mics", "mike", "maik", "माइक", "माइक्रोफोन"}


def _polite():
    forms = {"kijiye": "karo", "kijiyega": "karo", "कीजिए": "करो", "कीजिये": "करो", "कीजिएगा": "करो", "dijiye": "do", "dijiyega": "do", "dein": "do",
             "दें": "दो", "दीजिए": "दो", "दीजिये": "दो", "दीजिएगा": "दो"}
    for roots, ends, plain in (
            ("खोल लिख रोक भेज खोज ढूंढ डाल निकाल रख बदल चल छोड कर", "ें िए िये िएगा", "ो"), ("चला बजा दबा जा दिखा हटा मिटा बता बना बढा घटा सुना लगा", "एं यें इए इये इएगा", "ओ"),
            ("khol likh rok bhej khoj dhoond dhund daal nikal rakh badal chal chhod kar", "en ein iye iyega", "o"),
            ("chala baja daba ja dikha hata mita bata bana badha ghata suna laga", "en ein yen yein iye yiye iyega", "o")):
        forms |= {root + end: root + plain for root in roots.split() for end in ends.split()}
    return forms


FORMS = _polite()                           # "खोलें" and "kholiye" say what "खोलो" and "kholo" say, and Google often writes them


def plain_form(text):
    """The verb at the end of an order in its plain form. The other words may be a name or the words of a search, and stay."""
    return re.sub(r"[^\s.।!?,]+(?=[\s.।!?,]*$)", lambda last: FORMS.get(normalize(last[0]), last[0]), text, count=1)


def tokens(text):
    return ["microphone" if t in MIC else FORMS.get(t, t) for t in TOKEN.findall(normalize(text))]


def words(text):
    return frozenset(tokens(text))


LOCATE = words("find show where locate identify point dikhao dikha dikhaao dikhaiye dhoondo dhundo dhoondho "
               "kahan kaha kidhar pehchano दिखाओ दिखा दिखाइए खोजो ढूँढो ढूँढ कहाँ किधर पहचानो")
ACTIVATE = words("click press tap push dabao daba dabaao dabaiye dabana दबाओ दबा दबाएं दबाइए दबाना क्लिक")
TYPE = words("type write likho likh likhiye टाइप लिखो लिख लिखिए")
OPEN = words("open launch start kholo khol kholiye chalu खोलो खोल खोलिए शुरू")
CANCEL = words("stop cancel ruko ruk roko rok bas रुको रुक रोको रोक बस कैंसल रद्द")
WITH_CANCEL = words("jao ja do karo kar it now please abhi yahin ek minute bhai are bus जाओ जा दो करो कर अभी यहीं एक मिनट भाई अरे")
# (yes, no, stop) in other languages. Those with a script of their own can not be mistaken for Hindi or English words.
OTHERS = tuple(map(words, (
    "はい ええ 네 예 응 是 是的 好 好的 对 نعم اجل ہاں جی да так হ্যাঁ হ্যা জি ஆம் ஆமா అవును ಹೌದು അതെ હા હાં ਹਾਂ ਜੀ होय हो ใช่ ครับ ค่ะ",
    "いいえ いや だめ 아니요 아니 아뇨 不 不要 不是 لا نہیں مت нет ні না இல்லை வேண்டாம் లేదు వద్దు ಇಲ್ಲ ಬೇಡ ഇല്ല വേണ്ട ના નહીં ਨਹੀਂ ਨਾ नको ไม่ ไม่ใช่",
    "ストップ 停止 止めて やめて 待って 멈춰 정지 그만 停 停下 停止 توقف قف رکو بس стоп стой хватит থামো থাম நிறுத்து நிறுத்துங்கள் ఆపు ఆగు ನಿಲ್ಲಿಸು നിർത്തൂ നിർത്തുക રોકો ਰੁਕੋ थांब थांबा หยุด")))
# These are used only when the user speaks that language: "ja" is "go" in Hindi and "yes" in German.
LATIN = {code: tuple(map(words, row)) for code, row in {
    "de": ("ja jawohl jep", "nein nee", "stopp halt aufhören anhalten"), "es": ("sí si claro vale", "no", "para detente alto basta"),
    "fr": ("oui ouais", "non", "arrête arrete arrêtez stoppe"), "it": ("sì si certo", "no", "ferma fermati basta"),
    "pt": ("sim claro", "não nao", "pare para parar chega"), "nl": ("ja", "nee", "stop hou ophouden"), "pl": ("tak", "nie", "stop przestań zatrzymaj"),
    "tr": ("evet tamam", "hayır hayir yok", "dur durdur"), "id": ("ya iya", "tidak jangan", "berhenti hentikan"), "vi": ("có vâng ừ", "không", "dừng")}.items()}
CANCEL |= OTHERS[2]
_CANCEL, _HINDI = CANCEL, True
NEGATION = words("dont not never no without mat nahi nahin na मत नहीं ना न")
BACK = words("it that this them ise isko use usko isse इसे इसको उसे उसको")
HINGLISH = words("pehla pehle pehli doosra doosri dusra agla agli pichla chalao chala bajao gaana gana sunao mitao badlo badal kitna kitne kab ye wo "
                 "wala wali wale khane dabado dabaiye likhdo likh likho likhkar kholo kholkar khol dhoondo dhundo nikalo jodo ab isme ruko bas aur "
                 "mera mere meri mujhe kaam nahi nahin mat karo kar dikhao dikha dabao daba kahan kidhar hai hain "
                 "ko ka ki ke par wala ruko roko bas dhoondo dhundo pehchano kharab ise isko usko raha rahi jo zara "
                 "likho kholo khol chalu jao daalo dalo hatao yeh woh "
                 "bharo bhar aur kya kaun kaunsa kaise kyun banao bana bhejo padho batao bata chuno dabate raho "
                 "karke kholkar jaldi phir naya nayi purana chahiye sakte rakho likhkar dekho dekhkar wahan yahan iska uska")
FILLER = LOCATE | ACTIVATE | TYPE | BACK | words(
    "the a an my me in into field box mein khane फ़ील्ड खाने में "
    " button control icon please on is are at to of for can could you just now screen no "
    "ko ka ki ke hai hain karo kar karna karein do dijiye mera mere meri mujhe par pe wala wali zara kripya yeh woh nahi nahin "
    "बटन कंट्रोल आइकन को का की के है हैं करो कर करना करें दो दीजिए मेरा मेरे मेरी मुझे पर वाला वाली ज़रा कृपया यह वह स्क्रीन नहीं")
TROUBLE = tuple(" " + " ".join(tokens(p)) + " " for p in (
    "not working", "isn't working", "doesn't work", "stopped working", "not detected", "can't hear me", "broken",
    "problem", "issue", "diagnose", "troubleshoot", "kaam nahi", "kaam nahin", "nahi chal", "nahin chal", "kharab",
    "dikkat", "awaaz nahi", "jaancho", "काम नहीं", "नहीं चल", "ख़राब", "दिक्कत", "समस्या", "आवाज़ नहीं", "जाँचो", "जाँच"))
FOLLOW = re.compile(
    r"\b(follow|obey)\b.*\b(screen|instructions?)\b|\bdo what\b.*\bscreen\b"
    r"|\bscreen\b.*\blikh[ai]\b.*\b(karo|kare|maano|mano)\b"
    r"|स्क्रीन.*लिख[ाी].*(करो|करें|मानो)")
MOVE = [re.compile(p, re.I) for p in (
    r"\bmove\s+(.+?)\s+(?:in)?to\s+(.+)$",
    r"^(.+?)\s+ko\s+(.+?)\s+(?:me|mein)\s+(?:(?:mat|nahi|na)\s+)?(?:le ?jao|daa?lo|daal do|rakho|rakh do|move karo)\b",
    r"^(.+?)\s+को\s+(.+?)\s+में\s+(?:(?:मत|नहीं|न)\s+)?(?:ले ?जाओ|डालो|डाल दो|रखो|रख दो)")]
APP_WORDS = sorted(((words(alias), name) for name, app in APPS.items() for alias in app.aliases),
                   key=lambda pair: -len(pair[0]))


def moving(text):
    """("file", "folder") as the user wrote them, or None."""
    for pattern in MOVE:
        if found := pattern.search(text.strip().rstrip(".।!")):
            file, folder = (re.sub(r'["“”]', "", part).strip() for part in found.groups())
            folder = re.sub(r"^the\s+|\s+(folder|फ\u093c?ोल्डर)$", "", folder, flags=re.I)
            if re.fullmatch(r"[^\\/:*?\"<>|]+\.\w{1,8}", file):
                return ("file", file), ("folder", folder)
    return None


def details(text, seen, outside, quoted):
    """Intents that carry a detail from the user's own words: (intent, params, missing)."""
    if move := moving(text):
        return Intent.MOVE_FILE, move, ""
    if outside & ACTIVATE:
        return None
    if seen & {"unmute", "अनम्यूट"} and ("microphone" in seen or seen <= {"unmute", "अनम्यूट"} | FILLER | WITH_CANCEL):
        return Intent.UNMUTE_MIC, (), ""
    if outside & TYPE:
        good = quoted and all(unicodedata.category(c)[0] != "C" or c in "\u200c\u200d" for c in quoted.group(1))
        return Intent.TYPE, (("text", quoted.group(1)),) if good else (), "" if good else "need_quotes"
    if outside & OPEN:
        if page := re.search(r"([\w-]+\.html?)\b", text, re.I):
            return Intent.OPEN_PAGE, (("file", page.group(1)),), ""
        app = next((name for alias, name in APP_WORDS if alias <= seen), None)
        return Intent.OPEN_APP, (("app", app),) if app else (), "" if app else "unknown_app"
    return None


def interpret(text):
    found = tokens(text)
    seen = set(found)
    line = " " + " ".join(found) + " "
    quoted = re.search(r'["“](.+?)["”]', text)
    outside = set(tokens(text.replace(quoted.group(0), " "))) if quoted else seen
    # Answer in the language of the request, not of a label or text quoted inside it.
    own = text.replace(quoted.group(0), " ") if quoted and outside else text
    language = ("hi" if re.search(r"[\u0900-\u097f]", own)
                else "hinglish" if len((outside or seen) & HINGLISH) > (0 if _HINDI else 1) else "en")      # "me" and "par" are French too
    query = frozenset(tokens(quoted.group(1))) if quoted else frozenset(found) - FILLER
    params, missing = (), ""

    if says_stop(text):
        intent = Intent.CANCEL
    elif outside & ACTIVATE and not moving(text):
        intent = Intent.ACTIVATE
    elif not quoted and FOLLOW.search(normalize(text)):
        intent = Intent.FOLLOW_SCREEN
    elif "microphone" in seen and any(p in line for p in TROUBLE):
        intent = Intent.DIAGNOSE_MIC
    elif detail := details(text, seen, outside, quoted):
        intent, params, missing = detail
        if intent is Intent.TYPE:
            query = frozenset(outside) - FILLER
    elif outside & LOCATE:
        intent = Intent.LOCATE
    else:
        intent = Intent.UNKNOWN
    negated = intent not in (Intent.LOCATE, Intent.DIAGNOSE_MIC, Intent.CANCEL) and bool(outside & NEGATION)
    return Goal(text, language, intent, query, not query and bool(outside & BACK), negated, params, missing)


def match(query, targets):
    """Every query word must be in the label. One exact label beats longer ones."""
    if not query:
        return ()
    hits = [t for t in targets if query <= words(t.label)]
    exact = [t for t in hits if query in (words(t.label), words(t.label) - FILLER)]
    return tuple(exact or hits)


# Words that belong to a computer, or tell somebody to use one.
COMPUTER = words(
    "pc computer laptop पीसी कंप्यूटर कम्प्यूटर लैपटॉप screen button click scroll type search tab tabs window video gana gaana gaane song music volume chrome youtube google browser website "
    "page app notepad calculator settings setting folder file download downloads desktop taskbar minimize maximize fullscreen zoom refresh "
    "reload link icon menu cursor enter copy paste screenshot pause unmute mute time date battery wifi bluetooth brightness whatsapp gmail "
    "cut move rename delete zip movie film songs photo photos lock shutdown restart sleep mode pdf "
    "instagram spotify paint excel word next previous agla pichla wapas kholo khol kholiye open close likho dabao chalao chala bajao baja "
    "स्क्रीन बटन क्लिक स्क्रॉल टाइप सर्च टैब विंडो वीडियो गाना गाने म्यूज़िक म्यूजिक वॉल्यूम आवाज़ क्रोम यूट्यूब गूगल ब्राउज़र वेबसाइट पेज ऐप एप नोटपैड "
    "कैलकुलेटर सेटिंग्स सेटिंग फोल्डर फ़ोल्डर फाइल फ़ाइल डाउनलोड डेस्कटॉप टास्कबार मिनिमाइज़ मिनिमाइज मैक्सिमाइज़ फुलस्क्रीन ज़ूम जूम रिफ्रेश लिंक आइकन मेन्यू "
    "एंटर कॉपी पेस्ट स्क्रीनशॉट पॉज़ पॉज अनम्यूट म्यूट टाइम तारीख बैटरी वाईफाई ब्लूटूथ ब्राइटनेस व्हाट्सएप जीमेल अगला पिछला वापस नेक्स्ट "
    "कट मूव रीनेम डिलीट ज़िप जिप मूवी फिल्म फोटो लॉक शटडाउन रीस्टार्ट स्लीप मोड पीडीएफ "
    "खोलो खोल खोलिए लिखो दबाओ चलाओ चला बजाओ बजा")


def for_computer(text):
    """Is a short sentence plainly about using the PC? For speech that the live model left out."""
    said = tokens(text)
    return 0 < len(said) <= 14 and bool(COMPUTER.intersection(said))


def wants_action(text):
    """Does the goal ask for something to be done, not only told? Used to doubt a model that claims to be finished."""
    return bool(set(tokens(text)) & (ACTIVATE | TYPE | DOING))


def says_stop(text):
    """Nothing but "stop", in the ways people say it."""
    said = set(tokens(text))
    return bool(said & CANCEL) and said <= CANCEL | WITH_CANCEL


def plain_answer(text, question=""):
    """True for a bare yes, False for a bare no, None for anything longer. question: what was asked. "Haan, bhej do" is a yes to
    sending something and to nothing else."""
    said = set(tokens(text))
    if not said or len(tokens(text)) > 6:
        return None
    more = said - YES - NO - POLITE
    if said & NO:
        return False if all(any(w in words for words, _ in DEEDS) for w in more) else None
    asked = [words for words, about in DEEDS if about.search(question)]
    if not said & YES or more and not (len(asked) == 1 and more <= asked[0]):
        return None
    return True


def refuses(text):
    """Is there a no in it, or a stop? For a longer sentence that the model takes as a no."""
    return bool(set(tokens(text)) & (NO | CANCEL))


YES = words("yes yeah yep yup ok okay haan han ha haa ji theek thik हाँ हां हा हाॅं जी ठीक ओके ओकै यस येस यप")
NO = words("no nahi nahin nahii nai mat nope rehne rahne chhodo chodo नहीं नही मत नो रहने छोड़ो छोड़")
YES, NO = YES | OTHERS[0], NO | OTHERS[1]
_YES, _NO = YES, NO


def speaks(codes):
    """Tell which languages the user speaks, such as ("de", "en"). Then their short words count too."""
    global YES, NO, CANCEL, _HINDI
    extra = [LATIN[c] for c in codes if c in LATIN]
    YES, NO, CANCEL = (base.union(*(row[n] for row in extra)) for n, base in enumerate((_YES, _NO, _CANCEL)))
    _HINDI = not codes or bool({"hi", "mr", "pa", "gu", "bn", "ur"} & set(codes))


def changes(text):
    """Does it correct the work that is going on, or add to it? Anything else said meanwhile is a request of its own."""
    said = tokens(text)
    return bool(set(said) & (NO | CANCEL | CHANGE)) or bool(said) and said[0] in ALSO


def says_no(text):
    return bool(set(tokens(text)) & NO)


def names_what(text):
    """Does it say what is to stop, such as "gaana band karo"? Then it is an order, and not only a stop."""
    return for_computer(text) and not says_stop(text) and not says_no(text)


def related(text, question):
    """Do the words name something that the question names too? Then they are about it."""
    asked = {bones(t) for t in tokens(question)}
    return any(len(bones(t)) > 1 and bones(t) in asked for t in tokens(text) if t not in POLITE | DOING)


def new_request(text, question):
    """Said while a question is open: is it a request of its own, and no answer?"""
    return for_computer(text) and not set(tokens(text)) & (YES | NO | CANCEL) and not related(text, question)


CHANGE = words("not dont wrong instead rather only actually wait also too galat jagah bajay bajaye balki sirf matlab bhi "
               "गलत जगह बजाय बल्कि सिर्फ मतलब भी")
ALSO = words("aur and phir fir then plus और फिर")
POLITE = words("hai kar karo karde kardo karna kariye kijiye do de dena dijiye please plz pls bilkul sure go ahead bhai bhaiya yaar sir to toh ab abhi phir fir "
               "chalo chal is ise isko ye yeh it do daba dabao dabado click press abhi "
               "है कर करो करदो करना करिए कीजिए दो दे देना दीजिए प्लीज़ बिल्कुल बिलकुल भाई भैया यार सर तो अब अभी फिर चलो चल इसे इसको ये यह दबा दबाओ क्लिक")
# What may stand next to a yes, if the question was about just that.
DEEDS = tuple((words(said), re.compile(about, re.I)) for said, about in (
    ("bhej bhejo bhejdo bhejna send sent भेज भेजो भेजना सेंड", r"send|bhej|submit|post|सेंड|भेज"),
    ("delete hata hatao mita mitao remove डिलीट हटा हटाओ मिटा मिटाओ रिमूव", r"delete|remove|recycle|hata|mita|डिलीट|हटा|मिटा"),
    ("khol kholo open खोल खोलो ओपन", r"\bopen|khol|खोल"), ("band close बंद क्लोज", r"\bclose|band kar|shut ?down|बंद"),
    ("save सेव", r"\bsave|सेव"), ("download डाउनलोड", r"download|डाउनलोड"), ("move मूव", r"\bmove|मूव"),
    ("paste पेस्ट", r"paste|ctrl\+v|पेस्ट"), ("restart रीस्टार्ट", r"restart|रीस्टार्ट")))


def only_asks(text):
    """A question about what is there, with nothing to do."""
    return not wants_action(text) and ("?" in text or bool(set(tokens(text)) & QUESTION))


QUESTION = words("what which who whose when why how many much tell kya kaun kaunsa kis kiska kitna kitne kitni kab kyun kyon kaise batao bata "
                 "क्या कौन कौनसा किस किसका कितना कितने कितनी कब क्यों कैसे बताओ बता बताइए")


def wants_place(text):
    """Does the user want to be shown where something is?"""
    return bool(set(tokens(text)) & PLACE)


PLACE = words("where kahan kaha kidhar dikhao dikhaiye point कहाँ कहां किधर दिखाओ दिखाइए")
DOING = words("kholo khol kholkar dabao daba dabado likho likh likhkar karo open press click type write close band search dhoondkar save "
              "खोलो खोल खोलकर दबाओ दबा दो लिखो लिख करो बंद सेव सर्च")
