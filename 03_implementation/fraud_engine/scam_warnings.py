"""Customer-facing scam warnings (English + Hindi), tailored to the fraud pattern the engine detected.

Generic "beware of fraud" banners are ignored. A warning that names the exact scam the customer
is in the middle of ("Police never arrest anyone on a video call") breaks the scammer's spell.
"""

# Red-flag questions shown on HOLD. Answering "yes" to any one blocks the payment.
QUESTIONS = {
    "q_call": {
        "en": "Is someone on a call or chat asking you to make this payment right now?",
        "hi": "क्या कोई इस समय कॉल या चैट पर आपसे यह भुगतान करने को कह रहा है?",
    },
    "q_authority": {
        "en": "Did someone say they are from the police, CBI, ED, customs, RBI, TRAI or your bank?",
        "hi": "क्या किसी ने खुद को पुलिस, CBI, ED, कस्टम, RBI, TRAI या बैंक अधिकारी बताया?",
    },
    "q_promise": {
        "en": "Were you promised high returns, a job, a prize, or a refund?",
        "hi": "क्या आपको ज़्यादा रिटर्न, नौकरी, इनाम या रिफ़ंड का वादा किया गया है?",
    },
    "q_app": {
        "en": "Did you install an app or share your screen because someone asked you to?",
        "hi": "क्या किसी के कहने पर आपने कोई ऐप इंस्टॉल किया या अपनी स्क्रीन शेयर की?",
    },
}

HELPLINE = {
    "en": "Report cyber fraud: call 1930 or visit cybercrime.gov.in",
    "hi": "साइबर धोखाधड़ी की शिकायत: 1930 पर कॉल करें या cybercrime.gov.in पर जाएँ",
}


def detect_pattern(f: dict) -> str:
    """Pick the single most relevant scam pattern for the customer message (priority order)."""
    if f["on_active_call"] and (f["amount_ratio"] >= 3 or f["is_new_beneficiary"]):
        return "digital_arrest"
    if f["new_device"]:
        return "account_takeover"
    if f["sender_new_benef_24h"] >= 10:
        return "fan_out"
    if (f["benef_flagged"] or f["benef_passthrough_ratio"] >= 0.8
            or (f["benef_account_age_days"] < 90 and f["benef_unique_senders_24h"] >= 5)):
        return "mule_payee"
    if f["is_new_beneficiary"] and f["amount_ratio"] >= 5:
        return "large_new_payee"
    return "generic"


def _content(pattern: str, f: dict) -> dict:
    age, senders, ratio = f["benef_account_age_days"], f["benef_unique_senders_24h"], f["amount_ratio"]
    if pattern == "digital_arrest":
        return {
            "en": {"title": "Stop. This looks like a “digital arrest” scam.",
                   "body": "Police, CBI, ED, customs or RBI never arrest anyone over a video call, and never ask you "
                           "to transfer money to “verify” or “protect” it. There is no such thing as a digital arrest.",
                   "tips": ["Hang up the call now.", "Do not share your screen or install any app.",
                            "Talk to a family member before doing anything else."]},
            "hi": {"title": "रुकिए! यह “डिजिटल अरेस्ट” स्कैम लगता है।",
                   "body": "पुलिस, CBI, ED, कस्टम या RBI कभी भी वीडियो कॉल पर किसी को गिरफ्तार नहीं करते और न ही पैसे "
                           "“वेरिफाई” या “सुरक्षित” करने के लिए ट्रांसफर करवाते हैं। “डिजिटल अरेस्ट” जैसी कोई चीज़ नहीं होती।",
                   "tips": ["कॉल तुरंत काट दें।", "अपनी स्क्रीन शेयर न करें, कोई ऐप इंस्टॉल न करें।",
                            "कुछ भी करने से पहले परिवार के किसी सदस्य से बात करें।"]},
        }
    if pattern == "account_takeover":
        return {
            "en": {"title": "This payment is coming from a phone we have never seen.",
                   "body": "If you did not just log in on a new phone, someone may have your password. Did you recently "
                           "install an app from a WhatsApp or SMS link (KYC update, card activation, traffic challan)?",
                   "tips": ["Delete any app installed from a WhatsApp/SMS link.", "Change your PIN and password.",
                            "Use “Stop all payments” in this app if you did not start this."]},
            "hi": {"title": "यह भुगतान एक ऐसे फ़ोन से हो रहा है जिसे हमने पहले कभी नहीं देखा।",
                   "body": "अगर आपने अभी किसी नए फ़ोन पर लॉग इन नहीं किया है, तो हो सकता है किसी के पास आपका पासवर्ड हो। "
                           "क्या आपने हाल ही में WhatsApp या SMS लिंक से कोई ऐप (KYC अपडेट, कार्ड एक्टिवेशन, चालान) इंस्टॉल किया है?",
                   "tips": ["WhatsApp/SMS लिंक से इंस्टॉल किया गया कोई भी ऐप हटा दें।", "अपना पिन और पासवर्ड बदलें।",
                            "अगर यह भुगतान आपने शुरू नहीं किया, तो इस ऐप में “सभी भुगतान रोकें” दबाएँ।"]},
        }
    if pattern == "fan_out":
        n = f["sender_new_benef_24h"]
        return {
            "en": {"title": "Unusual burst of payments from your account.",
                   "body": f"Your account has paid {n} new beneficiaries in the last 24 hours. "
                           "This is a common sign that an account or payment portal has been taken over.",
                   "tips": ["Check every recent payment in your statement.", "Change all portal passwords now.",
                            "Contact your relationship manager through the app."]},
            "hi": {"title": "आपके खाते से असामान्य रूप से कई भुगतान।",
                   "body": f"पिछले 24 घंटों में आपके खाते से {n} नए लाभार्थियों को भुगतान किया गया है। "
                           "यह अक्सर इस बात का संकेत होता है कि खाता या पेमेंट पोर्टल किसी और के कब्ज़े में है।",
                   "tips": ["अपने स्टेटमेंट में हाल के सभी भुगतान जाँचें।", "पोर्टल के सभी पासवर्ड तुरंत बदलें।",
                            "ऐप के ज़रिए अपने रिलेशनशिप मैनेजर से संपर्क करें।"]},
        }
    if pattern == "mule_payee":
        if f["benef_flagged"]:
            en_body = "This account is on the national list of accounts suspected in cyber fraud."
            hi_body = "यह खाता साइबर धोखाधड़ी में संदिग्ध खातों की राष्ट्रीय सूची में है।"
        else:
            en_body = (f"This account was opened only {age} days ago and has received money from {senders} "
                       f"different people today. Investment, part-time job, task and refund scams use accounts like this.")
            hi_body = (f"यह खाता सिर्फ़ {age} दिन पहले खुला है और आज इसमें {senders} अलग-अलग लोगों से पैसे आए हैं। "
                       f"निवेश, पार्ट-टाइम जॉब, टास्क और रिफ़ंड स्कैम ऐसे खातों का इस्तेमाल करते हैं।")
        return {
            "en": {"title": "The account you are paying shows signs of fraud.", "body": en_body,
                   "tips": ["Real companies do not ask you to pay a personal account for a job or returns.",
                            "Never pay to “unlock” a refund, prize or withdrawal.",
                            "If you have already paid, call 1930 immediately — fast reporting can freeze the money."]},
            "hi": {"title": "जिस खाते में आप पैसे भेज रहे हैं, उसमें धोखाधड़ी के संकेत हैं।", "body": hi_body,
                   "tips": ["असली कंपनियाँ नौकरी या रिटर्न के लिए किसी निजी खाते में पैसे नहीं मँगवातीं।",
                            "रिफ़ंड, इनाम या निकासी “अनलॉक” करने के लिए कभी पैसे न दें।",
                            "अगर आप पहले ही भुगतान कर चुके हैं, तो तुरंत 1930 पर कॉल करें — जल्दी शिकायत से पैसा रोका जा सकता है।"]},
        }
    if pattern == "large_new_payee":
        return {
            "en": {"title": "Large amount to a new payee.",
                   "body": f"This is {ratio:.0f}x your usual payment and the first time you are paying this person. "
                           "Make sure you know who they are.",
                   "tips": ["Confirm the account details with the person directly, not via a forwarded message."]},
            "hi": {"title": "नए प्राप्तकर्ता को बड़ी राशि।",
                   "body": f"यह राशि आपके सामान्य भुगतान से {ratio:.0f} गुना है और आप इस व्यक्ति को पहली बार भुगतान कर रहे हैं। "
                           "पक्का कर लें कि आप उन्हें जानते हैं।",
                   "tips": ["खाते की जानकारी सीधे उस व्यक्ति से पुष्टि करें, किसी फ़ॉरवर्ड किए गए मैसेज से नहीं।"]},
        }
    return {
        "en": {"title": "This payment looks unusual.",
               "body": "It does not match how you normally use your account. Please check before you continue.",
               "tips": ["Never share your PIN, OTP or password with anyone, including bank staff."]},
        "hi": {"title": "यह भुगतान असामान्य लग रहा है।",
               "body": "यह आपके खाते के सामान्य इस्तेमाल से मेल नहीं खाता। आगे बढ़ने से पहले जाँच लें।",
               "tips": ["अपना पिन, OTP या पासवर्ड किसी को न बताएँ, बैंक कर्मचारी को भी नहीं।"]},
    }


def build_warning(features: dict, decision: str) -> dict | None:
    """Return the warning the customer app should show, or None for ALLOW."""
    if decision == "ALLOW":
        return None
    pattern = detect_pattern(features)
    w = {"pattern": pattern, "decision": decision, "helpline": HELPLINE, **_content(pattern, features)}
    if decision == "HOLD":
        w["questions"] = [{"id": k, **v} for k, v in QUESTIONS.items()]
    return w
