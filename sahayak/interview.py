"""Interview planner and answer parsing (English, Hindi, Marathi).

The planner only asks about a field if some verified scheme is still undecided and needs that field, so every
question can change at least one eligibility result. Parsing is deterministic; the LLM may also pass a clean value.
"""
import re
from datetime import date

from . import config, matcher
from .rules import age_on

DEV = str.maketrans("०१२३४५६७८९", "0123456789")
YES = {"yes", "y", "yeah", "yep", "true", "haan", "han", "ha", "ho", "hoy", "हाँ", "हां", "हो", "होय", "आहे", "जी", "ji", "1"}
NO = {"no", "n", "nope", "false", "nahi", "nahin", "na", "नहीं", "नही", "नाही", "नको", "0"}

STATES = ["Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana",
          "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya",
          "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura",
          "Uttar Pradesh", "Uttarakhand", "West Bengal", "Delhi", "Jammu and Kashmir", "Ladakh", "Puducherry", "Chandigarh"]
STATE_ALIASES = {"महाराष्ट्र": "Maharashtra", "गुजरात": "Gujarat", "कर्नाटक": "Karnataka", "उत्तर प्रदेश": "Uttar Pradesh",
                 "मध्य प्रदेश": "Madhya Pradesh", "राजस्थान": "Rajasthan", "बिहार": "Bihar", "दिल्ली": "Delhi", "गोवा": "Goa"}
MH_DISTRICTS = ["Ahilyanagar", "Ahmednagar", "Akola", "Amravati", "Beed", "Bhandara", "Buldhana", "Chandrapur",
                "Chhatrapati Sambhajinagar", "Aurangabad", "Dharashiv", "Osmanabad", "Dhule", "Gadchiroli", "Gondia", "Hingoli",
                "Jalgaon", "Jalna", "Kolhapur", "Latur", "Mumbai City", "Mumbai Suburban", "Mumbai", "Nagpur", "Nanded", "Nandurbar",
                "Nashik", "Palghar", "Parbhani", "Pune", "Raigad", "Ratnagiri", "Sangli", "Satara", "Sindhudurg", "Solapur",
                "Thane", "Wardha", "Washim", "Yavatmal"]
DISTRICT_ALIASES = {"पुणे": "Pune", "मुंबई": "Mumbai", "नागपूर": "Nagpur", "नाशिक": "Nashik", "ठाणे": "Thane", "सातारा": "Satara",
                    "सोलापूर": "Solapur", "कोल्हापूर": "Kolhapur", "नागपुर": "Nagpur", "नासिक": "Nashik"}


def _opts(**kw):
    return kw


# field -> spec. type: choice|bool|int|float|date|amount|text. q: question per language. options: value -> synonyms.
FIELDS = {
    "state": {"type": "state", "q": {
        "en": "Which state do you live in?", "hi": "आप किस राज्य में रहते हैं?", "mr": "तुम्ही कोणत्या राज्यात राहता?"}},
    "district": {"type": "text", "q": {
        "en": "Which district do you live in?", "hi": "आप किस ज़िले में रहते हैं?", "mr": "तुम्ही कोणत्या जिल्ह्यात राहता?"}},
    "taluka": {"type": "text", "q": {
        "en": "Which taluka (tehsil) is your village in? Say 'skip' if you are not sure.", "hi": "आपका गाँव किस तालुका (तहसील) में है? पता न हो तो 'skip' कहें।",
        "mr": "तुमचे गाव कोणत्या तालुक्यात आहे? माहीत नसल्यास 'skip' म्हणा."}},
    "residence": {"type": "choice", "q": {
        "en": "Do you live in a village (rural) or a town/city (urban)?", "hi": "आप गाँव (ग्रामीण) में रहते हैं या शहर (शहरी) में?",
        "mr": "तुम्ही गावात (ग्रामीण) राहता की शहरात (शहरी)?"},
        "options": {"rural": ["rural", "village", "gaon", "gaav", "गाँव", "गांव", "ग्रामीण", "गाव"],
                    "urban": ["urban", "city", "town", "shahar", "शहर", "शहरी"]}},
    "dob": {"type": "date", "q": {
        "en": "What is your date of birth? (DD/MM/YYYY). If you don't know it exactly, tell me your age.",
        "hi": "आपकी जन्म तिथि क्या है? (DD/MM/YYYY). ठीक से नहीं पता तो अपनी उम्र बताइए।",
        "mr": "तुमची जन्मतारीख काय आहे? (DD/MM/YYYY). नक्की माहीत नसेल तर वय सांगा."}},
    "gender": {"type": "choice", "q": {
        "en": "Are you male, female or other?", "hi": "आप पुरुष हैं, महिला हैं या अन्य?", "mr": "तुम्ही पुरुष आहात, महिला आहात की इतर?"},
        "options": {"male": ["male", "man", "purush", "पुरुष", "पुरुष"], "female": ["female", "woman", "mahila", "महिला", "स्त्री", "मुलगी"],
                    "other": ["other", "अन्य", "इतर"]}},
    "occupation": {"type": "choice", "q": {
        "en": "What is your main work? (farmer, student, street vendor, self-employed / small business, private job, government job, daily-wage / unorganised worker, homemaker, retired, unemployed)",
        "hi": "आपका मुख्य काम क्या है? (किसान, छात्र, रेहड़ी-पटरी वाला, स्वरोज़गार/छोटा व्यापार, निजी नौकरी, सरकारी नौकरी, दिहाड़ी/असंगठित मज़दूर, गृहिणी, सेवानिवृत्त, बेरोज़गार)",
        "mr": "तुमचे मुख्य काम काय आहे? (शेतकरी, विद्यार्थी, फेरीवाला, स्वयंरोजगार/लहान व्यवसाय, खाजगी नोकरी, सरकारी नोकरी, रोजंदारी/असंघटित कामगार, गृहिणी, निवृत्त, बेरोजगार)"},
        "options": {"farmer": ["farmer", "farming", "kisan", "shetkari", "cultivator", "किसान", "शेतकरी", "खेती", "शेती"],
                    "student": ["student", "studying", "chhatra", "छात्र", "विद्यार्थी", "विद्यार्थिनी"],
                    "street_vendor": ["street vendor", "vendor", "hawker", "rehdi", "pherivala", "फेरीवाला", "रेहड़ी", "पटरी"],
                    "self_employed": ["self-employed", "self employed", "business", "shop", "vyapar", "व्यापार", "व्यवसाय", "दुकान", "स्वरोज़गार", "स्वयंरोजगार"],
                    "salaried_govt": ["government job", "govt job", "sarkari", "government employee", "सरकारी नोकरी", "सरकारी नौकरी"],
                    "salaried_private": ["private job", "private", "salaried", "निजी", "खाजगी"],
                    "unorganised_worker": ["daily wage", "labour", "laborer", "worker", "unorganised", "unorganized", "मज़दूर", "मजदूर", "कामगार", "रोजंदारी", "दिहाड़ी"],
                    "homemaker": ["homemaker", "housewife", "home maker", "गृहिणी", "गृहिणी"],
                    "retired": ["retired", "pensioner", "सेवानिवृत्त", "निवृत्त"],
                    "unemployed": ["unemployed", "no job", "jobless", "बेरोज़गार", "बेरोजगार"]}},
    "annual_family_income": {"type": "amount", "q": {
        "en": "What is your family's total income in a year, from all sources? (e.g. 1.5 lakh or 150000)",
        "hi": "आपके परिवार की सालाना कुल आय कितनी है? (जैसे 1.5 लाख या 150000)",
        "mr": "तुमच्या कुटुंबाचे वार्षिक एकूण उत्पन्न किती आहे? (उदा. 1.5 लाख किंवा 150000)"}},
    "category": {"type": "choice", "q": {
        "en": "Which category are you in? (General, OBC, SC, ST)", "hi": "आप किस श्रेणी में आते हैं? (सामान्य, OBC, SC, ST)",
        "mr": "तुम्ही कोणत्या प्रवर्गात येता? (खुला/सामान्य, OBC, SC, ST)"},
        "options": {"general": ["general", "open", "सामान्य", "खुला"], "obc": ["obc", "other backward", "ओबीसी"],
                    "sc": ["sc", "scheduled caste", "dalit", "अनुसूचित जाति", "अनुसूचित जाती"],
                    "st": ["st", "scheduled tribe", "tribal", "adivasi", "अनुसूचित जनजाति", "अनुसूचित जमाती"]}},
    "disability_percent": {"type": "int", "q": {
        "en": "Do you have a disability? Tell me the percentage on your certificate, or 0 if none.",
        "hi": "क्या आपको कोई दिव्यांगता है? प्रमाणपत्र पर प्रतिशत बताइए, नहीं है तो 0।",
        "mr": "तुम्हाला काही दिव्यांगत्व आहे का? प्रमाणपत्रावरील टक्केवारी सांगा, नसेल तर 0."}},
    "has_udid": {"type": "bool", "q": {
        "en": "Do you have a UDID card or disability certificate?", "hi": "क्या आपके पास UDID कार्ड या दिव्यांगता प्रमाणपत्र है?",
        "mr": "तुमच्याकडे UDID कार्ड किंवा दिव्यांगत्व प्रमाणपत्र आहे का?"}},
    "owns_agri_land": {"type": "bool", "q": {
        "en": "Is there farmland in your name (or your family's) in the land records (7/12)?",
        "hi": "क्या ज़मीन के रिकॉर्ड (7/12) में आपके या आपके परिवार के नाम खेती की ज़मीन है?",
        "mr": "सात-बारा उताऱ्यावर तुमच्या किंवा कुटुंबाच्या नावावर शेतजमीन आहे का?"}},
    "land_hectares": {"type": "float", "q": {
        "en": "How many hectares of farmland does your family own in total? (1 acre = 0.4 hectare)",
        "hi": "आपके परिवार के पास कुल कितने हेक्टेयर खेती की ज़मीन है? (1 एकड़ = 0.4 हेक्टेयर)",
        "mr": "तुमच्या कुटुंबाकडे एकूण किती हेक्टर शेतजमीन आहे? (1 एकर = 0.4 हेक्टर)"}},
    "income_tax_payer": {"type": "bool", "q": {
        "en": "Did anyone in your family (husband, wife, minor children) pay income tax last year?",
        "hi": "क्या आपके परिवार में किसी ने (पति, पत्नी, नाबालिग बच्चे) पिछले साल आयकर भरा?",
        "mr": "तुमच्या कुटुंबातील कोणी (पती, पत्नी, अज्ञान मुले) गेल्या वर्षी आयकर भरला का?"}},
    "govt_service_or_pension_in_family": {"type": "bool", "q": {
        "en": "Is anyone in your family a government officer/employee (serving or retired, not Class IV), an MP/MLA/minister, or a pensioner with Rs 10,000+ a month?",
        "hi": "क्या आपके परिवार में कोई सरकारी अधिकारी/कर्मचारी (सेवारत या रिटायर, चतुर्थ श्रेणी को छोड़कर), सांसद/विधायक/मंत्री, या ₹10,000+ मासिक पेंशन वाला है?",
        "mr": "तुमच्या कुटुंबात कोणी सरकारी अधिकारी/कर्मचारी (सेवेत किंवा निवृत्त, चतुर्थ श्रेणी वगळून), खासदार/आमदार/मंत्री किंवा ₹10,000+ मासिक पेन्शनधारक आहे का?"}},
    "registered_professional": {"type": "bool", "q": {
        "en": "Is anyone in your family a registered doctor, engineer, lawyer, chartered accountant or architect who practises?",
        "hi": "क्या परिवार में कोई पंजीकृत डॉक्टर, इंजीनियर, वकील, CA या आर्किटेक्ट है जो प्रैक्टिस करता है?",
        "mr": "कुटुंबात कोणी नोंदणीकृत डॉक्टर, अभियंता, वकील, सीए किंवा आर्किटेक्ट आहे का जो व्यवसाय करतो?"}},
    "covered_other_pension": {"type": "bool", "q": {
        "en": "Are you already covered by NPS, ESIC or EPFO, or in the PM Shram Yogi / Laghu Vyapari pension?",
        "hi": "क्या आप पहले से NPS, ESIC या EPFO में हैं, या PM श्रम योगी / लघु व्यापारी पेंशन में?",
        "mr": "तुम्ही आधीच NPS, ESIC किंवा EPFO मध्ये आहात का, किंवा पीएम श्रम योगी / लघु व्यापारी पेन्शनमध्ये?"}},
    # grouped questions: "no" answers every member at once, "yes" asks the members one by one
    "grp_family": {"type": "bool", "q": {
        "en": "Does any of these apply to your family? (1) someone pays income tax; (2) someone is a government officer or employee "
              "(serving or retired, not Class IV), an MP/MLA/minister, or gets a pension of Rs 10,000+ a month; (3) someone practises as a "
              "doctor, engineer, lawyer, CA or architect; (4) you are already in NPS, ESIC, EPFO or the PM Shram Yogi / Laghu Vyapari "
              "pension. Say no if none of these apply.",
        "hi": "क्या इनमें से कुछ भी आपके परिवार पर लागू होता है? (1) कोई आयकर भरता है; (2) कोई सरकारी अधिकारी/कर्मचारी है (सेवा में या "
              "सेवानिवृत्त, चतुर्थ श्रेणी नहीं), सांसद/विधायक/मंत्री है, या 10,000 रुपये+ मासिक पेंशन पाता है; (3) कोई डॉक्टर, इंजीनियर, "
              "वकील, CA या आर्किटेक्ट के रूप में प्रैक्टिस करता है; (4) आप पहले से NPS, ESIC, EPFO या PM श्रम योगी / लघु व्यापारी पेंशन में "
              "हैं। कुछ भी लागू न हो तो 'नहीं' कहें।",
        "mr": "यापैकी काही तुमच्या कुटुंबाला लागू होते का? (1) कोणी आयकर भरतो; (2) कोणी सरकारी अधिकारी/कर्मचारी आहे (सेवेत किंवा "
              "निवृत्त, चतुर्थ श्रेणी नाही), खासदार/आमदार/मंत्री आहे, किंवा दरमहा 10,000 रुपये+ पेन्शन घेतो; (3) कोणी डॉक्टर, अभियंता, "
              "वकील, सीए किंवा आर्किटेक्ट म्हणून व्यवसाय करतो; (4) तुम्ही आधीच NPS, ESIC, EPFO किंवा पीएम श्रम योगी / लघु व्यापारी "
              "पेन्शनमध्ये आहात. काहीच लागू नसल्यास 'नाही' म्हणा."}},
    "grp_plans": {"type": "bool", "q": {
        "en": "Does any of these apply to you? (1) you want to start a new business; (2) you want a loan for a small business; "
              "(3) you work with your hands in a family trade such as carpenter, potter, blacksmith, goldsmith, tailor or barber; "
              "(4) you are studying after Class 10. Say no if none of these apply.",
        "hi": "क्या इनमें से कुछ भी आप पर लागू होता है? (1) आप नया व्यवसाय शुरू करना चाहते हैं; (2) आपको छोटे व्यवसाय के लिए कर्ज़ चाहिए; "
              "(3) आप परिवार का हाथ का काम करते हैं, जैसे बढ़ई, कुम्हार, लोहार, सुनार, दर्ज़ी या नाई; (4) आप 10वीं के बाद पढ़ रहे हैं। "
              "कुछ भी लागू न हो तो 'नहीं' कहें।",
        "mr": "यापैकी काही तुम्हाला लागू होते का? (1) तुम्हाला नवीन व्यवसाय सुरू करायचा आहे; (2) तुम्हाला लहान व्यवसायासाठी कर्ज हवे आहे; "
              "(3) तुम्ही कौटुंबिक हाताचे काम करता, जसे सुतार, कुंभार, लोहार, सोनार, शिंपी किंवा न्हावी; (4) तुम्ही 10 वी नंतर शिकत आहात. "
              "काहीच लागू नसल्यास 'नाही' म्हणा."}},
    "studying_after_10th": {"type": "bool", "q": {
        "en": "Are you a regular student studying after Class 10 (college, diploma, ITI, etc.)?",
        "hi": "क्या आप 10वीं के बाद नियमित पढ़ाई कर रहे हैं (कॉलेज, डिप्लोमा, ITI आदि)?",
        "mr": "तुम्ही 10 वी नंतर नियमित शिक्षण घेत आहात का (कॉलेज, डिप्लोमा, ITI इ.)?"}},
    "among_first_two_children": {"type": "bool", "q": {
        "en": "Are you one of the first two children of your parents?", "hi": "क्या आप अपने माता-पिता की पहली दो संतानों में से हैं?",
        "mr": "तुम्ही तुमच्या आई-वडिलांच्या पहिल्या दोन अपत्यांपैकी आहात का?"}},
    "receives_other_scholarship": {"type": "bool", "q": {
        "en": "Do you already get any other scholarship or stipend?", "hi": "क्या आपको पहले से कोई और छात्रवृत्ति या वजीफ़ा मिलता है?",
        "mr": "तुम्हाला आधीच दुसरी शिष्यवृत्ती किंवा विद्यावेतन मिळते का?"}},
    "marital_status": {"type": "choice", "q": {
        "en": "Are you married, unmarried, widowed, divorced or deserted?", "hi": "आप विवाहित, अविवाहित, विधवा, तलाकशुदा या परित्यक्ता हैं?",
        "mr": "तुम्ही विवाहित, अविवाहित, विधवा, घटस्फोटित की परित्यक्ता आहात?"},
        "options": {"married": ["married", "shaadishuda", "विवाहित"], "unmarried": ["unmarried", "single", "अविवाहित"],
                    "widowed": ["widow", "widowed", "विधवा"], "divorced": ["divorced", "तलाक", "घटस्फोट"],
                    "deserted": ["deserted", "परित्यक्ता"]}},
    "only_unmarried_woman_in_family": {"type": "bool", "q": {
        "en": "Are you the only unmarried woman in your family applying?", "hi": "क्या आप परिवार में आवेदन करने वाली एकमात्र अविवाहित महिला हैं?",
        "mr": "कुटुंबातून अर्ज करणारी तुम्ही एकमेव अविवाहित महिला आहात का?"}},
    "has_bank_account": {"type": "bool", "q": {
        "en": "Do you have a bank account in your own name linked to Aadhaar?", "hi": "क्या आपके नाम का बैंक खाता है जो आधार से जुड़ा है?",
        "mr": "तुमच्या नावावर आधारशी जोडलेले बँक खाते आहे का?"}},
    "pregnant_or_lactating": {"type": "bool", "q": {
        "en": "Are you pregnant or breastfeeding a baby now?", "hi": "क्या आप गर्भवती हैं या अभी शिशु को स्तनपान करा रही हैं?",
        "mr": "तुम्ही गर्भवती आहात का किंवा सध्या बाळाला स्तनपान करता का?"}},
    "pregnancy_order": {"type": "int", "q": {
        "en": "Is this your first, second or third (or later) child? Tell me 1, 2 or 3.", "hi": "यह आपकी पहली, दूसरी या तीसरी (या बाद की) संतान है? 1, 2 या 3 बताइए।",
        "mr": "हे तुमचे पहिले, दुसरे की तिसरे (किंवा नंतरचे) अपत्य आहे? 1, 2 किंवा 3 सांगा."}},
    "second_child_is_girl": {"type": "bool", "q": {
        "en": "Is the second child a girl?", "hi": "क्या दूसरी संतान लड़की है?", "mr": "दुसरे अपत्य मुलगी आहे का?"}},
    "receives_maternity_benefit_other": {"type": "bool", "q": {
        "en": "Do you already get paid maternity benefit under any other law or scheme?", "hi": "क्या आपको किसी और कानून या योजना से मातृत्व लाभ मिल रहा है?",
        "mr": "तुम्हाला इतर कायदा किंवा योजनेतून मातृत्व लाभ मिळत आहे का?"}},
    "has_girl_child_under_10": {"type": "bool", "q": {
        "en": "Do you have a daughter below 10 years of age?", "hi": "क्या आपकी 10 साल से छोटी बेटी है?", "mr": "तुम्हाला 10 वर्षांपेक्षा लहान मुलगी आहे का?"}},
    "ssy_accounts_existing": {"type": "int", "q": {
        "en": "How many Sukanya Samriddhi accounts does your family already have?", "hi": "आपके परिवार में सुकन्या समृद्धि के कितने खाते पहले से हैं?",
        "mr": "तुमच्या कुटुंबात सुकन्या समृद्धीची किती खाती आधीच आहेत?"}},
    "ration_card_type": {"type": "choice", "q": {
        "en": "Which ration card do you have? (Antyodaya/AAY, yellow, orange, white, or none)", "hi": "आपके पास कौन सा राशन कार्ड है? (अंत्योदय/AAY, पीला, केसरी, सफ़ेद, या नहीं)",
        "mr": "तुमच्याकडे कोणते रेशन कार्ड आहे? (अंत्योदय/AAY, पिवळे, केशरी, पांढरे, किंवा नाही)"},
        "options": {"aay": ["aay", "antyodaya", "अंत्योदय"], "yellow": ["yellow", "पीला", "पिवळे", "पिवळा"],
                    "orange": ["orange", "saffron", "केसरी", "केशरी"], "white": ["white", "सफ़ेद", "सफेद", "पांढरे", "पांढरा"],
                    "none": ["none", "no card", "nahi", "नहीं है", "नाही"]}},
    "bpl": {"type": "bool", "q": {
        "en": "Is your household in the BPL (below poverty line) list or does it have a BPL card?", "hi": "क्या आपका परिवार BPL (गरीबी रेखा से नीचे) सूची में है या BPL कार्ड है?",
        "mr": "तुमचे कुटुंब BPL (दारिद्र्यरेषेखालील) यादीत आहे का किंवा BPL कार्ड आहे का?"}},
    "pmuy_listed_group": {"type": "bool", "q": {
        "en": "Do you belong to a Most Backward Class, forest-dweller, tea-garden tribe, island community, or the SECC list?",
        "hi": "क्या आप अति पिछड़ा वर्ग, वनवासी, चाय बागान जनजाति, द्वीपवासी या SECC सूची में आते हैं?",
        "mr": "तुम्ही अति मागास वर्ग, वनवासी, चहाबागेतील जमात, बेटावरील रहिवासी किंवा SECC यादीत येता का?"}},
    "can_install_rooftop_solar": {"type": "bool", "q": {
        "en": "Do you own your house, with a roof where solar panels could be fixed, and a working electricity connection?",
        "hi": "क्या आपका अपना घर है, जिसकी छत पर सोलर पैनल लग सकते हैं और बिजली कनेक्शन चालू है?",
        "mr": "तुमचे स्वतःचे घर आहे का, ज्याच्या छतावर सोलर पॅनेल बसू शकतात आणि वीज जोडणी चालू आहे?"}},
    "got_solar_subsidy": {"type": "bool", "q": {
        "en": "Have you already received a government subsidy for solar panels?", "hi": "क्या आपको सोलर पैनल के लिए पहले सरकारी सब्सिडी मिली है?",
        "mr": "तुम्हाला सोलर पॅनेलसाठी आधी सरकारी अनुदान मिळाले आहे का?"}},
    "girl_born_after_apr_2023": {"type": "bool", "q": {
        "en": "Was a daughter born in your family on or after 1 April 2023?", "hi": "क्या आपके परिवार में 1 अप्रैल 2023 या उसके बाद बेटी का जन्म हुआ है?",
        "mr": "तुमच्या कुटुंबात 1 एप्रिल 2023 रोजी किंवा नंतर मुलीचा जन्म झाला आहे का?"}},
    "traditional_trade": {"type": "bool", "q": {
        "en": "Do you work with your hands in a family trade such as carpenter, potter, blacksmith, goldsmith, cobbler, mason, barber, tailor, washerman or garland maker?",
        "hi": "क्या आप परिवार का पारंपरिक हाथ का काम करते हैं, जैसे बढ़ई, कुम्हार, लोहार, सुनार, मोची, राजमिस्त्री, नाई, दर्ज़ी, धोबी या माला बनाने वाले?",
        "mr": "तुम्ही कौटुंबिक पारंपरिक हाताचे काम करता का, जसे सुतार, कुंभार, लोहार, सोनार, चांभार, गवंडी, न्हावी, शिंपी, धोबी किंवा हार बनवणारे?"}},
    "farm_water_no_power": {"type": "bool", "q": {
        "en": "Do you have a water source on your farm (well, borewell, farm pond, river) but no electricity connection for a farm pump?",
        "hi": "क्या आपके खेत में पानी का स्रोत (कुआँ, बोरवेल, तालाब, नदी) है, पर खेत के पंप के लिए बिजली कनेक्शन नहीं है?",
        "mr": "तुमच्या शेतात पाण्याचा स्रोत (विहीर, बोअरवेल, शेततळे, नदी) आहे, पण शेतीपंपासाठी वीज जोडणी नाही का?"}},
    "has_lpg_connection": {"type": "bool", "q": {
        "en": "Does your household already have an LPG gas connection?", "hi": "क्या आपके घर में पहले से LPG गैस कनेक्शन है?",
        "mr": "तुमच्या घरी आधीच LPG गॅस जोडणी आहे का?"}},
    "age_related_impairment": {"type": "bool", "q": {
        "en": "Do you have an age-related problem such as weak eyesight, hearing loss, no teeth or difficulty walking?",
        "hi": "क्या आपको उम्र से जुड़ी समस्या है, जैसे कम दिखना, कम सुनना, दाँत न होना या चलने में कठिनाई?",
        "mr": "तुम्हाला वयाशी संबंधित त्रास आहे का, जसे कमी दिसणे, कमी ऐकू येणे, दात नसणे किंवा चालण्यात अडचण?"}},
    "secc_listed": {"type": "bool", "q": {
        "en": "Is your family on the Ayushman Bharat / SECC list? (If unsure, say no; the hospital desk can check.)",
        "hi": "क्या आपका परिवार आयुष्मान भारत / SECC सूची में है? (पता न हो तो 'नहीं' कहें; अस्पताल की डेस्क जाँच सकती है।)",
        "mr": "तुमचे कुटुंब आयुष्मान भारत / SECC यादीत आहे का? (माहीत नसल्यास 'नाही' म्हणा; रुग्णालयाचा कक्ष तपासू शकतो.)"}},
    "house_status": {"type": "choice", "q": {
        "en": "What is your family's house like? (pucca/permanent, kutcha/temporary, or no house)", "hi": "आपके परिवार का घर कैसा है? (पक्का, कच्चा, या घर नहीं है)",
        "mr": "तुमच्या कुटुंबाचे घर कसे आहे? (पक्के, कच्चे, किंवा घर नाही)"},
        "options": {"pucca": ["pucca", "permanent", "पक्का", "पक्के"], "kutcha": ["kutcha", "kachcha", "temporary", "कच्चा", "कच्चे"],
                    "houseless": ["no house", "houseless", "homeless", "घर नहीं", "घर नाही"]}},
    "received_housing_assistance": {"type": "bool", "q": {
        "en": "Has your family already received government housing help (like an earlier Awas Yojana house)?",
        "hi": "क्या आपके परिवार को पहले सरकारी आवास सहायता (जैसे पुरानी आवास योजना का घर) मिल चुकी है?",
        "mr": "तुमच्या कुटुंबाला आधी सरकारी घरकुल मदत (जसे जुनी आवास योजना) मिळाली आहे का?"}},
    "wants_business_loan": {"type": "bool", "q": {
        "en": "Do you want a loan for a small non-farm business (shop, trade, making or selling goods, services)?",
        "hi": "क्या आप छोटे गैर-कृषि व्यवसाय (दुकान, व्यापार, सामान बनाना/बेचना, सेवा) के लिए लोन चाहते हैं?",
        "mr": "तुम्हाला लहान बिगर-शेती व्यवसायासाठी (दुकान, व्यापार, वस्तू बनवणे/विकणे, सेवा) कर्ज हवे आहे का?"}},
    "has_vending_proof": {"type": "bool", "q": {
        "en": "Do you have a vending certificate, Letter of Recommendation or vendor ID card from your municipality?",
        "hi": "क्या आपके पास नगरपालिका से वेंडिंग सर्टिफ़िकेट, सिफ़ारिश पत्र (LoR) या वेंडर आईडी है?",
        "mr": "तुमच्याकडे नगरपालिकेकडून विक्रेता प्रमाणपत्र, शिफारस पत्र (LoR) किंवा विक्रेता ओळखपत्र आहे का?"}},
    "wants_new_enterprise": {"type": "bool", "q": {
        "en": "Do you plan to start a new small enterprise (manufacturing, service or trade)?", "hi": "क्या आप नया छोटा उद्यम (निर्माण, सेवा या व्यापार) शुरू करना चाहते हैं?",
        "mr": "तुम्ही नवीन लहान उद्योग (उत्पादन, सेवा किंवा व्यापार) सुरू करणार आहात का?"}},
}

# tie-break: natural order of conversation
PRIORITY = ["state", "dob", "gender", "occupation", "district", "residence", "annual_family_income", "category",
            "owns_agri_land", "land_hectares", "income_tax_payer", "govt_service_or_pension_in_family", "registered_professional"]
FORM_ONLY = {"full_name", "address", "mobile", "village", "pincode", "bank_name", "ifsc"}  # asked later, at application time

UI = {
    "en": {"consent_title": "Before we start", "agree": "I agree", "chat": "Chat", "schemes": "My schemes", "docs": "Documents",
           "apply": "Application review", "track": "Tracker", "admin": "Admin", "lang": "Language",
           "hello": "Hello! I will ask a few short questions to find government schemes you may qualify for. I only ask what can change the result. Applications are free: never pay anyone to apply.",
           "done_interview": "Thank you. I have enough to check the schemes. Open **My schemes** to see the results with the rule behind each one.",
           "didnt_get": "Sorry, I could not understand that. ", "delete": "Delete all my data"},
    "hi": {"consent_title": "शुरू करने से पहले", "agree": "मैं सहमत हूँ", "chat": "बातचीत", "schemes": "मेरी योजनाएँ", "docs": "दस्तावेज़",
           "apply": "आवेदन समीक्षा", "track": "ट्रैकर", "admin": "एडमिन", "lang": "भाषा",
           "hello": "नमस्ते! मैं कुछ छोटे सवाल पूछूँगा ताकि जान सकूँ कि आप किन सरकारी योजनाओं के पात्र हो सकते हैं। मैं वही पूछता हूँ जिससे नतीजा बदल सकता है। आवेदन मुफ़्त है: किसी को पैसे न दें।",
           "done_interview": "धन्यवाद। योजनाएँ जाँचने के लिए पर्याप्त जानकारी मिल गई। हर नतीजे के नियम के साथ देखने के लिए **मेरी योजनाएँ** खोलें।",
           "didnt_get": "माफ़ कीजिए, मैं समझ नहीं पाया। ", "delete": "मेरा सारा डेटा मिटाएँ"},
    "mr": {"consent_title": "सुरू करण्यापूर्वी", "agree": "मी सहमत आहे", "chat": "गप्पा", "schemes": "माझ्या योजना", "docs": "कागदपत्रे",
           "apply": "अर्ज तपासणी", "track": "ट्रॅकर", "admin": "अ‍ॅडमिन", "lang": "भाषा",
           "hello": "नमस्कार! तुम्ही कोणत्या सरकारी योजनांसाठी पात्र असू शकता हे शोधण्यासाठी मी थोडे प्रश्न विचारतो. निकाल बदलू शकेल तेवढेच विचारतो. अर्ज मोफत आहे: कोणाला पैसे देऊ नका.",
           "done_interview": "धन्यवाद. योजना तपासण्यासाठी पुरेशी माहिती मिळाली. प्रत्येक निकालामागील नियमासह पाहण्यासाठी **माझ्या योजना** उघडा.",
           "didnt_get": "माफ करा, मला समजले नाही. ", "delete": "माझा सर्व डेटा हटवा"},
}


def t(lang: str, key: str) -> str:
    return UI.get(lang, UI["en"]).get(key) or UI["en"][key]


def question(field: str, lang: str = "en") -> str:
    return FIELDS[field]["q"].get(lang) or FIELDS[field]["q"]["en"]


# ------------------------------------------------------------------ parsing
class ParseError(ValueError):
    pass


LIMITS = {"disability_percent": (0, 100), "land_hectares": (0, 1000), "annual_family_income": (0, 10 ** 10)}  # more than this is a typing slip
ACRE_HA, GUNTHA_HA = 0.404686, 0.01011714   # 1 acre = 40 guntha (the unit Maharashtra land records use)
_LAND_UNIT = re.compile(r"(\d+(?:\.\d+)?)\s*(acres?|एकर|एकड़|एकड|gunthas?|gunthe|gunta|guntha|गुंठा|गुंठे|गुंठ्या|गुंठ|hectares?|हेक्टर|हेक्टेयर|ha)")
_MONTHLY = re.compile(r"per\s*month|a\s*month|monthly|/\s*month|mahina|mahine|महिना|महिन्याला|महीना|महीने|दरमहा|मासिक|प्रति\s*माह")


def _num(text: str) -> float:
    s = text.translate(DEV).lower().replace(",", "")
    if re.search(r"(^|[^\d.])-\s*\d", s) or re.search(r"\d\s*e\s*[+-]?\d", s):  # "-1" must not become 1; "1e309" is not a number
        raise ParseError("number")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(crore|cr|करोड़|कोटी|lakh|lac|lakhs|लाख|thousand|k|हज़ार|हजार|हजार)?", s)
    if not m:
        raise ParseError("number")
    v = float(m.group(1))
    mult = {"crore": 1e7, "cr": 1e7, "करोड़": 1e7, "कोटी": 1e7, "lakh": 1e5, "lac": 1e5, "lakhs": 1e5, "लाख": 1e5,
            "thousand": 1e3, "k": 1e3, "हज़ार": 1e3, "हजार": 1e3}.get(m.group(2) or "", 1)
    return v * mult


def _match_in(text: str, table: dict, aliases: dict | None = None):
    low = text.lower().strip()
    for alias, val in (aliases or {}).items():
        if alias in text:
            return val
    for val in table:
        if low == val.lower():
            return val
    for val in sorted(table, key=len, reverse=True):
        if re.search(rf"(?<![a-z]){re.escape(val.lower())}(?![a-z])", low):
            return val
    return None


def parse_answer(field: str, text, today: date | None = None):
    """Return a normalised value or raise ParseError. Accepts already-clean values (bool/int/str) too."""
    today = today or config.today()
    spec = FIELDS[field]
    ty = spec["type"]
    if isinstance(text, bool) and ty == "bool":
        return text
    s = str(text).strip()
    if not s:
        raise ParseError("empty")
    low = s.lower().translate(DEV)
    if ty == "bool":
        words = set(re.findall(r"[\wऀ-ॿ]+", low))
        if words & YES and not words & NO:
            return True
        if words & NO and not words & YES:
            return False
        raise ParseError("bool")
    if ty == "int":
        if field in ("disability_percent", "ssy_accounts_existing") and set(re.findall(r"[\wऀ-ॿ]+", low)) & (NO | {"none", "nil", "kahi", "नाही", "काही"}) :
            return 0
        v = int(_num(s))
        _check(field, v)
        return v
    if ty == "float":
        units = _LAND_UNIT.findall(low.translate(DEV).replace(",", ""))
        if field == "land_hectares" and units:   # "2 acre 20 guntha" adds up; guntha is not hectare
            if re.search(r"(^|[^\d.])-\s*\d", low.translate(DEV)):
                raise ParseError("number")
            v = sum(float(n) * (ACRE_HA if u.startswith(("acre", "एक")) else GUNTHA_HA if u.startswith(("gun", "गुं")) else 1) for n, u in units)
        else:
            v = _num(s)
        v = round(v, 2)
        _check(field, v)
        return v
    if ty == "amount":
        v = int(_num(s))
        if _MONTHLY.search(low):   # people say what they earn per month; the question asks per year
            v *= 12
        _check(field, v)
        return v
    if ty == "date":
        m = re.search(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})", low)
        if m:
            d, mo, y = map(int, m.groups())
            try:
                return date(y, mo, d).isoformat() if date(y, mo, d) <= today else _raise()
            except ValueError:
                raise ParseError("date")
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", low)
        if m:
            try:
                d = date(*map(int, m.groups()))
            except ValueError:
                raise ParseError("date")
            return d.isoformat() if d <= today else _raise()
        m = re.fullmatch(r"\s*(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2})\s*", low)  # 12/6/90: the century is the latest one that is not in the future
        if m:
            d, mo, yy = map(int, m.groups())
            y = 2000 + yy if 2000 + yy <= today.year else 1900 + yy
            try:
                return date(y, mo, d).isoformat() if date(y, mo, d) <= today else _raise()
            except ValueError:
                raise ParseError("date")
        if re.search(r"(^|[^\d])-\s*\d", low):
            raise ParseError("date")
        m = re.fullmatch(r"\D*?(\d{1,3})\D*", low)  # a plain age
        if m and 0 < int(m.group(1)) < 121:
            try:
                return date(today.year - int(m.group(1)), today.month, min(today.day, 28)).isoformat()
            except ValueError:
                pass
        raise ParseError("date")
    if ty == "state":
        v = _match_in(s, {x: 0 for x in STATES}, STATE_ALIASES)
        if not v:
            raise ParseError("state")
        return v
    if ty == "choice":
        syn = {val: [x.lower() for x in words] for val, words in spec["options"].items()}
        for val, words in syn.items():
            if low == val or low in words:
                return val
        best = None
        for val, words in syn.items():
            for w in words:
                if re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", low) if w.isascii() else w in low:
                    if best is None or len(w) > best[1]:
                        best = (val, len(w))
        if best:
            return best[0]
        raise ParseError("choice")
    if ty == "text":
        return s.title() if s.isascii() else DISTRICT_ALIASES.get(s, s)
    raise ParseError("type")


def _check(field: str, v) -> None:
    lo, hi = LIMITS.get(field, (0, 10 ** 6))
    if not lo <= v <= hi:
        raise ParseError("range")


def _raise():
    raise ParseError("future date")


def normalise_district(value: str, state: str | None) -> str:
    v = DISTRICT_ALIASES.get(value, value)
    if state == "Maharashtra":
        m = _match_in(v, {d: 0 for d in MH_DISTRICTS})
        if not m:
            raise ParseError("district")
        return {"Aurangabad": "Chhatrapati Sambhajinagar", "Osmanabad": "Dharashiv", "Ahmednagar": "Ahilyanagar"}.get(m, m)
    return v


# ------------------------------------------------------------------ planning
BASICS = ["state", "dob", "gender", "occupation"]  # gate almost every scheme, asked first
PROFILE_ONLY = ["district", "taluka"]  # never changes eligibility; asked last because forms and the profile need it


CHOICE_LABELS = {  # button text for choice answers; the stored value stays the English key
    "en": {"salaried_govt": "government job", "salaried_private": "private job", "unorganised_worker": "daily wage worker",
           "self_employed": "self-employed / small business", "street_vendor": "street vendor", "aay": "Antyodaya (AAY)",
           "none": "none (no card)", "houseless": "no house"},
    "mr": {"male": "पुरुष", "female": "महिला", "other": "इतर", "rural": "गाव (ग्रामीण)", "urban": "शहर (शहरी)",
           "farmer": "शेतकरी", "student": "विद्यार्थी", "street_vendor": "फेरीवाला", "self_employed": "स्वयंरोजगार / लहान व्यवसाय",
           "salaried_govt": "सरकारी नोकरी", "salaried_private": "खाजगी नोकरी", "unorganised_worker": "रोजंदारी / असंघटित कामगार",
           "homemaker": "गृहिणी", "retired": "निवृत्त", "unemployed": "बेरोजगार", "general": "खुला / सामान्य", "obc": "ओबीसी",
           "sc": "अनुसूचित जाती (SC)", "st": "अनुसूचित जमाती (ST)", "married": "विवाहित", "unmarried": "अविवाहित", "widowed": "विधवा",
           "divorced": "घटस्फोटित", "deserted": "परित्यक्ता", "aay": "अंत्योदय (AAY)", "yellow": "पिवळे", "orange": "केशरी",
           "white": "पांढरे", "none": "रेशन कार्ड नाही", "pucca": "पक्के घर", "kutcha": "कच्चे घर", "houseless": "घर नाही"},
    "hi": {"male": "पुरुष", "female": "महिला", "other": "अन्य", "rural": "गाँव (ग्रामीण)", "urban": "शहर (शहरी)",
           "farmer": "किसान", "student": "छात्र", "street_vendor": "रेहड़ी-पटरी वाला", "self_employed": "स्वरोज़गार / छोटा व्यापार",
           "salaried_govt": "सरकारी नौकरी", "salaried_private": "निजी नौकरी", "unorganised_worker": "दिहाड़ी / असंगठित मज़दूर",
           "homemaker": "गृहिणी", "retired": "सेवानिवृत्त", "unemployed": "बेरोज़गार", "general": "सामान्य", "obc": "OBC",
           "sc": "अनुसूचित जाति (SC)", "st": "अनुसूचित जनजाति (ST)", "married": "विवाहित", "unmarried": "अविवाहित", "widowed": "विधवा",
           "divorced": "तलाकशुदा", "deserted": "परित्यक्ता", "aay": "अंत्योदय (AAY)", "yellow": "पीला", "orange": "केसरी",
           "white": "सफ़ेद", "none": "राशन कार्ड नहीं है", "pucca": "पक्का घर", "kutcha": "कच्चा घर", "houseless": "घर नहीं"},
}


def choice_label(value: str, lang: str) -> str:
    return CHOICE_LABELS.get(lang, {}).get(value) or value.replace("_", " ")


GROUPS = {  # usually all "no": one question instead of four
    "grp_family": ["income_tax_payer", "govt_service_or_pension_in_family", "registered_professional", "covered_other_pension"],
    "grp_plans": ["wants_new_enterprise", "wants_business_loan", "traditional_trade", "studying_after_10th"],
}


DERIVED = {  # answers that apply_answer fills in from another answer; changing the source must clear them
    "owns_agri_land": ["land_hectares"], "disability_percent": ["has_udid"], "has_girl_child_under_10": ["girl_born_after_apr_2023"],
}


_OLD_NAMES = {"Aurangabad", "Osmanabad", "Ahmednagar", "Mumbai"}   # renamed or split: the current names are in the list too


def mh_district_choices() -> list[str]:
    """The Maharashtra districts to offer as a list (current names only)."""
    return sorted(d for d in MH_DISTRICTS if d not in _OLD_NAMES)


def reopen(profile: dict, field: str) -> dict:
    """The profile with one answer taken back, plus everything that was derived from it, so it is asked again properly."""
    p = dict(profile)
    p.pop(field, None)
    for m in GROUPS.get(field, []):   # a group question reopens its members too
        p.pop(m, None)
    for derived in DERIVED.get(field, []):   # e.g. "no farmland" had set land to 0 hectares
        p.pop(derived, None)
    return p


def _grouped(f: str, profile: dict) -> str:
    """Ask the group question instead of f while two or more of its group are still open; ask about a daughter under 10 before
    asking when she was born."""
    for g, members in GROUPS.items():
        if f in members and g not in profile and sum(m not in profile for m in members) >= 2:
            return g
    if f == "girl_born_after_apr_2023" and "has_girl_child_under_10" not in profile:
        return "has_girl_child_under_10"
    return f


def next_field(profile: dict, user_docs=None) -> str | None:
    """The question that can still change the most undecided, verified schemes. None when nothing is left."""
    for f in BASICS:
        if f not in profile:
            return f
    counts: dict[str, int] = {}
    for r in matcher.match_all(profile, user_docs):
        if r["status"] == "need_more_info":
            # only the first unanswered rule of each scheme: gate questions come before detail questions
            first = next(x for x in r["rules"] if x["kind"] == "required" and x["result"] == "unknown")
            for f in first["missing"]:
                if f in FIELDS and f not in profile:
                    counts[f] = counts.get(f, 0) + 1
    if counts:
        return _grouped(sorted(counts, key=lambda f: (-counts[f], PRIORITY.index(f) if f in PRIORITY else 99, f))[0], profile)
    for f in PROFILE_ONLY:
        if f not in profile:
            return f
    return None


def apply_answer(profile: dict, field: str, raw) -> dict:
    """Parse and store one answer. Returns the updated profile (raises ParseError)."""
    value = parse_answer(field, raw)
    p = dict(profile)
    if field == "district":
        value = normalise_district(value, p.get("state"))
    if field == "taluka" and str(value).strip().lower() in ("skip", "-", "dont know", "don't know", "not sure", "माहीत नाही", "पता नहीं"):
        value = "-"
    p[field] = value
    if field in GROUPS and value is False:
        for m in GROUPS[field]:
            p.setdefault(m, False)
    if field == "has_girl_child_under_10" and value is False:
        p.setdefault("girl_born_after_apr_2023", False)  # no daughter under 10 means none born after April 2023
    if field == "dob":
        p["dob_estimated"] = not re.search(r"\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}|\d{4}-\d{2}-\d{2}", str(raw).translate(DEV))
    if field == "owns_agri_land" and value is False:
        p["land_hectares"] = 0
    if field == "disability_percent" and value == 0:
        p["has_udid"] = False
    return p


def describe_age(profile: dict) -> int | None:
    return age_on(date.fromisoformat(profile["dob"]), config.today()) if profile.get("dob") else None
