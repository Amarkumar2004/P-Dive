"""What the assistant says after trying something. code -> (English, Hindi, Hinglish)."""
LANGUAGES = ("en", "hi", "hinglish")

RESULTS = {
    "done": ("Done and checked.", "काम हो गया और जाँच भी लिया।", "Kaam ho gaya aur check bhi kar liya."),
    "responded": ("Clicked once. The window responded. Please check that this is what you wanted.",
                  "एक बार क्लिक किया। विंडो में बदलाव दिखा। कृपया देख लीजिए कि यही चाहिए था।",
                  "Ek baar click kiya. Window me badlav dikha. Please dekh lijiye ki yahi chahiye tha."),
    "unverified": ("I tried, but could not confirm the result. I will not repeat it on my own.",
                   "कोशिश की, पर नतीजा पक्का नहीं कर सका। अपने आप दोबारा नहीं करूँगा।",
                   "Koshish ki, par result confirm nahi kar saka. Apne aap dobara nahi karunga."),
    "partial": ("Stopped partway. Something may already have changed, so please check.",
                "बीच में रुक गया। कुछ बदल चुका हो सकता है, कृपया देख लीजिए।",
                "Beech me ruk gaya. Kuch badal chuka ho sakta hai, please dekh lijiye."),
    "declined": ("Okay, I did not do it.", "ठीक है, मैंने नहीं किया।", "Theek hai, maine nahi kiya."),
    "stopped": ("Stopped.", "रोक दिया।", "Rok diya."),
    "takeover": ("You used the mouse or keyboard, so I stopped.", "आपने माउस या कीबोर्ड इस्तेमाल किया, इसलिए मैं रुक गया।",
                 "Aapne mouse ya keyboard use kiya, isliye main ruk gaya."),
    "timeout": ("It took too long, so I stopped.", "बहुत समय लग गया, इसलिए रुक गया।", "Bahut time lag gaya, isliye ruk gaya."),
    "busy": ("Please let go of the mouse and keyboard for a second, then ask again.",
             "एक पल के लिए माउस और कीबोर्ड छोड़िए, फिर दोबारा कहिए।",
             "Ek pal ke liye mouse aur keyboard chhodiye, phir dobara kahiye."),
    "covered": ("Another window is covering that control.", "उस कंट्रोल के ऊपर दूसरी विंडो है।", "Us control ke upar doosri window hai."),
    "window_covered": ("I need to see this window. Move other windows, and me, off it.",
                       "यह विंडो पूरी दिखनी चाहिए। बाकी विंडो और मुझे उस पर से हटाइए।",
                       "Yeh window poori dikhni chahiye. Baaki windows aur mujhe us par se hataiye."),
    "not_foreground": ("The window did not stay in front, so I did nothing more.",
                       "विंडो सामने नहीं रही, इसलिए आगे कुछ नहीं किया।", "Window saamne nahi rahi, isliye aage kuch nahi kiya."),
    "changed": ("The control changed just before the action, so I did not touch it.",
                "ठीक पहले कंट्रोल बदल गया, इसलिए मैंने नहीं छुआ।", "Theek pehle control badal gaya, isliye maine nahi chhua."),
    "disabled": ("That control is disabled.", "वह कंट्रोल बंद (disabled) है।", "Woh control disabled hai."),
    "password": ("That is a password field. Please fill it in yourself.", "यह पासवर्ड का खाना है। कृपया खुद भरिए।",
                 "Yeh password field hai. Please khud bhariye."),
    "not_editable": ("I cannot type into that.", "उसमें लिखा नहीं जा सकता।", "Usme likha nahi ja sakta."),
    "gone": ("That window is closed or minimized.", "वह विंडो बंद या मिनिमाइज़ है।", "Woh window band ya minimize hai."),
    "window_gone": ("That window is closed or minimized.", "वह विंडो बंद या मिनिमाइज़ है।", "Woh window band ya minimize hai."),
    "window_unreadable": ("I cannot read that window. It may be running as administrator.",
                          "मैं वह विंडो पढ़ नहीं पा रहा। शायद वह एडमिन के रूप में चल रही है।",
                          "Main woh window padh nahi pa raha. Shayad woh admin ke roop me chal rahi hai."),
    "no_window": ("Open the window you want help with, then ask again.", "जिस विंडो में मदद चाहिए उसे खोलिए, फिर कहिए।",
                  "Jis window me madad chahiye use kholiye, phir kahiye."),
    "no_stop": ("The Stop key is not working, so actions are off. Close other copies of P-Dive and restart.",
                "Stop कुंजी काम नहीं कर रही, इसलिए काम बंद हैं। P-Dive की दूसरी कॉपी बंद करके फिर चलाइए।",
                "Stop key kaam nahi kar rahi, isliye actions band hain. P-Dive ki doosri copy band karke phir chalaiye."),
    "unavailable": ("Windows did not allow that or did not answer.", "Windows ने अनुमति नहीं दी या जवाब नहीं दिया।",
                    "Windows ne permission nahi di ya jawab nahi diya."),
    "outside_folder": ("I can only use plain names inside the P-Dive test folder.",
                       "मैं सिर्फ़ P-Dive के टेस्ट फ़ोल्डर के अंदर के नाम इस्तेमाल कर सकता हूँ।",
                       "Main sirf P-Dive ke test folder ke andar ke naam use kar sakta hoon."),
    "file_missing": ("That file is not in the test folder.", "वह फ़ाइल टेस्ट फ़ोल्डर में नहीं है।", "Woh file test folder me nahi hai."),
    "folder_missing": ("That folder does not exist in the test folder.", "वह फ़ोल्डर टेस्ट फ़ोल्डर में नहीं है।",
                       "Woh folder test folder me nahi hai."),
    "file_exists": ("A file with that name is already there. I did not overwrite it.",
                    "वहाँ इसी नाम की फ़ाइल पहले से है। मैंने ओवरराइट नहीं किया।",
                    "Wahan isi naam ki file pehle se hai. Maine overwrite nahi kiya."),
    "file_locked": ("Another program is using that file.", "वह फ़ाइल किसी दूसरे प्रोग्राम में खुली है।", "Woh file kisi doosre program me khuli hai."),
    "error": ("Something went wrong and I stopped.", "कुछ गड़बड़ हुई और मैं रुक गया।", "Kuch gadbad hui aur main ruk gaya."),
    "no_mic": ("I cannot open a microphone. Please type instead.", "माइक नहीं खुल रहा। कृपया लिखकर बताइए।",
               "Mic nahi khul raha. Please likhkar batayein."),
    "nothing_heard": ("I did not catch a phrase I know. Please type instead.", "कोई जाना हुआ वाक्य नहीं सुना। कृपया लिखकर बताइए।",
                      "Koi jaana hua vaakya nahi suna. Please likhkar batayein."),
    "mic_silent": ("I heard no speech from the default microphone. Speak closer to it, or check that it is the right one.",
                   "डिफ़ॉल्ट माइक से बोलने की आवाज़ नहीं आई। पास आकर बोलिए, या देखिए कि सही माइक चुना है।",
                   "Default mic se bolne ki awaaz nahi aayi. Paas aakar bolein, ya dekhein ki sahi mic chuna hai."),
    "no_recognizer": ("Windows has no speech engine I can use. Please type instead.",
                      "Windows में इस्तेमाल लायक स्पीच इंजन नहीं है। कृपया लिखकर बताइए।",
                      "Windows me use karne layak speech engine nahi hai. Please likhkar batayein."),
}
GEMINI = {
    "stuck": ("My steps change nothing in this window, so I stopped. Please show me another way.",
              "मेरे कदमों से इस विंडो में कुछ नहीं बदल रहा, इसलिए मैं रुक गया। कोई और तरीका बताइए।",
              "Mere kadmon se is window me kuch nahi badal raha, isliye main ruk gaya. Koi aur tareeka bataiye."),
    "overloaded": ("The AI service is overloaded right now. Please try again in a minute.",
                   "AI सेवा पर अभी बहुत भीड़ है। एक मिनट बाद फिर कोशिश करें।",
                   "AI service par abhi bahut bheed hai. Ek minute baad phir koshish karein."),
    "missing_key": ("No API key found. Paste one to start.", "API key नहीं मिली। शुरू करने के लिए उसे paste कीजिए।",
                    "API key nahi mili. Shuru karne ke liye use paste kijiye."),
    "auth": ("The AI service did not accept the key.", "AI सेवा ने key स्वीकार नहीं की।", "AI service ne key accept nahi ki."),
    "quota": ("The limit or credit of this key is used up. Try again later.", "इस key की limit या credit अभी पूरा हो गया। बाद में कोशिश कीजिए।",
              "Is key ki limit ya credit abhi poora ho gaya. Baad me koshish kijiye."),
    "timeout": ("The AI service took too long to answer.", "AI सेवा ने जवाब देने में बहुत देर की।", "AI service ne jawab dene me bahut der ki."),
    "network": ("I cannot reach the AI service. Check the internet.", "AI सेवा तक नहीं पहुँच पा रहा। इंटरनेट देखिए।",
                "AI service tak nahi pahunch pa raha. Internet check kijiye."),
    "bad_reply": ("The AI gave an answer I cannot use, so I stopped.", "AI का जवाब काम का नहीं था, इसलिए रुक गया।",
                  "AI ka jawab kaam ka nahi tha, isliye ruk gaya."),
    "provider": ("The AI service could not do this. Check the model and the key.", "AI सेवा यह नहीं कर सकी। model का नाम और key देखिए।",
                 "AI service yeh nahi kar saki. Model ka naam aur key check kijiye."),
    "step_limit": ("That took too many steps, so I stopped.", "बहुत ज़्यादा कदम हो गए, इसलिए रुक गया।",
                   "Bahut zyada kadam ho gaye, isliye ruk gaya."),
    "no_ears": ("This key cannot turn speech into text, so please type. Voice works with a Gemini, OpenAI, Groq or Mistral key.",
                "यह key आवाज़ को text में नहीं बदल सकती, इसलिए लिखकर बताइए। आवाज़ Gemini, OpenAI, Groq या Mistral की key से चलती है।",
                "Yeh key awaaz ko text me nahi badal sakti, isliye likhkar batayein. Awaaz Gemini, OpenAI, Groq ya Mistral ki key se chalti hai."),
}
GEMINI["empty"] = GEMINI["bad_reply"]
PAUSED = ("You are using the PC, so I am waiting.", "आप PC चला रहे हैं, इसलिए मैं रुका हूँ।", "Aap PC chala rahe hain, isliye main ruka hoon.")
PLAYING = ("It is playing.", "चल रहा है।", "Chal raha hai.")
PRESS = ("I did not hear a clear yes or no. Say only \"yes\" or \"no\", or press a button.",
         "साफ़ हाँ या नहीं सुनाई नहीं दिया। सिर्फ़ \"हाँ\" या \"नहीं\" बोलिए।",
         "Saaf haan ya nahi sunai nahi diya. Sirf \"haan\" ya \"nahi\" boliye.")
QUIET_MIC = ("I have not heard anything yet. If you are speaking, press Test microphone in the settings.",
             "अभी तक कोई आवाज़ नहीं आई। अगर आप बोल रहे हैं तो settings में Test microphone दबाइए।",
             "Abhi tak koi awaaz nahi aayi. Agar aap bol rahe hain to settings me Test microphone dabaiye.")
LIMITED = ("The AI service's per-minute limit is reached. I will try again in half a minute.",
           "AI सेवा की प्रति मिनट सीमा पूरी हो गई। आधे मिनट में फिर कोशिश करता हूँ।",
           "AI service ki per-minute limit poori ho gayi. Aadhe minute me phir koshish karta hoon.")
GO_BACK = ("You moved to another window. Shall I go back and carry on?", "आप दूसरी विंडो में गए। क्या मैं वापस जाकर जारी रखूँ?",
           "Aap doosri window me gaye. Kya main wapas jaakar jaari rakhun?")
PRIVATE = ("This looks like a private window, so I do not read it.", "यह निजी विंडो लगती है, इसलिए मैं इसे नहीं पढ़ता।",
           "Yeh private window lagti hai, isliye main ise nahi padhta.")
SEVERAL = ("Several fit. Which one?", "कई मिले। इनमें से कौन सा?", "Kai mile. Inme se kaun sa?")
UNANSWERED = ("No answer came for 5 minutes, so I did not do this.", "5 मिनट तक जवाब नहीं आया, इसलिए यह काम नहीं किया।",
              "5 minute tak jawab nahi aaya, isliye yeh kaam nahi kiya.")
MISSED = ("Its time has passed, because P-Dive was closed or busy: ", "इसका समय निकल गया, क्योंकि P-Dive बंद या किसी काम में था: ",
          "Iska samay nikal gaya, kyunki P-Dive band ya kisi kaam me tha: ")
NEEDS_AI = ("Its time has come, but the AI is switched off: ", "इसका समय हो गया, पर AI बंद है: ", "Iska samay ho gaya, par AI band hai: ")
MIC_ON = ("Mic on. Speak now...", "माइक चालू है। बोलिए...", "Mic on. Boliye...")
MIC_TEST = ("Speak normally for 5 seconds. I am checking all microphones at once...", "5 सेकंड तक सामान्य आवाज़ में बोलिए। सभी माइक एक साथ जाँच रहा हूँ...",
            "5 second tak normal awaaz me boliye. Sabhi mic ek saath jaanch raha hoon...")
MIC_CHOSEN = ("Chosen: ", "इसे चुना: ", "Ise chuna: ")
MIC_DEAD = ("No microphone picked up a voice. Check the headset's mute button, the plug and the Windows sound settings.",
            "किसी माइक में आवाज़ नहीं आई। हेडसेट का म्यूट बटन, प्लग और Windows की साउंड सेटिंग देखिए।",
            "Kisi mic me awaaz nahi aayi. Headset ka mute button, plug aur Windows ki Sound settings dekhein.")
NEXT = ("Next: ", "इसके बाद: ", "Iske baad: ")
KEYED = ("Pressed {}.", "{} दबाया।", "{} dabaya.")
OPENED = ("{} is open.", "{} खुल गया।", "{} khul gaya.")
STARTING = ("{} has been started and is still loading.", "{} शुरू कर दिया है, खुलने में थोड़ा समय लग रहा है।", "{} shuru kar diya hai, khulne me thoda time lag raha hai.")
FINISHED = ("Done.", "हो गया।", "Ho gaya.")
DOWNLOADED = ("Download finished", "डाउनलोड पूरा हुआ", "Download poora ho gaya")
DOWNLOAD_STOPPED = ("The download stopped before it was finished.", "डाउनलोड पूरा होने से पहले रुक गया।", "Download poora hone se pehle ruk gaya.")
STEPS = {
    "click": ("Click", "क्लिक", "Click"), "double_click": ("Double-click", "डबल क्लिक", "Double click"),
    "right_click": ("Right-click", "राइट क्लिक", "Right click"), "type": ("Type", "लिखना", "Likhna"), "key": ("Press", "दबाना", "Key dabana"),
    "scroll": ("Scroll", "स्क्रोल", "Scroll"), "drag": ("Drag", "खींचना", "Kheenchna"), "open_app": ("Open app", "ऐप खोलना", "App kholna"),
    "open_url": ("Open website", "वेबसाइट खोलना", "Website kholna"), "switch": ("Switch to window", "विंडो पर जाना", "Window par jaana"),
    "set": ("Set", "सेट करना", "Set karna"), "wait": ("Wait", "रुकना", "Rukna"), "point": ("Show", "दिखाना", "Dikhana"),
    "copy_file": ("Copy", "कॉपी करना", "Copy karna"), "move_file": ("Move", "ले जाना", "Move karna"),
    "rename_file": ("Rename", "नाम बदलना", "Naam badalna"), "delete_file": ("Move to Recycle Bin", "Recycle Bin में डालना", "Recycle Bin me daalna"),
    "new_folder": ("New folder", "नया फ़ोल्डर", "Naya folder"), "open_file": ("Open", "खोलना", "Kholna"),
    "show_file": ("Show in File Explorer", "File Explorer में दिखाना", "File Explorer me dikhana"), "zip_file": ("Zip", "ज़िप बनाना", "Zip banana"),
    "unzip_file": ("Unzip", "ज़िप खोलना", "Zip kholna"), "undo_file": ("Undo the last file step", "फ़ाइल का पिछला काम वापस लेना", "File ka pichhla kaam wapas lena"),
    "wait_download": ("Wait for the download", "डाउनलोड का इंतज़ार", "Download ka intezaar"), "copy_text": ("Copy", "कॉपी करना", "Copy karna"),
    "window": ("Window", "विंडो", "Window"), "system": ("PC", "PC", "PC"),
    "save_task": ("Remember task", "काम याद रखना", "Kaam yaad rakhna"), "later": ("Later", "बाद में", "Baad me"), "remind": ("Remind", "याद दिलाना", "Yaad dilana"),
    "cancel_later": ("Cancel for later", "बाद का काम हटाना", "Baad ka kaam hatana"), "remember": ("Remember", "याद रखना", "Yaad rakhna"),
    "forget_task": ("Forget task", "काम भूलना", "Kaam bhoolna"),
}
_HIDDEN = ("Windows recognised by name as banking, payment, password or private browsing are blacked out, but this is not certain. "
           "Keep private things closed.")
_TERMS = "How {who} uses this data depends on its terms. On free plans it may be used to improve its products."


def pictures(who):
    return (f"While it works, P-Dive will send {who} a picture of the window it is working in. This lets the AI understand photos, videos and "
            f"buttons without a name.\n\nPassword fields are blacked out. {_HIDDEN}\n\nTurn on?")


def voice(who):
    return f"What you say will be sent to {who} to turn it into text. The microphone opens only when you press Mic.\n\nTurn on?"


def live(who, sees=True, hears=True):
    """What the user agrees to once. who gets the data, and whether this key can watch the screen all the time or hear at all."""
    lines = [f"- your WHOLE screen is sent to {who} every second, not only one window"] if sees else []
    if hears:
        lines.append(f"- the microphone stays open, and what it hears is sent to {who}")
    lines += [f"- what you type is sent to {who}{' too' if lines else ''}, with a picture of the window being worked on" + (", also when LIVE is off" if sees or hears else ""),
              "- P-Dive works on your PC when you ask, and asks first only before risky steps (sending, deleting, paying, signing in)"]
    return (("While LIVE is on:" if sees or hears else "With this key:") + "\n\n" + "\n".join(lines) + f"\n\n{_HIDDEN}"
            + (" LIVE turns itself off after 15 minutes without speech or work." if sees or hears else "")
            + f"\n\n{_TERMS.format(who=who)}\n\nThis answer is remembered. To take it back, switch the AI off in the settings.\n\nTurn on?")


def consent(who):
    return (f"With the AI on, this is sent to {who}:\n\n- what you type, earlier tasks of this session and your instructions\n"
            "- the title of the window being worked on, which can change during a task\n- the buttons and text in it, such as subjects of emails or messages\n\n"
            f"Pictures and voice are asked about separately. {_TERMS.format(who=who)} Do not use it on banking, password or private windows.\n\nTurn on?")


FINDINGS = {
    "mic_none": ("Likely cause: Windows sees no working microphone. Check the cable or Bluetooth.",
                 "संभावित कारण: Windows को कोई चालू माइक नहीं दिख रहा। केबल या Bluetooth जाँचिए।",
                 "Sambhavit kaaran: Windows ko koi chalu mic nahi dikh raha. Cable ya Bluetooth check kijiye."),
    "mic_blocked": ("Likely cause: Windows privacy settings block apps from the microphone.",
                    "संभावित कारण: Windows की प्राइवेसी सेटिंग ऐप्स को माइक से रोक रही है।",
                    "Sambhavit kaaran: Windows ki privacy setting apps ko mic se rok rahi hai."),
    "mic_no_default": ("Likely cause: no default microphone is chosen.", "संभावित कारण: कोई डिफ़ॉल्ट माइक चुना नहीं है।",
                       "Sambhavit kaaran: koi default mic chuna nahi hai."),
    "mic_muted": ("Likely cause: the default microphone is muted.", "संभावित कारण: डिफ़ॉल्ट माइक म्यूट है।",
                  "Sambhavit kaaran: default mic mute hai."),
    "mic_level_zero": ("Likely cause: the microphone level is 0.", "संभावित कारण: माइक का लेवल 0 है।",
                       "Sambhavit kaaran: mic ka level 0 hai."),
    "mic_several": ("The default microphone looks fine, but several are connected. The wrong one may be chosen.",
                    "डिफ़ॉल्ट माइक ठीक लगता है, पर कई माइक जुड़े हैं। शायद गलत माइक चुना है।",
                    "Default mic theek lagta hai, par kai mic jude hain. Shayad galat mic chuna hai."),
    "mic_ok": ("The settings look fine. I have not recorded any sound, so the microphone itself is untested.",
               "सेटिंग ठीक लगती हैं। मैंने आवाज़ रिकॉर्ड नहीं की, इसलिए माइक खुद जाँचा नहीं गया।",
               "Settings theek lagti hain. Maine awaaz record nahi ki, isliye mic khud check nahi hua."),
}
# A suggestion goes back through the planner as if the user had typed it, after they click it.
SUGGESTIONS = {
    "unmute": ("unmute the mic", "माइक अनम्यूट करो", "mic unmute karo"),
    "sound_settings": ("open sound settings", "साउंड सेटिंग खोलो", "sound settings kholo"),
    "mic_settings": ("open microphone settings", "माइक सेटिंग खोलो", "microphone settings kholo"),
}
APPROVE = ("Approve this step?", "क्या यह काम करूँ?", "Kya yeh kaam karun?")
ENABLE = ("To let me do it, tick Actions allowed and ask again.", "मुझसे करवाने के लिए Actions allowed चुनकर दोबारा कहिए।",
          "Mujhse karwane ke liye Actions allowed tick karke dobara kahiye.")
DEFAULT_MIC = ("Default microphone", "डिफ़ॉल्ट माइक", "Default mic")


def pick(texts, language):
    return texts[LANGUAGES.index(language)]


def result(code, language):
    return pick(RESULTS.get(code, RESULTS["error"]), language)
