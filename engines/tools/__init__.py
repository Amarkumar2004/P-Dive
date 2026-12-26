"""Registry of actions a plan may propose. Descriptions only. engines/orchestrator/executor.py runs them."""
from dataclasses import dataclass

from core.contracts import Intent, Risk, Step


@dataclass(frozen=True)
class Tool:
    name: str
    args: tuple[str, ...]       # what a provider supplies: only ever a target ref
    risk: Risk
    needs_approval: bool
    # language -> (explanation, precondition, expected outcome, recovery)
    text: dict
    bound: tuple[str, ...] = ()  # copied from the user's goal, never from a provider


def _read(name, args, **text):
    return Tool(name, args, Risk.READ, False, text)


def _change(name, args, bound, **text):
    return Tool(name, args, Risk.CHANGE, True, text, bound)


REGISTRY = {tool.name: tool for tool in (
    _read("identify_target", ("target",),
        en=("Point out this item on the screen", "The item is still in the same place",
            "You can see which item was meant", "Look at the screen again and ask you"),
        hi=("स्क्रीन पर यह चीज़ दिखाना", "वह चीज़ अभी भी उसी जगह पर हो",
            "आपको दिख जाए कि किस चीज़ की बात है", "स्क्रीन दोबारा देखकर आपसे पूछना"),
        hinglish=("Screen par yeh cheez dikhana", "Woh cheez abhi bhi usi jagah par ho",
                  "Aapko dikh jaye ki kis cheez ki baat hai", "Screen dobara dekhkar aapse poochna")),
    _read("list_input_devices", (),
        en=("List the microphones Windows can see", "Read access to the audio device list",
            "The expected microphone is listed, or is missing", "Ask you to check the cable or Bluetooth"),
        hi=("Windows को दिख रहे माइक की सूची पढ़ना", "ऑडियो डिवाइस की सूची पढ़ी जा सके",
            "पता चले कि सही माइक सूची में है या नहीं", "आपसे केबल या Bluetooth जाँचने को कहना"),
        hinglish=("Windows ko dikh rahe mic ki list padhna", "Audio device list padhi ja sake",
                  "Pata chale ki sahi mic list me hai ya nahi", "Aapse cable ya Bluetooth check karne ko kehna")),
    _read("read_default_input", (),
        en=("Check which microphone is the default and whether it is muted", "At least one microphone is listed",
            "Shows if the wrong microphone is chosen or it is muted", "Ask which microphone you use"),
        hi=("देखना कि डिफ़ॉल्ट माइक कौन सा है और क्या वह म्यूट है", "सूची में कम से कम एक माइक हो",
            "पता चले कि गलत माइक चुना है या वह म्यूट है", "आपसे पूछना कि आप कौन सा माइक इस्तेमाल करते हैं"),
        hinglish=("Dekhna ki default mic kaun sa hai aur kya woh mute hai", "List me kam se kam ek mic ho",
                  "Pata chale ki galat mic chuna hai ya woh mute hai", "Aapse poochna ki aap kaun sa mic use karte hain")),
    _read("read_mic_privacy", (),
        en=("Read the Windows microphone privacy setting", "The setting can be read without admin rights",
            "Shows if Windows is blocking apps from the microphone", "Show you where the setting is"),
        hi=("Windows की माइक प्राइवेसी सेटिंग पढ़ना", "सेटिंग बिना एडमिन अधिकार के पढ़ी जा सके",
            "पता चले कि Windows ऐप्स को माइक से रोक रहा है या नहीं", "आपको दिखाना कि सेटिंग कहाँ है"),
        hinglish=("Windows ki mic privacy setting padhna", "Setting bina admin rights ke padhi ja sake",
                  "Pata chale ki Windows apps ko mic se rok raha hai ya nahi", "Aapko dikhana ki setting kahan hai")),
    Tool("activate_target", ("target",), Risk.CHANGE, True, dict(
        en=("Click this control once", "You approve, and the control is unchanged just before the click",
            "The control responds once", "Stop, look again and ask you. No repeated clicks"),
        hi=("इस कंट्रोल पर एक बार क्लिक करना", "आप अनुमति दें और क्लिक से ठीक पहले कंट्रोल बदला न हो",
            "कंट्रोल एक बार प्रतिक्रिया दे", "रुकना, दोबारा देखना और आपसे पूछना। बार-बार क्लिक नहीं"),
        hinglish=("Is control par ek baar click karna", "Aap permission dein aur click se theek pehle control badla na ho",
                  "Control ek baar respond kare", "Rukna, dobara dekhna aur aapse poochna. Baar-baar click nahi"))),
    _change("type_text", ("target",), ("text",),
        en=("Type this text into the field", "You approve, and the field stays in front",
            "The field contains exactly this text", "Stop typing and tell you what was left"),
        hi=("इस खाने में यह टेक्स्ट लिखना", "आप अनुमति दें और वह खाना सामने रहे",
            "खाने में ठीक यही टेक्स्ट हो", "लिखना रोककर आपको बताना"),
        hinglish=("Is field me yeh text likhna", "Aap permission dein aur field saamne rahe",
                  "Field me theek yahi text ho", "Likhna rokkar aapko batana")),
    _change("move_file", (), ("file", "folder"),
        en=("Move this file inside the P-Dive test folder", "The file and folder exist and nothing gets overwritten",
            "The file is in the new folder with the same content", "Leave the file where it is"),
        hi=("P-Dive के टेस्ट फ़ोल्डर में यह फ़ाइल ले जाना", "फ़ाइल और फ़ोल्डर मौजूद हों और कुछ ओवरराइट न हो",
            "फ़ाइल नए फ़ोल्डर में उसी सामग्री के साथ हो", "फ़ाइल को वहीं छोड़ना"),
        hinglish=("P-Dive ke test folder me yeh file le jana", "File aur folder maujood hon aur kuch overwrite na ho",
                  "File naye folder me usi content ke saath ho", "File ko wahin chhodna")),
    _change("open_app", (), ("app",),
        en=("Open this app or settings page", "It is on P-Dive's short list", "A new window appears", "Tell you it did not open"),
        hi=("यह ऐप या सेटिंग खोलना", "वह P-Dive की छोटी सूची में हो", "नई विंडो दिखे", "आपको बताना कि नहीं खुला"),
        hinglish=("Yeh app ya setting kholna", "Woh P-Dive ki chhoti list me ho", "Nayi window dikhe",
                  "Aapko batana ki nahi khula")),
    _change("open_page", (), ("file",),
        en=("Open this page from the P-Dive test folder in your browser", "It is an HTML file in that folder",
            "A browser window shows it", "Tell you it did not open"),
        hi=("P-Dive के टेस्ट फ़ोल्डर का यह पेज ब्राउज़र में खोलना", "वह उसी फ़ोल्डर की HTML फ़ाइल हो",
            "ब्राउज़र में पेज दिखे", "आपको बताना कि नहीं खुला"),
        hinglish=("P-Dive ke test folder ka yeh page browser me kholna", "Woh usi folder ki HTML file ho",
                  "Browser me page dikhe", "Aapko batana ki nahi khula")),
    _change("unmute_microphone", (), (),
        en=("Unmute the default microphone", "You approve", "Windows reports it as not muted", "Open Sound settings with you"),
        hi=("डिफ़ॉल्ट माइक को अनम्यूट करना", "आप अनुमति दें", "Windows बताए कि वह म्यूट नहीं है", "आपके साथ साउंड सेटिंग खोलना"),
        hinglish=("Default mic ko unmute karna", "Aap permission dein", "Windows bataye ki woh mute nahi hai",
                  "Aapke saath Sound settings kholna")),
)}

# A provider cannot widen a goal, for example by clicking when asked only to look.
ALLOWED = {
    Intent.LOCATE: frozenset({"identify_target"}),
    Intent.ACTIVATE: frozenset({"identify_target", "activate_target"}),
    Intent.DIAGNOSE_MIC: frozenset({"list_input_devices", "read_default_input", "read_mic_privacy"}),
    Intent.TYPE: frozenset({"type_text"}),
    Intent.MOVE_FILE: frozenset({"move_file"}),
    Intent.OPEN_APP: frozenset({"open_app"}),
    Intent.OPEN_PAGE: frozenset({"open_page"}),
    Intent.UNMUTE_MIC: frozenset({"unmute_microphone"}),
}


def make_step(name, args, language, risk=None):
    tool = REGISTRY[name]
    explanation, precondition, expected, recovery = tool.text[language]
    return Step(name, tuple(sorted(args.items())), explanation, precondition, expected, recovery,
                risk or tool.risk, tool.needs_approval)
