"""Where to go to apply. No office address is stored or invented: each office type becomes a map search for the
user's taluka/district, or a "near me" search that uses the phone's own location when the link is opened."""
from urllib.parse import quote_plus

# key -> (map search words, English name, Marathi name, what they do in English, what they do in Marathi)
OFFICES = {
    "csc": ("Common Service Centre CSC", "Common Service Centre (CSC) / Aaple Sarkar Seva Kendra", "सामायिक सेवा केंद्र (CSC) / आपले सरकार सेवा केंद्र",
            "Fills online forms for you and prints receipts. Fee is small and fixed; never pay an agent extra.",
            "ऑनलाइन अर्ज भरून देतात आणि पावती देतात. शुल्क कमी आणि ठरलेले असते; एजंटला जास्त पैसे देऊ नका."),
    "tehsil": ("Tehsil office tahsildar", "Tehsil (Tahsildar) office", "तहसील कार्यालय",
               "Income, caste, domicile certificates and pension schemes (Sanjay Gandhi, Shravan Bal) are handled here.",
               "उत्पन्न, जात, अधिवास दाखले आणि पेन्शन योजना (संजय गांधी, श्रावणबाळ) येथे मिळतात."),
    "gram_panchayat": ("Gram Panchayat office", "Gram Panchayat office (ask the Gram Sevak)", "ग्रामपंचायत कार्यालय (ग्रामसेवकांना भेटा)",
                       "Housing lists, residence proof, birth/death records and village-level schemes.",
                       "घरकुल यादी, रहिवासी दाखला, जन्म-मृत्यू नोंद आणि गावपातळीवरील योजना."),
    "panchayat_samiti": ("Panchayat Samiti Block Development Officer", "Panchayat Samiti (BDO office)", "पंचायत समिती (गटविकास अधिकारी कार्यालय)",
                         "Block office for rural housing (PMAY-G) and rural development schemes.",
                         "ग्रामीण घरकुल (PMAY-G) आणि ग्रामविकास योजनांसाठी तालुका कार्यालय."),
    "taluka_agri": ("Taluka Krishi Adhikari agriculture office", "Taluka Agriculture Officer office", "तालुका कृषी अधिकारी कार्यालय",
                    "Farmer registration, crop insurance and farm schemes.",
                    "शेतकरी नोंदणी, पीक विमा आणि शेती योजना."),
    "bank": ("Bank branch", "Your bank branch (where your account is)", "तुमची बँक शाखा (जिथे खाते आहे)",
             "Loans, insurance and pension forms. Take your passbook and Aadhaar. The account must be linked to Aadhaar.",
             "कर्ज, विमा आणि पेन्शन अर्ज. पासबुक आणि आधार घ्या. खाते आधारशी जोडलेले असावे."),
    "post_office": ("Post office", "Post office", "टपाल कार्यालय",
                    "Sukanya Samriddhi and other savings accounts.", "सुकन्या समृद्धी आणि इतर बचत खाती."),
    "anganwadi": ("Anganwadi centre", "Anganwadi centre in your village", "तुमच्या गावातील अंगणवाडी केंद्र",
                  "Mother and child benefits; the Anganwadi Sevika can help fill forms.",
                  "माता-बालक लाभ; अंगणवाडी सेविका अर्ज भरण्यास मदत करतात."),
    "hospital": ("Ayushman Bharat empanelled hospital Arogya Mitra", "Empanelled hospital (Arogya Mitra desk)", "सूचीबद्ध रुग्णालय (आरोग्य मित्र कक्ष)",
                 "Health insurance cards are made and checked at this desk.", "आरोग्य विमा कार्ड येथे तयार आणि तपासले जाते."),
    "lpg": ("LPG gas distributor", "LPG gas distributor", "गॅस वितरक (एजन्सी)", "Gas connection KYC form.", "गॅस जोडणीचा KYC अर्ज."),
    "municipal": ("Municipal council corporation office", "Municipal council / corporation office", "नगरपरिषद / महानगरपालिका कार्यालय",
                  "Urban housing and street-vendor schemes.", "शहरी घरकुल आणि फेरीवाले योजना."),
    "dic": ("District Industries Centre", "District Industries Centre (DIC)", "जिल्हा उद्योग केंद्र",
            "Guidance and approval for new business schemes.", "नवीन उद्योग योजनांसाठी मार्गदर्शन आणि मंजुरी."),
    "social_welfare": ("Social Justice Special Assistance department office", "Social Justice / Samaj Kalyan office (district)", "समाज कल्याण कार्यालय (जिल्हा)",
                       "Scholarships, disability and pension schemes.", "शिष्यवृत्ती, दिव्यांग आणि पेन्शन योजना."),
    "bus_stand": ("MSRTC bus stand office", "MSRTC bus stand (enquiry / pass counter)", "एसटी बस स्थानक (चौकशी / पास काउंटर)",
                  "Smart card and concession enquiries.", "स्मार्ट कार्ड आणि सवलतीची चौकशी."),
    "college": ("College scholarship section", "Your college office (scholarship section)", "तुमच्या महाविद्यालयाचे कार्यालय (शिष्यवृत्ती विभाग)",
                "Verifies your application on the online portal.", "ऑनलाइन अर्जाची पडताळणी करतात."),
}

# scheme id -> office keys in the order to visit. Default is csc then tehsil.
SCHEME_OFFICES = {
    "pm-kisan": ["csc", "taluka_agri", "tehsil"], "pmfby": ["bank", "csc", "taluka_agri"], "kcc": ["bank"],
    "pm-kmy": ["csc"], "namo-shetkari": ["taluka_agri", "csc"], "ebc-shahu": ["college", "csc"], "pms-sc": ["college", "csc"],
    "pmmvy": ["anganwadi"], "ladki-bahin": ["anganwadi", "gram_panchayat", "csc"], "ssy": ["post_office", "bank"],
    "pmuy": ["lpg", "csc"], "ignoaps": ["tehsil"], "igndps": ["tehsil"], "sgnay": ["tehsil"], "rvy": ["social_welfare", "tehsil"],
    "adip": ["social_welfare"], "pmjay": ["hospital", "csc"], "mjpjay": ["hospital"], "pmjjby": ["bank"], "pmsby": ["bank"],
    "pmay-g": ["gram_panchayat", "panchayat_samiti"], "pmay-u": ["municipal", "csc"], "mudra": ["bank"],
    "pm-svanidhi": ["municipal", "csc"], "pmegp": ["dic", "bank"],
    "apy": ["bank", "post_office"], "pmjdy": ["bank"], "eshram": ["csc"], "pm-surya-ghar": ["csc"], "jsy": ["anganwadi", "hospital"],
    "standup-india": ["bank"], "pm-vishwakarma": ["csc", "gram_panchayat"], "pm-yasasvi": ["college", "csc"],
    "ramai-awas": ["gram_panchayat", "panchayat_samiti", "social_welfare"], "sbsy": ["tehsil"], "vayoshri": ["social_welfare", "tehsil"],
    "lek-ladki": ["anganwadi", "csc"], "gopinath-munde": ["taluka_agri", "csc"], "magel-tyala-shettale": ["taluka_agri", "csc"],
    "saur-pump": ["csc", "taluka_agri"], "ignwps": ["tehsil"], "msrtc-women": ["bus_stand"], "msrtc-senior": ["bus_stand"],
    "pmksy-pdmc": ["taluka_agri", "csc"],
}


def map_url(words: str, district: str | None = None, taluka: str | None = None) -> str:
    """With a taluka/district: search that place. Without: 'near me', which the phone resolves from its GPS."""
    place = " ".join(x for x in (taluka if taluka and taluka != "-" else None, district, "Maharashtra" if district else None) if x)
    q = f"{words} {place}" if place else f"{words} near me"
    return "https://www.google.com/maps/search/?api=1&query=" + quote_plus(q)


def where_to_go(scheme_id: str, district: str | None = None, taluka: str | None = None, lang: str = "en") -> list[dict]:
    mr = lang == "mr"
    out = []
    for k in SCHEME_OFFICES.get(scheme_id, ["csc", "tehsil"]):
        words, en, mr_name, what_en, what_mr = OFFICES[k]
        out.append({"key": k, "name": mr_name if mr else en, "what": what_mr if mr else what_en,
                    "map": map_url(words, district, taluka), "near_me": map_url(words)})
    return out


def apply_steps(scheme: dict, have: set[str], doc_label, lang: str = "en") -> list[str]:
    """Plain steps for an application that cannot be completed online (or needs a visit)."""
    need = [d for d in scheme["docs_required"] if d not in have]
    got = [d for d in scheme["docs_required"] if d in have]
    mr = lang == "mr"
    steps = []
    if mr:
        steps.append("सोबत घ्या: " + (", ".join(doc_label(d) for d in scheme["docs_required"]) or "कोणतेही विशेष कागदपत्र नाही") + " (मूळ आणि एक झेरॉक्स).")
        if need:
            steps.append("अजून तुमच्याकडे नसलेले: " + ", ".join(doc_label(d) for d in need) + ". आधी हे मिळवा (कागदपत्रे पानावर कसे मिळवायचे ते पहा).")
        steps.append("वर दिलेल्या कार्यालयात जा आणि योजनेचे नाव सांगा: " + scheme["name"] + ".")
        steps.append("अर्जाची पावती / पोच क्रमांक मागा आणि जपून ठेवा.")
        steps.append("अर्ज मोफत आहे. कोणी पैसे मागितले तर देऊ नका.")
    else:
        steps.append("Carry: " + (", ".join(doc_label(d) for d in scheme["docs_required"]) or "no special papers") + " (originals and one photocopy each).")
        if need:
            steps.append("You do not have yet: " + ", ".join(doc_label(d) for d in need) + ". Get these first (see 'how to get' on the Documents page).")
        steps.append("Go to an office listed above and say the scheme name: " + scheme["name"] + ".")
        steps.append("Ask for the application receipt / acknowledgement number and keep it safe.")
        steps.append("Applying is free. Do not pay anyone who asks for money.")
    if got and not need:
        steps.insert(1, ("तुमच्याकडे सर्व कागदपत्रे आहेत." if mr else "You already have all the papers."))
    return steps
