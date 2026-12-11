"""Fixed reply templates for the offline engine (en / hinglish / hi).

Operations only: no diagnosis, symptom grading or medicine names ever appear here.
Every dynamic value comes from a tool result or an approved KB chunk.
"""
from __future__ import annotations

T: dict[str, dict[str, str]] = {
    "ASK_PHONE": {
        "en": "Welcome to ArogyaCare. To pull up your record, please tell me your registered 10-digit mobile number.",
        "hinglish": "ArogyaCare mein aapka swagat hai. Aapka record dekhne ke liye apna registered 10-digit mobile number batayiye.",
        "hi": "ArogyaCare में आपका स्वागत है। आपका रिकॉर्ड देखने के लिए अपना रजिस्टर्ड 10 अंकों का मोबाइल नंबर बताइए।",
    },
    "NEW_PATIENT": {
        "en": "I don't see a record for this number, so let's register you quickly{ctx}. Please tell me the patient's full name, age, and whether it's insurance (TPA) or self-pay.",
        "hinglish": "Is number par koi record nahi mila, toh pehle jaldi se registration kar lete hain{ctx}. Kripya patient ka poora naam, umar, aur payment — insurance (TPA) ya self-pay — batayiye.",
        "hi": "इस नंबर पर कोई रिकॉर्ड नहीं मिला, तो पहले जल्दी से रजिस्ट्रेशन कर लेते हैं{ctx}। कृपया मरीज़ का पूरा नाम, उम्र, और भुगतान — बीमा (TPA) या सेल्फ़-पे — बताइए।",
    },
    "CTX_BOOKING": {
        "en": " for your {what} appointment",
        "hinglish": " — {what} appointment ke liye",
        "hi": " — {what} अपॉइंटमेंट के लिए",
    },
    "ASK_MISSING": {
        "en": "Thank you. I still need the patient's {missing}.",
        "hinglish": "Dhanyavaad. Mujhe abhi patient ka {missing} chahiye.",
        "hi": "धन्यवाद। मुझे अभी मरीज़ का {missing} चाहिए।",
    },
    "ASK_NAME_MULTIPLE": {
        "en": "More than one patient is registered on this number. Which patient is this call for? Please tell me the full name.",
        "hinglish": "Is number par ek se zyada patient registered hain. Yeh call kis patient ke liye hai? Poora naam batayiye.",
        "hi": "इस नंबर पर एक से ज़्यादा मरीज़ रजिस्टर्ड हैं। यह कॉल किस मरीज़ के लिए है? पूरा नाम बताइए।",
    },
    "REGISTERED": {
        "en": "Let me read that back: {who}. You're registered — your MRN is {mrn}.",
        "hinglish": "Main confirm kar leti hoon: {who}. Registration ho gaya — aapka MRN {mrn} hai.",
        "hi": "मैं दोहरा देती हूँ: {who}। रजिस्ट्रेशन हो गया — आपका MRN {mrn} है।",
    },
    "AGE": {"en": "{age} years", "hinglish": "{age} saal", "hi": "{age} साल"},
    "ASK_DEPARTMENT": {
        "en": "Which department or doctor would you like to see — Cardiology, General Medicine or Orthopedics?",
        "hinglish": "Aapko kis department ya doctor ko dikhana hai — Cardiology, General Medicine ya Orthopedics?",
        "hi": "आपको किस विभाग या डॉक्टर को दिखाना है — कार्डियोलॉजी, जनरल मेडिसिन या ऑर्थोपेडिक्स?",
    },
    "OFFER_SLOTS": {
        "en": "{doctor} has {slots} open {date}. Shall I book {first}?",
        "hinglish": "{doctor} ke paas {date} {slots} khali hain. Kya main {first} book kar doon?",
        "hi": "{doctor} के पास {date} {slots} खाली हैं। क्या मैं {first} बुक कर दूँ?",
    },
    "NO_SLOTS": {
        "en": "Sorry, {doctor} has no open slots that match {date}.",
        "hinglish": "Maaf kijiye, {date} {doctor} ke paas is time ke hisaab se koi slot khali nahi hai.",
        "hi": "माफ़ कीजिए, {date} {doctor} के पास इस समय के हिसाब से कोई स्लॉट खाली नहीं है।",
    },
    "OTHER_TIMES": {
        "en": "Other open times: {slots}.",
        "hinglish": "Doosre khali time: {slots}.",
        "hi": "दूसरे खाली समय: {slots}।",
    },
    "SLOT_TAKEN": {
        "en": "{time} is not available with {doctor}.",
        "hinglish": "{doctor} ke saath {time} available nahi hai.",
        "hi": "{doctor} के साथ {time} उपलब्ध नहीं है।",
    },
    "DOCTOR_DELAYED": {
        "en": "Please note: {doctor} is running about {mins} minutes late today.",
        "hinglish": "Dhyan dijiye: {doctor} aaj lagbhag {mins} minute late chal rahe hain.",
        "hi": "ध्यान दीजिए: {doctor} आज लगभग {mins} मिनट देरी से चल रहे हैं।",
    },
    "ALTERNATE": {
        "en": "If you prefer no wait, {doctor} ({dept}) has {slots} open.",
        "hinglish": "Agar aap wait nahi karna chahte, toh {doctor} ({dept}) ke paas {slots} khali hain.",
        "hi": "अगर आप इंतज़ार नहीं करना चाहते, तो {doctor} ({dept}) के पास {slots} खाली हैं।",
    },
    "BOOKED": {
        "en": "Done! Your appointment with {doctor} is booked {date} at {time}. Your OPD token is {token} — Room {room}, {floor}. I've sent the confirmation and document checklist on WhatsApp.",
        "hinglish": "Ho gaya! {doctor} ke saath {date} {time} ka appointment book ho gaya hai. Aapka OPD token {token} hai — Room {room}, {floor}. Confirmation aur documents checklist WhatsApp par bhej diya hai.",
        "hi": "हो गया! {doctor} के साथ {date} {time} का अपॉइंटमेंट बुक हो गया है। आपका OPD टोकन {token} है — रूम {room}, {floor}। कन्फ़र्मेशन और दस्तावेज़ों की सूची WhatsApp पर भेज दी है।",
    },
    "ASK_RESCHEDULE_TIME": {
        "en": "Sure. Your appointment is with {doctor} at {current}. Open times: {slots}. Which time would you like?",
        "hinglish": "Zaroor. Aapka appointment {doctor} ke saath {current} baje hai. Khali time: {slots}. Kaunsa time chahiye?",
        "hi": "ज़रूर। आपका अपॉइंटमेंट {doctor} के साथ {current} बजे है। खाली समय: {slots}। कौन सा समय चाहिए?",
    },
    "RESCHEDULED": {
        "en": "Done — your appointment with {doctor} has moved from {old} to {new} ({date}). Your OPD token stays {token}. The update is on WhatsApp.",
        "hinglish": "Ho gaya — {doctor} ke saath aapka appointment {old} se {new} shift kar diya hai ({date}). Aapka OPD token {token} hi rahega. Update WhatsApp par bhej diya hai.",
        "hi": "हो गया — {doctor} के साथ आपका अपॉइंटमेंट {old} से {new} कर दिया है ({date})। आपका OPD टोकन {token} ही रहेगा। अपडेट WhatsApp पर भेज दिया है।",
    },
    "SAME_SLOT": {
        "en": "Your appointment is already at {time}.",
        "hinglish": "Aapka appointment pehle se hi {time} par hai.",
        "hi": "आपका अपॉइंटमेंट पहले से ही {time} पर है।",
    },
    "NO_ACTIVE_APPT": {
        "en": "I don't see an upcoming appointment for you. Would you like to book one?",
        "hinglish": "Aapka koi upcoming appointment nahi dikh raha. Kya naya appointment book karna hai?",
        "hi": "आपका कोई आने वाला अपॉइंटमेंट नहीं दिख रहा। क्या नया अपॉइंटमेंट बुक करना है?",
    },
    "REPORT_READY": {
        "en": "Your {tests} report{s} {is_are} ready since {since}. You can collect it from the Lab Desk on the Ground Floor or receive it on WhatsApp.",
        "hinglish": "Aapki {tests} report {since} se ready hai. Aap Ground Floor Lab Desk se le sakte hain ya WhatsApp par mil jayegi.",
        "hi": "आपकी {tests} रिपोर्ट {since} से तैयार है। आप ग्राउंड फ़्लोर लैब डेस्क से ले सकते हैं या WhatsApp पर मिल जाएगी।",
    },
    "REPORT_PENDING": {
        "en": "Your {tests} report is still being processed.",
        "hinglish": "Aapki {tests} report abhi process ho rahi hai.",
        "hi": "आपकी {tests} रिपोर्ट अभी प्रोसेस हो रही है।",
    },
    "NO_REPORTS": {
        "en": "I don't see any lab reports on your record.",
        "hinglish": "Aapke record mein koi lab report nahi dikh rahi.",
        "hi": "आपके रिकॉर्ड में कोई लैब रिपोर्ट नहीं दिख रही।",
    },
    "BILLING": {
        "en": "Your outstanding balance is ₹{balance}{tpa}.",
        "hinglish": "Aapka baaki balance ₹{balance} hai{tpa}.",
        "hi": "आपका बकाया ₹{balance} है{tpa}।",
    },
    "BILLING_TPA": {
        "en": "; insurance (TPA) status: {status}",
        "hinglish": "; insurance (TPA) status: {status}",
        "hi": "; बीमा (TPA) स्थिति: {status}",
    },
    "QUEUE": {
        "en": "Your token {token} is with {doctor}, Room {room}, {floor}. {ahead} patient(s) ahead of you; expected start around {expected} (about {wait} min wait).",
        "hinglish": "Aapka token {token} hai, {doctor}, Room {room}, {floor}. Aapse pehle {ahead} patient hain; lagbhag {expected} tak number aayega (karib {wait} minute).",
        "hi": "आपका टोकन {token} है, {doctor}, रूम {room}, {floor}। आपसे पहले {ahead} मरीज़ हैं; लगभग {expected} तक नंबर आएगा (करीब {wait} मिनट)।",
    },
    "ARRIVED": {
        "en": "Welcome — I've marked you as arrived at the hospital.",
        "hinglish": "Swagat hai — maine aapko hospital mein pahuncha hua mark kar diya hai.",
        "hi": "स्वागत है — मैंने आपको अस्पताल में पहुँचा हुआ दर्ज कर दिया है।",
    },
    "POLICY": {
        "en": "As per hospital policy: {text}",
        "hinglish": "Hospital policy ke hisaab se: {text}",
        "hi": "अस्पताल की नीति के अनुसार: {text}",
    },
    "NO_SOURCE": {
        "en": "I don't have an approved hospital answer for that, so I won't guess. Shall I connect you to our staff?",
        "hinglish": "Iska approved hospital jawab mere paas nahi hai, isliye main andaza nahi lagaungi. Kya main aapko staff se connect kar doon?",
        "hi": "इसका स्वीकृत अस्पताल जवाब मेरे पास नहीं है, इसलिए मैं अंदाज़ा नहीं लगाऊँगी। क्या मैं आपको स्टाफ़ से जोड़ दूँ?",
    },
    "TOOL_FALLBACK": {
        "en": "I'm sorry — I can't reach the hospital system right now, so I won't guess any slot or detail. Shall I connect you to the front-desk staff, or would you like to call back in a few minutes?",
        "hinglish": "Maaf kijiye — abhi hospital system se jaankari nahi mil pa rahi hai, isliye main koi slot ya detail andaze se nahi bataungi. Kya main aapko front-desk staff se connect kar doon, ya aap thodi der baad call karenge?",
        "hi": "माफ़ कीजिए — अभी अस्पताल सिस्टम से जानकारी नहीं मिल पा रही है, इसलिए मैं कोई स्लॉट या जानकारी अंदाज़े से नहीं बताऊँगी। क्या मैं आपको फ़्रंट-डेस्क स्टाफ़ से जोड़ दूँ, या आप थोड़ी देर बाद कॉल करेंगे?",
    },
    "CANCEL_INFO": {
        "en": "You can cancel free of charge up to 2 hours before your slot using the Cancel button on your WhatsApp confirmation, or I can connect you to the front desk.",
        "hinglish": "Slot se 2 ghante pehle tak aap WhatsApp confirmation par Cancel button se free mein cancel kar sakte hain, ya main aapko front desk se connect kar sakti hoon.",
        "hi": "स्लॉट से 2 घंटे पहले तक आप WhatsApp कन्फ़र्मेशन पर Cancel बटन से मुफ़्त में रद्द कर सकते हैं, या मैं आपको फ़्रंट डेस्क से जोड़ सकती हूँ।",
    },
    "CLARIFY": {
        "en": "I can help with booking or rescheduling appointments, queue status, lab-report and billing status, and hospital directions or preparation instructions. What would you like to do?",
        "hinglish": "Main appointment book ya reschedule karne, queue status, lab report aur bill ki jaankari, aur hospital directions ya test ki tayyari mein madad kar sakti hoon. Aap kya karna chahenge?",
        "hi": "मैं अपॉइंटमेंट बुक या बदलने, कतार की स्थिति, लैब रिपोर्ट और बिल की जानकारी, और अस्पताल के रास्ते या जाँच की तैयारी में मदद कर सकती हूँ। आप क्या करना चाहेंगे?",
    },
    "GREETING": {
        "en": "Hello {name}! How can I help you today?",
        "hinglish": "Namaste {name}! Bataiye, main aapki kya madad kar sakti hoon?",
        "hi": "नमस्ते {name}! बताइए, मैं आपकी क्या मदद कर सकती हूँ?",
    },
    "DECLINED": {
        "en": "No problem. Is there anything else I can help with?",
        "hinglish": "Koi baat nahi. Kya main aur kisi cheez mein madad kar sakti hoon?",
        "hi": "कोई बात नहीं। क्या मैं और किसी चीज़ में मदद कर सकती हूँ?",
    },
    "ASK_REPEAT": {
        "en": "Sorry, I couldn't hear that clearly. Could you please say it again?",
        "hinglish": "Maaf kijiye, awaaz saaf nahi aayi. Kya aap ek baar phir bol sakte hain?",
        "hi": "माफ़ कीजिए, आवाज़ साफ़ नहीं आई। क्या आप एक बार फिर बोल सकते हैं?",
    },
    "ESCALATED_HOLD": {
        "en": "A staff member has been alerted and is joining this call now. Please stay on the line.",
        "hinglish": "Staff ko alert kar diya gaya hai aur woh abhi is call par aa rahe hain. Kripya line par bane rahiye.",
        "hi": "स्टाफ़ को सूचित कर दिया गया है और वे अभी इस कॉल पर आ रहे हैं। कृपया लाइन पर बने रहिए।",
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
