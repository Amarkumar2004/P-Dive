"""Which steps need the user first when P-Dive asks only about risky ones. Any doubt means ask."""
import re

from engines.apps.pc import POWER
from engines.files.user import BIG, FILE_STEPS
from engines.security import SENSITIVE

MORE = re.compile(
    r"\b(post|publish|transfer|checkout|check out|subscribe|unsubscribe|order|place order|book|accept|agree|allow|authori[sz]e|grant"
    r"|keep|download (dangerous|suspicious|insecure|unverified)|(open|run|download) anyway|sign in|log ?in|sign up|register|call|dial|block|report|empty|discard|don.t save|replace|overwrite|move to (bin|trash)|save changes"
    r"|bhej\w*|hata\w*|mita\w*|kharid\w*|bhugtan)\b"
    r"|सबमिट|पोस्ट करें|प्रकाशित|ऑर्डर|जमा करें|चुका|स्वीकार|सहमत|अनुमति|साइन इन|लॉग ?इन|कॉल|ट्रांसफ़?र|पुष्टि"
    r"|[₹$€£]\s?\d|\b(rs|inr|usd)\.? ?\d", re.I)
SECRET = re.compile(r"password|passcode|\bpin\b|\botp\b|\bcvv\b|card number|aadhaar|\bpan\b|पासवर्ड|ओटीपी|आधार", re.I)
SEARCH = re.compile(r"search|address|url|find|filter|खोज|पता|ढूँढ|sear?ch box", re.I)
# These only move around, or can be undone at once.
QUIET_KEYS = {"tab", "shift+tab", "esc", "up", "down", "left", "right", "home", "end", "pageup", "pagedown", "backspace",
              "ctrl+a", "ctrl+c", "ctrl+z", "ctrl+y", "ctrl+f", "ctrl+l", "ctrl+t", "ctrl+home", "ctrl+end", "ctrl+tab", "ctrl+b",
              "ctrl+i", "ctrl+u", "ctrl+shift+tab", "ctrl+shift+t", "ctrl+plus", "ctrl+minus", "ctrl+0", "f5", "f11", "alt+left", "alt+right"}
# Never sent: they close P-Dive's own stop, switch the user away or lock things up.
NO_KEYS = re.compile(r"win|ctrl\+alt|alt\+tab|alt\+space|ctrl\+esc|ctrl\+shift\+(space|esc)|alt\+esc")
# Windows a model never gets to see, whatever the goal is.
PRIVATE = re.compile(r"\b(net ?banking|internet banking|bank|upi|paytm|phonepe|gpay|google pay|wallet|password|passkey|authenticator"
                     r"|incognito|inprivate|private browsing|bitlocker|digilocker|aadhaar|income tax|demat|trading)\b"
                     r"|नेटबैंकिंग|बैंक|पासवर्ड|गुप्त", re.I)


# What the user must have said for these to need no question. Words on a page can not say it for them.
FILES = re.compile(r"cop(y|ied)|paste|\bcut\b|\bmove|renam|\bfile|folder|\bzip|extract|undo|wapas|daa?l|\brakh|bhar|\bnaam\b|download"
                   r"|कॉपी|पेस्ट|कट|मूव|रीनेम|फ\u093c?ाइल|फ\u093c?ोल्डर|ज\u093c?िप|वापस|डाल|रख|नाम|डाउनलोड", re.I)
OPENING = re.compile(r"\bkhol|\bopen|dikha|\bshow|chala|\bplay|baja|dekh|padh|खोल|दिखा|चला|बजा|देख|पढ", re.I)
PASTING = re.compile(r"cop(y|ied)|paste|\bcut\b|\bmove|कॉपी|पेस्ट|कट|मूव|daa?l|\brakh|डाल|रख", re.I)
LOADING = re.compile(r"download|\bsave|\bget\b|utaar|डाउनलोड|सेव|उतार", re.I)
CLOSING = re.compile(r"\bband|clos|\bquit|\bexit|hata|बंद|बन्द|क्लोज|हटा", re.I)
SAVING = re.compile(r"yaa?d|save|see?kh|remember|\bnaam|bhool|forget|याद|सेव|सीख|नाम|भूल", re.I)
TIMING = re.compile(r"\bba[ja][aej]|baad\b|later|\bafter\b|\bat \d|\bin \d|remind|yaad|minute|ghant|hour|\bkal\b|tomorrow|\broz|daily|every day|cancel|hata|subah|shaam|raat"
                    r"|बजे|बाद|याद|मिनट|घंट|कल|रोज|हटा|कैंसल|सुबह|शाम|रात|रिमाइंड", re.I)
LOCKING = re.compile(r"\block|लॉक", re.I)


KINDS = (SENSITIVE, FILES, CLOSING, LOADING)
OWN = {*FILE_STEPS, "undo_file", "copy_text", "window", "system", "save_task", "forget_task", "later", "remind", "cancel_later", "remember"}
CALM = {"volume", "mute", "unmute", "brightness", "play_pause", "next_track", "previous_track", "screenshot", "cancel_shutdown", "show_desktop"}


def _own(step, goal, job):
    """The same question for the steps P-Dive does itself."""
    do = step.do
    if do in FILE_STEPS:
        if do == "delete_file" or job and (job.runs_a_program or len(job.sources) > BIG):
            return True
        if do == "open_file" and job and all(p.is_dir() for p in job.sources):
            return False                    # only looking into a folder
        return do != "show_file" and not (OPENING if do == "open_file" else FILES).search(goal)
    if do == "undo_file":
        return not FILES.search(goal)
    if do == "copy_text":
        return not PASTING.search(goal)
    if do == "window":
        return step.text == "close" and not CLOSING.search(goal)
    if do == "system":
        return step.text in POWER or step.text == "lock" and not LOCKING.search(goal)
    if do in {"save_task", "later", "remember"} and any(kind.search(f"{step.text} {step.into}") and not kind.search(goal) for kind in KINDS):
        return True                         # work that the user did not speak of is about to be kept
    if do in {"later", "remind", "cancel_later"}:
        return not TIMING.search(goal)
    return not SAVING.search(goal)          # save_task, forget_task, remember


# "I'm not a robot" asks for a human, so P-Dive leaves it to one, whatever the answer to a question was.
HUMAN = re.compile(r"not a robot|captcha|(you are|you're) (a )?human|are you (a )?(robot|human)|cloudflare security challenge|रोबोट नहीं", re.I)


def private(title):
    return bool(PRIVATE.search(title))


def label(text):
    return bool(SENSITIVE.search(text) or MORE.search(text))


def ask(step, name="", role="", goal="", job=None):
    """Must the user agree to this step? name and role are what Windows says is there, not what the model says.
    goal: only the user's own words. job: the files a step is about."""
    if step.do in {"point", "wait", "scroll", "wait_download"}:      # these change nothing
        return False
    if step.do in OWN:
        return step.risky and step.do in {*FILE_STEPS, "system"} and step.do != "show_file" and step.text not in CALM or _own(step, goal, job)
    if step.risky or label(step.what):
        return True
    if step.do in {"switch", "open_app"}:
        from engines.apps.installed import powerful
        return step.do == "open_app" and powerful(step.text)
    if step.do == "open_url":
        from engines.apps.installed import host
        words = set(re.findall(r"[a-z0-9]+", goal.casefold()))
        place = (host(step.text) or "").split(".")
        # A page the user named, or a plain search. Another address could carry data out.
        return not (set(place[:-1]) & words or place[-2:] in (["google", "com"], ["youtube", "com"], ["wikipedia", "org"], ["bing", "com"]))
    if step.do == "type":
        return bool(SECRET.search(name) or re.search(r"\d[\d -]{10,}\d", step.text))
    if step.do == "key":
        if step.key in QUIET_KEYS:
            return False
        if step.key == "ctrl+w":
            return not CLOSING.search(goal)
        if step.key == "ctrl+s":
            return not SAVING.search(goal)
        if step.key in {"ctrl+x", "ctrl+v"}:     # ctrl+z takes both back
            return not PASTING.search(goal)
        if step.key in {"enter", "space"}:      # the keyboard's click: it depends on what has the focus
            if role == "Text field":
                return step.key == "enter" and not SEARCH.search(name)
            return not name or label(name)
        return True
    if step.do == "drag":
        return True
    if re.fullmatch(r"(cut|paste|काटें|चिपकाएँ|पेस्ट करें)\b.{0,12}", name, re.I):
        return not PASTING.search(goal)
    if re.search(r"download|डाउनलोड", name, re.I) and not LOADING.search(goal):
        return True
    return not name or label(name)
