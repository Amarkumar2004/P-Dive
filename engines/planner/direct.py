"""Goals that need no model: open an app or a site, a new tab, a web search. Only the user's own words come here.

read("Chrome kholo aur weather search karo") gives the acts in order and whether they are all of the goal. Anything unclear is left
to the model: a wrong guess is worse than a slow answer."""
from dataclasses import dataclass, field, replace
import re
from urllib.parse import parse_qs, quote_plus, urlsplit

from engines.planner.language import TOKEN, normalize, plain_form, says_no


@dataclass(frozen=True)
class Act:
    kind: str                           # app, url or tab
    text: str = field(repr=False)       # name of the app, or the address
    name: str = field(default="", repr=False)   # for telling the user
    play: str = field(default="", repr=False)   # the first fitting video for these words is all that is left to do


SITES = {name: (title, url) for names, title, url in (
    ("youtube|you tube|यूट्यूब|यूटयूब|यू ट्यूब", "YouTube", "https://www.youtube.com/"), ("google|गूगल", "Google", "https://www.google.com/"),
    ("gmail|जीमेल", "Gmail", "https://mail.google.com/"), ("google maps|maps|गूगल मैप|गूगल मैप्स", "Google Maps", "https://maps.google.com/"),
    ("google drive|गूगल ड्राइव", "Google Drive", "https://drive.google.com/"), ("facebook|फेसबुक", "Facebook", "https://www.facebook.com/"),
    ("instagram|insta|इंस्टाग्राम|इंस्टा", "Instagram", "https://www.instagram.com/"), ("twitter|ट्विटर", "X", "https://x.com/"),
    ("whatsapp|whatsapp web|व्हाट्सएप|व्हाट्सऐप|वाट्सएप", "WhatsApp Web", "https://web.whatsapp.com/"), ("linkedin|लिंक्डइन", "LinkedIn", "https://www.linkedin.com/"),
    ("amazon|अमेजन|अमेज़न", "Amazon", "https://www.amazon.in/"), ("flipkart|फ्लिपकार्ट", "Flipkart", "https://www.flipkart.com/"),
    ("netflix|नेटफ्लिक्स", "Netflix", "https://www.netflix.com/"), ("hotstar|jiohotstar|हॉटस्टार", "Hotstar", "https://www.hotstar.com/"),
    ("wikipedia|विकिपीडिया", "Wikipedia", "https://www.wikipedia.org/"), ("github|git hub|गिटहब", "GitHub", "https://github.com/"),
    ("reddit|रेडिट", "Reddit", "https://www.reddit.com/"), ("chatgpt|chat gpt|चैट जीपीटी|चैटजीपीटी", "ChatGPT", "https://chatgpt.com/"),
    ("gemini|जेमिनी", "Gemini", "https://gemini.google.com/")) for name in map(normalize, names.split("|"))}
_CHROME = r"(?:google chrome|chrome|browser|गूगल क्रोम|क्रोम|ब्राउजर)"
_IN = r"(?:me|mein|main|par|pe|pr|mai|on|in|में|मे|पर|पे)"
_DO = r"(?: (?:karo|kar do|kardo|kar|kar de|kar dena|karna|kijiye|kar dijiye|do|करो|कर दो|कर|कर दे|कर देना|करना|कीजिए|कर दीजिए|दो))?"
_OPEN = (r"(?:kholo|khol do|kholdo|khol de|khol|kholiye|kholna|khol dena|khol dijiye|खोलो|खोल दो|खोल दे|खोल|खोलिए|खोलिये|खोलना|खोल देना|खोल दीजिए"
         r"|(?:open|launch|start|chalu|ओपन|लॉन्च|स्टार्ट|चालू)" + _DO + ")")
_FIND = r"(?:search|google|dhoondo|dhundo|dhoond|khojo|सर्च|गूगल|ढूंढो|ढूंढ|खोजो)" + _DO
_PLAY = r"(?:chalao|chala do|bajao|baja do|play" + _DO + r"|चलाओ|चला दो|बजाओ|बजा दो|प्ले" + _DO + ")"
_NEW = r"(?:ek |एक )?(?:naya|nayi|naye|new|नया|नई|नये|न्यू)(?: hi| ही)?"
SOFT = (r"(?:please|plz|zara|jara|abhi|bhai|yaar|acha|accha|ok|okay|haan|han|hey|hello|suno|jaldi|se|ab|to|mere liye|can you|could you|just|now"
        r"|प्लीज|जरा|अभी|भाई|यार|अच्छा|ओके|हां|हेलो|सुनो|जल्दी|से|अब|तो|मेरे लिए)")
JOIN = re.compile(r"\s*(?:[,;।]|\.(?=\s|$)|(?<!\S)(?:aur phir|aur fir|and then|aur|and|phir|fir|then|और फिर|और|फिर)(?!\S))\s*")
# Words that show the text between is more than a name or the words of a search.
MORE = re.compile(r"(?<!\S)(?:khol\w*|open|jao|jaa?kar|karo|karke|kar|phir|fir|then|usme|usko|isko|isme|ye|yeh|wo|woh|wahan|likh\w*|click|band|close|bhej\w*|download"
                  r"|pehl[aeiy]\w*|first|agl[aei]|next|pichl[aei]|doosr[aei]|dusr[aei]|second|last wala|wala|wali|wapas|dobara|tab"
                  r"|खोल\S*|ओपन|जाओ|जाकर|करो|करके|कर|फिर|उसमें|उसको|इसको|इसमें|ये|यह|वो|वह|लिख\S*|बंद|भेज\S*|डाउनलोड|पहल\S*|अगल\S*|पिछल\S*|दूसर\S*|वाला|वाली|वापस|दोबारा|टैब)(?!\S)")


_WORK = re.compile(rf"{_IN}|minimi[sz]e|maximi[sz]e|save|copy|paste|cut|mat|nahi|nahin|not|dont|don't|no|never|search|find|play|type|select|delete|remove|send|call|message|mute"
                   r"|chala\w*|baja\w*|hata\w*|mita\w*|dikha\w*|dekh\w*|bata\w*|bana\w*|dhoo?nd\w*|daal\w*|dal\w*|badal\w*|rok\w*|kam|zyada|plus|minus|into|jod\w*|ghata\w*"
                   r"|मिनिमाइज|मैक्सिमाइज|सेव|कॉपी|पेस्ट|मत|नहीं|सर्च|प्ले|टाइप|चला\S*|बजा\S*|हटा\S*|मिटा\S*|दिखा\S*|देख\S*|बता\S*|बना\S*|ढूं?ढ\S*|डाल\S*|बदल\S*|रोक\S*|कम|ज्यादा")


def _more(name, found=""):
    """Does this ask for some work, and not only name a thing? "calculator band karo" and "notepad me likhna" hold a name too."""
    own = re.findall(r"\w+", normalize(found))
    return any(MORE.search(word) or _WORK.fullmatch(word) for word in name.split() if word not in own)


def _plain(text):
    """Only words and the marks a search can need, without the words at both ends that say nothing."""
    text = " ".join(re.sub(r"[\"“”?!]+", " ", normalize(text)).split()).strip(" .,।")
    text = re.sub(rf"^(?:{SOFT} )+", "", text)
    return plain_form(re.sub(rf"(?: {SOFT})+$", "", text))


def _search(place, words):
    words = re.sub(r" (?:ko|को|ke baare mein|ke bare me|के बारे में)$", "", words.strip())
    if not words or len(words) > 120 or MORE.search(words) or not TOKEN.search(words):
        return None
    if place == "YouTube":
        return Act("url", "https://www.youtube.com/results?search_query=" + quote_plus(words), "YouTube")
    return Act("url", "https://www.google.com/search?q=" + quote_plus(words), "Google")


def _place(text):
    """Where to search, or None if P-Dive has no address for it."""
    if re.fullmatch(rf"{_CHROME}|net|internet|web|नेट|इंटरनेट", text):
        return "Google"
    site = SITES.get(text)
    return site[0] if site and site[0] in {"Google", "YouTube"} else None


def _named(name, app):
    """An installed app of exactly this name first, then a well-known site, then an app whose name fits."""
    name = re.sub(r"^(?:the|my|mera|meri|mere|apna|मेरा|मेरी|मेरे|अपना) ", "", name.strip())
    name = re.sub(r"(?: (?:ko|को|app|application|software|ऐप|एप|एप्लीकेशन|एप्लिकेशन))+$", "", name)
    if not name or len(name) > 60:
        return None
    site = SITES.get(re.sub(r" (?:website|site|वेबसाइट|साइट)$", "", name))
    found = app(name)
    if found and _more(name, found):
        return None
    if found and (not site or site[0].startswith(found)):       # WhatsApp and ChatGPT are both
        return Act("app", name, found)
    return Act("url", site[1], site[0]) if site else None


def _one(text, app, before=None):
    """The acts for one clause, or None. before: the act of the clause in front of it, such as an open YouTube."""
    if re.fullmatch(rf"(?:{_CHROME} {_IN} )?{_NEW} (?:tab|टैब)(?: {_OPEN}| banao)?|(?:open )?(?:a )?new tab(?: {_IN} {_CHROME})?", text):
        return [Act("tab", "Chrome", "New tab")]
    if hit := re.fullmatch(rf"(?:search|google) (?:for )?(.+) (?:on|in) (.+)|play (.+) (?:on|in) (.+)", text):
        words, place = hit[1] or hit[3], _place(hit[2] or hit[4])
        act = _search(place, words) if place and (hit[1] or place == "YouTube") else None
        return [act] if act else None
    hit = re.fullmatch(rf"(.+?) ({_IN}) (?:jakar |jaakar |ja ke |जाकर )?(.+?) (?:{_FIND}|({_PLAY}))", text)
    if hit and (_place(hit[1]) or hit[2] not in {"in", "on"}):      # "weather in delhi" names no place to search
        place = _place(hit[1])
        act = _search(place, hit[3]) if place and (place == "YouTube" or not hit[4]) else None
        return [act] if act else None
    if (hit := re.fullmatch(rf"(.+ (?:gaan[ae]|gan[ae]|song|songs|गाना|गाने|सॉन्ग)) {_PLAY}", text)) and not _VAGUE.search(hit[1]) and not _MINE.search(hit[1]):
        act = _search("YouTube", hit[1])    # no place was named: the pilot looks whether a music player is in front
        return [act] if act else None
    if before and before.kind != "tab" and (hit := re.fullmatch(
            rf"(?:(?:usme|us par|us pe|wahan|उसमें|उस पर|वहां) )?(.+?) (?:{_FIND}|({_PLAY}))|(?:search|google) (?:for )?(.+)", text)):
        place = before.name if before.name in {"YouTube", "Google"} else "Google" if before.name == "Google Chrome" else None
        act = _search(place, hit[1] or hit[3]) if place and (place == "YouTube" or not hit[2]) else None
        return [act] if act else None
    hit = re.fullmatch(rf"(.+?) {_OPEN}|(?:open up|open|launch|start|kholo|खोलो|ओपन) (.+)", text)
    if not hit:
        return None
    name = hit[1] or hit[2]
    if inside := re.fullmatch(rf"{_CHROME} {_IN} (?:{_NEW} (?:tab|टैब) {_IN} )?(.+)|(.+) (?:in|on) {_CHROME}", name):
        site = SITES.get(inside[1] or inside[2])
        return [Act("url", site[1], site[0])] if site else None
    several = [_named(part, app) for part in JOIN.split(name)]      # "Notepad aur Calculator kholo"
    return several if len(several) <= 5 and all(several) else None


@dataclass(frozen=True)
class Inside:
    """One thing to do in the window that is in front."""
    kind: str                           # key, scroll, window, system, press, type
    text: str = field(default="", repr=False)   # the key, direction, label or words
    amount: int = 0
    where: str = field(default="", repr=False)  # name of the field to type into
    web: bool = False                   # only in a browser


_THIS = r"(?:(?:ye|yeh|is|ise|isko|the|this|page|ये|यह|इस|इसे|इसको|पेज) )*(?:ko |को )?"
_GO = r"(?: (?:jao|jaao|chalo|karo|kar do|le jao|kholo|dikhao|जाओ|चलो|करो|कर दो|खोलो|दिखाओ))?"
_SHUT = r"(?:band|close|बंद|क्लोज)" + _DO
_SONG = r"(?:(?:ye|is|the|ये|इस) )?(?:gaan[ae]|gan[ae]|song|music|video|gaane|गाना|गाने|सॉन्ग|म्यूजिक|वीडियो)"
INSIDE = [(re.compile(pattern), act) for pattern, act in (
    (rf"{_THIS}(?:tab|टैब) (?:ko |को )?{_SHUT}|close (?:the |this )?tab", Inside("key", "ctrl+w", web=True)),
    (rf"(?:agl[aei]|next|अगल[ाीे]|नेक्स्ट) (?:tab|टैब)(?: (?:par|pe|पर|पे))?{_GO}", Inside("key", "ctrl+tab", web=True)),
    (rf"(?:pichl[aei]|previous|पिछल[ाीे]) (?:tab|टैब)(?: (?:par|pe|पर|पे))?{_GO}", Inside("key", "ctrl+shift+tab", web=True)),
    (rf"(?:wapas|wapis|peeche|piche|pichhe|back|go back|वापस|पीछे|बैक){_GO}", Inside("key", "alt+left", web=True)),
    (rf"{_THIS}(?:refresh|reload|रिफ्रेश|रीलोड){_DO}", Inside("key", "f5", web=True)),
    (rf"{_THIS}(?:zoom in|ज़ूम इन|जूम इन){_DO}", Inside("key", "ctrl+plus", web=True)), (rf"{_THIS}(?:zoom out|जूम आउट){_DO}", Inside("key", "ctrl+minus", web=True)),
    (rf"{_THIS}(?:sabse|bilkul|ekdum|सबसे|बिल्कुल|एकदम) (?:neeche|niche|नीचे){_GO}", Inside("key", "ctrl+end", web=True)),
    (rf"{_THIS}(?:sabse|bilkul|ekdum|सबसे|बिल्कुल|एकदम) (?:upar|oopar|ऊपर){_GO}", Inside("key", "ctrl+home", web=True)),
    (rf"(?:sab|sab kuch|all|सब|सब कुछ) (?:select|सेलेक्ट){_DO}|select all", Inside("key", "ctrl+a")),
    (rf"{_THIS}(?:copy|कॉपी){_DO}", Inside("key", "ctrl+c")), (rf"(?:yahan |यहां )?{_THIS}(?:paste|पेस्ट){_DO}", Inside("key", "ctrl+v")),
    (rf"{_THIS}(?:undo|अनडू){_DO}", Inside("key", "ctrl+z")),
    (rf"{_THIS}(?:thoda |thoda sa |थोड़ा |थोडा |थोड़ा सा )(?:(?:neeche|niche|नीचे) (?:scroll|स्क्रॉल)?|scroll down){_DO}", Inside("scroll", "down", 2)),
    (rf"{_THIS}(?:thoda |thoda sa |थोड़ा |थोडा |थोड़ा सा )(?:(?:upar|oopar|ऊपर) (?:scroll|स्क्रॉल)?|scroll up){_DO}", Inside("scroll", "up", 2)),
    (rf"{_THIS}(?:(?:neeche|niche|नीचे)(?: (?:scroll|स्क्रॉल)){_DO}|scroll down|scroll{_DO}|स्क्रॉल{_DO}|(?:neeche|niche|नीचे) (?:jao|karo|जाओ|करो))", Inside("scroll", "down", 6)),
    (rf"{_THIS}(?:(?:upar|oopar|ऊपर)(?: (?:scroll|स्क्रॉल)){_DO}|scroll up|(?:upar|oopar|ऊपर) (?:jao|karo|जाओ|करो))", Inside("scroll", "up", 6)),
    (rf"{_THIS}(?:window |विंडो )?(?:ko |को )?(?:minimi[sz]e|मिनिमाइज){_DO}", Inside("window", "minimize")),
    (rf"{_THIS}(?:window |विंडो )?(?:ko |को )?(?:maximi[sz]e|मैक्सिमाइज){_DO}", Inside("window", "maximize")),
    (rf"{_SONG} (?:ko |को )?(?:pause|roko|rok do|पॉज|रोको|रोक दो){_DO}|pause{_DO}|पॉज{_DO}", Inside("press", "pause")),
    (rf"(?:play|resume|प्ले){_DO}|{_SONG} (?:play|resume|प्ले){_DO}|{_SONG} (?:chalao|चलाओ)", Inside("press", "play")),
    (rf"(?:pc |computer )?(?:mute|म्यूट){_DO}", Inside("system", "mute")), (rf"(?:unmute|अनम्यूट){_DO}", Inside("system", "unmute")))]
_CLOSES = re.compile(rf"(.+?)(?: (?:app|window|program|ऐप|विंडो|प्रोग्राम))?(?: (?:ko|को))? {_SHUT}|(?:close|quit|exit) (?:the )?(.+?)(?: (?:app|window|program))?")
_PLACES = re.compile(r"p[ -]?dive|live|पी ?डाइव|लाइव|app|window|program|tab|page|screen|pc|computer|laptop|ऐप|विंडो|प्रोग्राम|टैब|पेज|स्क्रीन|पीसी|कंप्यूटर|लैपटॉप")
_LEVEL = re.compile(rf"(?:pc ki |pc ka |computer ki )?(volume|awaz|awaaz|aawaz|aawaaz|वॉल्यूम|आवाज|brightness|ब्राइटनेस) (?:ko |को )?(\d{{1,3}})(?: ?%| percent| प्रतिशत| परसेंट)?(?: (?:par|pe|पर|पे))?{_DO}")
_PRESS = re.compile(rf"(.+?) (?:(?:button |बटन )?(?:ko |को )?(?:dabao|daba do|press karo|दबाओ|दबा दो)|(?:button |बटन )?(?:par|pe|ko|पर|पे|को) (?:click|tap|क्लिक){_DO}|(?:click|क्लिक){_DO}|{_OPEN})|(?:click|press|open)(?: on)? (.+)")
_TYPE = re.compile(r"(?:(.{1,40}?) (?:me|mein|main|में|मे) )?(.+?) (?:likho|likh do|likh de|type karo|type kar do|लिखो|लिख दो|टाइप करो|टाइप कर दो)|(?:type|write) (.+)", re.I | re.S)
# More than one order, or a text that has to be composed first: "leave application likho".
_FREE = re.compile(r"(?<!\S)(?:aur|phir|fir|and|then|kholkar|kholo|jaakar|jakar|enter|send|bhejo|message|msg|reply|translate|essay|letter|email|mail|application|story|kahani|poem|kavita|shayari|wish|code"
                   r"|paragraph|summary|caption|bio|ek|kuch|baare|bare|about|बारे|और|फिर|खोलकर|खोलो|भेजो|मैसेज|कुछ|एक|पत्र|निबंध|कहानी|कविता|शायरी|एप्लीकेशन)(?!\S)|[;\n]", re.I)
_VAGUE = re.compile(r"(?<!\S)(?:usko|use|isko|ise|ye|yeh|wo|woh|us|is|it|this|that|pehl[aei]\w*|first|doosr[aei]|dusr[aei]|second|last|wala|wali|kisi|koi|sab|all|file|folder|naya|nayi|new"
                    r"|उसको|उसे|इसको|इसे|ये|यह|वो|वह|पहल\S*|दूसर\S*|आखिरी|वाला|वाली|किसी|कोई|सब|फाइल|फोल्डर|नया|नई)(?!\S)")


def inside(goal):
    """What a short order means in the window in front, or None. Whether that window takes it is seen later."""
    text = _plain(goal)
    if not text or len(text) > 300:
        return None
    for pattern, act in INSIDE:
        if pattern.fullmatch(text):
            return act
    if hit := _LEVEL.fullmatch(text):
        return Inside("system", "brightness" if hit[1] in {"brightness", "ब्राइटनेस"} else "volume", int(hit[2])) if int(hit[2]) <= 100 else None
    if (hit := _TYPE.fullmatch(plain_form(" ".join(goal.split()).strip(" ।")))):        # the words as the user gave them, capitals included
        words = (hit[2] or hit[3]).strip("\"“”'")
        plainly = hit[1] or re.search(r"type|टाइप", goal, re.I)     # "X likho" alone may also mean: write something about X
        return Inside("type", words, where=normalize(hit[1] or "")) if words and plainly and not _FREE.search(words) and not _VAGUE.search(words.casefold()) else None
    if hit := _PRESS.fullmatch(text):
        name = re.sub(r"^(?:the|ye|yeh|ये|यह) |(?: (?:button|link|menu|बटन|लिंक))$", "", (hit[1] or hit[2]).strip())
        return Inside("press", name) if name and len(name) <= 60 and not _VAGUE.search(name) and len(JOIN.split(name)) == 1 else None
    return None


def closes(goal):
    """The name in "Calculator band karo", or None. Whether a program has this name is seen later."""
    hit = _CLOSES.fullmatch(_plain(goal))
    name = hit and (hit[1] or hit[2])
    return name if name and len(name) <= 60 and not _VAGUE.search(name) and not _PLACES.fullmatch(name) and not _more(name) and len(JOIN.split(name)) == 1 else None


def alone(goal, app=lambda name: None if _VAGUE.search(name) else name):
    """Is it a whole order, clear without the work or the question before it? "Next dabao" and "Name me Asha likho" may well be a part of
    that work. Without app every plain name counts as one."""
    if says_no(goal):
        return False
    acts, complete = read(goal, app)
    order = None if acts else inside(goal)
    if not acts and (name := closes(goal)) and app(name):
        return True
    return bool(acts) and (complete or bool(acts[-1].play)) or order is not None and (order.kind not in {"press", "type"} or order.text in {"play", "pause"})


_MINE = re.compile(r"(?<!\S)(?:mer[aei]|apn[aei]|acch?[aei]|achh?[aei]|kuch|wahi|yahi|dusr[aei]|spotify|मेर\S|अपन\S|अच्छ\S|कुछ|वही|यही)(?!\S)")


def _playing(acts):
    """The last act, a search on YouTube, with the words whose video is to be played."""
    words = parse_qs(urlsplit(acts[-1].text).query).get("search_query", [""])[0]
    return [*acts[:-1], replace(acts[-1], play=words)]


def _half(clause):
    """A page with results is only the first half of playing something."""
    return bool(re.search(rf"(?:^play .+|(?:^| ){_PLAY})$", clause))


def read(goal, app):
    """(acts, complete). app(name) gives the full name of an installed app, or None."""
    text = _plain(goal)
    if not text or len(text) > 300:
        return [], False
    if acts := _one(text, app):
        return (_playing(acts), False) if _half(text) else (acts, True)
    acts, clauses = [], [part for part in map(_plain, JOIN.split(text)) if part]
    if len(clauses) > 6:
        return [], False
    for number, clause in enumerate(clauses, 1):
        before = acts[-1] if acts else None
        new = _one(clause, app, before)
        if not new:
            return acts, False
        if before and new[0].kind == "url" and before.name in {new[0].name, "Google Chrome"}:
            acts.pop()                      # the search opens the place by itself
        acts += new
        if _half(clause):
            return _playing(acts) if number == len(clauses) else acts, False
    return acts, bool(acts)
