"""Fixed reply templates for the offline engine (en / hinglish / hi).

Operations only: no diagnosis, symptom grading or medicine names ever appear here.
Every dynamic value comes from a tool result or an approved KB chunk.
"""
from __future__ import annotations

T: dict[str, dict[str, str]] = {
    "ASK_PHONE": {
        "en": "Hi there, welcome to ArogyaCare! Could you share your registered 10-digit mobile number so I can pull up your record?",
        "hinglish": "Namaste ji, ArogyaCare mein aapka swagat hai! Record check karne ke liye apna registered 10-digit mobile number bata dijiye?",
        "hi": "नमस्ते जी, ArogyaCare में आपका स्वागत है! आपका रिकॉर्ड देखने के लिए अपना रजिस्टर्ड 10 अंकों का मोबाइल नंबर बता दीजिए?",
    },
    "NEW_PATIENT": {
        "en": "Sure thing, I'd be happy to help{ctx}! Looks like your number is new to us — could you share the patient's full name, age, and whether it's insurance (TPA) or self-pay?",
        "hinglish": "Ji bilkul, main abhi help kar deti hoon{ctx}! Bas aapka number naya lag raha hai — apna poora naam, umar, aur bata dijiye ki insurance (TPA) hai ya self-pay?",
        "hi": "जी बिल्कुल, मैं अभी मदद कर देती हूँ{ctx}! आपका नंबर हमारे सिस्टम में नया लग रहा है — कृपया मरीज़ का पूरा नाम, उम्र, और बताइए कि बीमा (TPA) है या सेल्फ़-पे?",
    },
    "CTX_BOOKING": {
        "en": " for your {what} appointment",
        "hinglish": " — {what} appointment ke liye",
        "hi": " — {what} अपॉइंटमेंट के लिए",
    },
    "ASK_MISSING": {
        "en": "Thanks for that! I just need the patient's {missing} to finish registering.",
        "hinglish": "Shukriya ji! Bas registration poora karne ke liye patient ka {missing} aur bata dijiye.",
        "hi": "धन्यवाद जी! बस रजिस्ट्रेशन पूरा करने के लिए मरीज़ का {missing} और बता दीजिए।",
    },
    "ASK_NAME_MULTIPLE": {
        "en": "I see more than one patient on this number — could you tell me the full name of who this call is for?",
        "hinglish": "Is number par ek se zyada log registered hain — yeh call kis patient ke liye hai, unka poora naam bata dijiye?",
        "hi": "इस नंबर पर एक से ज़्यादा मरीज़ रजिस्टर्ड हैं — यह कॉल किस मरीज़ के लिए है, कृपया उनका पूरा नाम बता दीजिए?",
    },
    "REGISTERED": {
        "en": "Got it — let me just confirm: {who}. You're all registered, and your MRN is {mrn}.",
        "hinglish": "Thank you ji! Ek baar confirm kar leti hoon — {who}. Aapka registration done hai, MRN {mrn} note kar lijiye.",
        "hi": "धन्यवाद जी! एक बार कन्फ़र्म कर लेती हूँ — {who}। आपका रजिस्ट्रेशन हो गया है, MRN {mrn} है।",
    },
    "AGE": {"en": "{age} years", "hinglish": "{age} saal", "hi": "{age} साल"},
    "ASK_DEPARTMENT": {
        "en": "Of course — which department or doctor would you like to see: Cardiology, General Medicine or Orthopedics?",
        "hinglish": "Ji zaroor — kis department ya doctor ko dikhana hai: Cardiology, General Medicine ya Orthopedics?",
        "hi": "जी ज़रूर — आपको किस विभाग या डॉक्टर को दिखाना है: कार्डियोलॉजी, जनरल मेडिसिन या ऑर्थोपेडिक्स?",
    },
    "OFFER_SLOTS": {
        "en": "{doctor} has {slots} open {date}. Should I go ahead and book {first} for you?",
        "hinglish": "{doctor} ke paas {date} {slots} khali hain. Kya main {first} book kar doon?",
        "hi": "{doctor} के पास {date} {slots} खाली हैं। क्या मैं {first} बुक कर दूँ?",
    },
    "NO_SLOTS": {
        "en": "Ah, sorry — {doctor} doesn't have any open slots matching {date}.",
        "hinglish": "Oh, sorry ji — {date} {doctor} ke paas is time ke hisaab se koi slot khali nahi hai.",
        "hi": "माफ़ कीजिए जी — {date} {doctor} के पास इस समय कोई स्लॉट खाली नहीं है।",
    },
    "OTHER_TIMES": {
        "en": "Other open times I see are {slots}.",
        "hinglish": "Doosre khali time yeh hain: {slots}.",
        "hi": "दूसरे खाली समय ये हैं: {slots}।",
    },
    "SLOT_TAKEN": {
        "en": "Oh, {time} isn't available with {doctor} anymore.",
        "hinglish": "Achha, {doctor} ke saath {time} ab available nahi hai.",
        "hi": "अच्छा, {doctor} के साथ {time} अभी उपलब्ध नहीं है।",
    },
    "DOCTOR_DELAYED": {
        "en": "Just a heads-up: {doctor} is running about {mins} minutes late today.",
        "hinglish": "Ek chhota update — {doctor} aaj lagbhag {mins} minute late chal rahe hain.",
        "hi": "एक छोटा अपडेट — {doctor} आज लगभग {mins} मिनट देरी से चल रहे हैं।",
    },
    "ALTERNATE": {
        "en": "If you'd rather not wait, {doctor} ({dept}) is free at {slots}.",
        "hinglish": "Agar aap wait nahi karna chahte, toh {doctor} ({dept}) ke paas {slots} khali hain.",
        "hi": "अगर आप इंतज़ार नहीं करना चाहते, तो {doctor} ({dept}) के पास {slots} खाली हैं।",
    },
    "BOOKED": {
        "en": "All done! You're booked with {doctor} {date} at {time}. Your OPD token is {token} at Room {room}, {floor} — I've sent the confirmation and checklist on WhatsApp.",
        "hinglish": "Done ji! {doctor} ke saath {date} {time} ka appointment book ho gaya. Aapka OPD token {token} hai — Room {room}, {floor}. Confirmation aur checklist WhatsApp par bhej di hai.",
        "hi": "हो गया जी! {doctor} के साथ {date} {time} का अपॉइंटमेंट बुक हो गया है। आपका OPD टोकन {token} है — रूम {room}, {floor}। कन्फ़र्मेशन और दस्तावेज़ों की सूची WhatsApp पर भेज दी है।",
    },
    "ASK_RESCHEDULE_TIME": {
        "en": "Sure, I can help move that! You're currently with {doctor} at {current}, and I have {slots} open — which works best?",
        "hinglish": "Ji bilkul! Aapka appointment {doctor} ke saath {current} baje hai, aur abhi {slots} khali hain — Kaunsa time rakh doon?",
        "hi": "जी बिल्कुल! आपका अपॉइंटमेंट {doctor} के साथ {current} बजे है, और अभी {slots} खाली हैं — कौन सा समय रख दूँ?",
    },
    "RESCHEDULED": {
        "en": "All set — I've moved your appointment with {doctor} from {old} to {new} ({date}). Your OPD token stays {token}, and the update is on WhatsApp.",
        "hinglish": "Ho gaya ji — {doctor} ke saath aapka appointment {old} se {new} shift kar diya hai ({date}). Aapka OPD token {token} hi rahega, aur update WhatsApp par bhej diya hai.",
        "hi": "हो गया जी — {doctor} के साथ आपका अपॉइंटमेंट {old} से {new} कर दिया है ({date})। आपका OPD टोकन {token} ही रहेगा, अपडेट WhatsApp पर भेज दिया है।",
    },
    "SAME_SLOT": {
        "en": "You're actually already booked for {time}!",
        "hinglish": "Aapka appointment toh pehle se hi {time} par hai ji.",
        "hi": "आपका अपॉइंटमेंट तो पहले से ही {time} पर है जी।",
    },
    "NO_ACTIVE_APPT": {
        "en": "I don't see an upcoming appointment on your record right now. Would you like me to book a fresh one?",
        "hinglish": "Aapka abhi koi upcoming appointment nahi dikh raha hai. Kya main naya appointment book kar doon?",
        "hi": "आपका अभी कोई आने वाला अपॉइंटमेंट नहीं दिख रहा है। क्या मैं नया अपॉइंटमेंट बुक कर दूँ?",
    },
    "REPORT_READY": {
        "en": "Good news — your {tests} report{s} {is_are} ready since {since}! You can pick it up from the Lab Desk on the Ground Floor or get it on WhatsApp.",
        "hinglish": "Good news ji — aapki {tests} report {since} se ready hai! Aap Ground Floor Lab Desk se le sakte hain ya WhatsApp par bhi mil jayegi.",
        "hi": "अच्छी खबर जी — आपकी {tests} रिपोर्ट {since} से तैयार है! आप ग्राउंड फ़्लोर लैब डेस्क से ले सकते हैं या WhatsApp पर भी मिल जाएगी।",
    },
    "REPORT_PENDING": {
        "en": "Your {tests} report is still being processed — it's not quite ready yet.",
        "hinglish": "Aapki {tests} report abhi process ho rahi hai, thoda time aur lagega.",
        "hi": "आपकी {tests} रिपोर्ट अभी प्रोसेस हो रही है, थोड़ा समय और लगेगा।",
    },
    "NO_REPORTS": {
        "en": "I don't see any lab reports on your record at the moment.",
        "hinglish": "Abhi aapke record mein koi lab report nahi dikh rahi hai.",
        "hi": "अभी आपके रिकॉर्ड में कोई लैब रिपोर्ट नहीं दिख रही है।",
    },
    "BILLING": {
        "en": "Your current outstanding balance is ₹{balance}{tpa}.",
        "hinglish": "Aapka abhi baaki balance ₹{balance} hai{tpa}.",
        "hi": "आपका अभी बकाया ₹{balance} है{tpa}।",
    },
    "BILLING_TPA": {
        "en": "; insurance (TPA) status: {status}",
        "hinglish": "; insurance (TPA) status: {status}",
        "hi": "; बीमा (TPA) स्थिति: {status}",
    },
    "QUEUE": {
        "en": "Your token {token} is with {doctor} in Room {room}, {floor}. There are {ahead} patient(s) ahead of you, so your turn should be around {expected} (about a {wait} min wait).",
        "hinglish": "Aapka token {token} hai, {doctor} ke saath Room {room}, {floor} mein. Aapse pehle {ahead} patient hain, toh lagbhag {expected} tak number aayega — karib {wait} minute ka wait hai.",
        "hi": "आपका टोकन {token} है, {doctor} के साथ रूम {room}, {floor} में। आपसे पहले {ahead} मरीज़ हैं, तो लगभग {expected} तक नंबर आएगा — करीब {wait} मिनट का इंतज़ार है।",
    },
    "ARRIVED": {
        "en": "Welcome in! I've marked you as arrived at the desk.",
        "hinglish": "Swagat hai ji — maine aapko hospital mein arrived mark kar diya hai.",
        "hi": "स्वागत है जी — मैंने आपको अस्पताल में पहुँचा हुआ दर्ज कर दिया है।",
    },
    "POLICY": {
        "en": "As per hospital policy: {text}",
        "hinglish": "Hospital policy ke hisaab se: {text}",
        "hi": "अस्पताल की नीति के अनुसार: {text}",
    },
    "NO_SOURCE": {
        "en": "I don't have an approved hospital answer for that, so I wouldn't want to guess. Shall I connect you to our staff?",
        "hinglish": "Iska approved hospital jawab mere paas nahi hai, isliye main andaza nahi lagaungi. Kya main aapko staff se connect kar doon?",
        "hi": "इसका स्वीकृत अस्पताल जवाब मेरे पास नहीं है, इसलिए मैं अंदाज़ा नहीं लगाऊँगी। क्या मैं आपको स्टाफ़ से जोड़ दूँ?",
    },
    "TOOL_FALLBACK": {
        "en": "I'm really sorry — our hospital system isn't responding right now, so I won't guess any slot or detail. Should I connect you to the front-desk staff, or would you prefer calling back in a few minutes?",
        "hinglish": "Maaf kijiye ji — abhi hospital system respond nahi kar raha hai, isliye main koi slot ya detail andaze se nahi bataungi. Kya main aapko front-desk staff se connect kar doon, ya aap thodi der baad call karenge?",
        "hi": "माफ़ कीजिए जी — अभी अस्पताल सिस्टम से जानकारी नहीं मिल पा रही है, इसलिए मैं कोई स्लॉट या जानकारी अंदाज़े से नहीं बताऊँगी। क्या मैं आपको फ़्रंट-डेस्क स्टाफ़ से जोड़ दूँ, या आप थोड़ी देर बाद कॉल करेंगे?",
    },
    "CANCELLED": {
        "en": "Done — I've cancelled your appointment with {doctor} ({date} at {time}, token {token}) and sent the confirmation on WhatsApp.",
        "hinglish": "Ho gaya ji — {doctor} ke saath aapka {date} {time} ka appointment (token {token}) cancel kar diya hai. Confirmation WhatsApp par bhej diya hai.",
        "hi": "हो गया जी — {doctor} के साथ आपका {date} {time} का अपॉइंटमेंट (टोकन {token}) रद्द कर दिया गया है। कन्फ़र्मेशन WhatsApp पर भेज दिया गया है।",
    },
    "CANCEL_INFO": {
        "en": "You can cancel free of charge up to 2 hours before your slot right here with me or on WhatsApp, or I can put you through to the front desk.",
        "hinglish": "Slot se 2 ghante pehle tak aap yahin call par ya WhatsApp se free mein cancel kar sakte hain, ya main aapko front desk se connect kar sakti hoon.",
        "hi": "स्लॉट से 2 घंटे पहले तक आप यहीं कॉल पर या WhatsApp से मुफ़्त में रद्द कर सकते हैं, या मैं आपको फ़्रंट डेस्क से जोड़ सकती हूँ।",
    },
    "CLARIFY": {
        "en": "I'd be happy to help with booking or rescheduling appointments, queue status, lab reports, billing, or hospital directions. What can I do for you today?",
        "hinglish": "Main appointment book ya reschedule karne, queue status, lab report aur bill ki jaankari, ya directions aur test prep mein help kar sakti hoon. Bataiye, kya karoon aapke liye?",
        "hi": "मैं अपॉइंटमेंट बुक या बदलने, कतार की स्थिति, लैब रिपोर्ट और बिल की जानकारी, या अस्पताल के रास्ते और जाँच की तैयारी में मदद कर सकती हूँ। बताइए, क्या मदद करूँ?",
    },
    "GREETING": {
        "en": "Hi {name}! How can I help you today?",
        "hinglish": "Namaste {name}! Bataiye, kaise madad kar sakti hoon aapki?",
        "hi": "नमस्ते {name}! बताइए, मैं आपकी क्या मदद कर सकती हूँ?",
    },
    "DECLINED": {
        "en": "No problem at all! Is there anything else I can help with?",
        "hinglish": "Koi baat nahi ji! Kya main aur kisi cheez mein help kar sakti hoon?",
        "hi": "कोई बात नहीं जी! क्या मैं और किसी चीज़ में मदद कर सकती हूँ?",
    },
    "ASK_REPEAT": {
        "en": "Sorry, I couldn't hear that clearly — could you say that one more time?",
        "hinglish": "Sorry ji, awaaz saaf nahi aayi — kya aap ek baar phir bol denge?",
        "hi": "माफ़ कीजिए जी, आवाज़ साफ़ नहीं आई — क्या आप एक बार फिर बोल देंगे?",
    },
    "ESCALATED_HOLD": {
        "en": "I've alerted our staff and they're joining this call right now — please stay on the line.",
        "hinglish": "Maine staff ko alert kar diya hai aur woh abhi is call par aa rahe hain — kripya line par bane rahiye.",
        "hi": "मैंने स्टाफ़ को सूचित कर दिया है और वे अभी इस कॉल पर आ रहे हैं — कृपया लाइन पर बने रहिए।",
    },
    "ASK_PHI_VERIFY": {
        "en": "Just for privacy on a shared number, could you confirm the patient's name or age before I share billing or lab report details?",
        "hinglish": "Shared number par privacy ke liye, bill ya lab report batane se pehle bas patient ka naam ya umar confirm kar dijiye?",
        "hi": "शेयर्ड फ़ोन पर गोपनीयता के लिए, बिल या लैब रिपोर्ट बताने से पहले कृपया मरीज़ का नाम या उम्र कन्फ़र्म कर दीजिए?",
    },
    "PHI_MISMATCH": {
        "en": "Hmm, that doesn't match the patient on this number, so for privacy I can't share billing or lab report details. I can connect you to the front desk if you'd like.",
        "hinglish": "Hmm, yeh detail is number par registered patient se match nahi kar rahi, isliye privacy ke liye main bill ya lab report share nahi kar sakti. Chahein toh main aapko front desk se connect kar doon?",
        "hi": "यह जानकारी इस नंबर पर रजिस्टर्ड मरीज़ से मेल नहीं खाती, इसलिए गोपनीयता के लिए मैं बिल या लैब रिपोर्ट साझा नहीं कर सकती। चाहें तो मैं आपको फ़्रंट डेस्क से जोड़ दूँ?",
    },
}

MISSING_LABELS = {
    "name": {"en": "full name", "hinglish": "poora naam", "hi": "पूरा नाम"},
    "age": {"en": "age", "hinglish": "umar", "hi": "उम्र"},
}
JOIN = {"en": " and ", "hinglish": " aur ", "hi": " और "}
TOMORROW = {"en": "tomorrow", "hinglish": "kal", "hi": "कल"}


def say(key: str, lang: str, **kw) -> str:
    entry = T[key]
    return (entry.get(lang) or entry["en"]).format(**kw)


def join_list(items: list[str], lang: str) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + JOIN.get(lang, " and ") + items[-1]
