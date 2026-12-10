import datetime
import functools
import json
import os
import re
import time
import threading

import requests
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

load_dotenv()  # reads SARVAM_API_KEY from .env (key is never printed)
SARVAM_URL = os.getenv("SARVAM_STT_URL", "https://api.sarvam.ai/speech-to-text")
SARVAM_TTS_URL = os.getenv("SARVAM_TTS_URL", "https://api.sarvam.ai/text-to-speech")
SARVAM_TRANSLIT_URL = os.getenv("SARVAM_TRANSLIT_URL", "https://api.sarvam.ai/transliterate")
# Voice settings (.env-la maathalam): ta-IN-ku Sarvam recommend: ishita/ritu (female), ratan/rohan (male)
TTS_MODEL = os.getenv("SARVAM_TTS_MODEL", "bulbul:v3")
TTS_SPEAKER = os.getenv("SARVAM_TTS_SPEAKER", "ishita")
TTS_PACE = float(os.getenv("SARVAM_TTS_PACE", "0.9"))  # 0.9 = konjam slow, clear-a kekum
DATA_DIR = os.getenv("DATA_DIR", "data")  # every shop gets its own file here: data/acct_<mobile>.json
import contextvars
CUR_ACCT = contextvars.ContextVar("cur_acct", default="")
_ACCT_LOCK = threading.Lock()
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def now_ist():
    """Server Render-la UTC-la irundhaalum, kadai neram (IST) dhaan: bill neram, 'ena mani', innaiku sales ellam IST."""
    return datetime.datetime.now(IST).replace(tzinfo=None)


app = FastAPI()

# Starter stock. First run-la stock.json create aagum; apram adha edit pannalam.
STARTER_STOCK = {
    "items": [
        {"name": "soap", "aliases": ["soap", "சோப்பு", "sopu", "soappu"], "stock": 20, "unit": "piece", "price": 10, "cost_price": None, "min_stock": 5},
        {"name": "chips packet", "aliases": ["chips", "chips packet", "சிப்ஸ்"], "stock": 15, "unit": "packet", "price": 20, "cost_price": None, "min_stock": 5},
        {"name": "அரிசி (rice)", "aliases": ["அரிசி", "arisi", "rice"], "stock": 50, "unit": "kg", "price": 60, "cost_price": None, "min_stock": 10},
        {"name": "ரொட்டி (bread)", "aliases": ["ரொட்டி", "rotti", "bread"], "stock": 12, "unit": "piece", "price": 5, "cost_price": None, "min_stock": 5},
        {"name": "பால் (milk)", "aliases": ["பால்", "paal", "milk"], "stock": 10, "unit": "packet", "price": 25, "cost_price": None, "min_stock": 5},
        {"name": "முட்டை (egg)", "aliases": ["முட்டை", "muttai", "egg", "eggs"], "stock": 30, "unit": "piece", "price": 6, "cost_price": None, "min_stock": 10},
    ],
    "sales": [],
    "udhaar": {},
    "customers": {},
    "expenses": [],
    "wastage": [],
    "written_off": 0,
}

TAMIL_NUMBERS = {
    "ஒரு": 1, "ஒன்று": 1, "oru": 1, "onnu": 1, "one": 1,
    "இரண்டு": 2, "rendu": 2, "irandu": 2, "two": 2,
    "மூன்று": 3, "moonu": 3, "moondru": 3, "three": 3,
    "நான்கு": 4, "naalu": 4, "naangu": 4, "four": 4,
    "ஐந்து": 5, "aindhu": 5, "anju": 5, "five": 5,
    "ஆறு": 6, "aaru": 6, "six": 6,
    "ஏழு": 7, "ezhu": 7, "elu": 7, "seven": 7,
    "எட்டு": 8, "ettu": 8, "eight": 8,
    "ஒன்பது": 9, "onbathu": 9, "onpathu": 9, "nine": 9,
    "பத்து": 10, "pathu": 10, "patthu": 10, "ten": 10,
    "randu": 2, "ரெண்டு": 2, "rendu": 2, "moonru": 3, "மூணு": 3, "munu": 3, "nalu": 4, "நாலு": 4, "anju": 5, "அஞ்சு": 5,
    "aindhu": 5, "yezhu": 7, "ஏழு": 7, "ettu": 8, "onbadhu": 9, "ஒம்பது": 9, "ombathu": 9, "padhu": 10,
    "பதினைந்து": 15, "pathinaindhu": 15, "இருபது": 20, "irubathu": 20, "இருவது": 20, "twenty": 20,
    "இருபத்தைந்து": 25, "முப்பது": 30, "muppathu": 30, "நாற்பது": 40, "ஐம்பது": 50, "aimbathu": 50, "நூறு": 100, "nooru": 100,
}

# Sale-request filler words: quantity-ku pin adikkadi varum, item peru illa
FILLER = ["குடு", "கூடு", "கொடு", "கொடுங்க", "kudu", "koodu", "kodu", "kodunga",
          "வேணும்", "venum", "venam", "please", "ஒரு"]

# Restock intent words: "soap 20 vandhuchu", "சோப்பு 20 வந்துச்சு", "stock add"
RESTOCK_WORDS = ["வந்துச்சு", "வந்துடுச்சு", "வந்தது", "வந்திருக்கு", "வச்சு", "வை",
                 "vandhuchu", "vanthuchu", "vandhudhu", "vanthudhu", "vandhiruku",
                 "vanthathu", "vandhathu", "vanthiruku", "vandhirukku",
                 "stock", "restock", "சேர்", "seru", "சேர்க்க", "கூட்டு", "kootu", "போடு", "podu"]

# Pudhu item add: "colgate paste add pannu 10", "puthu item colgate paste 10", "new item X 5"
ADD_TRIGGERS = ["add", "ஆட்", "ஆடு"]
NEW_WORDS = ["puthu", "pudhu", "புது", "புதிய", "புதுசு", "new", "puthusu"]
ITEM_WORDS = ["item", "ஐட்டம்", "பொருள்", "பொருளை", "items"]
ADD_FILLER = ["add", "ஆட்", "ஆடு", "பண்ணு", "பண்ணுங்க", "பண்ணுங்கள்", "பண்ணிடு", "pannu", "panunga",
              "pannunga", "panni", "பண்ணி", "செய்", "பண்ணனும்", "puthu", "pudhu", "புது", "புதிய", "புதுசு",
              "puthusu", "new", "item", "items", "ஐட்டம்", "பொருள்", "பொருளை", "stock", "ஸ்டாக்"]


def is_add_phrase(text):
    toks = [t.strip(",.;!?\u0022'").lower() for t in text.split()]
    if any(t in ADD_TRIGGERS for t in toks):
        return True
    return any(t in NEW_WORDS for t in toks) and any(t in ITEM_WORDS for t in toks)


UNIT_WORDS = ["kg", "kilo", "kilogram", "கிலோ", "packet", "packets", "piece", "pieces",
              "litre", "liter", "litres", "liters", "லிட்டர்", "box", "boxes", "dozen"]
UNIT_CANON = {"kg": "kg", "kilo": "kg", "kilogram": "kg", "கிலோ": "kg", "packet": "packet", "packets": "packet",
              "piece": "piece", "pieces": "piece", "litre": "litre", "liter": "litre", "litres": "litre",
              "liters": "litre", "லிட்டர்": "litre", "box": "box", "boxes": "box", "dozen": "dozen"}

# Udhaar (kadan khata): "Murugan-ku 200 udhaar", "Murugan evlo tharanum?"
UDHAAR_WORDS = ["உதார்", "உதாரு", "udhaar", "udaar", "udhar", "கடன்", "கடனா", "kadan", "baaki", "பாக்கி"]
UDHAAR_QUERY_WORDS = ["evlo", "எவ்லோ", "எவ்வளவு", "tharanum", "தரணும்", "baaki", "பாக்கி"]
UDHAAR_PAY_WORDS = ["kuduthaan", "கொடுத்தான்", "kuduthaar", "கொடுத்தார்", "thiruppi", "திருப்பி", "thirumba"]
SUMMARY_WORDS = ["inniku", "இன்னைக்கு", "இன்று", "today", "total", "மொத்தம்", "மொத்த"]
NAME_SUFFIXES = ["னுக்கு", "க்கு", "கிட்ட", "கு", "kitta", "kita", "kku", "ku"]
MONEY_WORDS = ["rupai", "ரூபாய்", "rs", "₹", "rs.", "rupees"]

# "arisi cost 52" / "soap sell 12" - item cost/sell price set
COST_WORDS = ["cost", "காஸ்ட்", "வாங்கிய", "vaangiya", "வாங்கின"]
SELL_WORDS = ["sell", "price", "விலை", "vilai", "விக்கிற", "vikkira"]
# "selavu 100", "rent 500 selavu" - shop expense
EXPENSE_WORDS = ["selavu", "செலவு", "expense", "செலவாச்சு", "selaavachu"]
# "soap 1 veenaachu" - wastage / damage
WASTE_WORDS = ["damage", "damaged", "damages", "spoiled", "spoilt", "expired", "broken", "broke", "wasted", "veenaa", "veena", "veenaagi", "வீணா", "வீணாகி", "வீணாப்", "போச்சு", "poiduchu", "poiduchi", "poyiduchu", "போயிடுச்சு", "போய்டுச்சு", "உடைஞ்சு", "udainjuduchu", "veenaachu", "வீணாச்சு", "வீணாயிடுச்சு", "veen", "வீண்", "waste", "நஷ்டம்", "nashtam", "கெட்டுப்", "kettu"] 


# "enna stock iruku" - stock kelvi
STOCK_QUERY_WORDS = ["enna", "என்ன", "evlo", "எவ்வளோ", "எவ்வலோ", "details", "list", "காட்டு", "kaattu", "sollu", "சொல்லு"]

LOW_STOCK_LIMIT = 5  # sale reject panna maattom; warning mattum


def starter_price(name):
    for i in STARTER_STOCK["items"]:
        if i["name"] == name:
            return i["price"]
    return 0


def name_parts(name):
    """'பீன்ஸ் (beans)' -> ['பீன்ஸ்', 'beans'] (rendu peyarum voice alias-aa)."""
    mm = re.match(r"^(.+?)\s*\(([^()]+)\)\s*$", name or "")
    return [mm.group(1).strip().lower(), mm.group(2).strip().lower()] if mm else []


def ensure_alias_parts(item):
    al = item.setdefault("aliases", [])
    ch = False
    for a in [item["name"].lower()] + name_parts(item["name"]):
        if a and a not in al:
            al.append(a)
            ch = True
    if apply_synonyms(item):
        ch = True
    return ch

# ---------- Village synonyms: ore porul-ku pala peyar (Tamil / English / romanized). Search + voice rendukkum ----------
# Item-oda peyar / alias ithula irundha, kuzhu-vula ulla ellaa peyarum alias-aa serum. Screen-la romanized ethum kaattaadhu.
SYN_GROUPS = [
    ["sugar", "சர்க்கரை", "சக்கரை", "சீனி", "ஜீனி", "sarkarai", "sakkarai", "sarkkarai", "sakkarai", "seeni", "cheeni", "jeeni", "jini", "chini"],
    ["tomato", "தக்காளி", "thakkali", "takkali", "thakali", "tamatar"],
    ["potato", "உருளைக்கிழங்கு", "உருளை", "urulai", "urulaikizhangu", "urulai kilangu", "aloo", "alu", "batata"],
    ["onion", "வெங்காயம்", "பெரிய வெங்காயம்", "vengayam", "vengaayam", "periya vengayam", "pyaz", "bellary onion"],
    ["small onion", "சின்ன வெங்காயம்", "சாம்பார் வெங்காயம்", "chinna vengayam", "shallot", "sambar onion"],
    ["carrot", "கேரட்", "gajar"],
    ["beans", "பீன்ஸ்", "green beans", "beans kai"],
    ["brinjal", "கத்திரிக்காய்", "கத்தரிக்காய்", "kathirikai", "kathirikkai", "kathrikai", "eggplant", "baingan"],
    ["ladies finger", "வெண்டைக்காய்", "வெண்டக்காய்", "வெண்டகாய்", "vendakkai", "vendaikai", "okra", "bhindi"],
    ["cabbage", "முட்டைகோஸ்", "muttaikose", "muttai kose", "kosu", "gobi", "patta gobi"],
    ["beetroot", "பீட்ரூட்", "beet", "beet root"],
    ["green chilli", "பச்சை மிளகாய்", "pachai milagai", "pachamilagai", "pachai molagai", "hari mirch", "green chili"],
    ["drumstick", "முருங்கைக்காய்", "murungakkai", "murungaikai", "murunga", "moringa"],
    ["ginger", "இஞ்சி", "inji", "injee", "adrak"],
    ["garlic", "பூண்டு", "poondu", "poondhu", "lasun"],
    ["coriander leaves", "கொத்தமல்லி", "kothamalli", "kothumalli", "malli", "cilantro", "dhania leaves"],
    ["curry leaves", "கறிவேப்பிலை", "karuveppilai", "kariveppilai", "karivepilai", "kadi patta"],
    ["coconut", "தேங்காய்", "thengai", "thenkai", "nariyal"],
    ["lemon", "எலுமிச்சை", "elumichai", "elumichampazham", "nimbu", "lime"],
    ["banana", "வாழைப்பழம்", "வாழைப்பழம்", "vazhaipazham", "valaipazham", "vazhapazham", "kela"],
    ["apple", "ஆப்பிள்", "apple pazham", "seb"],
    ["orange", "ஆரஞ்சு", "orange pazham", "narangi", "santra"],
    ["grapes", "திராட்சை", "dhratchai", "thiratchai", "angoor"],
    ["mango", "மாம்பழம்", "mambazham", "mampazham", "aam"],
    ["papaya", "பப்பாளி", "pappali", "papali", "papita"],
    ["pomegranate", "மாதுளை", "mathulai", "madhulai", "anar"],
    ["ponni rice", "பொன்னி அரிசி", "ponni arisi", "ponni"],
    ["rice", "அரிசி", "arisi", "chawal"],
    ["atta", "கோதுமை மாவு", "godhumai maavu", "godhumai mavu", "wheat flour", "gehu atta", "ஆட்டா"],
    ["maida", "மைதா", "maithaa", "all purpose flour"],
    ["rava", "ரவை", "ravai", "sooji", "suji", "semolina", "rawa"],
    ["rice flour", "அரிசி மாவு", "arisi maavu", "arisi mavu"],
    ["besan", "கடலை மாவு", "kadalai maavu", "kadalai mavu", "gram flour"],
    ["toor dal", "tur dal", "துவரம் பருப்பு", "thuvaram paruppu", "thuvaram parupu", "tuvar dal", "arhar dal", "paruppu"],
    ["urad dal", "உளுத்தம் பருப்பு", "உளுந்து", "ulutham paruppu", "ulundhu", "ulundu", "ulunthu"],
    ["moong dal", "பாசிப்பருப்பு", "பயத்தம் பருப்பு", "pasi paruppu", "pasiparuppu", "payatham paruppu", "green gram dal"],
    ["chana dal", "கடலைப்பருப்பு", "kadalai paruppu", "kadalaiparuppu"],
    ["groundnut", "நிலக்கடலை", "வேர்க்கடலை", "nilakadalai", "verkadalai", "peanut", "moongphali"],
    ["salt", "உப்பு", "uppu", "namak"],
    ["jaggery", "வெல்லம்", "vellam", "gur", "gud"],
    ["tamarind", "புளி", "puli", "imli"],
    ["dry chilli", "வத்தல் மிளகாய்", "வற்றல்", "vathal milagai", "vathal", "red chilli", "red chili"],
    ["mustard", "கடுகு", "kadugu", "rai"],
    ["cumin", "சீரகம்", "seeragam", "jeeragam", "jeera"],
    ["pepper", "மிளகு", "milagu", "black pepper", "kali mirch"],
    ["turmeric", "turmeric powder", "மஞ்சள் தூள்", "மஞ்சள்", "manjal thool", "manjal powder", "manjal", "haldi"],
    ["chilli powder", "chili powder", "மிளகாய் தூள்", "milagai thool", "milagai podi", "மிளகாய்ப் பொடி", "mirchi powder"],
    ["coriander powder", "கொத்தமல்லி தூள்", "malli thool", "dhania powder", "dhaniya powder"],
    ["sambar powder", "சாம்பார் பொடி", "sambar podi", "sambar masala"],
    ["garam masala", "கரம் மசாலா", "garam masala powder"],
    ["papad", "அப்பளம்", "appalam", "papadam", "papadum"],
    ["vermicelli", "சேமியா", "semiya", "sevai"],
    ["maggi noodles", "மேகி", "maggi", "noodles", "மேகி நூடுல்ஸ்"],
    ["ghee", "நெய்", "nei", "neyyi"],
    ["gingelly oil", "நல்லெண்ணெய்", "nallennai", "nallenna", "sesame oil", "til oil"],
    ["coconut oil", "தேங்காய் எண்ணெய்", "thengai ennai", "thengai enna"],
    ["groundnut oil", "கடலை எண்ணெய்", "kadalai ennai", "kadalai enna", "peanut oil"],
    ["sunflower oil", "சூரியகாந்தி எண்ணெய்", "suriyakanthi ennai", "sunflower ennai"],
    ["curd", "தயிர்", "thayir", "thair", "yogurt", "dahi", "curds"],
    ["milk", "பால்", "paal", "pal", "doodh"],
    ["egg", "eggs", "முட்டை", "muttai", "anda"],
    ["bread", "ரொட்டி", "rotti", "roti", "bun bread"],
    ["bun", "பன்", "bun"],
    ["tea powder", "டீ தூள்", "tea thool", "chai powder"],
    ["coffee powder", "காபி தூள்", "coffee thool"],
    ["cool drink", "குளிர்பானம்", "cold drink", "soft drink", "pepsi", "sprite", "cola"],
    ["water bottle", "தண்ணீர் பாட்டில்", "thanni bottle"],
    ["soap", "சோப்பு", "sopu", "soappu", "sabun", "sabbu"],
    ["chips packet", "chips", "சிப்ஸ்", "chips pocket"],
    ["toothpaste", "பற்பசை", "tooth paste", "patpasai", "tooth powder"],
    ["toothbrush", "பிரஷ்", "tooth brush"],
    ["matchbox", "தீப்பெட்டி", "theepetti", "theepettii", "match box", "matches"],
    ["candle", "மெழுகுவர்த்தி", "mezhugu vathi", "mezhuguvarthi"],
    ["camphor", "கற்பூரம்", "karpooram", "kapoor"],
    ["agarbatti", "ஊதுபத்தி", "oodhu bathi", "oothubathi", "incense", "agarbathi"],
    ["murukku", "முறுக்கு", "murukkku", "murukku packet"],
    ["mixture", "மிக்சர்", "mixer", "mixture packet"],
    ["candy", "மிட்டாய்", "mittai", "toffee"],
]
# Extra product words (brands, household, drinks) so a spoken product is always recognised as a product.
EXTRA_KNOWN = {"colgate", "pepsodent", "closeup", "close up", "lux", "lifebuoy", "hamam", "dove", "pears", "sunsilk", "clinic", "clinic plus",
               "head and shoulders", "pantene", "chik", "vim", "surf", "surf excel", "ariel", "tide", "rin", "harpic", "dettol", "savlon", "santoor",
               "cinthol", "medimix", "fiama", "shampoo", "conditioner", "detergent", "juice", "water", "radish", "lady's finger", "ladys finger",
               "biscuit", "biscuits", "chocolate", "bournvita", "horlicks", "boost", "complan", "tea", "coffee", "pepsi", "coke", "sprite", "fanta", "maaza",
               "bru", "nescafe", "lays", "kurkure", "parle", "britannia", "oreo", "sauce", "ketchup", "jam", "honey", "oats", "cornflakes", "sanitary pad",
               "pen", "pencil", "notebook", "battery", "bulb", "cream", "powder", "oil", "razor", "comb", "mirror", "towel", "broom", "mop", "bucket",
               "முள்ளங்கி", "radish", "பீர்க்கங்காய்", "புடலங்காய்", "பாகற்காய்", "ஜூஸ்", "தண்ணீர்", "ஷாம்பூ", "ஷாம்பு", "கோல்கேட்", "பிஸ்கட்", "சாக்லேட்"}
SYN_INDEX = {}
for _g in SYN_GROUPS:
    for _t in _g:
        SYN_INDEX.setdefault(_t.lower(), []).append(_g)


KNOWN_TOKENS = set()
for _g in SYN_GROUPS:
    for _t in _g:
        KNOWN_TOKENS.add(_t.lower())
KNOWN_TOKENS |= {t.lower() for t in EXTRA_KNOWN}
_KNOWN_SINGLE = set()
for _t in KNOWN_TOKENS:
    for _w in _t.split():
        if len(_w) > 2:
            _KNOWN_SINGLE.add(_w)
_KNOWN_SINGLE -= {"and", "the", "pal", "aam", "gud", "gur", "rai", "rin", "bun", "kela", "seb", "tea", "til", "jam"} | {"packet", "powder", "pocket", "box", "oil", "red", "dry", "green", "black", "all", "purpose", "tooth", "bottle", "leaves", "rice", "water"}
_KNOWN_SINGLE |= {"tea", "jam", "rice", "water", "oil", "powder"}


def is_known_product(name):
    """True when the spoken name is a real product word (soap, Colgate, onion, juice...)."""
    # Tamil vowel signs are not \w in Python, so keep the whole Tamil block or words like முட்டை get cut into pieces
    n = re.sub(r"[^\w\s'\u0b80-\u0bff]", " ", (name or "").lower()).strip()
    if not n:
        return False
    if n in KNOWN_TOKENS:
        return True
    if any(w in _KNOWN_SINGLE or w in KNOWN_TOKENS for w in n.split()):
        return True
    return bool(ai_is_product(n))


# ---------- Optional AI understanding (Gemini). Only used when GEMINI_API_KEY is set in .env. Any failure = fall back to the built-in rules ----------
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
_AI_CACHE = {}


def _gemini_json(prompt, timeout=5):
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
                          headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                          json={"contents": [{"parts": [{"text": prompt}]}],
                                "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}}, timeout=timeout)
        if r.status_code != 200:
            return None
        txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(txt)
    except Exception:
        return None


def ai_is_product(name):
    """Is this spoken phrase something a village shop sells? None = no AI available."""
    k = ("p", (name or "").lower())
    if k in _AI_CACHE:
        return _AI_CACHE[k]
    j = _gemini_json('A shopkeeper in Tamil Nadu spoke this phrase (speech-to-text, may be misheard, may be Tamil, English or Tanglish): "%s". '
                     'Is it the name of a product a small grocery or general store sells (food, vegetables, soap, toothpaste, drinks, stationery, etc.)? '
                     'Reply JSON {"product": true or false}.' % (name or "").replace('"', "'")[:80])
    v = bool(j.get("product")) if isinstance(j, dict) and "product" in j else None
    _AI_CACHE[k] = v
    return v


def ai_clean_sale(text, stock_names):
    """Fix misheard words (shop->soap) and keep only the sale part. Returns a short English sentence like 'soap 2, colgate 1', '' for not-a-sale, None = no AI."""
    k = ("c", (text or "").lower(), tuple(stock_names[:40]))
    if k in _AI_CACHE:
        return _AI_CACHE[k]
    j = _gemini_json('You help a village shop billing app. A shopkeeper spoke (speech-to-text, may be misheard; Tamil, English or Tanglish): "%s". '
                     'Shop stock names: %s. Decide if he is asking to bill items. If yes, return only the items with quantities, product names corrected to the '
                     'most likely real product (for example "shop" is probably "soap"), as: {"sale": true, "text": "soap 2, colgate 1"}. '
                     'If he is talking about anything else, return {"sale": false, "text": ""}.' % ((text or "").replace('"', "'")[:200], ", ".join(stock_names[:40])))
    v = None
    if isinstance(j, dict):
        v = (str(j.get("text", "")) if j.get("sale") else "")
    _AI_CACHE[k] = v
    return v


PRON_FIX = {"shop": "soap", "shap": "soap", "ஷாப்": "soap", "ஷாப்பு": "soap", "சாப்": "soap", "சாப்பு": "soap", "sope": "soap", "sop": "soap"}


def fix_pronunciation(text):
    """Speech-to-text often hears 'soap' as 'shop'. Only used where a product name is expected."""
    return " ".join(PRON_FIX.get(t.lower().strip(",.;!?"), t) for t in (text or "").split())


def canonical_product(name):
    """Known product spelled in Tamil/Tanglish -> its standard name, so the app shows it in the user's language."""
    n = (name or "").strip().lower()
    g = SYN_INDEX.get(n)
    return g[0][0] if g else name


def apply_synonyms(item):
    """Item-oda peyar/alias ethavadhu oru kuzhu-vula irundha, andha kuzhu-vin ellaa peyarum alias-aa serkum."""
    al = item.setdefault("aliases", [])
    have = {a.lower() for a in al} | {item["name"].lower()} | set(name_parts(item["name"]))
    ch = False
    for t in list(have):
        for g in SYN_INDEX.get(t, []):
            for w in g:
                w = w.lower()
                if w not in have:
                    al.append(w)
                    have.add(w)
                    ch = True
    return ch


# ---------- Categories (one level only) ----------
CATEGORIES = ["veg", "fruit", "grocery", "masala", "snacks", "drinks", "soap", "other"]
_MASALA_WORDS = ["தூள்", "மிளகாய்", "கடுகு", "சீரகம்", "புளி", "மிளகு", "மசாலா", "பொடி", "மஞ்சள்", "உப்பு", "வெல்லம்"]
_GROUP_CAT = {"காய்கறிகள்": "veg", "பழங்கள்": "fruit", "மளிகை": "grocery", "மசாலா": "masala", "எண்ணெய் & நெய்": "grocery",
              "பால் & முட்டை": "grocery", "பானங்கள்": "drinks", "தின்பண்டங்கள்": "snacks", "வீட்டு பொருட்கள்": "soap"}
_KW_CAT = [
    ("fruit", ["apple", "orange", "grape", "mango", "papaya", "pomegranate", "banana", "guava", "ஆப்பிள்", "ஆரஞ்சு", "திராட்சை", "மாம்பழம்", "பப்பாளி", "மாதுளை", "வாழைப்பழம்", "கொய்யா"]),
    ("veg", ["onion", "tomato", "potato", "carrot", "beans", "brinjal", "cabbage", "beetroot", "ginger", "garlic", "drumstick", "lemon", "coconut", "வெங்காயம்", "தக்காளி", "உருளை", "கேரட்", "பீன்ஸ்", "கத்திரி", "முட்டைகோஸ்", "இஞ்சி", "பூண்டு", "தேங்காய்"]),
    ("masala", ["masala", "powder", "chilli", "chili", "turmeric", "cumin", "mustard", "pepper", "tamarind", "மசாலா", "தூள்", "பொடி", "மிளகாய்", "மஞ்சள்", "சீரகம்", "கடுகு", "மிளகு", "புளி"]),
    ("soap", ["soap", "shampoo", "paste", "tooth", "detergent", "vim", "brush", "matchbox", "candle", "agarbatti", "camphor", "சோப்பு", "ஷாம்பு", "பற்பசை", "பிரஷ்", "தீப்பெட்டி", "மெழுகு", "ஊதுபத்தி", "கற்பூரம்"]),
    ("snacks", ["chips", "biscuit", "murukku", "mixture", "chocolate", "candy", "kurkure", "lays", "சிப்ஸ்", "பிஸ்கட்", "முறுக்கு", "மிக்சர்", "மிட்டாய்", "சாக்லேட்"]),
    ("drinks", ["tea", "coffee", "cool drink", "water", "juice", "soda", "டீ", "காபி", "குளிர்பானம்", "தண்ணீர்"]),
    ("grocery", ["rice", "dal", "oil", "sugar", "flour", "atta", "maida", "rava", "salt", "milk", "egg", "bread", "curd", "ghee", "noodles", "papad", "அரிசி", "பருப்பு", "எண்ணெய்", "சர்க்கரை", "மாவு", "உப்பு", "பால்", "முட்டை", "ரொட்டி", "தயிர்", "நெய்"]),
]
CAT_BY_NAME = {}


def guess_category(item):
    nm = item.get("name", "")
    if nm in CAT_BY_NAME:
        return CAT_BY_NAME[nm]
    hay = (nm + " " + " ".join(item.get("aliases", []))).lower()
    for cat, kws in _KW_CAT:
        if any(k in hay for k in kws):
            return cat
    return "other"



# ---------- Storage: Postgres (DATABASE_URL set, survives Render restarts) or local files (laptop) ----------
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
_PG = {"conn": None}
_PG_LOCK = threading.RLock()


def _pg_conn():
    import psycopg2
    c = _PG["conn"]
    if c is not None and not c.closed:
        return c
    c = psycopg2.connect(DATABASE_URL, connect_timeout=15)
    c.autocommit = True
    with c.cursor() as cur:
        cur.execute("CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated TIMESTAMPTZ DEFAULT now())")
    _PG["conn"] = c
    return c


def _pg_run(fn):
    """Run fn(cursor); reconnect once if an idle connection was dropped. Never falls back to files."""
    with _PG_LOCK:
        for attempt in (0, 1):
            try:
                with _pg_conn().cursor() as cur:
                    return fn(cur)
            except Exception:
                try:
                    if _PG["conn"] is not None:
                        _PG["conn"].close()
                except Exception:
                    pass
                _PG["conn"] = None
                if attempt == 1:
                    raise


def _kv_get(key, file_path):
    """Stored dict or None. With a DB, a local file is imported once if the DB has nothing yet."""
    if not DATABASE_URL:
        if os.path.exists(file_path):
            with open(file_path, encoding="utf-8") as f:
                return json.load(f)
        return None

    def q(cur):
        cur.execute("SELECT value FROM kv WHERE key = %s", (key,))
        r = cur.fetchone()
        return r[0] if r else None
    v = _pg_run(q)
    if v is not None:
        return json.loads(v)
    if os.path.exists(file_path):
        with open(file_path, encoding="utf-8") as f:
            d = json.load(f)
        _kv_set(key, d, file_path)
        return d
    return None


def _kv_set(key, data, file_path):
    if not DATABASE_URL:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = file_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, file_path)
        return
    txt = json.dumps(data, ensure_ascii=False)
    _pg_run(lambda cur: cur.execute(
        "INSERT INTO kv (key, value, updated) VALUES (%s, %s, now()) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated = now()", (key, txt)))


def _acct_file(acct=None):
    acct = acct or CUR_ACCT.get()
    if not re.fullmatch(r"\d{10}", acct or ""):
        raise PermissionError("no account")
    os.makedirs(DATA_DIR, exist_ok=True)
    return os.path.join(DATA_DIR, "acct_" + acct + ".json")


def blank_data():
    """A new shop starts completely empty: no items, no customers, no sales."""
    return {"items": [], "sales": [], "udhaar": {}, "customers": {}, "expenses": [], "wastage": [],
            "written_off": 0, "settings": {}, "units_v2": True}


def load_stock():
    path = _acct_file()
    key = "acct_" + os.path.basename(path)[5:-5]
    data = _kv_get(key, path)
    if data is None:
        data = blank_data()
        _kv_set(key, data, path)
    # Pazhaya stock.json-ku pudhu fields serkkurom
    changed = False
    for key, default in (("udhaar", {}), ("sales", []), ("customers", {}),
                         ("expenses", []), ("wastage", []), ("written_off", 0), ("settings", {})):
        if key not in data:
            data[key] = default
            changed = True
    for item in data["items"]:
        if "price" not in item:
            item["price"] = starter_price(item["name"])
            changed = True
        if "cost_price" not in item:
            item["cost_price"] = None  # unknown: profit kanakku-la serka maattom, "theriyadhu" nu kaattuvom
            changed = True
        if "min_stock" not in item:
            item["min_stock"] = 5
            changed = True
    # One-time: sariyana unit (soap=piece, arisi=kg ...). Oru thadavai mattum, apram un unit-a thodaadhu.
    if not data.get("units_v2"):
        UNIT_FIX = [(("soap", "சோப்பு"), "piece"), (("rice", "அரிசி"), "kg"), (("milk", "பால்"), "packet"),
                    (("chips", "சிப்ஸ்"), "packet"), (("bread", "ரொட்டி"), "piece"), (("egg", "முட்டை"), "piece"),
                    (("oil", "எண்ணெய்"), "litre"), (("sugar", "சர்க்கரை"), "kg"), (("biscuit", "பிஸ்கட்"), "packet")]
        for item in data["items"]:
            nm = item["name"].lower()
            for keys, u in UNIT_FIX:
                if any(k in nm or k in item["name"] for k in keys):
                    item["unit"] = u
                    break
            else:
                if not item.get("unit"):
                    item["unit"] = "piece"
        data["units_v2"] = True
        changed = True
    for item in data["items"]:
        if not item.get("unit"):
            item["unit"] = "piece"
            changed = True
        if ensure_alias_parts(item):
            changed = True
        if "category" not in item:
            item["category"] = guess_category(item)
            changed = True
    for cname, cval in list(data["customers"].items()):
        if not isinstance(cval, dict):  # pazhaya format: name -> phone string
            data["customers"][cname] = {"phone": cval, "limit": 0}
            changed = True
        elif "limit" not in cval:
            cval["limit"] = 0
            changed = True
    if changed:
        save_stock(data)
    return data


def save_stock(data):
    path = _acct_file()
    _kv_set("acct_" + os.path.basename(path)[5:-5], data, path)


# ---------- Accounts + devices (demo-level security): data/accounts.json ----------
def _acct_db():
    p = os.path.join(DATA_DIR, "accounts.json")
    d = _kv_get("accounts", p)
    return d if d is not None else {"accounts": {}, "devices": {}}


def _acct_db_save(db):
    _kv_set("accounts", db, os.path.join(DATA_DIR, "accounts.json"))


def find_number(tokens):
    """Digits-a mun preference; illana Tamil/English number word. Default 1.
    ('அரிசி ஒரு 10 kg' la 'ஒரு' filler, 10 dhaan quantity.)"""
    for t in tokens:
        if t.isdigit():
            return int(t), t
    for t in tokens:
        if t in TAMIL_NUMBERS and t not in FILLER:
            return TAMIL_NUMBERS[t], t
    return 1, None


def guess_unit(sent, default):
    low = sent.lower()
    if re.search(r"\b(kg|kilo|kilogram)\b", low) or "கிலோ" in sent:
        return "kg"
    return default


def has_any(text, low, words):
    return any(w in low or w in text for w in words)



# ---------- Pronunciation tolerance: sound-close words-um onnu-nu eduthukkum ----------
_TA_MAP = str.maketrans({"ள": "ல", "ழ": "ல", "ண": "ந", "ன": "ந", "ற": "ர", "ஜ": "ச", "ஷ": "ச", "ஸ": "ச", "ஹ": "க", "ட": "த",
                         "ா": "", "ீ": "ி", "ூ": "ு", "ே": "ெ", "ோ": "ொ", "ை": "ெ", "ஆ": "அ", "ஈ": "இ", "ஊ": "உ", "ஏ": "எ",
                         "ஓ": "ஒ", "ஃ": "", "்": "", "ங": "க", "ஞ": "ச"})
_LAT_SUBS = [("ck", "k"), ("zh", "l"), ("ph", "f"), ("sh", "s"), ("ch", "s"), ("th", "t"), ("dh", "t"), ("bh", "p"), ("kh", "k"),
             ("gh", "k"), ("ee", "i"), ("ii", "i"), ("oo", "u"), ("uu", "u"), ("aa", "a"), ("ai", "a"), ("au", "u"), ("ou", "u"),
             ("ay", "a"), ("ey", "i"), ("x", "ks")]
_LAT_TR = str.maketrans({"g": "k", "d": "t", "b": "p", "w": "v", "j": "s", "c": "s", "q": "k", "z": "s", "e": "i", "o": "u", "y": "i", "f": "p"})
_TAMIL_CH = re.compile(r"[\u0b80-\u0bff]")


@functools.lru_cache(maxsize=None)
def canon(tok):
    """Pronunciation-hash: thakkali/takkali/தக்காளி, seeni/jeeni/cheeni pondra sound-close varthaigal ore hash."""
    t = tok.lower().strip(",.;!?\u0022'-")
    if _TAMIL_CH.search(t):
        t = re.sub(r"[^\u0b80-\u0bff]", "", t).translate(_TA_MAP)
    else:
        t = re.sub(r"[^a-z]", "", t)
        for a, b in _LAT_SUBS:
            t = t.replace(a, b)
        t = t.translate(_LAT_TR).replace("h", "")
    return re.sub(r"(.)\1+", r"\1", t)


def _lev1(a, b):
    """True if edit distance <= 1."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = j = 0
    diff = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1; j += 1
        else:
            diff += 1
            if diff > 1:
                return False
            if len(a) == len(b):
                i += 1; j += 1
            else:
                j += 1
    return diff + (len(b) - j) + (len(a) - i) <= 1


def _command_words():
    out = set()
    for coll in (UNIT_WORDS, UDHAAR_WORDS, UDHAAR_QUERY_WORDS, UDHAAR_PAY_WORDS, SUMMARY_WORDS, MONEY_WORDS, COST_WORDS,
                 SELL_WORDS, EXPENSE_WORDS, WASTE_WORDS, STOCK_QUERY_WORDS, FILLER, RESTOCK_WORDS, ADD_TRIGGERS, NEW_WORDS,
                 ITEM_WORDS, ADD_FILLER, TAMIL_NUMBERS.keys(), GREET_TOK, HOW_TOK, THANKS_TOK, BYE_TOK, CHAT_PAD,
                 Q_TIME, Q_CLOCK, Q_DATE, Q_DAY, Q_YEAR, Q_PROFIT, Q_SALES, Q_KADAN, Q_STOCKW, Q_LOW, Q_PRICE, Q_MONTH, Q_WEEK,
                 Q_GENERIC):
        out.update(w.lower() for w in coll)
    return out


_CMD_CANON = None


def normalize_command_words(text, items):
    """Command vaarthai sound-close-a pesinaa (e.g. 'thedhi', 'kuduu', 'seelavu') adhai sariyaana vaarthaiyaa maatrum.
    Item alias / number / ellaame exact-a irundha thodaadhu. Randu vaarthai ore hash-na maatraadhu (guess panna maattom)."""
    global _CMD_CANON
    if _CMD_CANON is None:
        _CMD_CANON = {}
        for w in sorted(_command_words()):
            c = canon(w)
            if len(c) >= 4 and not w.isdigit():
                _CMD_CANON.setdefault(c, []).append(w)
    known_alias = {a.lower() for it in items for a in it["aliases"]}
    cmds = _command_words()
    out = []
    for tok in text.split():
        bare = tok.strip(",.;!?\u0022'").lower()
        if bare in cmds or bare in known_alias or bare.isdigit() or len(canon(bare)) < 4:
            out.append(tok); continue
        cand = _CMD_CANON.get(canon(bare), [])
        out.append(cand[0] if len(cand) == 1 or (cand and all(canon(x) == canon(cand[0]) for x in cand)) else tok)
    return " ".join(out)


# ---------- Multi-item parsing ----------
def find_alias_spans(tokens, items, fuzzy=True):
    """Token list-la ella item alias-um thedum. Longest alias first, overlap illa.
    Returns [(start, end, item)] token-index spans, start-order-la."""
    low_tokens = [t.lower() for t in tokens]
    cands = []  # (start, end, item, aliaslen)
    for item in items:
        for alias in item["aliases"]:
            a = alias.lower().split()
            n = len(a)
            for i in range(len(tokens) - n + 1):
                if low_tokens[i:i + n] == a:
                    cands.append((i, i + n, item, len(alias)))
    cands.sort(key=lambda c: (-c[3], c[0]))  # longest alias first
    chosen, used = [], set()
    for s, e, item, alen in cands:
        if any(i in used for i in range(s, e)):
            continue
        chosen.append((s, e, item))
        used.update(range(s, e))
    if fuzzy:
        chosen = _fuzzy_extend(tokens, items, chosen, used)
    chosen.sort(key=lambda c: c[0])
    return chosen


def _fuzzy_extend(tokens, items, chosen, used):
    """Exact match illaadha tokens-ku sound-close alias thedum (pronunciation hash). Rendu item-ku poruntha (sandhegam) na eduthukkaadhu.
    Multi-word alias ('luks soap') ore-oru exact single-word match-a (soap) maatri vidum."""
    skip = _command_words()
    ok = lambda j: tokens[j].strip(",.;!?").lower() not in skip and not tokens[j].strip(",.;!?").isdigit() and len(canon(tokens[j])) >= 3
    idx = {}
    for it in items:
        for a in it["aliases"]:
            key = tuple(canon(w) for w in a.split())
            if key and all(key):
                idx.setdefault(key, set()).add(it["name"])
    by_name = {it["name"]: it for it in items}
    chosen = list(chosen)
    used = set(used)
    single = {c[0]: c for c in chosen if c[1] - c[0] == 1}
    for n in (3, 2, 1):
        for i in range(len(tokens) - n + 1):
            win = list(range(i, i + n))
            if n == 1 and win[0] in used:
                continue
            if any(j in used and (n == 1 or j not in single) for j in win):
                continue
            if any(not ok(j) for j in win if j not in used):
                continue
            if n > 1 and all(j in used for j in win):
                continue
            key = tuple(canon(tokens[j]) for j in win)
            names = set(idx.get(key, set()))
            if not names and n == 1 and len(key[0]) >= 7:
                for k, v in idx.items():
                    if len(k) == 1 and len(k[0]) >= 7 and _lev1(k[0], key[0]):
                        names |= v
            if len(names) == 1:
                if n > 1:
                    chosen = [c for c in chosen if not (c[0] in win and c[1] - c[0] == 1)]
                chosen.append((i, i + n, by_name[next(iter(names))]))
                used.update(win)
    return chosen


def extract_items(text, items):
    """Items said in one sentence. Commas/semicolons separate the shopkeeper's phrases, so each phrase is read on its own
    (a number before a comma belongs to the word before it, not to the next product)."""
    parts = [p for p in re.split(r"[¦,;\n]+", text) if p.strip()]
    if len(parts) < 2:
        return _extract_items_one(text, items)
    found, left = [], []
    for p_ in parts:
        f_, l_ = _extract_items_one(p_, items)
        found += f_
        if l_:
            left.append(l_)
    return found, " ".join(left).strip()


def _extract_items_one(text, items):
    """Oru vaarthai-la irundhu neraya items-a pirikkum (punctuation venam).
    Quantity rule: alias-ku aprm, adutha item-ku mun vara number = adhu intha item-udhu.
    Appuram illana, alias-ku neer mun irukkura number. ('soap 2', '2 soap' rendume ok.)
    Returns (found, leftover) - leftover = edhum match aagatha words."""
    tokens = [t.strip(",.;!?\u0022'") for t in re.split(r"\s+", text)]
    tokens = [t for t in tokens if t]
    spans = find_alias_spans(tokens, items)
    if not spans:
        return [], " ".join(tokens)
    # Sentence pattern: "2 soap 3 chips" (number mun) vs "soap 2 arisi 3" (number pin).
    # First alias-ku mun number irundha -> number-before pattern.
    _pre = tokens[max(0, spans[0][0] - 3):spans[0][0]]
    _isn = lambda t: t.isdigit() or (t in TAMIL_NUMBERS and t not in FILLER) or t in ("oru", "ஒரு")
    pattern_before = bool(_pre) and (_isn(_pre[-1]) or (len(_pre) > 1 and _isn(_pre[-2]) and _pre[-1].lower() in UNIT_CANON))
    found = []
    covered = set()
    for idx, (s, e, item) in enumerate(spans):
        next_start = spans[idx + 1][0] if idx + 1 < len(spans) else len(tokens)
        prev_end = spans[idx - 1][1] if idx > 0 else 0
        if pattern_before:
            qty, hit = find_number(tokens[max(prev_end, s - 2):s])
            if not hit:
                qty, hit = find_number(tokens[e:next_start])
        else:
            qty, hit = find_number(tokens[e:next_start])
            if not hit:
                qty, hit = find_number(tokens[prev_end:s])
        if pattern_before:
            unit_window = " ".join(tokens[prev_end:e])  # "2 kg soap": unit number-oda mun varum
        else:
            unit_window = " ".join(tokens[s:min(e + 2, next_start)])
        found.append({"name": item["name"], "qty": qty,
                      "unit": guess_unit(unit_window, item["unit"]),
                      "stock": item["stock"], "price": item.get("price", 0),
                      "heard": " ".join(tokens[prev_end:next_start]).strip(), "new": False})
        covered.update(range(prev_end, next_start))
    leftover = " ".join(t for i, t in enumerate(tokens) if i not in covered).strip()
    return found, leftover


def unknown_chunks(text, items):
    """Stock-la illatha, sollappatta pearkal: [{name, qty, unit}] (sale-la silently drop aagakoodadhu)."""
    tokens = [t.strip(",.;!?\u0022'") for t in text.split()]
    tokens = [t for t in tokens if t]
    spans = find_alias_spans(tokens, items)
    covered = set()
    for s, e, _ in spans:
        covered.update(range(s, e))
    drop = (set(FILLER) | set(TAMIL_NUMBERS.keys()) | set(UNIT_WORDS) | set(RESTOCK_WORDS)
            | set(ADD_FILLER) | set(MONEY_WORDS) | {"and", "மற்றும்", "bill", "பில்", "¦"})
    chunks, cur = [], []   # cur = [(idx, token)]
    def flush():
        if cur:
            chunks.append(list(cur)); cur.clear()
    for i, t in enumerate(tokens):
        if i in covered or t.isdigit() or t in TAMIL_NUMBERS:
            flush(); continue
        if t.lower() in drop or t in drop:
            continue
        cur.append((i, t))
    flush()
    out = []
    for ch in chunks:
        first, last = ch[0][0], ch[-1][0]
        qty = None
        after = [t for t in tokens[last + 1:last + 4]]
        for k, t in enumerate(after):
            if (last + 1 + k) in covered:
                break
            if t.isdigit() or t in TAMIL_NUMBERS:
                qty = int(t) if t.isdigit() else TAMIL_NUMBERS[t]
                break
        if qty is None and first >= 1:
            for j in (first - 1, first - 2):
                if j >= 0 and j not in covered and (tokens[j].isdigit() or tokens[j] in TAMIL_NUMBERS):
                    qty = int(tokens[j]) if tokens[j].isdigit() else TAMIL_NUMBERS[tokens[j]]
                    break
        unit = "piece"
        cand = [last + 1, last + 2]
        if first >= 1:
            cand.append(first - 1)
        for j in cand:
            if 0 <= j < len(tokens) and j not in covered and tokens[j].lower() in UNIT_CANON:
                unit = UNIT_CANON[tokens[j].lower()]
                break
        if qty is None:   # qty sollala = item illa, casual pechu
            continue
        out.append({"name": " ".join(t for _, t in ch), "qty": qty or 1, "unit": unit})
    return out


GENERIC_WORDS = {"soap", "சோப்பு", "சோப்", "shampoo", "ஷாம்பூ", "paste", "பேஸ்ட்", "powder", "பவுடர்", "oil", "எண்ணெய்",
                 "biscuit", "biscuits", "பிஸ்கட்", "chips", "சிப்ஸ்", "tea", "coffee", "காபி", "டீ", "cream", "கிரீம்"}


def brand_guard(text, items, found):
    """'Lux soap 2' when only generic 'soap' is in stock: do NOT sell it as plain soap.
    Returns (kept_items, extra_missing)."""
    tokens = [t.strip(",.;!?\u0022'") for t in text.split()]
    tokens = [t for t in tokens if t]
    spans = find_alias_spans(tokens, items)
    covered = set()
    for a, b, _ in spans:
        covered.update(range(a, b))
    skip = (set(FILLER) | set(TAMIL_NUMBERS.keys()) | set(UNIT_WORDS) | set(RESTOCK_WORDS) | set(ADD_FILLER)
            | set(MONEY_WORDS) | {"and", "மற்றும்", "bill", "பில்", "the", "a", "of"} | _command_words())
    drop_names, extra = set(), []
    for a, b, it in spans:
        if b - a != 1 or tokens[a].lower() not in GENERIC_WORDS or a < 1:
            continue
        p = a - 1
        pt = tokens[p]
        if p in covered or pt.isdigit() or pt in TAMIL_NUMBERS or pt.lower() in skip or pt in skip or len(pt) < 2:
            continue
        got = next((f for f in found if f["name"] == it["name"]), None)
        if got is None:
            continue
        drop_names.add(it["name"])
        extra.append({"name": pt + " " + tokens[a], "qty": got["qty"], "unit": got.get("unit", "piece")})
    return [f for f in found if f["name"] not in drop_names], extra


def clean_new_item_name(sent):
    """Restock-la theriyatha item: number, filler, trigger words-a neeki peru edukkum."""
    drop = set(FILLER) | set(RESTOCK_WORDS) | set(TAMIL_NUMBERS.keys()) | set(UNIT_WORDS) | set(ADD_FILLER)
    tokens = [t.strip(",.;!?\u0022'") for t in re.split(r"\s+", sent) if t]
    tokens = [t for t in tokens if t]
    keep = [t for t in tokens if not t.isdigit() and t.lower() not in drop and t not in drop]
    return " ".join(keep).strip()


def clean_person_name(sent):
    """'Murugan-ku 200 udhaar' la irundhu 'murugan' edukkum."""
    drop = (set(UDHAAR_WORDS) | set(UDHAAR_QUERY_WORDS) | set(UDHAAR_PAY_WORDS)
            | set(TAMIL_NUMBERS.keys()) | set(MONEY_WORDS) | set(FILLER))
    tokens = [t for t in re.split(r"\s+", sent) if t]
    keep = [t for t in tokens if not t.isdigit() and t.lower() not in drop and t not in drop]
    name = " ".join(keep).strip().lower()
    for suf in NAME_SUFFIXES:
        if name.endswith(suf) and len(name) > len(suf) + 1:
            name = name[: -len(suf)]
            break
    return name.strip(" -")


def item_text(i):
    u = i.get("unit") or "piece"
    return f"{i['qty']} {'' if u == 'piece' else u + ' '}{i['name']}"


def today_summary_text(data):
    today = now_ist().date().isoformat()
    sales = [s for s in data["sales"] if str(s.get("ts", "")).startswith(today)]
    total = sum(s.get("total", 0) for s in sales)
    text = f"இன்று {len(sales)} விற்பனை, மொத்தம் {total} ரூபாய்."
    return text


def item_cost_map(data):
    return {i["name"]: i for i in data["items"]}


def last_pay_info(entry):
    """Last 'pay' entry: (amount, date str, days ago). Illana None."""
    pays = [e for e in entry.get("entries", []) if e.get("kind") == "pay" and e.get("ts")]
    if not pays:
        return None
    last = pays[-1]
    try:
        d = datetime.date.fromisoformat(str(last["ts"])[:10])
        days = (now_ist().date() - d).days
    except ValueError:
        days = None
    return {"amount": last.get("amount", 0), "date": str(last["ts"])[:10], "days_ago": days}


def stock_status(item):
    """red = min_stock-la paadhi illa adhukku kammi, yellow = min_stock-ku kammi, green = podhum."""
    ms = item.get("min_stock", 5)
    if item["stock"] <= ms / 2:
        return "red"
    if item["stock"] < ms:
        return "yellow"
    return "green"


def dashboard_data(data, period, day=""):
    """period: today | week | month. day=YYYY-MM-DD na andha oru thedi mattum. Full P&L: sales, cost, gross, expense+loss, net, margin."""
    today = now_ist().date()
    if day:
        start_s = day
        end_s = day
    else:
        if period == "week":
            start = today - datetime.timedelta(days=today.weekday())
        elif period == "month":
            start = today.replace(day=1)
        elif period == "yesterday":
            start = today - datetime.timedelta(days=1)
        else:
            start = today
        start_s = start.isoformat()
        end_s = start_s if period == "yesterday" else "9999-12-31"
    sales = [s for s in data["sales"] if start_s <= str(s.get("ts", ""))[:10] <= end_s]
    total = sum(s.get("total", 0) for s in sales)
    items_by_name = item_cost_map(data)
    cost_total = 0
    cost_unknown_names = set()
    per_item = {}
    for s in sales:
        for it in s.get("items", []):
            d = per_item.setdefault(it["name"], {"qty": 0, "amount": 0, "cost": 0, "cost_known": True})
            q = it.get("qty", 0)
            d["qty"] += q
            d["amount"] += q * it.get("price", 0)
            d["unit"] = it.get("unit") or d.get("unit") or "piece"
            # bills saved after build 3002 carry their own cost; older bills have no "cost" key and use the current cost
            cp = it["cost"] if "cost" in it else items_by_name.get(it["name"], {}).get("cost_price")
            if cp is None:
                d["cost_known"] = False
                cost_unknown_names.add(it["name"])
            else:
                d["cost"] += q * cp
                cost_total += q * cp
    expense_total = 0
    wastage = [w for w in data["wastage"] if start_s <= str(w.get("ts", ""))[:10] <= end_s]
    loss_total = sum(w.get("loss", 0) for w in wastage)
    gross = total - cost_total
    net = gross - expense_total - loss_total
    margin_pct = round(gross / total * 100, 1) if total else 0
    sold_all = sorted(({"name": n, "qty": d["qty"], "unit": d.get("unit", "piece"), "amount": d["amount"]}
                       for n, d in per_item.items()), key=lambda x: -x["amount"])
    top = sorted(({"name": n, **d} for n, d in per_item.items()), key=lambda x: -x["amount"])[:5]
    # Margin extremes: cost therinja items mattum
    with_margin = []
    for n, d in per_item.items():
        if d["cost_known"] and d["amount"] > 0:
            m = d["amount"] - d["cost"]
            with_margin.append({"name": n, "margin": m, "margin_pct": round(m / d["amount"] * 100, 1)})
    high = max(with_margin, key=lambda x: x["margin_pct"], default=None)
    lowm = min(with_margin, key=lambda x: x["margin_pct"], default=None)
    alerts = [{"name": i["name"], "stock": max(i["stock"], 0), "unit": i["unit"],
               "min_stock": i.get("min_stock", 5), "status": stock_status(i)}
              for i in data["items"] if stock_status(i) != "green"]
    return {"period": period, "from": start_s, "to": min(end_s, today.isoformat()),
            "sales_count": len(sales), "total": total,
            "cost_total": cost_total, "cost_unknown": sorted(cost_unknown_names),
            "gross": gross, "expense_total": expense_total, "loss_total": loss_total,
            "net": net, "margin_pct": margin_pct,
            "cost_share": round(cost_total / total * 100) if total else 0,
            "top_items": top, "items_sold": sold_all, "margin_high": high, "margin_low": lowm,
            "low_stock": alerts, "alert_red": sum(1 for a in alerts if a["status"] == "red"),
            "alert_yellow": sum(1 for a in alerts if a["status"] == "yellow")}


# Smalltalk / vanakkam: stock flow-kulla poga koodadhu
GREET_TOK = {"hello", "hi", "hey", "hai", "helo", "hallo", "hii", "hiii", "vanakkam", "vanakam", "வணக்கம்", "வணக்கங்க",
             "namaste", "good", "morning", "evening", "afternoon", "night", "gm"}
HOW_TOK = {"how", "are", "you", "epdi", "eppadi", "ippadi", "irukka", "irukeenga", "irukinga", "irukkeenga", "irukkinga",
           "எப்படி", "இருக்க", "இருக்கீங்க", "இருக்கிங்க", "இருக்கிறீங்க", "நலமா", "nalama"}
THANKS_TOK = {"thanks", "thank", "thankyou", "nandri", "நன்றி", "நன்றிங்க", "நன்றிகள்"}
BYE_TOK = {"bye", "tata", "ta-ta", "goodbye"}
CHAT_PAD = {"da", "டா", "anna", "அண்ணா", "sir", "ma", "மா", "bro", "please", "ok", "okay", "ஓகே", "and", "நீங்க", "neenga", "நீ", "nee"}


def smalltalk_reply(text, items, lang="ta"):
    en = (lang == "en")
    toks = [t.strip(",.;!?\u0022'").lower() for t in text.split()]
    toks = [t for t in toks if t]
    if not toks or any(t.isdigit() or t in TAMIL_NUMBERS for t in toks):
        return None
    if find_alias_spans(text.split(), items):
        return None
    allowed = GREET_TOK | HOW_TOK | THANKS_TOK | BYE_TOK | CHAT_PAD
    if not all(t in allowed for t in toks):
        return None
    s = set(toks)
    if s & HOW_TOK:
        return "I'm good! What do you need?" if en else "நல்லா இருக்கேன்! உங்களுக்கு என்ன வேணும்?"
    if s & THANKS_TOK:
        return "You're welcome! Anything else?" if en else "பரவாயில்லை! வேறு என்ன வேணும்?"
    if s & BYE_TOK:
        return "OK, see you later!" if en else "சரி, பிறகு பார்க்கலாம்!"
    if s & GREET_TOK:
        return "Hi, I'm Anon, welcome!" if en else "வணக்கம், நான் அனான். வரவேற்கிறேன்!"
    return None


# ---------- Voice questions (answer mattum, ethaiyum save panna maattom) ----------
Q_TIME = {"time", "neram", "நேரம்", "மணி", "mani", "date", "தேதி", "thethi", "theti", "naal", "நாள்", "day", "kizhamai", "கிழமை"}
Q_CLOCK = {"time", "neram", "நேரம்", "மணி", "mani", "clock", "நேரமாச்சு", "maniyaachu"}
Q_DATE = {"date", "தேதி", "thethi", "theti", "tarikh", "dhethi"}
Q_DAY = {"day", "kizhamai", "கிழமை", "naal", "நாள்", "kilamai"}
Q_YEAR = {"year", "வருடம்", "varusham", "வருஷம்", "ஆண்டு", "varudam"}
Q_PROFIT = {"profit", "laabam", "labam", "laabham", "லாபம்", "லாபமா"}
Q_SALES = {"sales", "sale", "vitpanai", "விற்பனை", "bill", "bills", "பில்", "business", "vyaparam", "வியாபாரம்"}
Q_KADAN = {"kadan", "udhaar", "udhar", "udaar", "கடன்", "உதார்", "baaki", "பாக்கி", "pending", "due", "outstanding", "கடனா"}
Q_STOCKW = {"stock", "ஸ்டாக்", "iruku", "irukku", "irukka", "இருக்கு", "இருக்கா", "ethana", "எத்தனை", "evlo", "எவ்வளவு",
            "எவ்வளோ", "how", "many", "much", "left", "meedham", "மீதம்", "quantity"}
Q_LOW = {"low", "kammi", "kuraivu", "குறைவு", "கம்மி", "theerndha", "தீர்ந்த", "vaanga", "வாங்க", "buy", "shortage", "finish"}
Q_PRICE = {"price", "vilai", "விலை", "rate"}
Q_MONTH = {"month", "mathaththu", "மாதம்", "monthly"}
Q_WEEK = {"week", "vaaram", "வாரம்", "weekly"}
Q_GENERIC = {"mottha", "mottham", "total", "மொத்த", "மொத்தம்", "மொத்தமா", "all", "overall", "inniku", "today", "innaiku",
             "இன்னைக்கு", "இன்று", "enna", "what", "is", "the", "how", "much", "are", "my", "evlo", "எவ்வளவு", "of", "a", "tell", "me",
             "show", "kaattu", "sollu", "list", "customers", "customer", "ellam", "எல்லாம்"}
TA_DAYS = ["திங்கட்கிழமை", "செவ்வாய்க்கிழமை", "புதன்கிழமை", "வியாழக்கிழமை", "வெள்ளிக்கிழமை", "சனிக்கிழமை", "ஞாயிற்றுக்கிழமை"]
TA_MONTHS = ["ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்", "செப்டம்பர்", "அக்டோபர்", "நவம்பர்", "டிசம்பர்"]


def _stem(tok, stems, skip=()):
    return any(tok.startswith(x) for x in stems) and not any(tok.startswith(x) for x in skip)


WEEK_STEMS = ("week", "vaar", "வார", "vaaram", "vara")
MONTH_STEMS = ("month", "maatha", "maadha", "madha", "maasa", "maatham", "மாத", "மாச", "mathath")
MONTH_SKIP = ("மாதிரி", "maathiri", "mathiri", "madhiri")
TODAY_STEMS = ("today", "inniku", "innaiku", "இன்னைக்கு", "இன்று", "indru", "inru", "இன்றைக்கு")
EXP_STEMS = ("selavu", "செலவ", "expens", "spend", "spent", "kharch", "selaav", "cost", "செலவா", "selavaa")
PROFIT_STEMS = ("profit", "laab", "lab", "லாப", "margin")
SALES_STEMS = ("sale", "sold", "sell", "vitp", "vitr", "விற்ப", "விற்ற", "vyaab", "வியாப", "business", "income", "varum", "வருமான",
               "collection", "vandhu", "vanthu", "வந்து", "vandha", "bill", "பில்", "revenue", "turnover", "vasool", "வசூல்", "earn", "vittu", "விட்டு")
ASK_STEMS = ("evlo", "evl", "எவ்", "எவ்வ", "எவ்ள", "evvalavu", "evalo", "how", "much", "what", "enna", "என்ன", "total", "mottha", "மொத்த",
             "sollu", "சொல்", "kaattu", "காட்டு", "show", "tell", "ethana", "எத்தன", "kamm", "report", "summary")


def _period_of(toks):
    if any(_stem(t, MONTH_STEMS, MONTH_SKIP) for t in toks):
        return "month"
    if any(_stem(t, WEEK_STEMS) for t in toks):
        return "week"
    return "today"


def _money_kind(toks, ts):
    if any(_stem(t, EXP_STEMS) for t in toks):
        return "expense"
    if any(_stem(t, PROFIT_STEMS) for t in toks):
        return "profit"
    return "sales"


def _is_money_query(toks, ts):
    """Sales / profit / expense questions for today, this week or this month, in Tamil, Tanglish or English."""
    if any(t.isdigit() or t in TAMIL_NUMBERS for t in toks):
        return False
    kind_hit = any(_stem(t, EXP_STEMS + PROFIT_STEMS + SALES_STEMS) for t in toks)
    period_hit = any(_stem(t, WEEK_STEMS + MONTH_STEMS + TODAY_STEMS, MONTH_SKIP) for t in toks)
    ask_hit = any(_stem(t, ASK_STEMS) for t in toks)
    if len(toks) > 9:
        return False
    return (kind_hit and (period_hit or ask_hit or len(toks) <= 2)) or (period_hit and ask_hit)


def _fmt_time(now):
    h = now.hour % 12 or 12
    return f"{h}:{now.minute:02d} {'AM' if now.hour < 12 else 'PM'}"


def answer_question(text, low, data, lang):
    en = (lang == "en")
    toks = [t.strip(",.;!?\u0022'").lower() for t in text.split()]
    toks = [t for t in toks if t]
    if not toks:
        return None
    ts = set(toks)
    if any(t.isdigit() or t in TAMIL_NUMBERS for t in toks):
        return None
    spans = find_alias_spans(text.split(), data["items"])
    period = _period_of(toks)
    p_en = {"today": "Today", "week": "This week", "month": "This month"}[period]
    p_ta = {"today": "இன்று", "week": "இந்த வாரம்", "month": "இந்த மாதம்"}[period]

    def ans(ta_text, en_text):
        return {"intent": "answer", "text": en_text if en else ta_text, "items": [], "skipped": []}

    asks_month = bool(ts & Q_MONTH) and bool(ts & {"enna", "என்ன", "what", "which"}) and not (ts & (Q_SALES | Q_PROFIT | Q_KADAN | set(EXPENSE_WORDS)))
    if (ts & (Q_CLOCK | Q_DATE | Q_DAY | Q_YEAR) or asks_month) and not spans and not (ts & (Q_SALES | Q_PROFIT | Q_KADAN)):
        # Kettadhai mattum solrom: neram / thethi / naal / maadham / varusham. Veru ethuvum serkaadhu.
        now = now_ist()
        pta, pen = [], []
        if ts & Q_CLOCK:
            pta.append(f"இப்போது மணி {_fmt_time(now)}."); pen.append(f"It is {_fmt_time(now)}.")
        if ts & Q_DATE:
            pta.append(f"இன்றைய தேதி {now.day} {TA_MONTHS[now.month - 1]} {now.year}."); pen.append(f"Today's date is {now.day} {now.strftime('%B %Y')}.")
        if ts & Q_DAY and not (ts & Q_DATE and "naal" in ts and not ts & {"day", "kizhamai", "கிழமை", "நாள்"} and False):
            pta.append(f"இன்று {TA_DAYS[now.weekday()]}."); pen.append(f"Today is {now.strftime('%A')}.")
        if asks_month:
            pta.append(f"இது {TA_MONTHS[now.month - 1]} மாதம்."); pen.append(f"It is {now.strftime('%B')}.")
        if ts & Q_YEAR:
            pta.append(f"இது {now.year} ஆண்டு."); pen.append(f"It is the year {now.year}.")
        if pta:
            return ans(" ".join(pta), " ".join(pen))
    if not spans and _is_money_query(toks, ts):
        kind = _money_kind(toks, ts)
        d = dashboard_data(data, period)
        if kind == "expense":
            loss, cost = d["loss_total"] + d["expense_total"], d["cost_total"]
            return ans(f"{p_ta} செலவு {loss} ரூபாய் (நஷ்டம் மற்றும் பதிவான செலவு). விற்ற பொருட்களின் வாங்கிய விலை {cost} ரூபாய்.",
                       f"{p_en} expenses: ₹{loss} (damage loss and recorded expenses). Cost price of items sold: ₹{cost}.")
        if kind == "profit":
            g, n = d["gross"], d["net"]
            return ans(f"{p_ta} லாபம் {g} ரூபாய். நஷ்டம் கழித்து நிகர லாபம் {n} ரூபாய்.",
                       f"{p_en} gross profit is ₹{g}. After loss, net profit is {'-' if n < 0 else ''}₹{abs(n)}.")
        return ans(f"{p_ta} {d['sales_count']} பில், மொத்த விற்பனை {d['total']} ரூபாய்.",
                   f"{p_en}: {d['sales_count']} bills, total sales ₹{d['total']}.")
    if ts & Q_PROFIT and not spans:
        d = dashboard_data(data, period)
        g, n = d["gross"], d["net"]
        return ans(f"{p_ta} லாபம் {g} ரூபாய். நஷ்டம் கழித்து நிகர லாபம் {n} ரூபாய்.",
                   f"{p_en} gross profit is ₹{g}. After loss, net profit is {'-' if n < 0 else ''}₹{abs(n)}.")
    if ts & Q_SALES and not spans:
        d = dashboard_data(data, period)
        return ans(f"{p_ta} {d['sales_count']} பில், மொத்த விற்பனை {d['total']} ரூபாய்.",
                   f"{p_en}: {d['sales_count']} bills, total sales ₹{d['total']}.")
    # Stock: low stock / buy list
    if ts & Q_LOW and (ts & Q_STOCKW or "stock" in low or "ஸ்டாக்" in text) and not spans:
        low_items = [i for i in data["items"] if i["stock"] <= i.get("min_stock", 5)]
        low_items.sort(key=lambda i: i["stock"] / max(i.get("min_stock", 5), 1))
        if not low_items:
            return ans("எல்லா பொருட்களும் போதுமான அளவில் உள்ளன.", "All items have enough stock.")
        top = low_items[:8]
        ta_l = ", ".join(f"{i['name']} {max(i['stock'], 0)} {i.get('unit', '')}" for i in top)
        en_l = ", ".join(f"{i['name']} {max(i['stock'], 0)} {i.get('unit', '')}" for i in top)
        more = len(low_items) - len(top)
        return ans(f"{len(low_items)} பொருட்கள் குறைவு: {ta_l}" + (f" மற்றும் {more} மேலும்." if more else "."),
                   f"{len(low_items)} item{'s' if len(low_items) != 1 else ''} {'are' if len(low_items) != 1 else 'is'} low: {en_l}" + (f" and {more} more." if more else "."))
    # Stock of one item
    if spans and ts & (Q_STOCKW | Q_PRICE):
        seen, parts_ta, parts_en = set(), [], []
        for _, _, it in spans:
            if it["name"] in seen:
                continue
            seen.add(it["name"])
            u = it.get("unit", "piece")
            if ts & Q_PRICE:
                parts_ta.append(f"{it['name']} விலை {it.get('price', 0)} ரூபாய்")
                parts_en.append(f"{it['name']} costs ₹{it.get('price', 0)}")
            else:
                parts_ta.append(f"{it['name']} {max(it['stock'], 0)} {u} இருக்கு")
                parts_en.append(f"{it['name']}: {max(it['stock'], 0)} {u} in stock")
        return ans(". ".join(parts_ta) + ".", ". ".join(parts_en) + ".")
    return None


def parse_transcript(text, lang="ta"):
    """Intent + payload. Returns dict ready for /parse response."""
    data = load_stock()
    _orig = text
    text = re.sub(r"[.,;!?।]+(?=\s|$)", "", text.strip())  # Sarvam "10." / "kadan." nu punctuation serkum
    text = normalize_command_words(text, data["items"])   # sound-close command words -> sariyaana vaarthai
    # same text but commas kept as a separator mark, so "முட்டை 2, soap 2" is read as two phrases
    text_seg = normalize_command_words(re.sub(r"[.!?।]+(?=\s|$)", "", re.sub(r"\s*[;,]\s+", " ¦ ", _orig.strip())), data["items"])
    low = text.lower()

    reply = smalltalk_reply(text, data["items"], lang)
    if reply:
        return {"intent": "chat", "text": reply, "items": [], "skipped": []}

    q = answer_question(text, low, data, lang)
    if q:
        return q

    if has_any(text, low, SUMMARY_WORDS) and ("sale" in low or "total" in low or "மொத்த" in text
                                              or "inniku" in low or "இன்னைக்கு" in text or "இன்று" in text):
        return {"intent": "summary", "text": today_summary_text(data), "items": [], "skipped": []}

    has_number = any(t.isdigit() or t in TAMIL_NUMBERS for t in low.split())
    spans = find_alias_spans(text.split(), data["items"])
    # Stock query: "enna stock iruku", "stock evlo iruku"
    if has_any(text, low, ["stock", "ஸ்டாக்"]) and has_any(text, low, STOCK_QUERY_WORDS):
        lines = []
        for i in data["items"]:
            ms = i.get("min_stock", 5)
            tag = " (குறைவு!)" if i["stock"] < ms else ""
            lines.append(f"{i['name']} {i['stock']} {i['unit']}{tag}")
        return {"intent": "summary", "text": "ஸ்டாக்: " + ", ".join(lines), "items": [], "skipped": []}

    # Item cost/sell price set: "arisi cost 52", "soap sell 12"
    if spans and has_number and has_any(text, low, COST_WORDS + SELL_WORDS):
        item = spans[0][2]
        amt, _ = find_number(text.split())
        kind = "cost" if has_any(text, low, COST_WORDS) else "sell"
        label = "வாங்கிய விலை" if kind == "cost" else "விற்பனை விலை"
        return {"intent": "item_price", "name": item["name"], "kind": kind, "amount": amt,
                "readback": f"{item['name']} {label} {amt} ரூபாய். சரியா?", "items": [], "skipped": []}

    # Wastage: "soap 1 veenaachu" - stock kammi + loss note
    if spans and has_any(text, low, WASTE_WORDS):
        found, _ = extract_items(text_seg, data["items"])
        rb = ", ".join(item_text(i) for i in found)
        return {"intent": "wastage", "items": found, "skipped": [],
                "readback": f"{rb} சேதம். சரியா?"}

    add_phrase = is_add_phrase(text)
    intent = "restock" if (add_phrase or has_any(text, low, RESTOCK_WORDS)) else "sale"
    found, leftover = extract_items(text_seg, data["items"])
    skipped = []
    missing = []
    if intent == "sale":
        missing = unknown_chunks(text_seg, data["items"])
        found, extra_missing = brand_guard(text, data["items"], found)
        missing = missing + extra_missing
        names_ = [x["name"].lower() for x in missing]
        missing = [x for x in missing if not any(x["name"].lower() != o and x["name"].lower() in o.split() for o in names_)]
        # items with stock 0 are kept too: the bill uses the said quantity (a warning is added in the read-back)

    if intent == "restock" and not found:
        # Theriyatha pudhu item restock: "sunlight soap 20 vandhuchu"
        name = clean_new_item_name(text)
        qty, _ = find_number(text.split())
        if name:
            found = [{"name": name, "qty": qty, "unit": guess_unit(text, "piece"),
                      "stock": 0, "price": 0, "heard": text, "new": True}]
    elif intent == "restock":
        # Known items + pudhu item leftover irundhaa adhayum seru
        new_name = clean_new_item_name(leftover) if leftover else ""
        if new_name:
            qty, _ = find_number(leftover.split())
            found.append({"name": new_name, "qty": qty, "unit": guess_unit(leftover, "piece"),
                          "stock": 0, "price": 0, "heard": leftover, "new": True})

    if intent == "restock":
        has_new = any(i["new"] for i in found)
        rb = ("புதிய பொருள் ஸ்டாக்: " if has_new else "ஸ்டாக் சேர்: ")
        rb += ", ".join(item_text(i) for i in found) + ". சேர்க்கலாமா?"
        if has_new:
            rb += " (விலை இப்போது தெரியாது. பிறகு ஸ்டாக் டேபில் அல்லது குரலில் சொல்லலாம்.)"
        return {"intent": "restock", "items": found, "skipped": skipped, "readback": rb}

    total = sum(i["qty"] * i["price"] for i in found)
    rb = ", ".join(item_text(i) for i in found) + "."
    if total:
        rb += f" மொத்தம் {total} ரூபாய்."
    if any(i["price"] == 0 for i in found):
        rb += " (சில பொருட்களுக்கு விலை இல்லை.)"
    for it in found:
        if it["qty"] > it["stock"]:
            rb += f" ({it['name']} ஸ்டாக்கில் {max(it['stock'], 0)} மட்டுமே உள்ளது. பில்லில் {it['qty']} போடப்படும், ஸ்டாக் 0 ஆகும்.)"
            continue
            rb += f" ({it['name']} ஸ்டாக் {it['stock']} மட்டும்தான், அதிகமா விற்க முடியாது.)"
    if skipped:
        rb += " கவனம்: " + "; ".join(skipped) + "."
    rb += " சரியா?"
    miss_q = " ".join(f"{x['name']} ஸ்டாக்-ல இல்லை, சேர்க்கவா?" for x in missing)
    return {"intent": "sale", "items": found, "skipped": skipped, "readback": rb, "total": total,
            "missing": missing, "missing_question": miss_q}


class TranscriptIn(BaseModel):
    transcript: str
    lang: str = "ta"
    page: str = ""


class SaleItem(BaseModel):
    name: str
    qty: int
    unit: str = "piece"
    price: int = 0   # client-side-la ketta vilai: item-oda stored vilai 0 na mattum use aagum


class SaleIn(BaseModel):
    items: list[SaleItem]
    person: str = ""      # kadan sale-na customer peru


class SpeakIn(BaseModel):
    text: str
    lang: str = "ta"


class CustomerIn(BaseModel):
    name: str
    phone: str = ""


class ItemUpdateIn(BaseModel):
    name: str
    price: int = -1       # -1 = maatha vendam
    cost_price: int = -1
    min_stock: int = -1


class WasteIn(BaseModel):
    items: list[SaleItem]


BUILD_ID = "2026-12-10-4750"


@app.get("/")
def home():
    # no-store: browser pazhaya index.html-a cache panna koodadhu
    return FileResponse("index.html", headers={"Cache-Control": "no-store, max-age=0"})


@app.get("/build")
def build():
    return {"build": BUILD_ID}


@app.post("/transcribe")
async def transcribe(audio: UploadFile = File(...), lang: str = Form("")):
    """Voice -> text. Tamil mode is exactly as before (saaras v4, codemix, ta-IN).
    English mode uses mode=transcribe with the language auto-detected, so a name spoken in English
    keeps its English spelling; a name spoken in Tamil comes back in Tamil script and /extract-name
    romanises it for English mode."""
    key = os.getenv("SARVAM_API_KEY")
    if not key:
        return JSONResponse({"error": ".env-ல் SARVAM_API_KEY இல்லை"}, status_code=500)

    data = await audio.read()
    if len(data) == 0:
        return JSONResponse({"error": "ஆடியோ காலி. மறுபடியும் பதிவு செய்யுங்கள்."}, status_code=400)

    try:
        r = requests.post(
            SARVAM_URL,
            headers={"api-subscription-key": key},
            # Sarvam "audio/webm" mattum edukkum; browser content_type-la ";codecs=opus" irukkum
            files={"file": (("audio.wav", data, "audio/wav") if data[:4] == b"RIFF" else ("audio.webm", data, "audio/webm"))},
            data=({"model": "saaras:v4", "mode": "transcribe"} if lang == "en"
                  else {"model": "saaras:v4", "mode": "codemix", "language_code": "ta-IN"}),
            timeout=60,
        )
    except requests.RequestException as e:
        return JSONResponse({"error": "voice_error", "friendly": "குரல் சேவையில் சிக்கல். சிறிது நேரம் கழித்து முயற்சிக்கவும்."}, status_code=502)

    if r.status_code != 200:
        # Sarvam's error text only (the key is never included)
        low = r.text.lower()
        fr = ("பதிவு மிக நீளமாகிவிட்டது. சுருக்கமாக மறுபடியும் சொல்லுங்கள்." if "duration" in low
              else "குரலை புரிந்துகொள்ள முடியவில்லை. மறுபடியும் முயற்சிக்கவும்." if r.status_code < 500 and r.status_code != 429
              else "குரல் சேவையில் சிக்கல். சிறிது நேரம் கழித்து முயற்சிக்கவும்.")
        print("Sarvam error", r.status_code, r.text[:300])
        return JSONResponse({"error": "voice_error", "friendly": fr}, status_code=502)

    return {"transcript": r.json().get("transcript", "")}


@app.post("/speak")
def speak(body: SpeakIn):
    """Text-a Sarvam TTS-la Tamil voice-a maathi base64 mp3 tharum. Key server-la mattum.
    Voice/speed .env-la maathalam: SARVAM_TTS_SPEAKER, SARVAM_TTS_PACE (0.5-2.0)."""
    key = os.getenv("SARVAM_API_KEY")
    if not key:
        return JSONResponse({"error": ".env-ல் SARVAM_API_KEY இல்லை"}, status_code=500)
    text = body.text.strip()[:2500]  # Sarvam limit
    if not text:
        return JSONResponse({"error": "Text empty"}, status_code=400)
    try:
        r = requests.post(
            SARVAM_TTS_URL,
            headers={"api-subscription-key": key, "Content-Type": "application/json"},
            json={"text": text, "language_code": ("en-IN" if body.lang == "en" else "ta-IN"), "model": TTS_MODEL,
                  "speaker": TTS_SPEAKER, "pace": TTS_PACE,
                  "output_audio_codec": "mp3", "enable_preprocessing": True},
            timeout=60,
        )
    except requests.RequestException as e:
        return JSONResponse({"error": f"Sarvam TTS-உடன் இணைக்க முடியவில்லை: {type(e).__name__}"}, status_code=502)
    if r.status_code != 200:
        return JSONResponse({"error": f"Sarvam TTS error {r.status_code}", "detail": r.text[:500]}, status_code=502)
    audios = r.json().get("audios") or []
    if not audios:
        return JSONResponse({"error": "TTS ஆடியோ வரவில்லை"}, status_code=502)
    return {"audio": audios[0], "format": "mp3"}


ACTION_INTENTS = ("sale", "restock", "wastage", "item_price", "item_rename", "item_delete")


def _confidence(text, items):
    """(good, junk): item/number/command-aa purinja vaarthai vs purinjadha. Songs / pesura noise = junk adhigam."""
    tokens = [t.strip(",.;!?\u0022'") for t in text.split()]
    tokens = [t for t in tokens if t]
    spans = find_alias_spans(tokens, items)
    covered = set()
    for a, b, _ in spans:
        covered.update(range(a, b))
    cmds = _command_words()
    good = sum(1 for i, t in enumerate(tokens) if i in covered or t.isdigit() or t.lower() in cmds)
    return good, len(tokens) - good


DEL_WORDS = ["delete", "remove", "நீக்கு", "நீக்கிடு", "நீக்கிவிடு", "அழி", "neekku", "neekkidu", "azhi", "alli"]
REN_WORDS = ["rename", "name change", "change name", "change the name", "peyar maatru", "peyar change", "பெயர் மாற்று", "பெயரை மாற்று", "பெயர் மாத்து", "பெயரை மாத்து", "பெயர்"]
EDIT_STOP = set("""rename renamed to as name change the of a an ah ai ku க்கு ஆக என்று என பெயர் பெயரை மாற்று மாத்து மாத்துங்க peyar peyarai maatru maathu
 pannu panu pannunga delete remove நீக்கு நீக்கிடு please new ஐ ya""".split())


def parse_item_edit(transcript):
    """Stock page voice: rename / delete a product. Needs a product already in stock; always read back + yes/no."""
    text = transcript.strip()
    low = text.lower()
    is_del = any(w in low or w in text for w in DEL_WORDS)
    is_ren = (not is_del) and any(w in low or w in text for w in REN_WORDS)
    if not (is_del or is_ren):
        return None
    data = load_stock()
    tokens = [t.strip(",.;!?\u0022'") for t in re.split(r"\s+", text)]
    tokens = [t for t in tokens if t]
    spans = find_alias_spans(tokens, data["items"])
    if not spans:
        return None
    s_, e_, item = max(spans, key=lambda x: x[1] - x[0])
    if is_del:
        return {"intent": "item_delete", "name": item["name"], "items": [], "skipped": [],
                "readback": f"{item['name']} ஸ்டாக் பட்டியலில் இருந்து நீக்கவா? பழைய பில்கள் அப்படியே இருக்கும். சரியா?"}
    rest = [t for i, t in enumerate(tokens) if not (s_ <= i < e_)]
    rest = [t for t in rest if t.lower() not in EDIT_STOP and not t.isdigit()]
    for w in ("name", "change"):
        rest = [t for t in rest if t.lower() != w]
    new = " ".join(rest).strip()
    if not new or len(new.split()) > 3:
        return {"error": "Say the new name too. Example: rename carrot to beetroot.", "skipped": [], "unclear": True}
    new = new[:1].upper() + new[1:] if new[:1].isascii() else new
    return {"intent": "item_rename", "name": item["name"], "new_name": new, "items": [], "skipped": [],
            "readback": f"{item['name']} பெயரை {new} என்று மாற்றவா? சரியா?"}


@app.post("/parse")
def parse(body: TranscriptIn):
    en = body.lang == "en"
    unclear = {"error": "I did not understand. Please say it again." if en else "புரியவில்லை. மறுபடியும் தெளிவாக சொல்லுங்கள்.",
               "skipped": [], "unclear": True}
    page = (body.page or "").strip()
    if page in ("Bill", "Stock"):
        body.transcript = fix_pronunciation(body.transcript)
    if page == "Bill" and os.getenv("GEMINI_API_KEY", "").strip():
        pre = parse_transcript(body.transcript, body.lang)
        if pre["intent"] not in ("answer", "chat", "summary"):
            cleaned = ai_clean_sale(body.transcript, [i["name"] for i in load_stock()["items"]])
            if cleaned is not None:
                if cleaned.strip():
                    body.transcript = cleaned
                else:
                    return JSONResponse({"error": "Say an item from your stock with a quantity." if en else "ஸ்டாக்கில் உள்ள அல்லது தெரிந்த பொருளையும் எண்ணிக்கையையும் சொல்லுங்கள்.",
                                         "skipped": [], "unclear": True}, status_code=422)
    if page == "Stock":
        edit = parse_item_edit(body.transcript)
        if edit:
            return edit
    result = parse_transcript(body.transcript, body.lang)
    if page == "Stock" and result["intent"] == "sale" and result.get("items") and not result.get("missing"):
        # On the Stock page a bare "carrot 20" / "rice 2 kg" means ADD stock (read-back + yes/no confirm still apply)
        its = [dict(i, new=False) for i in result["items"]]
        result = {"intent": "restock", "items": its, "skipped": result.get("skipped", []),
                  "readback": "ஸ்டாக் சேர்: " + ", ".join(item_text(i) for i in its) + ". சேர்க்கலாமா?"}
    if page in ("Dash", "Bill", "Stock", "Cust"):
        # Every page only accepts its own kind of voice command. Questions (answer/chat/summary) work anywhere.
        if result["intent"] not in ("answer", "chat", "summary") and not (page == "Stock" and ((result["intent"] in ("restock", "wastage") and result.get("items") and not any(i.get("new") for i in result["items"])) or (result["intent"] == "item_price" and result.get("name")))):
            if page == "Bill" and result["intent"] == "sale":
                allm = list(result.get("missing") or [])
                known = [m for m in allm if is_known_product(m["name"])]
                result["missing"] = known
                miss = [m["name"] for m in known]
                if known:
                    for m in known:
                        m["name"] = canonical_product(m["name"].lower()) if m["name"].lower() in SYN_INDEX else m["name"]
                    result["missing_question"] = " ".join(f"{m['name']} ஸ்டாக்-ல இல்லை, சேர்க்கவா?" for m in known)
                if not known:
                    result["missing_question"] = ""
                if not result.get("items") and not known:
                    return JSONResponse({"error": "Say an item from your stock with a quantity." if en else "ஸ்டாக்கில் உள்ள அல்லது தெரிந்த பொருளையும் எண்ணிக்கையையும் சொல்லுங்கள்.",
                                         "skipped": [], "unclear": True}, status_code=422)
            else:
                msgs = {"Dash": ("Say a question here, like today's sales. To bill, go to the Bill page.",
                                 "இங்கே கேள்வி மட்டும் கேளுங்கள், உதாரணம் இன்றைய விற்பனை. பில் போட பில் பக்கம் போங்கள்."),
                        "Bill": ("Say an item from your stock with a quantity.", "ஸ்டாக்கில் உள்ள பொருளையும் எண்ணிக்கையையும் சொல்லுங்கள்."),
                        "Stock": ("Use the add-item voice flow on the Stock page.", "ஸ்டாக் பக்கத்தில் பொருள் சேர்க்கும் குரல் பகுதியை பயன்படுத்துங்கள்."),
                        "Cust": ("Use the add-customer voice button here.", "இங்கே வாடிக்கையாளர் சேர்க்கும் குரல் பட்டனை பயன்படுத்துங்கள்.")}[page]
                return JSONResponse({"error": msgs[0] if en else msgs[1], "skipped": [], "wrong_page": True}, status_code=422)
    if result["intent"] in ACTION_INTENTS:
        # Data maatrum ethukkum high-confidence venum: purinja vaarthai-kal kammi, purinjadhadhu adhigam na ethuvum seiyaadhu.
        data = load_stock()
        norm = normalize_command_words(re.sub(r"[.,;!?।]+(?=\s|$)", "", body.transcript.strip()), data["items"])
        good, junk = _confidence(norm, data["items"])
        names = [len(str(i.get("name", "")).split()) for i in (result.get("items") or []) if i.get("new")]
        names += [len(str(m.get("name", "")).split()) for m in (result.get("missing") or [])]
        # On the Bill page extra words are ignored when a real stock item with a quantity was recognised:
        # only the item and its quantity are taken, the rest of the sentence is dropped.
        selective = (page == "Bill" and result["intent"] == "sale" and result.get("items")
                     and not any(i.get("new") for i in result["items"]))
        if good == 0 or ((junk >= 3 and junk > good) and not selective) or any(n > 3 for n in names) or len(str(result.get("person", "")).split()) > 3:
            return JSONResponse(unclear, status_code=422)
    if not result.get("items") and not result.get("missing") and result["intent"] in ("sale", "restock"):
        msg = ("Bill-ல் சேர்க்க எதுவும் இல்லை. ஸ்டாக்கில் உள்ள பொருள் பெயரையும் எண்ணிக்கையையும் சொல்லுங்கள்."
               if result.get("skipped") else
               "புரியவில்லை. பொருள் பெயருடன் எண்ணிக்கை சொல்லுங்கள்."
               if body.lang != "en" else "I did not understand. Say an item name with a quantity.")
        return JSONResponse(
            {"error": msg,
             "skipped": result.get("skipped", [])}, status_code=422)
    return result


@app.get("/stock")
def stock():
    return load_stock()


@app.get("/wastage")
def wastage_today(date: str = ""):
    """Indru veenaana items: newest first + that day's total loss. Read-only; /wastage POST records."""
    data = load_stock()
    day = date.strip()[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        day = now_ist().date().isoformat()
    rows = [w for w in data.get("wastage", []) if str(w.get("ts", ""))[:10] == day]
    rows.sort(key=lambda w: str(w.get("ts", "")), reverse=True)
    total = sum((w.get("loss") or 0) for w in rows)
    return {"date": day, "entries": rows, "count": len(rows), "total": total}


def _canon_item_names(body_items, data):
    """Spoken 'chocolate' must hit the stored 'Chocolate' (item-add capitalises): match case-insensitively, never create a ghost duplicate."""
    low = {i["name"].lower(): i["name"] for i in data["items"]}
    for it in body_items:
        if it.name not in {i["name"] for i in data["items"]} and it.name.lower() in low:
            it.name = low[it.name.lower()]


@app.post("/sale")
def sale(body: SaleIn):
    """Sale save. Stock kammi-a irundhaalum REJECT panna maattom, warning mattum.
    (Village-la ellam update panna maattaanga, so sales ledger dhaan main.)
    """
    data = load_stock()
    _canon_item_names(body.items, data)
    by_name = {i["name"]: i for i in data["items"]}
    # ஸ்டாக்கை விட அதிகமாக விற்க முடியாது: முழு block, எதுவும் சேமிக்கப்படாது
    if any(it.qty <= 0 for it in body.items) or not body.items:
        return JSONResponse({"error": "எண்ணிக்கை 1-க்கு மேல் இருக்க வேண்டும். விற்பனை சேமிக்கப்படவில்லை."}, status_code=400)
    want = {}
    for it in body.items:
        want[it.name] = want.get(it.name, 0) + it.qty
    # Selling more than the stock record is ALLOWED: the bill uses the quantity the shopkeeper said, stock goes to 0, and a clear warning is returned.
    oversold = []
    for nm, q in want.items():
        have = by_name[nm]["stock"] if nm in by_name else None
        if have is not None and q > max(have, 0):
            oversold.append((nm, max(have, 0), q))
    # Vilai illaama (0) bill save aagakoodadhu: client vilai anuppina adhai item-ku set pannum, illana reject
    for it in body.items:
        have_item = by_name.get(it.name)
        if have_item is not None and not (have_item.get("price") or 0):
            if it.price > 0:
                have_item["price"] = it.price
            else:
                return JSONResponse({"error": f"{it.name} விலை இல்லை. விலை சொல்லுங்கள் (அல்லது ஸ்டாக் டேபில் போடுங்கள்). விற்பனை சேமிக்கப்படவில்லை.",
                                     "item": it.name, "need_price": True}, status_code=409)
    warnings = []
    total = 0
    recorded = []
    for it in body.items:
        item = by_name.get(it.name)
        if item is None:
            warnings.append(f"{it.name} ஸ்டாக் பட்டியலில் இல்லை, விலை இல்லாமல் சேமிக்கப்படுகிறது")
            item = {"name": it.name, "aliases": [it.name.lower()], "stock": 0, "unit": it.unit, "price": 0}
            data["items"].append(item)
            by_name[it.name] = item
        sold_unit = it.unit
        if sold_unit != item.get("unit", "piece"):
            # Units: shops often leave 'piece' on things sold by weight. If the stock unit is piece and kg/litre is spoken, switch the
            # stock unit (same number, same price). Any other mismatch: keep the stock unit.
            if item.get("unit", "piece") == "piece" and sold_unit in ("kg", "litre"):
                warnings.append(f"{it.name} அலகு piece-லிருந்து {sold_unit} ஆக மாற்றப்பட்டது")
                item["unit"] = sold_unit
            else:
                sold_unit = item.get("unit", "piece")
        item["stock"] = max(0, item["stock"] - it.qty)
        total += it.qty * item.get("price", 0)
        recorded.append({"name": it.name, "qty": it.qty, "unit": sold_unit, "price": item.get("price", 0),
                         "cost": item.get("cost_price")})  # cost at billing time (None = unknown then)
        if item["stock"] < LOW_STOCK_LIMIT:
            warnings.append(f"{it.name} ஸ்டாக் குறைவு: {max(item['stock'], 0)} {item['unit']} மட்டுமே மீதம்")
    for nm, have, q in oversold:
        warnings.insert(0, f"{nm} ஸ்டாக்கில் {have} மட்டுமே இருந்தது. பில்லில் {q} போடப்பட்டது, ஸ்டாக் இப்போது 0.")
    sale_rec = {"items": recorded, "total": total,
                "ts": now_ist().isoformat(timespec="seconds")}
    speech = ""
    data["sales"].append(sale_rec)
    save_stock(data)
    return {"ok": True, "total": total, "warnings": warnings, "speech": speech, "ts": sale_rec["ts"],
            "stock": [i for i in data["items"]]}


@app.post("/restock")
def restock(body: SaleIn):
    """Voice-la stock add: 'soap 20 vandhuchu'. Pudhu item na create pannum."""
    data = load_stock()
    _canon_item_names(body.items, data)
    by_name = {i["name"]: i for i in data["items"]}
    created = []
    for it in body.items:
        if it.qty <= 0:
            continue
        item = by_name.get(it.name)
        if item is None:
            item = {"name": it.name, "aliases": [it.name.lower()], "stock": 0, "unit": it.unit,
                    "price": 0, "cost_price": None, "min_stock": 5}
            data["items"].append(item)
            by_name[it.name] = item
            created.append(it.name)
        if item.get("unit", "piece") == "piece" and it.unit in ("kg", "litre"):
            item["unit"] = it.unit
        item["stock"] += it.qty
    save_stock(data)
    speech = ""
    if created:
        speech = (", ".join(created) + " புதிய பொருளாக சேர்க்கப்பட்டது. விலை தெரியாது: ஸ்டாக் டேபில் அல்லது குரலில் '"
                  + created[0].lower() + " cost 40' என்று சொல்லி விலை போடலாம்.")
    return {"ok": True, "created": created, "speech": speech, "stock": [i for i in data["items"]]}


# Maadhiri stock: 80 pothu kadai porutkal (merge mattum, ethaiyum maathaathu)
SAMPLE_CATALOG = [
    {'group': 'காய்கறிகள்', 'name': 'வெங்காயம் (onion)', 'aliases': ['வெங்காயம்', 'vengayam', 'onion', 'bellary onion'], 'unit': 'kg', 'price': 40, 'cost_price': 32, 'stock': 4, 'min_stock': 2},
    {'group': 'காய்கறிகள்', 'name': 'சின்ன வெங்காயம் (small onion)', 'aliases': ['சின்ன வெங்காயம்', 'chinna vengayam', 'small onion', 'shallots', 'sambar onion'], 'unit': 'kg', 'price': 90, 'cost_price': 75, 'stock': 2, 'min_stock': 1},
    {'group': 'காய்கறிகள்', 'name': 'தக்காளி (tomato)', 'aliases': ['தக்காளி', 'thakkali', 'takkali', 'tomato'], 'unit': 'kg', 'price': 30, 'cost_price': 24, 'stock': 3, 'min_stock': 2},
    {'group': 'காய்கறிகள்', 'name': 'உருளைக்கிழங்கு (potato)', 'aliases': ['உருளைக்கிழங்கு', 'urulai', 'urulaikizhangu', 'potato', 'aloo'], 'unit': 'kg', 'price': 40, 'cost_price': 32, 'stock': 3, 'min_stock': 2},
    {'group': 'காய்கறிகள்', 'name': 'கேரட் (carrot)', 'aliases': ['கேரட்', 'carrot'], 'unit': 'kg', 'price': 55, 'cost_price': 45, 'stock': 2, 'min_stock': 1},
    {'group': 'காய்கறிகள்', 'name': 'பீன்ஸ் (beans)', 'aliases': ['பீன்ஸ்', 'beans'], 'unit': 'kg', 'price': 70, 'cost_price': 58, 'stock': 2, 'min_stock': 1},
    {'group': 'காய்கறிகள்', 'name': 'கத்திரிக்காய் (brinjal)', 'aliases': ['கத்திரிக்காய்', 'kathirikai', 'kathirikkai', 'brinjal', 'eggplant'], 'unit': 'kg', 'price': 45, 'cost_price': 36, 'stock': 2, 'min_stock': 1},
    {'group': 'காய்கறிகள்', 'name': 'வெண்டைக்காய் (ladies finger)', 'aliases': ['வெண்டைக்காய்', 'வெண்டக்காய்', 'வெண்டகாய்', 'vendakkai', 'vendaikai', 'ladies finger', 'okra'], 'unit': 'kg', 'price': 50, 'cost_price': 40, 'stock': 2, 'min_stock': 1},
    {'group': 'காய்கறிகள்', 'name': 'முட்டைகோஸ் (cabbage)', 'aliases': ['முட்டைகோஸ்', 'muttaikose', 'muttai kose', 'cabbage'], 'unit': 'kg', 'price': 35, 'cost_price': 28, 'stock': 2, 'min_stock': 1},
    {'group': 'காய்கறிகள்', 'name': 'பீட்ரூட் (beetroot)', 'aliases': ['பீட்ரூட்', 'beetroot'], 'unit': 'kg', 'price': 45, 'cost_price': 36, 'stock': 2, 'min_stock': 1},
    {'group': 'காய்கறிகள்', 'name': 'பச்சை மிளகாய் (green chilli)', 'aliases': ['பச்சை மிளகாய்', 'pachai milagai', 'green chilli', 'green chili'], 'unit': 'kg', 'price': 80, 'cost_price': 65, 'stock': 1, 'min_stock': 1},
    {'group': 'காய்கறிகள்', 'name': 'முருங்கைக்காய் (drumstick)', 'aliases': ['முருங்கைக்காய்', 'murungakkai', 'murungaikai', 'drumstick'], 'unit': 'kg', 'price': 90, 'cost_price': 72, 'stock': 1, 'min_stock': 1},
    {'group': 'காய்கறிகள்', 'name': 'இஞ்சி (ginger)', 'aliases': ['இஞ்சி', 'inji', 'ginger'], 'unit': 'kg', 'price': 200, 'cost_price': 170, 'stock': 1, 'min_stock': 1},
    {'group': 'காய்கறிகள்', 'name': 'பூண்டு (garlic)', 'aliases': ['பூண்டு', 'poondu', 'garlic'], 'unit': 'kg', 'price': 300, 'cost_price': 250, 'stock': 1, 'min_stock': 1},
    {'group': 'காய்கறிகள்', 'name': 'கொத்தமல்லி (coriander leaves)', 'aliases': ['கொத்தமல்லி', 'kothamalli', 'coriander leaves', 'coriander'], 'unit': 'piece', 'price': 10, 'cost_price': 7, 'stock': 5, 'min_stock': 3},
    {'group': 'காய்கறிகள்', 'name': 'கறிவேப்பிலை (curry leaves)', 'aliases': ['கறிவேப்பிலை', 'karuveppilai', 'kariveppilai', 'curry leaves'], 'unit': 'piece', 'price': 5, 'cost_price': 3, 'stock': 5, 'min_stock': 3},
    {'group': 'காய்கறிகள்', 'name': 'தேங்காய் (coconut)', 'aliases': ['தேங்காய்', 'thengai', 'coconut'], 'unit': 'piece', 'price': 30, 'cost_price': 24, 'stock': 5, 'min_stock': 3},
    {'group': 'காய்கறிகள்', 'name': 'எலுமிச்சை (lemon)', 'aliases': ['எலுமிச்சை', 'elumichai', 'lemon'], 'unit': 'piece', 'price': 5, 'cost_price': 3, 'stock': 10, 'min_stock': 5},
    {'group': 'காய்கறிகள்', 'name': 'வாழைப்பழம் (banana)', 'aliases': ['வாழைப்பழம்', 'vazhaipazham', 'valaipazham', 'banana'], 'unit': 'dozen', 'price': 60, 'cost_price': 50, 'stock': 2, 'min_stock': 1},
    {'group': 'மளிகை', 'name': 'பொன்னி அரிசி (ponni rice)', 'aliases': ['பொன்னி அரிசி', 'ponni arisi', 'ponni rice', 'ponni'], 'unit': 'kg', 'price': 62, 'cost_price': 54, 'stock': 10, 'min_stock': 5},
    {'group': 'மளிகை', 'name': 'சர்க்கரை (sugar)', 'aliases': ['சர்க்கரை', 'sakkarai', 'sugar', 'seeni'], 'unit': 'kg', 'price': 46, 'cost_price': 42, 'stock': 5, 'min_stock': 3},
    {'group': 'மளிகை', 'name': 'கோதுமை மாவு (atta)', 'aliases': ['கோதுமை மாவு', 'godhumai maavu', 'atta', 'wheat flour'], 'unit': 'kg', 'price': 48, 'cost_price': 42, 'stock': 4, 'min_stock': 2},
    {'group': 'மளிகை', 'name': 'மைதா (maida)', 'aliases': ['மைதா', 'maida'], 'unit': 'kg', 'price': 44, 'cost_price': 38, 'stock': 2, 'min_stock': 1},
    {'group': 'மளிகை', 'name': 'ரவை (rava)', 'aliases': ['ரவை', 'ravai', 'rava', 'sooji'], 'unit': 'kg', 'price': 52, 'cost_price': 45, 'stock': 2, 'min_stock': 1},
    {'group': 'மளிகை', 'name': 'அரிசி மாவு (rice flour)', 'aliases': ['அரிசி மாவு', 'arisi maavu', 'rice flour'], 'unit': 'kg', 'price': 55, 'cost_price': 46, 'stock': 2, 'min_stock': 1},
    {'group': 'மளிகை', 'name': 'கடலை மாவு (besan)', 'aliases': ['கடலை மாவு', 'kadalai maavu', 'besan', 'gram flour'], 'unit': 'kg', 'price': 100, 'cost_price': 88, 'stock': 2, 'min_stock': 1},
    {'group': 'மளிகை', 'name': 'துவரம் பருப்பு (toor dal)', 'aliases': ['துவரம் பருப்பு', 'thuvaram paruppu', 'toor dal', 'tur dal', 'paruppu'], 'unit': 'kg', 'price': 150, 'cost_price': 135, 'stock': 4, 'min_stock': 2},
    {'group': 'மளிகை', 'name': 'உளுத்தம் பருப்பு (urad dal)', 'aliases': ['உளுத்தம் பருப்பு', 'ulutham paruppu', 'urad dal', 'ulundhu'], 'unit': 'kg', 'price': 140, 'cost_price': 125, 'stock': 3, 'min_stock': 2},
    {'group': 'மளிகை', 'name': 'பாசிப்பருப்பு (moong dal)', 'aliases': ['பாசிப்பருப்பு', 'pasi paruppu', 'moong dal', 'green gram dal'], 'unit': 'kg', 'price': 130, 'cost_price': 115, 'stock': 2, 'min_stock': 1},
    {'group': 'மளிகை', 'name': 'கடலைப்பருப்பு (chana dal)', 'aliases': ['கடலைப்பருப்பு', 'kadalai paruppu', 'chana dal'], 'unit': 'kg', 'price': 100, 'cost_price': 88, 'stock': 2, 'min_stock': 1},
    {'group': 'மளிகை', 'name': 'நிலக்கடலை (groundnut)', 'aliases': ['நிலக்கடலை', 'nilakadalai', 'verkadalai', 'groundnut', 'peanut'], 'unit': 'kg', 'price': 140, 'cost_price': 120, 'stock': 2, 'min_stock': 1},
    {'group': 'மளிகை', 'name': 'உப்பு (salt)', 'aliases': ['உப்பு', 'uppu', 'salt'], 'unit': 'packet', 'price': 25, 'cost_price': 20, 'stock': 6, 'min_stock': 3},
    {'group': 'மளிகை', 'name': 'வெல்லம் (jaggery)', 'aliases': ['வெல்லம்', 'vellam', 'jaggery'], 'unit': 'kg', 'price': 70, 'cost_price': 58, 'stock': 2, 'min_stock': 1},
    {'group': 'மளிகை', 'name': 'புளி (tamarind)', 'aliases': ['புளி', 'puli', 'tamarind'], 'unit': 'kg', 'price': 240, 'cost_price': 200, 'stock': 1, 'min_stock': 1},
    {'group': 'மளிகை', 'name': 'வத்தல் மிளகாய் (dry chilli)', 'aliases': ['வத்தல் மிளகாய்', 'vathal milagai', 'dry chilli', 'red chilli'], 'unit': 'kg', 'price': 350, 'cost_price': 300, 'stock': 1, 'min_stock': 1},
    {'group': 'மளிகை', 'name': 'கடுகு (mustard)', 'aliases': ['கடுகு', 'kadugu', 'mustard'], 'unit': 'kg', 'price': 120, 'cost_price': 100, 'stock': 1, 'min_stock': 1},
    {'group': 'மளிகை', 'name': 'சீரகம் (cumin)', 'aliases': ['சீரகம்', 'seeragam', 'jeeragam', 'cumin', 'jeera'], 'unit': 'packet', 'price': 40, 'cost_price': 32, 'stock': 3, 'min_stock': 2},
    {'group': 'மளிகை', 'name': 'மஞ்சள் தூள் (turmeric powder)', 'aliases': ['மஞ்சள் தூள்', 'manjal thool', 'manjal powder', 'turmeric'], 'unit': 'packet', 'price': 20, 'cost_price': 16, 'stock': 6, 'min_stock': 3},
    {'group': 'மளிகை', 'name': 'மிளகாய் தூள் (chilli powder)', 'aliases': ['மிளகாய் தூள்', 'milagai thool', 'chilli powder', 'chili powder'], 'unit': 'packet', 'price': 35, 'cost_price': 28, 'stock': 5, 'min_stock': 3},
    {'group': 'மளிகை', 'name': 'சாம்பார் பொடி (sambar powder)', 'aliases': ['சாம்பார் பொடி', 'sambar podi', 'sambar powder'], 'unit': 'packet', 'price': 30, 'cost_price': 24, 'stock': 5, 'min_stock': 3},
    {'group': 'மளிகை', 'name': 'அப்பளம் (papad)', 'aliases': ['அப்பளம்', 'appalam', 'papad', 'papadam'], 'unit': 'packet', 'price': 30, 'cost_price': 24, 'stock': 3, 'min_stock': 2},
    {'group': 'மளிகை', 'name': 'சேமியா (vermicelli)', 'aliases': ['சேமியா', 'semiya', 'vermicelli'], 'unit': 'packet', 'price': 25, 'cost_price': 20, 'stock': 4, 'min_stock': 2},
    {'group': 'மளிகை', 'name': 'மேகி நூடுல்ஸ் (maggi noodles)', 'aliases': ['மேகி', 'maggi', 'noodles', 'maggi noodles'], 'unit': 'packet', 'price': 14, 'cost_price': 12, 'stock': 8, 'min_stock': 4},
    {'group': 'எண்ணெய் & நெய்', 'name': 'சூரியகாந்தி எண்ணெய் (sunflower oil)', 'aliases': ['சூரியகாந்தி எண்ணெய்', 'sooriyakanthi ennai', 'sunflower oil', 'cooking oil', 'refined oil'], 'unit': 'litre', 'price': 140, 'cost_price': 125, 'stock': 4, 'min_stock': 2},
    {'group': 'எண்ணெய் & நெய்', 'name': 'கடலை எண்ணெய் (groundnut oil)', 'aliases': ['கடலை எண்ணெய்', 'kadalai ennai', 'groundnut oil', 'peanut oil'], 'unit': 'litre', 'price': 220, 'cost_price': 195, 'stock': 2, 'min_stock': 1},
    {'group': 'எண்ணெய் & நெய்', 'name': 'நல்லெண்ணெய் (gingelly oil)', 'aliases': ['நல்லெண்ணெய்', 'nallennai', 'gingelly oil', 'sesame oil'], 'unit': 'litre', 'price': 450, 'cost_price': 400, 'stock': 2, 'min_stock': 1},
    {'group': 'எண்ணெய் & நெய்', 'name': 'தேங்காய் எண்ணெய் (coconut oil)', 'aliases': ['தேங்காய் எண்ணெய்', 'thengai ennai', 'coconut oil'], 'unit': 'piece', 'price': 150, 'cost_price': 130, 'stock': 3, 'min_stock': 2},
    {'group': 'எண்ணெய் & நெய்', 'name': 'நெய் (ghee)', 'aliases': ['நெய்', 'nei', 'ghee'], 'unit': 'piece', 'price': 135, 'cost_price': 118, 'stock': 3, 'min_stock': 2},
    {'group': 'பால் & முட்டை', 'name': 'தயிர் (curd)', 'aliases': ['தயிர்', 'thayir', 'curd', 'yogurt'], 'unit': 'packet', 'price': 28, 'cost_price': 24, 'stock': 5, 'min_stock': 3},
    {'group': 'பால் & முட்டை', 'name': 'பன் (bun)', 'aliases': ['பன்', 'bun'], 'unit': 'piece', 'price': 10, 'cost_price': 7, 'stock': 6, 'min_stock': 3},
    {'group': 'பானங்கள்', 'name': 'டீ தூள் (tea powder)', 'aliases': ['டீ தூள்', 'tea thool', 'tea powder', 'chai powder'], 'unit': 'packet', 'price': 120, 'cost_price': 100, 'stock': 3, 'min_stock': 2},
    {'group': 'பானங்கள்', 'name': 'காபி தூள் (coffee powder)', 'aliases': ['காபி தூள்', 'coffee thool', 'coffee powder'], 'unit': 'packet', 'price': 70, 'cost_price': 58, 'stock': 3, 'min_stock': 2},
    {'group': 'பானங்கள்', 'name': 'குளிர்பானம் (cool drink)', 'aliases': ['குளிர்பானம்', 'cool drink', 'cold drink', 'soft drink', 'pepsi', 'sprite'], 'unit': 'piece', 'price': 40, 'cost_price': 34, 'stock': 6, 'min_stock': 3},
    {'group': 'பானங்கள்', 'name': 'தண்ணீர் பாட்டில் (water bottle)', 'aliases': ['தண்ணீர் பாட்டில்', 'thanni bottle', 'water bottle', 'mineral water'], 'unit': 'piece', 'price': 20, 'cost_price': 14, 'stock': 6, 'min_stock': 3},
    {'group': 'தின்பண்டங்கள்', 'name': 'லேஸ் சிப்ஸ் (Lays chips)', 'aliases': ['லேஸ்', 'lays', 'lays chips'], 'unit': 'packet', 'price': 20, 'cost_price': 17, 'stock': 6, 'min_stock': 3},
    {'group': 'தின்பண்டங்கள்', 'name': 'குர்குரே (Kurkure)', 'aliases': ['குர்குரே', 'kurkure'], 'unit': 'packet', 'price': 20, 'cost_price': 17, 'stock': 6, 'min_stock': 3},
    {'group': 'தின்பண்டங்கள்', 'name': 'வாழைக்காய் சிப்ஸ் (banana chips)', 'aliases': ['வாழைக்காய் சிப்ஸ்', 'vazhakkai chips', 'banana chips'], 'unit': 'packet', 'price': 30, 'cost_price': 24, 'stock': 4, 'min_stock': 2},
    {'group': 'தின்பண்டங்கள்', 'name': 'பார்லே ஜி (Parle-G biscuit)', 'aliases': ['பார்லே', 'parle g', 'parle-g', 'parle'], 'unit': 'packet', 'price': 10, 'cost_price': 8, 'stock': 10, 'min_stock': 5},
    {'group': 'தின்பண்டங்கள்', 'name': 'குட் டே பிஸ்கட் (Good Day biscuit)', 'aliases': ['குட் டே', 'good day', 'gud day'], 'unit': 'packet', 'price': 30, 'cost_price': 25, 'stock': 5, 'min_stock': 3},
    {'group': 'தின்பண்டங்கள்', 'name': 'மேரி பிஸ்கட் (Marie biscuit)', 'aliases': ['மேரி', 'marie', 'marie biscuit'], 'unit': 'packet', 'price': 25, 'cost_price': 20, 'stock': 5, 'min_stock': 3},
    {'group': 'தின்பண்டங்கள்', 'name': 'கிரீம் பிஸ்கட் (cream biscuit)', 'aliases': ['கிரீம் பிஸ்கட்', 'cream biscuit', 'bourbon'], 'unit': 'packet', 'price': 30, 'cost_price': 25, 'stock': 4, 'min_stock': 2},
    {'group': 'தின்பண்டங்கள்', 'name': 'முறுக்கு (murukku)', 'aliases': ['முறுக்கு', 'murukku', 'murukkku'], 'unit': 'packet', 'price': 30, 'cost_price': 24, 'stock': 4, 'min_stock': 2},
    {'group': 'தின்பண்டங்கள்', 'name': 'மிக்சர் (mixture)', 'aliases': ['மிக்சர்', 'mixture', 'mixer'], 'unit': 'packet', 'price': 30, 'cost_price': 24, 'stock': 4, 'min_stock': 2},
    {'group': 'தின்பண்டங்கள்', 'name': 'டைரி மில்க் (Dairy Milk chocolate)', 'aliases': ['டைரி மில்க்', 'dairy milk', 'chocolate'], 'unit': 'piece', 'price': 20, 'cost_price': 17, 'stock': 8, 'min_stock': 4},
    {'group': 'தின்பண்டங்கள்', 'name': 'மிட்டாய் (candy)', 'aliases': ['மிட்டாய்', 'mittai', 'candy', 'toffee'], 'unit': 'piece', 'price': 2, 'cost_price': 1, 'stock': 20, 'min_stock': 10},
    {'group': 'வீட்டு பொருட்கள்', 'name': 'லைஃப்பாய் சோப்பு (Lifebuoy soap)', 'aliases': ['லைஃப்பாய்', 'lifebuoy', 'life buoy'], 'unit': 'piece', 'price': 36, 'cost_price': 31, 'stock': 6, 'min_stock': 3},
    {'group': 'வீட்டு பொருட்கள்', 'name': 'லக்ஸ் சோப்பு (Lux soap)', 'aliases': ['லக்ஸ்', 'lux', 'lux soap'], 'unit': 'piece', 'price': 40, 'cost_price': 34, 'stock': 4, 'min_stock': 2},
    {'group': 'வீட்டு பொருட்கள்', 'name': 'சந்தூர் சோப்பு (Santoor soap)', 'aliases': ['சந்தூர்', 'santoor'], 'unit': 'piece', 'price': 40, 'cost_price': 34, 'stock': 4, 'min_stock': 2},
    {'group': 'வீட்டு பொருட்கள்', 'name': 'ஷாம்பு சாஷே (shampoo sachet)', 'aliases': ['ஷாம்பு', 'shampoo', 'shampoo sachet', 'sachet'], 'unit': 'piece', 'price': 2, 'cost_price': 1, 'stock': 20, 'min_stock': 10},
    {'group': 'வீட்டு பொருட்கள்', 'name': 'பற்பசை (toothpaste)', 'aliases': ['பற்பசை', 'tooth paste', 'toothpaste', 'colgate toothpaste'], 'unit': 'piece', 'price': 65, 'cost_price': 56, 'stock': 4, 'min_stock': 2},
    {'group': 'வீட்டு பொருட்கள்', 'name': 'க்ளோஸ்அப் பற்பசை (Closeup toothpaste)', 'aliases': ['க்ளோஸ்அப்', 'closeup', 'close up', 'closeup toothpaste'], 'unit': 'piece', 'price': 70, 'cost_price': 60, 'stock': 3, 'min_stock': 2},
    {'group': 'வீட்டு பொருட்கள்', 'name': 'பிரஷ் (toothbrush)', 'aliases': ['பிரஷ்', 'toothbrush', 'brush'], 'unit': 'piece', 'price': 25, 'cost_price': 20, 'stock': 4, 'min_stock': 2},
    {'group': 'வீட்டு பொருட்கள்', 'name': 'துணி சோப்பு பவுடர் (washing powder)', 'aliases': ['சோப்பு பவுடர்', 'washing powder', 'surf', 'detergent powder', 'wheel'], 'unit': 'packet', 'price': 55, 'cost_price': 46, 'stock': 4, 'min_stock': 2},
    {'group': 'வீட்டு பொருட்கள்', 'name': 'துணி சோப்பு கட்டி (detergent bar)', 'aliases': ['துணி சோப்பு', 'detergent bar', 'rin bar', 'washing bar'], 'unit': 'piece', 'price': 20, 'cost_price': 16, 'stock': 6, 'min_stock': 3},
    {'group': 'வீட்டு பொருட்கள்', 'name': 'விம் பார் (Vim bar)', 'aliases': ['விம்', 'vim', 'vim bar', 'dishwash bar'], 'unit': 'piece', 'price': 10, 'cost_price': 8, 'stock': 6, 'min_stock': 3},
    {'group': 'வீட்டு பொருட்கள்', 'name': 'தேங்காய் எண்ணெய் சிறியது (hair oil)', 'aliases': ['பாராசூட்', 'parachute', 'hair oil'], 'unit': 'piece', 'price': 45, 'cost_price': 38, 'stock': 3, 'min_stock': 2},
    {'group': 'வீட்டு பொருட்கள்', 'name': 'தீப்பெட்டி (matchbox)', 'aliases': ['தீப்பெட்டி', 'theepettii', 'theepetti', 'matchbox', 'match box', 'matches'], 'unit': 'piece', 'price': 2, 'cost_price': 1, 'stock': 10, 'min_stock': 5},
    {'group': 'வீட்டு பொருட்கள்', 'name': 'மெழுகுவர்த்தி (candle)', 'aliases': ['மெழுகுவர்த்தி', 'mezhugu vathi', 'candle'], 'unit': 'packet', 'price': 20, 'cost_price': 16, 'stock': 4, 'min_stock': 2},
    {'group': 'வீட்டு பொருட்கள்', 'name': 'ஊதுபத்தி (agarbatti)', 'aliases': ['ஊதுபத்தி', 'oodhu bathi', 'agarbatti', 'incense'], 'unit': 'packet', 'price': 10, 'cost_price': 8, 'stock': 8, 'min_stock': 4},
    {'group': 'வீட்டு பொருட்கள்', 'name': 'கற்பூரம் (camphor)', 'aliases': ['கற்பூரம்', 'karpooram', 'camphor'], 'unit': 'packet', 'price': 10, 'cost_price': 8, 'stock': 6, 'min_stock': 3},
    {'group': 'பழங்கள்', 'name': 'ஆப்பிள் (apple)', 'aliases': ['ஆப்பிள்', 'apple'], 'unit': 'kg', 'price': 180, 'cost_price': 150, 'stock': 2, 'min_stock': 1},
    {'group': 'பழங்கள்', 'name': 'ஆரஞ்சு (orange)', 'aliases': ['ஆரஞ்சு', 'orange'], 'unit': 'kg', 'price': 80, 'cost_price': 65, 'stock': 2, 'min_stock': 1},
    {'group': 'பழங்கள்', 'name': 'திராட்சை (grapes)', 'aliases': ['திராட்சை', 'grapes'], 'unit': 'kg', 'price': 90, 'cost_price': 72, 'stock': 2, 'min_stock': 1},
    {'group': 'பழங்கள்', 'name': 'மாம்பழம் (mango)', 'aliases': ['மாம்பழம்', 'mango'], 'unit': 'kg', 'price': 100, 'cost_price': 80, 'stock': 2, 'min_stock': 1},
    {'group': 'பழங்கள்', 'name': 'பப்பாளி (papaya)', 'aliases': ['பப்பாளி', 'papaya'], 'unit': 'kg', 'price': 40, 'cost_price': 30, 'stock': 2, 'min_stock': 1},
    {'group': 'பழங்கள்', 'name': 'மாதுளை (pomegranate)', 'aliases': ['மாதுளை', 'pomegranate'], 'unit': 'kg', 'price': 150, 'cost_price': 120, 'stock': 2, 'min_stock': 1},
    {'group': 'மசாலா', 'name': 'மிளகு (pepper)', 'aliases': ['மிளகு', 'pepper', 'black pepper'], 'unit': 'packet', 'price': 60, 'cost_price': 48, 'stock': 3, 'min_stock': 2},
    {'group': 'மசாலா', 'name': 'கொத்தமல்லி தூள் (coriander powder)', 'aliases': ['கொத்தமல்லி தூள்', 'coriander powder'], 'unit': 'packet', 'price': 35, 'cost_price': 28, 'stock': 3, 'min_stock': 2},
    {'group': 'மசாலா', 'name': 'கரம் மசாலா (garam masala)', 'aliases': ['கரம் மசாலா', 'garam masala'], 'unit': 'packet', 'price': 45, 'cost_price': 36, 'stock': 3, 'min_stock': 2},
]

for _s in SAMPLE_CATALOG:
    _c = _GROUP_CAT.get(_s['group'], 'other')
    if _s['group'] == 'மளிகை' and any(w in _s['name'] for w in _MASALA_WORDS):
        _c = 'masala'
    if 'வாழைப்பழம்' in _s['name']:
        _c = 'fruit'
    CAT_BY_NAME[_s['name']] = _c


class ItemAddIn(BaseModel):
    name: str
    price: int = 0
    cost_price: int = -1   # -1 = theriyadhu
    qty: int = 0
    unit: str = "piece"
    min_stock: int = 5
    category: str = ""


@app.post("/item-add")
def item_add(body: ItemAddIn):
    """Stock tab-la pudhu item serkka (voice illama)."""
    name = body.name.strip()
    if name[:1].isascii() and name[:1].islower():
        name = name[:1].upper() + name[1:]
    if not name:
        return JSONResponse({"error": "பொருள் பெயர் காலி"}, status_code=400)
    data = load_stock()
    low = name.lower()
    for i in data["items"]:
        if i["name"].lower() == low or low in [a.lower() for a in i.get("aliases", [])]:
            return JSONResponse({"error": f"{i['name']} ஏற்கனவே பட்டியலில் உள்ளது. '+ வந்தது' பயன்படுத்துங்கள்."}, status_code=409)
    item = {"name": name, "aliases": [low], "stock": max(body.qty, 0), "unit": body.unit or "piece",
            "price": max(body.price, 0),
            "cost_price": body.cost_price if body.cost_price >= 0 else None,
            "min_stock": body.min_stock if body.min_stock >= 0 else 5}
    ensure_alias_parts(item)
    item["category"] = body.category if body.category in CATEGORIES else guess_category(item)
    data["items"].append(item)
    save_stock(data)
    return {"ok": True, "item": item}



def _sample_missing(data):
    """Already irukkura item (name / alias match) vittu, pudhusa serkka vendiyavai."""
    known = set()
    for i in data["items"]:
        known.add(i["name"].lower())
        known.update(a.lower() for a in i.get("aliases", []))
    out = []
    for s in SAMPLE_CATALOG:
        keys = [s["name"].lower()] + s["aliases"]
        if any(k in known for k in keys):
            continue
        out.append(s)
    return out


@app.get("/sample-stock-info")
def sample_stock_info():
    data = load_stock()
    return {"total": len(SAMPLE_CATALOG), "to_add": len(_sample_missing(data))}


@app.post("/load-sample-stock")
def load_sample_stock():
    """Maadhiri stock merge: illaadha item mattum serkum. Ulla item / sales / customers / price touch aagaadhu."""
    data = load_stock()
    missing = _sample_missing(data)
    for s in missing:
        data["items"].append({k: s[k] for k in ("name", "aliases", "stock", "unit", "price", "cost_price", "min_stock")})
        data["items"][-1]["category"] = CAT_BY_NAME.get(s["name"], "other")
    if missing:
        save_stock(data)
    return {"ok": True, "added": len(missing), "skipped": len(SAMPLE_CATALOG) - len(missing)}


def _used_names(data):
    used = set()
    for s in data["sales"]:
        for i in s.get("items", []):
            used.add(i.get("name"))
    for w in data.get("wastage", []):
        for i in w.get("items", []):
            used.add(i.get("name"))
    return used


def _sample_clearable(data):
    """Maadhiri stock-la irundhu, innum thodaadha items mattum: sales/wastage-la varala, vilai/stock maaralai."""
    by = {s["name"]: s for s in SAMPLE_CATALOG}
    used = _used_names(data)
    clear, keep = [], []
    for it in data["items"]:
        c = by.get(it["name"])
        if not c:
            continue
        same = (it.get("stock") == c["stock"] and it.get("price") == c["price"]
                and it.get("cost_price") == c["cost_price"] and it.get("min_stock") == c["min_stock"])
        (clear if same and it["name"] not in used else keep).append(it["name"])
    return clear, keep


@app.get("/sample-clear-info")
def sample_clear_info():
    clear, keep = _sample_clearable(load_stock())
    return {"remove": len(clear), "keep": len(keep)}


@app.post("/clear-sample-stock")
def clear_sample_stock():
    """Thodaadha maadhiri items-ai mattum neekkum. Vitra/maatriya/un-ow items, sales, customers, kadan thodaadhu."""
    data = load_stock()
    clear, keep = _sample_clearable(data)
    if clear:
        cs = set(clear)
        data["items"] = [i for i in data["items"] if i["name"] not in cs]
        save_stock(data)
    return {"ok": True, "removed": len(clear), "kept": len(keep)}




class SettingsIn(BaseModel):
    owner_phone: str = ""


@app.get("/settings")
def get_settings():
    return load_stock()["settings"]


@app.post("/settings")
def set_settings(body: SettingsIn):
    """Owner-oda WhatsApp number (buy-list-ku). Kaali = nikku."""
    digits = re.sub(r"\D", "", body.owner_phone)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if digits and (len(digits) != 10 or digits[0] not in "6789"):
        return JSONResponse({"error": "சரியான 10 இலக்க எண் போடுங்கள்"}, status_code=400)
    data = load_stock()
    data["settings"]["owner_phone"] = digits
    save_stock(data)
    return {"ok": True, "owner_phone": digits}


class ShopProfileIn(BaseModel):
    name: str = ""
    address: str = ""
    phone: str = ""
    maps: str = ""


@app.get("/shop-profile")
def get_shop_profile():
    return load_stock()["settings"].get("shop", {"name": "", "address": "", "phone": ""})


@app.post("/shop-profile")
def set_shop_profile(body: ShopProfileIn):
    """Kadai vivaram (peyar, mugavari, phone) - bill header-ku. Login illai. Peyar eppadi type pannaro appadiye save."""
    name, addr = body.name.strip()[:60], body.address.strip()[:200]
    phone = body.phone.strip()[:25]
    if phone and not re.fullmatch(r"[+\d][\d\s\-]{6,22}", phone):
        return JSONResponse({"error": "சரியான போன் எண் போடுங்கள்"}, status_code=400)
    data = load_stock()
    data["settings"]["shop"] = {"name": name, "address": addr, "phone": phone}
    save_stock(data)
    return {"ok": True, "shop": data["settings"]["shop"]}


@app.get("/history")
def history(customer: str = "", limit: int = 300):
    """Saved sales-ai padikkirom. Customer peyar irundha (kadan allathu bill-la peyar sertha), illai na walk-in."""
    data = load_stock()
    cust = customer.strip().lower()
    bills, people = [], {}
    for s in reversed(data["sales"]):
        who = (s.get("customer") or "").strip().lower()
        if who:
            p = people.setdefault(who, {"name": who, "bills": 0, "total": 0})
            p["bills"] += 1
            p["total"] += s.get("total", 0)
        if cust and who != cust:
            continue
        if len(bills) < max(1, min(limit, 1000)):
            bills.append({"ts": s.get("ts", ""), "total": s.get("total", 0), "customer": who or None,
                          "items": [{"name": i.get("name", ""), "qty": i.get("qty", 0), "unit": i.get("unit", ""),
                                     "price": i.get("price", 0)} for i in s.get("items", [])]})
    return {"bills": bills, "customers": sorted(people.values(), key=lambda x: -x["total"]),
            "all_count": len(data["sales"])}


class SaleCustomerIn(BaseModel):
    ts: str
    name: str


@app.post("/sale-customer")
def sale_customer(body: SaleCustomerIn):
    """Bill share-la customer peyar thernthedutha, andha (cash) sale-ku peyar serkum. Kadan sale-ku already credit_to irukkum."""
    name = body.name.strip().lower()[:60]
    if not name:
        return JSONResponse({"error": "பெயர் வேண்டும்"}, status_code=400)
    data = load_stock()
    for s in reversed(data["sales"]):
        if s.get("ts") == body.ts:
            s["customer"] = name
            data["customers"].setdefault(name, {"phone": ""})
            save_stock(data)
            return {"ok": True, "customer": name}
    return JSONResponse({"error": "அந்த பில் கிடைக்கவில்லை"}, status_code=404)


def _customer_names(data):
    names = set(data["customers"].keys())
    for s in data["sales"]:
        if s.get("customer"):
            names.add(s["customer"].strip().lower())
    return names


def _ensure_cids(data):
    """Every customer gets an app-made ID C001, C002... once. Returns True if anything changed."""
    changed = False
    top = 0
    for c in data["customers"].values():
        m = re.fullmatch(r"C(\d+)", str(c.get("cid", "")))
        if m:
            top = max(top, int(m.group(1)))
    first = {}
    for s in data["sales"]:
        n = (s.get("customer") or "").strip().lower()
        if n and n not in first:
            first[n] = str(s.get("ts", ""))
    for n in first:
        if n not in data["customers"]:
            data["customers"][n] = {"phone": ""}
            changed = True
    order = sorted(data["customers"], key=lambda n: (first.get(n, "9"), n))
    for n in order:
        c = data["customers"][n]
        if not c.get("cid"):
            top += 1
            c["cid"] = "C%03d" % top
            changed = True
    return changed


def _cust_bills(data, name):
    out = []
    for s in data["sales"]:
        if (s.get("customer") or "").strip().lower() == name:
            out.append({"ts": s.get("ts", ""), "total": s.get("total", 0),
                        "items": [{"name": i.get("name", ""), "qty": i.get("qty", 0), "unit": i.get("unit", ""),
                                   "price": i.get("price", 0)} for i in s.get("items", [])]})
    out.sort(key=lambda x: str(x["ts"]), reverse=True)
    return out


TA_FINAL = {"a": "", "e": "\u0bc7", "i": "\u0bbf", "y": "\u0bbf", "o": "\u0bcb", "u": "\u0bc1"}
TA_SHORT = {"i", "y", "e"}


def ta_close_name(en, ta):
    """Tamil spellings of spoken English names lose the last vowel and the doubled consonant
    (Vicky comes back as விக்). Put the ending back: விக்கி. Anything already ending in a vowel is left alone."""
    en = (en or "").strip().lower()
    ta = (ta or "").strip()
    if not en or not ta or not has_tamil(ta):
        return ta
    last = en[-1]
    if last not in TA_FINAL or not ta.endswith("\u0bcd"):
        return ta
    base = ta[:-1]
    if last in TA_SHORT:
        hit = re.search(r"([\u0b95-\u0bb9])$", base)
        if hit:                                  # write the short vowel the Tamil way, with the doubled consonant
            base = base + "\u0bcd" + hit.group(1)
    return base + TA_FINAL[last]


def sarvam_transliterate(text, src, tgt, timeout=6):
    """Same text in the other script, through the Sarvam key the app already uses.
    Returns None when it cannot be done, so callers keep whatever they already have."""
    key = os.getenv("SARVAM_API_KEY")
    text = (text or "").strip()
    if not key or not text:
        return None
    try:
        r = requests.post(SARVAM_TRANSLIT_URL,
                          headers={"api-subscription-key": key, "Content-Type": "application/json"},
                          json={"input": text[:500], "source_language_code": src,
                                "target_language_code": tgt, "numerals_format": "international"},
                          timeout=timeout)
    except requests.RequestException as e:
        print("Sarvam translit exception", type(e).__name__)
        return None
    if r.status_code != 200:
        print("Sarvam translit error", r.status_code, r.text[:200])
        return None
    try:
        out = (r.json().get("transliterated_text") or "").strip()
    except ValueError:
        return None
    if not out:
        return None
    # only accept an answer in the script we asked for; anything else would put Tamil in the Latin slot
    if tgt == "en-IN" and has_tamil(out):
        return None
    if tgt == "ta-IN" and not has_tamil(out):
        return None
    return out


def fill_name_scripts(rec, name, timeout=6):
    """Keep both scripts on a customer record. A hand-typed name always wins and is never replaced;
    the other script is filled only while it has no hand-typed value."""
    name = (name or "").strip()
    if not name:
        return False
    changed = False
    if has_tamil(name) and not rec.get("name_ta"):
        rec["name_ta"] = name; changed = True
    if (not has_tamil(name)) and not rec.get("name_en"):
        rec["name_en"] = name.lower()[:60]; changed = True
    ta = rec.get("name_ta") or ""
    en = rec.get("name_en") or ""
    if ta and not en and not rec.get("name_en_typed"):
        got = sarvam_transliterate(ta, "ta-IN", "en-IN", timeout)
        if got:
            rec["name_en"] = got.lower()[:60]; changed = True
    if en and not ta and not rec.get("name_ta_typed"):
        got = sarvam_transliterate(en, "en-IN", "ta-IN", timeout)
        if got:
            rec["name_ta"] = ta_close_name(en, got)[:60]; changed = True
    return changed


# ---------- Sound matching: the same customer said again, spelled the way it is already stored ----------
PHON = str.maketrans({"k": "K", "g": "K", "q": "K", "c": "S", "s": "S", "x": "S", "z": "S",
                      "p": "P", "b": "P", "t": "T", "d": "T", "j": "J", "n": "N", "m": "M",
                      "l": "L", "r": "R", "v": "V", "y": "Y"})


def sound_key(name):
    """Rough sound skeleton: vowels dropped (first letter kept), similar letters folded together.
    raagul / ragul -> RK L, murugan / murukan -> MRKN. Only used to find an existing customer."""
    s = re.sub(r"[^a-z]", "", (name or "").lower())
    if len(s) < 3:
        return ""
    s = re.sub(r"(.)\1+", r"\1", s)
    for a, b in (("zh", "l"), ("sh", "s"), ("ch", "s"), ("th", "t"), ("dh", "d"), ("ph", "p"), ("kh", "k"), ("gh", "g")):
        s = s.replace(a, b)
    head, rest = s[0], s[1:]
    return (head + re.sub(r"[aeiouyhw]", "", rest)).translate(PHON)


def find_customer_by_sound(data, name, lang):
    """Existing customer whose stored name sounds like this one. Ambiguous = no match (never guess)."""
    key = sound_key(name)
    if not key:
        return None
    hits = []
    for nm, rec in data["customers"].items():
        for cand in (nm, rec.get("name_ta") or "", rec.get("name_en") or ""):
            if cand and sound_key(cand) == key:
                hits.append((nm, rec))
                break
    if len(hits) != 1:
        return None
    nm, rec = hits[0]
    shown = (rec.get("name_ta") if lang != "en" else rec.get("name_en")) or nm
    return {"person": nm, "cid": rec.get("cid", ""), "shown": shown,
            "name_ta": rec.get("name_ta", ""), "name_en": rec.get("name_en", ""),
            "phone": rec.get("phone", "")}


CUST_DELETE_WORDS = {"delete", "remove", "neeku", "neekkanum", "neekanum", "நீக்கு", "நீக்க", "நீக்கவும்",
                     "அழி", "அழிக்க", "தூக்கு", "தூக்கணும்"}
CUST_NOISE_WORDS = {"customer", "customers", "the", "a", "an", "வாடிக்கையாளர்", "வாடிக்கையாளரை", "வாடிக்கையாளரின்",
                    "பெயர்", "name"}


def name_base(s):
    """Letters only, no vowel signs or virama, so 'முருகனை' and 'முருகன்' are the same name."""
    s = (s or "").lower()
    s = re.sub(r"[\u0bbe-\u0bcd\u0bd7]", "", s)
    return re.sub(r"[^0-9a-z\u0b80-\u0bff]", "", s)


def name_close(a, b):
    """Two names the same once case endings and vowel signs are set aside."""
    a, b = name_base(a), name_base(b)
    if not a or not b:
        return False
    return a == b or a in b or b in a


@app.post("/cust-command")
def cust_command(body: TranscriptIn):
    """Customer voice commands on the Customers page. '<name> delete' finds that customer and the app
    asks before deleting; if the name cannot be told apart the app asks which customer instead of guessing."""
    text = (body.transcript or "").strip()
    low = text.lower()
    if not any(w in low for w in CUST_DELETE_WORDS):
        return {"action": "none"}
    data = load_stock()
    toks = [t for t in re.sub(r"[.,;!?।]+", " ", text).split() if t]
    rest = [t for t in toks
            if not any(w in t.lower() for w in CUST_DELETE_WORDS) and t.lower() not in CUST_NOISE_WORDS]
    nm = " ".join(rest).strip().lower()
    if nm:
        for key, rec in data["customers"].items():
            names = [key] + [x for x in (rec.get("name_ta", ""), rec.get("name_en", "")) if x]
            if any(name_close(nm, n) for n in names):
                shown = (rec.get("name_ta") if body.lang != "en" else rec.get("name_en")) or key
                return {"action": "delete", "person": key, "cid": rec.get("cid", ""), "shown": shown}
        hit = find_customer_by_sound(data, nm, body.lang)
        if hit:
            return {"action": "delete", "person": hit["person"], "cid": hit["cid"], "shown": hit["shown"]}
    return {"action": "delete", "person": None}


class NameScriptsIn(BaseModel):
    names: list[str] = []
    want: str = "en"


@app.post("/name-scripts")
def name_scripts(body: NameScriptsIn):
    """Give already-saved names their other script. Cached on the record; nothing is renamed."""
    want = "ta" if body.want == "ta" else "en"
    key = "name_ta" if want == "ta" else "name_en"
    src, tgt = ("en-IN", "ta-IN") if want == "ta" else ("ta-IN", "en-IN")
    data = load_stock()
    out, changed = {}, False
    for raw in (body.names or [])[:40]:
        name = (raw or "").strip().lower()[:60]
        if not name:
            continue
        rec = data["customers"].get(name)
        if rec is None:
            continue
        if rec.get(key):
            out[name] = rec[key]
            continue
        if rec.get(key + "_typed"):
            continue
        got = sarvam_transliterate(name, src, tgt)
        if got:
            rec[key] = (ta_close_name(name, got) if want == "ta" else got.lower())[:60]
            out[name] = rec[key]
            changed = True
    if changed:
        save_stock(data)
    return {"scripts": out}


@app.get("/customer-list")
def customer_list():
    data = load_stock()
    if _ensure_cids(data):
        save_stock(data)
    out = []
    for name, cust in data["customers"].items():
        bl = _cust_bills(data, name)
        out.append({"person": name, "cid": cust.get("cid", ""), "phone": cust.get("phone", ""),
                    "name_ta": cust.get("name_ta", ""), "name_en": cust.get("name_en", ""),
                    "bills": len(bl), "last": str(bl[0]["ts"]) if bl else "",
                    "total": sum(b["total"] for b in bl)})
    out.sort(key=lambda x: x["cid"])
    return {"people": out}


@app.get("/customer-detail")
def customer_detail(person: str):
    data = load_stock()
    if _ensure_cids(data):
        save_stock(data)
    name = person.strip().lower()
    cust = data["customers"].get(name)
    if cust is None:
        return JSONResponse({"error": "வாடிக்கையாளர் கிடைக்கவில்லை"}, status_code=404)
    bl = _cust_bills(data, name)
    return {"person": name, "cid": cust.get("cid", ""), "phone": cust.get("phone", ""),
            "name_ta": cust.get("name_ta", ""), "name_en": cust.get("name_en", ""),
            "bills": bl[:200], "bill_count": len(bl), "total": sum(b["total"] for b in bl)}


@app.get("/buy-list")
def buy_list():
    """min stock-ku keezha / samam irukkura items. Suggest = 2 x min_stock varaikkum vaanga."""
    data = load_stock()
    out = []
    for i in data["items"]:
        ms = i.get("min_stock", 5)
        if i["stock"] <= ms:
            out.append({"name": i["name"], "unit": i.get("unit", "piece"), "stock": i["stock"],
                        "min_stock": ms, "need": max(ms * 2 - i["stock"], 1)})
    out.sort(key=lambda x: x["stock"] / max(x["min_stock"], 1))
    return {"items": out, "owner_phone": data["settings"].get("owner_phone", "")}


@app.post("/item-update")
def item_update(body: ItemUpdateIn):
    """Item-oda sell price / cost price / min stock edit. -1 = touch vendaam."""
    data = load_stock()
    item = next((i for i in data["items"] if i["name"] == body.name), None)
    if item is None:
        return JSONResponse({"error": f"{body.name} ஸ்டாக் பட்டியலில் இல்லை"}, status_code=404)
    if body.price >= 0:
        item["price"] = body.price
    if body.cost_price >= 0:
        item["cost_price"] = body.cost_price
    if body.min_stock >= 0:
        item["min_stock"] = body.min_stock
    save_stock(data)
    return {"ok": True, "item": item}


class ItemRenameIn(BaseModel):
    name: str
    new_name: str


class ItemDeleteIn(BaseModel):
    name: str


@app.post("/item-rename")
def item_rename(body: ItemRenameIn):
    """Stock list-la item peyar maatrum. Pazhaya sales/kadan history-ya thodaathu (snapshot peyar apdiye)."""
    data = load_stock()
    new = body.new_name.strip()
    item = next((i for i in data["items"] if i["name"] == body.name), None)
    if item is None:
        return JSONResponse({"error": f"{body.name} ஸ்டாக் பட்டியலில் இல்லை"}, status_code=404)
    if not new:
        return JSONResponse({"error": "புதிய பெயர் எழுதுங்கள்"}, status_code=422)
    if any(i is not item and i["name"].strip().lower() == new.lower() for i in data["items"]):
        return JSONResponse({"error": f"{new} என்ற பெயர் ஏற்கனவே உள்ளது"}, status_code=409)
    old = item["name"]
    item["name"] = new
    al = item.setdefault("aliases", [])
    for a in [new.lower(), old.lower()] + name_parts(new) + name_parts(old):
        if a and a not in al:
            al.append(a)
    save_stock(data)
    return {"ok": True, "old": old, "item": item}


@app.post("/item-delete")
def item_delete(body: ItemDeleteIn):
    """Item-ah stock list-la irundhu mattum neekkum. sales/wastage/kadan history apdiye irukkum."""
    data = load_stock()
    item = next((i for i in data["items"] if i["name"] == body.name), None)
    if item is None:
        return JSONResponse({"error": f"{body.name} ஸ்டாக் பட்டியலில் இல்லை"}, status_code=404)
    data["items"] = [i for i in data["items"] if i is not item]
    save_stock(data)
    return {"ok": True, "deleted": body.name}


@app.get("/wastage/all")
def wastage_all(limit: int = 300):
    """Every damage ever recorded for this shop, newest first, grouped by day on the client.
    The record already exists in data["wastage"]: nothing here is reconstructed."""
    data = load_stock()
    rows = [w for w in data.get("wastage", []) if w.get("name")]
    rows.sort(key=lambda w: str(w.get("ts", "")), reverse=True)
    rows = rows[:max(1, min(limit, 2000))]
    days = {}
    for w in rows:
        d = str(w.get("ts", ""))[:10]
        days[d] = days.get(d, 0) + (w.get("loss") or 0)
    return {"entries": rows, "count": len(rows),
            "total": sum((w.get("loss") or 0) for w in rows),
            "days": [{"date": k, "loss": v} for k, v in sorted(days.items(), reverse=True)]}


@app.post("/wastage")
def wastage(body: WasteIn):
    """Veen/damage: stock kammi, loss = qty * cost_price (cost theriyalana loss 0, note mattum)."""
    data = load_stock()
    _canon_item_names(body.items, data)
    by_name = {i["name"]: i for i in data["items"]}
    recorded = []
    total_loss = 0
    unknown = []
    for it in body.items:   # veenaachu-vum stock-ai minus-ku konduvara koodadhu
        item = by_name.get(it.name)
        if item is not None and it.qty > max(item["stock"], 0):
            avail = max(item["stock"], 0)
            return JSONResponse({"error": f"{it.name} ஸ்டாக் உள்ளது: {avail} மட்டும். சேதம் சேமிக்கப்படவில்லை.",
                                 "item": it.name, "available": avail}, status_code=409)
    for it in body.items:
        item = by_name.get(it.name)
        if item is None or it.qty <= 0:
            continue
        item["stock"] -= it.qty
        cp = item.get("cost_price")
        loss = it.qty * cp if cp is not None else 0
        if cp is None:
            unknown.append(it.name)
        total_loss += loss
        rec = {"name": it.name, "qty": it.qty, "unit": it.unit, "loss": loss,
               "ts": now_ist().isoformat(timespec="seconds")}
        data["wastage"].append(rec)
        recorded.append(rec)
    save_stock(data)
    return {"ok": True, "recorded": recorded, "loss": total_loss,
            "cost_unknown": unknown,
            "stock": [i for i in data["items"]]}


@app.get("/dashboard")
def dashboard(period: str = "today", date: str = ""):
    day = date.strip()[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        day = ""
    if period not in ("today", "week", "month", "yesterday", "date"):
        period = "today"
    return dashboard_data(load_stock(), period, day if period == "date" else "")


@app.get("/bill-no")
def bill_no(ts: str = ""):
    """Running bill number = position of the sale in this shop's saved sales (1 = first ever)."""
    data = load_stock()
    for i, s_ in enumerate(data["sales"]):
        if s_.get("ts") == ts:
            return {"no": str(i + 1).zfill(4)}
    return {"no": ""}


@app.get("/customers")
def customers():
    return load_stock()["customers"]


@app.post("/customer")
def customer(body: CustomerIn):
    """Customer name (+ optional WhatsApp number). App makes the ID."""
    name = body.name.strip().lower()[:60]
    if not name:
        return JSONResponse({"error": "பெயர் வேண்டும்"}, status_code=400)
    digits = re.sub(r"\D", "", body.phone)
    if body.phone and len(digits) < 10:
        return JSONResponse({"error": "10 இலக்க எண் போடுங்கள்"}, status_code=400)
    data = load_stock()
    if digits:
        # same mobile number already saved under another name = same person coming back: use the saved one
        for nm, c in data["customers"].items():
            if (c or {}).get("phone") == digits[-10:] and nm != name:
                return {"ok": True, "name": nm, "existing": True, **c}
    # customer identity = phone number. Same typed name but a DIFFERENT number = a different person: own record, never overwrite
    if digits and (data["customers"].get(name) or {}).get("phone") and data["customers"][name]["phone"] != digits[-10:]:
        ph = digits[-10:]
        for n_ in range(4, 11):
            key = (name + " " + ph[-n_:])[:70]
            if key not in data["customers"] or (data["customers"][key] or {}).get("phone") == ph:
                break
        name = key
    cur = data["customers"].get(name, {"phone": ""})
    existed = name in data["customers"]
    if digits:
        cur["phone"] = digits[-10:]
    fill_name_scripts(cur, name)
    data["customers"][name] = cur
    _ensure_cids(data)
    save_stock(data)
    return {"ok": True, "name": name, "existing": existed, **data["customers"][name]}


@app.get("/summary")
def summary():
    return {"text": today_summary_text(load_stock())}


# ---------- Round 2: voice name capture, stock voice add, backup, setup/login (demo-level) ----------
NAME_DROP = {"add", "new", "customer", "customers", "name", "naam", "peru", "peyar", "pera", "is", "my", "the", "a", "an",
             "please", "save", "enter", "puthu", "pudhu", "putusu", "புது", "புதிய", "பெயர்", "பேர்", "வாடிக்கையாளர்",
             "சேர்", "சேர்க்க", "சேருங்க", "போடு", "போடுங்க", "ஒரு", "என்", "என்னோட", "ennoda", "en", "oru", "sollu",
             "சொல்லு", "இவர்", "இவரு", "serkka", "serunga", "sertha", "ok", "okay", "hello", "hi", "um", "uh", "ah", "pannunga", "pannu", "panni", "pannungo", "பண்ணுங்க", "பண்ணு", "பண்ணி", "செய்", "செய்யுங்க", "kudunga", "தாங்க", "la", "ல", "ல்", "ku", "க்கு", "ah", "ஆ",
             "நம்பர்", "நம்பெர்", "எண்", "மொபைல்", "கைபேசி", "போன்", "number", "mobile", "phone", "no", "num", "நான்", "எனக்கு", "வணக்கம்", "நன்றி",
             "இது", "அது", "இந்த", "அந்த", "அவர்", "அவரு", "எல்லாம்", "இங்க", "அங்க", "சொன்னேன்", "சொன்னது", "பேரு"}


NAME_STOP = {"சரி", "ஆமா", "ஆம்", "இல்ல", "இல்லை", "ஓகே", "ஹலோ", "வணக்கம்", "நன்றி", "என்ன", "எப்படி",
             "யார்", "எது", "எங்கே", "சொல்லு", "சொல்லுங்க", "பேசு", "ok", "okay", "yes", "no", "hello", "hi", "thanks"}
NAME_BAD_END = ("லே", "இல்", "க்கு", "க்கும்", "கிறேன்", "கிறது", "கிறார்", "கிறாள்", "வில்லை", "வேண்டும்",
                "இருக்கு", "உள்ளது", "போட்டு", "பண்ணு", "பண்ணுங்க", "சொல்லு", "சொல்லுங்க", "பேசு", "பேசுறேன்",
                "வரேன்", "போறேன்", "வந்து", "ஆமா", "இல்ல", "இல்லை", "தெரியும்", "தெரியல", "முடியும்", "முடியல",
                "சாப்பிட", "வாங்க", "போங்க")


DELETE_WORDS = ("delete", "remove", "நீக்கு", "நீக்க", "அழி", "டெலீட்", "தூக்கு", "வேண்டாம்")
# build 4750: damage said on the stock page used to fall through to the add-item flow (which asks the
# buying price first). These words route it to the damage path instead.
DAMAGE_WORDS = ("சேதம்", "சேதமாக்க", "வீண", "damage", "damaged", "broken", "waste", "wasted", "உடைந்த", "உடஞ்ச")
LOW_WORDS = ("low stock", "lowstock", "லோ ஸ்டாக்", "குறைந்த ஸ்டாக்", "குறைவான ஸ்டாக்", "ஸ்டாக் குறைவு", "கம்மி")


@app.post("/stock-command")
def stock_command(body: TranscriptIn):
    """Stock voice commands: '<item> delete' removes that product (the app asks first), 'low stock' jumps to the
    low-stock list. Anything else is a normal add, so the field-by-field flow takes over."""
    text = (body.transcript or "").strip()
    low = text.lower()
    data = load_stock()
    if any(w in low for w in LOW_WORDS):
        return {"action": "lowstock"}
    # a bare item name ("பூண்டு") must never reach the remove path: a delete needs a delete word in the
    # same sentence, and never when a quantity is being given for that item.
    _toks = [t for t in re.sub(r"[.,;!?।]+", " ", text).split() if t]
    _del_hit = any(any(w in t.lower() for w in DELETE_WORDS) for t in _toks)
    _num_hit = any(any(c.isdigit() for c in t) for t in _toks)
    if _del_hit and not _num_hit:
        toks = [t for t in re.sub(r"[.,;!?।]+", " ", text).split() if t]
        spans = find_alias_spans(toks, data["items"])
        if spans:
            return {"action": "delete", "name": spans[0][2]["name"]}
        rest = [t for t in toks if not any(w in t.lower() for w in DELETE_WORDS)]
        nm = " ".join(rest).strip()
        if nm:
            for it in data["items"]:
                if nm.lower() in it["name"].lower() or it["name"].lower() in nm.lower():
                    return {"action": "delete", "name": it["name"]}
        return {"action": "delete", "name": None}
    if any(w in low for w in DAMAGE_WORDS):
        toks = [t for t in re.sub(r"[.,;!?।]+", " ", text).split() if t]
        spans = find_alias_spans(toks, data["items"])
        name = spans[0][2]["name"] if spans else None
        qty = None
        for t in toks:
            d = re.sub(r"\D", "", t)
            if d and len(d) <= 4:
                qty = int(d)
                break
        return {"action": "damage", "name": name, "qty": qty}
    return {"action": "add"}


# ---------- Which script is this name in? ----------
TA_RANGE = re.compile(r"[\u0b80-\u0bff]")


def has_tamil(s):
    return bool(TA_RANGE.search(s or ""))


PHONE_IN_TEXT = re.compile(r"(?<!\d)((?:\d[\s\-]?){9,14}\d)(?!\d)")


@app.post("/extract-name")
def extract_name(body: TranscriptIn):
    """Voice customer add: out of whatever was said keep ONLY a customer name and a mobile number.
    Every other word is ignored, so a stray sentence yields no name and nothing is offered to save."""
    raw = body.transcript or ""
    phone = ""
    m = PHONE_IN_TEXT.search(raw)
    if m:
        d = re.sub(r"\D", "", m.group(1))
        if len(d) >= 10:
            phone = d[-10:]
    text = re.sub(r"[.,;!?।]+", " ", PHONE_IN_TEXT.sub(" ", raw)).strip()
    keep = []
    for t in [x for x in text.split() if x]:
        if t.lower() in NAME_DROP or t in NAME_DROP:
            continue
        if any(c.isdigit() for c in t):
            continue
        if len([c for c in t if c.isalpha()]) < 2:
            continue
        if t.lower() in NAME_STOP or t in NAME_STOP:
            continue
        if t in TAMIL_NUMBERS or t.lower() in TAMIL_NUMBERS:
            continue
        if t.endswith(NAME_BAD_END):
            continue
        keep.append(t)
        if len(keep) == 3:
            break
    if not keep:
        return JSONResponse({"error": "பெயர் புரியவில்லை. பெயரை மட்டும் சொல்லுங்கள்." if body.lang != "en"
                             else "Could not catch a name. Say only the name."}, status_code=422)
    name = " ".join(keep).strip().lower()[:60]
    data = load_stock()
    if body.lang == "en" and has_tamil(name):
        latin = sarvam_transliterate(name, "ta-IN", "en-IN")   # Tamil-spoken name in English mode
        if latin:
            name = latin.lower()[:60]
    hit = find_customer_by_sound(data, name, body.lang)
    if hit:
        return {"name": hit["shown"].lower()[:60], "phone": phone or hit["phone"],
                "existing": {"person": hit["person"], "cid": hit["cid"]}}
    return {"name": name, "phone": phone}


STOCK_NOISE = NAME_DROP | set(RESTOCK_WORDS) | set(FILLER) | set(ADD_FILLER) | {"stock", "ஸ்டாக்", "item", "பொருள்", "quantity", "qty"}


@app.post("/stock-voice-parse")
def stock_voice_parse(body: TranscriptIn):
    """Voice stock add: only item name + quantity. Everything else ignored. Client reads back and asks yes/no."""
    data = load_stock()
    text = re.sub(r"[.,;!?।]+(?=\s|$)", "", (body.transcript or "").strip())
    toks = text.split()
    qty, _ = find_number(toks)
    has_num = any(t.isdigit() or t in TAMIL_NUMBERS for t in toks)
    if not has_num:
        return JSONResponse({"error": "எண்ணிக்கை புரியவில்லை. பொருள் பெயர் மற்றும் எண்ணிக்கை சொல்லுங்கள்." if body.lang != "en"
                             else "No quantity heard. Say the item name and a number."}, status_code=422)
    spans = find_alias_spans(toks, data["items"])
    if spans:
        it = spans[0][2]
        name, exists, unit = it["name"], True, it.get("unit", "piece")
    else:
        drop = STOCK_NOISE | set(TAMIL_NUMBERS.keys()) | set(UNIT_WORDS)
        keep = [t for t in toks if not t.isdigit() and t.lower() not in drop and t not in drop]
        if not keep or len(keep) > 3:
            return JSONResponse({"error": "பொருள் பெயர் புரியவில்லை." if body.lang != "en" else "Could not catch the item name."},
                                status_code=422)
        name, exists, unit = " ".join(keep), False, guess_unit(text, "piece")
    if qty <= 0 or qty > 100000:
        return JSONResponse({"error": "எண்ணிக்கை சரியில்லை." if body.lang != "en" else "Quantity is not valid."}, status_code=422)
    return {"name": name, "qty": qty, "unit": unit, "exists": exists}


EXTRA_NUMS = {"பதினொன்று": 11, "பன்னிரண்டு": 12, "இருபது": 20, "முப்பது": 30, "நாற்பது": 40, "ஐம்பது": 50, "அம்பது": 50,
              "அறுபது": 60, "எழுபது": 70, "எண்பது": 80, "தொண்ணூறு": 90, "நூறு": 100, "irupathu": 20, "muppathu": 30,
              "nalpathu": 40, "naarpathu": 40, "aimbathu": 50, "ambathu": 50, "arubathu": 60, "ezhupathu": 70, "enbathu": 80,
              "thonnooru": 90, "nooru": 100, "nootru": 100, "hundred": 100, "eleven": 11, "twelve": 12, "thirteen": 13,
              "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
              "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
              "பதினைந்து": 15, "pathinaindhu": 15, "paththu": 10, "thousand": 1000, "aayiram": 1000, "ஆயிரம்": 1000}
SKIP_WORDS = {"skip", "no", "none", "illa", "illai", "இல்ல", "இல்லை", "vendam", "venam", "வேண்டாம்", "வேணாம்", "next", "default", "அடுத்து"}


def spoken_number(text):
    """First number in the speech: digits, or Tamil/Tanglish/English words ('fifty five', 'nooru', 'இருபது'). None if no number."""
    toks = [t.strip(",.;!?\u0022'₹").lower() for t in re.split(r"\s+", text or "") if t.strip(",.;!?\u0022'₹")]
    vals = []
    for t in toks:
        t2 = t.replace(",", "")
        if re.fullmatch(r"\d+(\.\d+)?", t2):
            vals.append(float(t2) if "." in t2 else int(t2))
        elif t in EXTRA_NUMS:
            vals.append(EXTRA_NUMS[t])
        elif t in TAMIL_NUMBERS:
            vals.append(TAMIL_NUMBERS[t])
        elif vals and vals[-1] is not None:
            vals.append(None)   # a non-number word ends a number group once we have started
        if vals and vals[-1] is None:
            break
    nums = [v for v in vals if v is not None]
    if not nums:
        return None
    if isinstance(nums[0], float) or (len(toks) and re.fullmatch(r"[\d,.]+", toks[0]) is not None):
        return nums[0]
    total, cur = 0, 0
    for v in nums:
        if v == 100:
            cur = (cur or 1) * 100
        elif v == 1000:
            total += (cur or 1) * 1000; cur = 0
        else:
            cur += v
    return total + cur


class StockFieldIn(BaseModel):
    field: str
    transcript: str
    lang: str = "ta"


NAME_NOISE_STOCK = {"the", "is", "a", "an", "name", "product", "item", "peru", "peyar", "பெயர்", "பொருள்", "ஐட்டம்", "add",
                    "new", "puthu", "pudhu", "புது", "புதிய", "it", "its", "called", "this", "sollu", "சொல்லு", "ok", "okay", "um", "uh",
                    "என்", "ennoda", "என்னோட", "oru", "ஒரு", "pannu", "பண்ணு", "stock", "ஸ்டாக்"}


@app.post("/stock-field")
def stock_field(body: StockFieldIn):
    """One answer of the stock voice-add flow: name | cost | price | qty | limit. Brand names are kept as spoken."""
    en = body.lang == "en"
    text = re.sub(r"[.,;!?।]+(?=\s|$)", "", (body.transcript or "").strip())
    f = body.field
    bad = lambda ta, e: JSONResponse({"error": e if en else ta}, status_code=422)
    if f == "name":
        text = fix_pronunciation(text)
        toks = [t for t in text.split() if t]
        # build 4750: pull the item name out of normal speech ("onion 5 vangi vachen") by matching the
        # words against the items already in stock. Numbers and filler are ignored, not treated as part of
        # the name, so a normal sentence is not rejected any more.
        data = load_stock()
        spans = find_alias_spans(toks, data["items"])
        if spans:
            item = spans[0][2]
            qty = None
            for t in toks:
                d = re.sub(r"\D", "", t)
                if d and len(d) <= 4:
                    qty = int(d)
                    break
            out = {"value": item["name"], "exists": True}
            if qty:
                out["qty"] = qty
            return out
        keep = [t for t in toks if t.lower() not in NAME_NOISE_STOCK and t not in NAME_NOISE_STOCK
                and not any(c.isdigit() for c in t)]
        if not keep or len(keep) > 5:
            return bad("பொருள் பெயர் புரியவில்லை. பெயரை மட்டும் சொல்லுங்கள்.", "Could not catch the product name. Say only the name.")
        name = " ".join(w[:1].upper() + w[1:] if w.isascii() else w for w in keep)[:60]
        if name.lower() in SYN_INDEX:
            name = canonical_product(name.lower())
        m = next((i for i in data["items"] if i["name"].lower() == name.lower()), None)
        return {"value": m["name"] if m else name, "exists": bool(m)}
    low = set(t.strip(",.;!?").lower() for t in text.split())
    if f == "limit" and (low & SKIP_WORDS or not text):
        return {"value": None, "skipped": True}
    n = spoken_number(text)
    if n is None:
        return bad("எண் புரியவில்லை. எண்ணை மட்டும் சொல்லுங்கள்.", "Could not catch a number. Say only the number.")
    if f in ("cost", "price", "qty") and n <= 0 or n > 10000000:
        return bad("எண் சரியில்லை.", "That number is not valid.")
    if f == "limit" and n < 0:
        return bad("எண் சரியில்லை.", "That number is not valid.")
    out = {"value": n}
    if f == "qty":
        unit = guess_unit(text, "piece")
        for t in text.lower().split():
            if t.strip(",.") in UNIT_CANON:
                unit = UNIT_CANON[t.strip(",.")]
                break
        out["unit"] = unit
    return out


class CustEditIn(BaseModel):
    old: str
    new: str = ""
    phone: str = ""


@app.post("/customer-edit")
def customer_edit(body: CustEditIn):
    """Fix a mis-heard name and/or phone. Renaming moves that customer's bills to the new name, as before.
    The script he typed the name in is remembered as hand-typed, so transliteration never replaces it again."""
    old = body.old.strip().lower()
    new = (body.new.strip().lower() or old)[:60]
    data = load_stock()
    if old not in data["customers"]:
        return JSONResponse({"error": "வாடிக்கையாளர் கிடைக்கவில்லை"}, status_code=404)
    digits = re.sub(r"\D", "", body.phone)
    if body.phone and len(digits) < 10:
        return JSONResponse({"error": "10 இலக்க எண் போடுங்கள்"}, status_code=400)
    if new != old and new in data["customers"]:
        return JSONResponse({"error": "இந்த பெயர் ஏற்கனவே உள்ளது"}, status_code=409)
    cust = data["customers"].pop(old)
    cust["phone"] = digits[-10:] if digits else ""
    if new != old:                                 # a save with the name untouched must not mark it hand-typed
        if has_tamil(new):
            cust["name_ta"] = new
            cust["name_ta_typed"] = True
            if not cust.get("name_en_typed"):
                cust.pop("name_en", None)          # the Latin side follows the corrected Tamil name
        else:
            cust["name_en"] = new
            cust["name_en_typed"] = True
            if not cust.get("name_ta_typed"):
                cust.pop("name_ta", None)          # the Tamil side follows the corrected Latin name
        fill_name_scripts(cust, new)
    data["customers"][new] = cust
    if new != old:
        for s in data["sales"]:
            if (s.get("customer") or "").strip().lower() == old:
                s["customer"] = new
    save_stock(data)
    return {"ok": True, "name": new, "name_ta": cust.get("name_ta", ""),
            "name_en": cust.get("name_en", ""), "phone": cust.get("phone", ""), "cid": cust.get("cid", "")}


class CustDelIn(BaseModel):
    name: str


@app.post("/customer-delete")
def customer_delete(body: CustDelIn):
    """Remove a customer. Their old bills stay in history as normal (no name) bills, nothing else is lost."""
    name = body.name.strip().lower()
    data = load_stock()
    if name not in data["customers"]:
        return JSONResponse({"error": "வாடிக்கையாளர் கிடைக்கவில்லை"}, status_code=404)
    data["customers"].pop(name)
    kept = 0
    for s in data["sales"]:
        if (s.get("customer") or "").strip().lower() == name:
            s["customer"] = ""
            kept += 1
    save_stock(data)
    return {"ok": True, "bills_kept": kept}


@app.get("/backup")
def backup():
    data = load_stock()
    s = dict(data.get("settings", {}))
    s.pop("auth", None)
    out = dict(data)
    out["settings"] = s
    fn = "anon-voice-backup-" + now_ist().strftime("%Y%m%d-%H%M") + ".json"
    return JSONResponse(out, headers={"Content-Disposition": f'attachment; filename="{fn}"'})


class SetupIn(BaseModel):
    name: str = ""
    phone: str = ""
    store: str = ""
    password: str = ""
    pin: str = ""
    device: str = ""


def _pw_hash(pw, salt):
    import hashlib
    return hashlib.sha256((salt + pw).encode("utf-8")).hexdigest()


def _norm_phone(p):
    digits = re.sub(r"\D", "", p or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return digits


def _dev_acct(device):
    if not device:
        return ""
    return _acct_db()["devices"].get(device, "")


@app.middleware("http")
async def _tenant(request, call_next):
    """Each request belongs to the shop linked to its X-Device header. No linked shop = no data access."""
    path = request.url.path
    open_paths = ("/", "/build", "/setup-status", "/signup", "/login", "/logout", "/favicon.ico", "/config", "/google-login")
    dev = request.headers.get("x-device", "") or request.query_params.get("device", "")
    acct = _dev_acct(dev)
    tok = CUR_ACCT.set(acct)
    try:
        if not acct and path not in open_paths:
            return JSONResponse({"error": "login", "need_login": True}, status_code=401)
        return await call_next(request)
    finally:
        CUR_ACCT.reset(tok)


@app.get("/setup-status")
def setup_status(device: str = ""):
    acct = _dev_acct(device)
    if not acct:
        return {"setup": False, "known": False}
    tok = CUR_ACCT.set(acct)
    try:
        data = load_stock()
    finally:
        CUR_ACCT.reset(tok)
    owner = data["settings"].get("owner", {})
    return {"setup": True, "known": True, "name": owner.get("name", ""),
            "store": (data["settings"].get("shop", {}).get("name", "") or ""),
            "phone": data["settings"].get("owner_phone", "")}


def _link_response(digits):
    return {"ok": True}


@app.post("/signup")
def signup(body: SetupIn):
    """Sign up: name, mobile, shop name, password. A mobile that already has an account must log in instead."""
    name, store = body.name.strip()[:60], body.store.strip()[:60]
    digits = _norm_phone(body.phone)
    if not name or not store:
        return JSONResponse({"error": "பெயர் மற்றும் கடை பெயர் வேண்டும்"}, status_code=400)
    if len(digits) != 10 or digits[0] not in "6789":
        return JSONResponse({"error": "சரியான 10 இலக்க எண் போடுங்கள்"}, status_code=400)
    if len(body.password) < 1:
        return JSONResponse({"error": "கடவுச்சொல் வேண்டும்"}, status_code=400)
    if not body.device:
        return JSONResponse({"error": "சாதனம் தெரியவில்லை"}, status_code=400)
    with _ACCT_LOCK:
        db = _acct_db()
        if digits in db["accounts"]:
            return JSONResponse({"error": "இந்த எண்ணில் கணக்கு ஏற்கனவே உள்ளது. உள்நுழையுங்கள்.", "exists": True}, status_code=409)
        salt = os.urandom(8).hex()
        db["accounts"][digits] = {"salt": salt, "hash": _pw_hash(body.password, salt)}
        db["devices"][body.device] = digits
        _acct_db_save(db)
    tok = CUR_ACCT.set(digits)
    try:
        data = load_stock()
        data["settings"]["owner"] = {"name": name}
        data["settings"]["owner_phone"] = digits
        data["settings"]["shop"] = {"name": store, "address": "", "phone": ""}
        save_stock(data)
    finally:
        CUR_ACCT.reset(tok)
    return {"ok": True}


@app.post("/login")
def login(body: SetupIn):
    """Returning user: mobile + password only."""
    digits = _norm_phone(body.phone)
    if len(digits) != 10:
        return JSONResponse({"error": "சரியான 10 இலக்க எண் போடுங்கள்"}, status_code=400)
    if not body.device:
        return JSONResponse({"error": "சாதனம் தெரியவில்லை"}, status_code=400)
    with _ACCT_LOCK:
        db = _acct_db()
        acc = db["accounts"].get(digits)
        if not acc:
            return JSONResponse({"error": "இந்த எண்ணில் கணக்கு இல்லை. முதலில் பதிவு செய்யுங்கள்.", "no_account": True}, status_code=404)
        if _pw_hash(body.password, acc["salt"]) != acc["hash"]:
            return JSONResponse({"error": "கடவுச்சொல் தவறு"}, status_code=401)
        db["devices"][body.device] = digits
        _acct_db_save(db)
    return {"ok": True}


# ---------- Optional Google sign-in (also used for "forgot password") ----------
@app.get("/config")
def public_config():
    return {"google_client_id": os.getenv("GOOGLE_CLIENT_ID", "").strip()}


def _verify_google(credential):
    """Check a Google sign-in token with Google. Returns (sub, email) or None. Needs GOOGLE_CLIENT_ID."""
    cid = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    if not cid or not credential:
        return None
    try:
        r = requests.get("https://oauth2.googleapis.com/tokeninfo", params={"id_token": credential}, timeout=8)
        if r.status_code != 200:
            return None
        j = r.json()
    except Exception:
        return None
    if j.get("aud") != cid or j.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        return None
    if str(j.get("email_verified")).lower() != "true" or not j.get("sub"):
        return None
    try:
        if int(j.get("exp", 0)) < time.time():
            return None
    except Exception:
        return None
    return j["sub"], j.get("email", "")


class GoogleIn(BaseModel):
    credential: str = ""
    device: str = ""


class PwIn(BaseModel):
    password: str = ""


@app.post("/google-login")
def google_login(body: GoogleIn):
    if not os.getenv("GOOGLE_CLIENT_ID", "").strip():
        return JSONResponse({"error": "Google sign-in is not set up yet", "disabled": True}, status_code=503)
    g = _verify_google(body.credential)
    if not g or not body.device:
        return JSONResponse({"error": "Google sign-in failed"}, status_code=401)
    with _ACCT_LOCK:
        db = _acct_db()
        digits = db.get("google", {}).get(g[0])
        if not digits or digits not in db["accounts"]:
            return JSONResponse({"error": "This Google account is not linked yet", "unlinked": True}, status_code=404)
        db["devices"][body.device] = digits
        _acct_db_save(db)
    return {"ok": True}


@app.post("/google-link")
def google_link(body: GoogleIn):
    """Logged-in shop links one Google account to itself (so it can sign in with Google later)."""
    acct = CUR_ACCT.get()
    g = _verify_google(body.credential)
    if not g:
        return JSONResponse({"error": "Google sign-in failed"}, status_code=401)
    with _ACCT_LOCK:
        db = _acct_db()
        gm = db.setdefault("google", {})
        if gm.get(g[0]) not in (None, acct):
            return JSONResponse({"error": "This Google account is already linked to another shop"}, status_code=409)
        for k in [k for k, v in gm.items() if v == acct]:
            gm.pop(k)
        gm[g[0]] = acct
        db["accounts"][acct]["google_email"] = g[1]
        _acct_db_save(db)
    return {"ok": True, "email": g[1]}


@app.post("/google-unlink")
def google_unlink():
    acct = CUR_ACCT.get()
    with _ACCT_LOCK:
        db = _acct_db()
        gm = db.setdefault("google", {})
        for k in [k for k, v in gm.items() if v == acct]:
            gm.pop(k)
        db["accounts"][acct].pop("google_email", None)
        _acct_db_save(db)
    return {"ok": True}


@app.get("/account-status")
def account_status():
    acct = CUR_ACCT.get()
    acc = _acct_db()["accounts"].get(acct, {})
    return {"google_enabled": bool(os.getenv("GOOGLE_CLIENT_ID", "").strip()),
            "google_email": acc.get("google_email", "")}


@app.post("/set-password")
def set_password(body: PwIn):
    """Signed-in shop sets a new password (used right after the Forgot-password Google sign-in)."""
    acct = CUR_ACCT.get()
    if len(body.password) < 1:
        return JSONResponse({"error": "கடவுச்சொல் வேண்டும்"}, status_code=400)
    with _ACCT_LOCK:
        db = _acct_db()
        acc = db["accounts"].get(acct)
        if not acc:
            return JSONResponse({"error": "login"}, status_code=401)
        salt = os.urandom(8).hex()
        acc["salt"], acc["hash"] = salt, _pw_hash(body.password, salt)
        _acct_db_save(db)
    return {"ok": True}


@app.post("/logout")
def logout(body: SetupIn):
    with _ACCT_LOCK:
        db = _acct_db()
        db["devices"].pop(body.device, None)
        _acct_db_save(db)
    return {"ok": True}


class OwnerIn(BaseModel):
    name: str = ""
    phone: str = ""


@app.post("/owner")
def set_owner(body: OwnerIn):
    if not body.name.strip():
        return JSONResponse({"error": "பெயர் வேண்டும்"}, status_code=400)
    data = load_stock()
    data["settings"]["owner"] = {"name": body.name.strip()[:60]}
    if body.phone.strip():
        d = _norm_phone(body.phone)
        if len(d) != 10:
            return JSONResponse({"error": "10 இலக்க எண் போடுங்கள்"}, status_code=400)
        data["settings"]["owner_phone"] = d
    save_stock(data)
    return {"ok": True}
