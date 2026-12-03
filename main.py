import datetime
import json
import os
import re

import requests
from dotenv import load_dotenv
from fastapi import FastAPI, File, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

load_dotenv()  # reads SARVAM_API_KEY from .env (key is never printed)
SARVAM_URL = os.getenv("SARVAM_STT_URL", "https://api.sarvam.ai/speech-to-text")
SARVAM_TTS_URL = os.getenv("SARVAM_TTS_URL", "https://api.sarvam.ai/text-to-speech")
# Voice settings (.env-la maathalam): ta-IN-ku Sarvam recommend: ishita/ritu (female), ratan/rohan (male)
TTS_MODEL = os.getenv("SARVAM_TTS_MODEL", "bulbul:v3")
TTS_SPEAKER = os.getenv("SARVAM_TTS_SPEAKER", "ishita")
TTS_PACE = float(os.getenv("SARVAM_TTS_PACE", "0.9"))  # 0.9 = konjam slow, clear-a kekum
STOCK_FILE = "stock.json"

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
WASTE_WORDS = ["veenaachu", "வீணாச்சு", "வீணாயிடுச்சு", "veen", "வீண்", "waste", "நஷ்டம்", "nashtam", "கெட்டுப்", "kettu"] 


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
    return ch


def load_stock():
    if not os.path.exists(STOCK_FILE):
        with open(STOCK_FILE, "w", encoding="utf-8") as f:
            json.dump(STARTER_STOCK, f, ensure_ascii=False, indent=2)
    with open(STOCK_FILE, encoding="utf-8") as f:
        data = json.load(f)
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
    with open(STOCK_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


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


# ---------- Multi-item parsing ----------
def find_alias_spans(tokens, items):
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
    chosen.sort(key=lambda c: c[0])
    return chosen


def extract_items(text, items):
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
    pattern_before = bool(find_number(tokens[:spans[0][0]])[1])
    found = []
    covered = set()
    for idx, (s, e, item) in enumerate(spans):
        next_start = spans[idx + 1][0] if idx + 1 < len(spans) else len(tokens)
        prev_end = spans[idx - 1][1] if idx > 0 else 0
        if pattern_before:
            qty, hit = find_number(tokens[prev_end:s])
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
            | set(ADD_FILLER) | set(MONEY_WORDS) | {"and", "மற்றும்", "bill", "பில்"})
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
    today = datetime.date.today().isoformat()
    sales = [s for s in data["sales"] if str(s.get("ts", "")).startswith(today)]
    total = sum(s.get("total", 0) for s in sales)
    udhaar_total = sum(u.get("balance", 0) for u in data["udhaar"].values())
    text = f"இன்று {len(sales)} விற்பனை, மொத்தம் {total} ரூபாய்."
    if udhaar_total:
        text += f" கடன் பாக்கி மொத்தம் {udhaar_total} ரூபாய்."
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
        days = (datetime.date.today() - d).days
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


def dashboard_data(data, period):
    """period: today | week | month. Full P&L: sales, cost, gross, expense+loss, net, margin."""
    today = datetime.date.today()
    if period == "week":
        start = today - datetime.timedelta(days=today.weekday())
    elif period == "month":
        start = today.replace(day=1)
    else:
        start = today
    start_s = start.isoformat()
    sales = [s for s in data["sales"] if str(s.get("ts", ""))[:10] >= start_s]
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
            cp = items_by_name.get(it["name"], {}).get("cost_price")
            if cp is None:
                d["cost_known"] = False
                cost_unknown_names.add(it["name"])
            else:
                d["cost"] += q * cp
                cost_total += q * cp
    expenses = [e for e in data["expenses"] if str(e.get("ts", ""))[:10] >= start_s]
    expense_total = sum(e.get("amount", 0) for e in expenses)
    wastage = [w for w in data["wastage"] if str(w.get("ts", ""))[:10] >= start_s]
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
    people = []
    over_limit = 0
    for p, u in data["udhaar"].items():
        bal = u.get("balance", 0)
        lim = data["customers"].get(p, {}).get("limit", 0)
        if bal > 0:
            people.append({"person": p, "balance": bal})
            if lim and bal > lim:
                over_limit += 1
    people.sort(key=lambda x: -x["balance"])
    alerts = [{"name": i["name"], "stock": max(i["stock"], 0), "unit": i["unit"],
               "min_stock": i.get("min_stock", 5), "status": stock_status(i)}
              for i in data["items"] if stock_status(i) != "green"]
    return {"period": period, "from": start_s, "to": today.isoformat(),
            "sales_count": len(sales), "total": total,
            "cost_total": cost_total, "cost_unknown": sorted(cost_unknown_names),
            "gross": gross, "expense_total": expense_total, "loss_total": loss_total,
            "net": net, "margin_pct": margin_pct,
            "cost_share": round(cost_total / total * 100) if total else 0,
            "top_items": top, "items_sold": sold_all, "margin_high": high, "margin_low": lowm,
            "udhaar_outstanding": sum(p["balance"] for p in people),
            "udhaar_people": people, "udhaar_over_limit": over_limit,
            "written_off": data.get("written_off", 0),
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


def smalltalk_reply(text, items):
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
        return "நல்லா இருக்கேன்! உங்களுக்கு என்ன வேணும்?"
    if s & THANKS_TOK:
        return "பரவாயில்லை! வேறு என்ன வேணும்?"
    if s & BYE_TOK:
        return "சரி, பிறகு பார்க்கலாம்!"
    if s & GREET_TOK:
        return "வணக்கம்! என்ன வேணும்?"
    return None


# ---------- Voice questions (answer mattum, ethaiyum save panna maattom) ----------
Q_TIME = {"time", "neram", "நேரம்", "மணி", "mani", "date", "தேதி", "thethi", "theti", "naal", "நாள்", "day", "kizhamai", "கிழமை"}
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
TA_DAYS = ["திங்கள்", "செவ்வாய்", "புதன்", "வியாழன்", "வெள்ளி", "சனி", "ஞாயிறு"]
TA_MONTHS = ["ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்", "செப்டம்பர்", "அக்டோபர்", "நவம்பர்", "டிசம்பர்"]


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
    period = "month" if ts & Q_MONTH else "week" if ts & Q_WEEK else "today"
    p_en = {"today": "Today", "week": "This week", "month": "This month"}[period]
    p_ta = {"today": "இன்று", "week": "இந்த வாரம்", "month": "இந்த மாதம்"}[period]

    def ans(ta_text, en_text):
        return {"intent": "answer", "text": en_text if en else ta_text, "items": [], "skipped": []}

    if ts & Q_TIME and not spans and not (ts & (Q_SALES | Q_PROFIT | Q_KADAN)):
        now = datetime.datetime.now()
        wd, mo = now.weekday(), now.month - 1
        return ans(f"இப்போது மணி {_fmt_time(now)}. இன்று {TA_DAYS[wd]}கிழமை, {now.day} {TA_MONTHS[mo]} {now.year}.",
                   f"It is {_fmt_time(now)}. Today is {now.strftime('%A')}, {now.day} {now.strftime('%B %Y')}.")
    if ts & Q_PROFIT and not spans:
        d = dashboard_data(data, period)
        g, n = d["gross"], d["net"]
        return ans(f"{p_ta} லாபம் {g} ரூபாய். செலவு, நஷ்டம் கழித்து நிகர லாபம் {n} ரூபாய்.",
                   f"{p_en} gross profit is ₹{g}. After expenses and loss, net profit is {'-' if n < 0 else ''}₹{abs(n)}.")
    if ts & set(EXPENSE_WORDS) and not spans:
        d = dashboard_data(data, period)
        e, lo = d["expense_total"], d["loss_total"]
        return ans(f"{p_ta} செலவு {e} ரூபாய்" + (f", நஷ்டம் {lo} ரூபாய்." if lo else "."),
                   f"{p_en} expenses are ₹{e}" + (f", and damage loss is ₹{lo}." if lo else "."))
    if ts & Q_SALES and not spans and not (ts & Q_KADAN):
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
    # Kadan: total or one customer
    if (ts & Q_KADAN or ts & set(UDHAAR_QUERY_WORDS)) and not spans:
        drop = (set(UDHAAR_WORDS) | set(UDHAAR_QUERY_WORDS) | set(UDHAAR_PAY_WORDS) | set(FILLER) | Q_GENERIC | Q_KADAN
                | set(MONEY_WORDS))
        rest = [t for t in toks if t not in drop]
        person = clean_person_name(" ".join(rest)) if rest else ""
        if not person:
            if not ts & Q_KADAN and not ts & {"mottha", "total", "மொத்த", "மொத்தம்"}:
                return None
            ppl = [(p, u.get("balance", 0)) for p, u in data["udhaar"].items() if u.get("balance", 0) > 0]
            tot = sum(b for _, b in ppl)
            ppl.sort(key=lambda x: -x[1])
            names = ", ".join(f"{p} {b}" for p, b in ppl[:5])
            return ans(f"மொத்த கடன் {tot} ரூபாய், {len(ppl)} பேர்." + (f" அதிகம்: {names}." if names else ""),
                       f"Total credit outstanding is ₹{tot} from {len(ppl)} people." + (f" Highest: {names}." if names else ""))
        keys = set(data["udhaar"]) | set(data["customers"])
        key = person if person in keys else next((k for k in keys if person in k or k in person), None)
        if key is None:
            if not ts & Q_KADAN:
                return None
            return ans(f"{person}-க்கு கடன் பதிவு இல்லை.", f"No credit record for {person}.")
        bal = data["udhaar"].get(key, {}).get("balance", 0)
        lim = data["customers"].get(key, {}).get("limit", 0)
        ta_t = f"{key}-க்கு {bal} ரூபாய் பாக்கி." if bal else f"{key}-க்கு கடன் இல்லை."
        en_t = f"{key} owes ₹{bal}." if bal else f"{key} has no credit due."
        if lim:
            ta_t += f" வரம்பு {lim} ரூபாய்."
            en_t += f" Credit limit is ₹{lim}."
        return ans(ta_t, en_t)
    return None


def parse_transcript(text, lang="ta"):
    """Intent + payload. Returns dict ready for /parse response."""
    data = load_stock()
    text = re.sub(r"[.,;!?।]+(?=\s|$)", "", text.strip())  # Sarvam "10." / "kadan." nu punctuation serkum
    low = text.lower()

    reply = smalltalk_reply(text, data["items"])
    if reply:
        return {"intent": "chat", "text": reply, "items": [], "skipped": []}

    q = answer_question(text, low, data, lang)
    if q:
        return q

    if has_any(text, low, SUMMARY_WORDS) and ("sale" in low or "total" in low or "மொத்த" in text
                                              or "inniku" in low or "இன்னைக்கு" in text or "இன்று" in text):
        return {"intent": "summary", "text": today_summary_text(data), "items": [], "skipped": []}

    has_number = any(t.isdigit() or t in TAMIL_NUMBERS for t in low.split())
    is_udhaar = has_any(text, low, UDHAAR_WORDS)
    spans = find_alias_spans(text.split(), data["items"])
    # Pay word + amount + peru (udhaar word illamalum): "murugan 50 thiruppi kuduthaan"
    if has_any(text, low, UDHAAR_PAY_WORDS) and has_number and not spans:
        person = clean_person_name(text)
        amount, _ = find_number(text.split())
        if person:
            return {"intent": "udhaar_pay", "person": person, "amount": amount,
                    "readback": f"{person} {amount} ரூபாய் திருப்பிக் கொடுத்தார். சரியா?",
                    "items": [], "skipped": []}

    # Item + udhaar word ore sentence-la: "soap 2 murugan kadan" -> kadan sale
    if is_udhaar and has_number and spans:
        # items-a neeki meedhi irukkurathu person peru
        covered = set()
        for s, e, _ in spans:
            covered.update(range(s, e))
        rest = " ".join(t for i, t in enumerate(text.split()) if i not in covered)
        person = clean_person_name(rest)
        if person:
            found, _ = extract_items(text, data["items"])
            total = sum(i["qty"] * i["price"] for i in found)
            rb = ", ".join(item_text(i) for i in found)
            rb += f". மொத்தம் {total} ரூபாய், {person} கடன்." if total else f", {person} கடன்."
            return {"intent": "sale", "items": found, "skipped": [], "total": total,
                    "credit_to": person, "readback": rb + " சரியா?"}

    if is_udhaar and has_number:
        person = clean_person_name(text)
        amount, _ = find_number(text.split())
        if person:
            return {"intent": "udhaar_add", "person": person, "amount": amount,
                    "readback": f"{person}-க்கு {amount} ரூபாய் கடன். சரியா?",
                    "items": [], "skipped": []}
    # Stock query: "enna stock iruku", "stock evlo iruku"
    if has_any(text, low, ["stock", "ஸ்டாக்"]) and has_any(text, low, STOCK_QUERY_WORDS):
        lines = []
        for i in data["items"]:
            ms = i.get("min_stock", 5)
            tag = " (குறைவு!)" if i["stock"] < ms else ""
            lines.append(f"{i['name']} {i['stock']} {i['unit']}{tag}")
        return {"intent": "summary", "text": "ஸ்டாக்: " + ", ".join(lines), "items": [], "skipped": []}

    if is_udhaar or has_any(text, low, UDHAAR_QUERY_WORDS):
        person = clean_person_name(text)
        if person:
            entry = data["udhaar"].get(person)
            bal = entry["balance"] if entry else 0
            msg = (f"{person}-க்கு {bal} ரூபாய் பாக்கி." if bal else f"{person}-க்கு கடன் இல்லை.")
            return {"intent": "udhaar_query", "text": msg, "items": [], "skipped": []}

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
        found, _ = extract_items(text, data["items"])
        rb = ", ".join(item_text(i) for i in found)
        return {"intent": "wastage", "items": found, "skipped": [],
                "readback": f"{rb} வீணானது. சரியா?"}

    # Expense: "selavu 100 current bill", "rent 500 selavu"
    if has_any(text, low, EXPENSE_WORDS) and has_number and not spans:
        amount, _ = find_number(text.split())
        drop = set(EXPENSE_WORDS) | set(TAMIL_NUMBERS.keys()) | set(MONEY_WORDS) | set(FILLER)
        note = " ".join(t for t in text.split() if not t.isdigit()
                        and t.lower() not in drop and t not in drop).strip()
        return {"intent": "expense", "amount": amount, "note": note,
                "readback": f"செலவு {amount} ரூபாய்" + (f" ({note})" if note else "") + ". சரியா?",
                "items": [], "skipped": []}

    add_phrase = is_add_phrase(text)
    intent = "restock" if (add_phrase or has_any(text, low, RESTOCK_WORDS)) else "sale"
    found, leftover = extract_items(text, data["items"])
    skipped = []
    missing = []
    if intent == "sale":
        missing = unknown_chunks(text, data["items"])
        ok = []
        for it in found:
            if it["stock"] <= 0:
                skipped.append(f"{it['name']}: ஸ்டாக் இல்லை ({max(it['stock'], 0)}), bill-ல் சேர்க்கப்படவில்லை")
            else:
                ok.append(it)
        found = ok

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


class SaleItem(BaseModel):
    name: str
    qty: int
    unit: str = "piece"
    price: int = 0   # client-side-la ketta vilai: item-oda stored vilai 0 na mattum use aagum


class SaleIn(BaseModel):
    items: list[SaleItem]
    person: str = ""      # kadan sale-na customer peru
    credit: bool = False  # True na total udhaar-la serum


class SpeakIn(BaseModel):
    text: str
    lang: str = "ta"


class UdhaarIn(BaseModel):
    person: str
    amount: int
    kind: str = "credit"  # "credit" (kadan) or "pay" (thiruppi)


class CustomerIn(BaseModel):
    name: str
    phone: str = ""
    limit: int = 0


class ItemUpdateIn(BaseModel):
    name: str
    price: int = -1       # -1 = maatha vendam
    cost_price: int = -1
    min_stock: int = -1


class WasteIn(BaseModel):
    items: list[SaleItem]


class ExpenseIn(BaseModel):
    amount: int
    note: str = ""


BUILD_ID = "2026-12-03-1640"


@app.get("/")
def home():
    # no-store: browser pazhaya index.html-a cache panna koodadhu
    return FileResponse("index.html", headers={"Cache-Control": "no-store, max-age=0"})


@app.get("/build")
def build():
    return {"build": BUILD_ID}


@app.post("/transcribe")
async def transcribe(audio: UploadFile = File(...)):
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
            files={"file": ("audio.webm", data, "audio/webm")},
            data={"model": "saaras:v4", "mode": "codemix", "language_code": "ta-IN"},
            timeout=60,
        )
    except requests.RequestException as e:
        return JSONResponse({"error": f"Sarvam-உடன் இணைக்க முடியவில்லை: {type(e).__name__}"}, status_code=502)

    if r.status_code != 200:
        # Sarvam's error text only (the key is never included)
        return JSONResponse({"error": f"Sarvam error {r.status_code}", "detail": r.text[:500]}, status_code=502)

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


@app.post("/parse")
def parse(body: TranscriptIn):
    result = parse_transcript(body.transcript, body.lang)
    if not result.get("items") and not result.get("missing") and result["intent"] in ("sale", "restock"):
        msg = ("Bill-ல் சேர்க்க எதுவும் இல்லை. ஸ்டாக்கில் உள்ள பொருள் பெயரையும் எண்ணிக்கையையும் சொல்லுங்கள்."
               if result.get("skipped") else
               "புரியல, item பெயருடன் எண்ணிக்கை சொல்லுங்கள்"
               if body.lang != "en" else "I did not understand. Say an item name with a quantity.")
        return JSONResponse(
            {"error": msg,
             "skipped": result.get("skipped", [])}, status_code=422)
    return result


@app.get("/stock")
def stock():
    return load_stock()


@app.post("/sale")
def sale(body: SaleIn):
    """Sale save. Stock kammi-a irundhaalum REJECT panna maattom, warning mattum.
    (Village-la ellam update panna maattaanga, so sales ledger dhaan main.)
    credit=true + person irundha, total adhu person-oda udhaar-la serum."""
    data = load_stock()
    by_name = {i["name"]: i for i in data["items"]}
    # ஸ்டாக்கை விட அதிகமாக விற்க முடியாது: முழு block, எதுவும் சேமிக்கப்படாது
    if any(it.qty <= 0 for it in body.items) or not body.items:
        return JSONResponse({"error": "எண்ணிக்கை 1-க்கு மேல் இருக்க வேண்டும். விற்பனை சேமிக்கப்படவில்லை."}, status_code=400)
    want = {}
    for it in body.items:
        want[it.name] = want.get(it.name, 0) + it.qty
    for nm, q in want.items():
        have = by_name[nm]["stock"] if nm in by_name else 0
        if q > have:
            avail = max(have, 0)
            return JSONResponse({"error": f"{nm} ஸ்டாக் உள்ளது: {avail} மட்டும் (கேட்டது {q}). விற்பனை சேமிக்கப்படவில்லை.",
                                 "item": nm, "available": avail, "requested": q}, status_code=409)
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
        item["stock"] -= it.qty
        total += it.qty * item.get("price", 0)
        recorded.append({"name": it.name, "qty": it.qty, "unit": it.unit, "price": item.get("price", 0)})
        if item["stock"] < LOW_STOCK_LIMIT:
            warnings.append(f"{it.name} ஸ்டாக் குறைவு: {max(item['stock'], 0)} {item['unit']} மட்டுமே மீதம்")
    sale_rec = {"items": recorded, "total": total,
                "ts": datetime.datetime.now().isoformat(timespec="seconds")}
    speech = ""
    if body.credit and body.person:
        person = body.person.strip().lower()
        sale_rec["credit_to"] = person
        entry = data["udhaar"].setdefault(person, {"balance": 0, "entries": []})
        entry["balance"] += total
        entry["entries"].append({"amount": total, "kind": "credit",
                                 "ts": sale_rec["ts"], "note": "sale kadan"})
        speech = f"{person}-க்கு {entry['balance']} ரூபாய் பாக்கி."
    data["sales"].append(sale_rec)
    save_stock(data)
    return {"ok": True, "total": total, "warnings": warnings, "speech": speech,
            "credit_to": sale_rec.get("credit_to", ""),
            "stock": [i for i in data["items"]]}


@app.post("/restock")
def restock(body: SaleIn):
    """Voice-la stock add: 'soap 20 vandhuchu'. Pudhu item na create pannum."""
    data = load_stock()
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
        item["stock"] += it.qty
    save_stock(data)
    speech = ""
    if created:
        speech = (", ".join(created) + " புதிய பொருளாக சேர்க்கப்பட்டது. விலை தெரியாது: ஸ்டாக் டேபில் அல்லது குரலில் '"
                  + created[0].lower() + " cost 40' என்று சொல்லி விலை போடலாம்.")
    return {"ok": True, "created": created, "speech": speech, "stock": [i for i in data["items"]]}


@app.post("/udhaar")
def udhaar(body: UdhaarIn):
    """Kadan khata: credit = baaki koodum, pay = baaki kuraiyum."""
    data = load_stock()
    entry = data["udhaar"].setdefault(body.person, {"balance": 0, "entries": []})
    if body.kind == "pay":
        entry["balance"] = max(0, entry["balance"] - body.amount)
    else:
        entry["balance"] += body.amount
    entry["entries"].append({"amount": body.amount, "kind": body.kind,
                             "ts": datetime.datetime.now().isoformat(timespec="seconds")})
    save_stock(data)
    return {"ok": True, "person": body.person, "balance": entry["balance"],
            "speech": f"{body.person}-க்கு {entry['balance']} ரூபாய் பாக்கி."}


@app.get("/udhaar-list")
def udhaar_list():
    """Kadan card screen-ku: balance + limit + last payment + status."""
    data = load_stock()
    out = []
    for person, u in data["udhaar"].items():
        bal = u.get("balance", 0)
        cust = data["customers"].get(person, {})
        lim = cust.get("limit", 0)
        if lim and bal > lim:
            st = "over"
        elif lim and bal >= lim * 0.75:
            st = "near"
        else:
            st = "ok"
        out.append({"person": person, "balance": bal,
                    "entries": u.get("entries", [])[-10:],
                    "phone": cust.get("phone", ""), "limit": lim,
                    "status": st, "last_pay": last_pay_info(u)})
    out.sort(key=lambda x: -x["balance"])
    return {"people": out, "total": sum(p["balance"] for p in out),
            "written_off": data.get("written_off", 0)}


@app.get("/customer-detail")
def customer_detail(person: str):
    data = load_stock()
    u = data["udhaar"].get(person, {"balance": 0, "entries": []})
    cust = data["customers"].get(person, {})
    return {"person": person, "balance": u.get("balance", 0),
            "limit": cust.get("limit", 0), "phone": cust.get("phone", ""),
            "last_pay": last_pay_info(u), "entries": u.get("entries", [])[-20:],
            "written_off": data.get("written_off", 0)}


@app.post("/udhaar-writeoff")
def udhaar_writeoff(body: TranscriptIn):
    """Thirumba varaatha kadan: balance-a 0 aaki written_off-la serum. Confirm UI-la nadakum."""
    person = body.transcript.strip().lower()
    data = load_stock()
    entry = data["udhaar"].get(person)
    if not entry or entry.get("balance", 0) <= 0:
        return JSONResponse({"error": f"{person}-க்கு பாக்கி இல்லை"}, status_code=400)
    amt = entry["balance"]
    entry["balance"] = 0
    entry["entries"].append({"amount": amt, "kind": "writeoff",
                             "ts": datetime.datetime.now().isoformat(timespec="seconds")})
    data["written_off"] = data.get("written_off", 0) + amt
    save_stock(data)
    return {"ok": True, "person": person, "amount": amt,
            "speech": f"{person} கடன் {amt} ரூபாய் தள்ளுபடி செய்யப்பட்டது."}


# Maadhiri stock: 80 pothu kadai porutkal (merge mattum, ethaiyum maathaathu)
SAMPLE_CATALOG = [
    {'group': 'காய்கறிகள்', 'name': 'வெங்காயம் (onion)', 'aliases': ['வெங்காயம்', 'vengayam', 'onion', 'bellary onion'], 'unit': 'kg', 'price': 40, 'cost_price': 32, 'stock': 4, 'min_stock': 2},
    {'group': 'காய்கறிகள்', 'name': 'சின்ன வெங்காயம் (small onion)', 'aliases': ['சின்ன வெங்காயம்', 'chinna vengayam', 'small onion', 'shallots', 'sambar onion'], 'unit': 'kg', 'price': 90, 'cost_price': 75, 'stock': 2, 'min_stock': 1},
    {'group': 'காய்கறிகள்', 'name': 'தக்காளி (tomato)', 'aliases': ['தக்காளி', 'thakkali', 'takkali', 'tomato'], 'unit': 'kg', 'price': 30, 'cost_price': 24, 'stock': 3, 'min_stock': 2},
    {'group': 'காய்கறிகள்', 'name': 'உருளைக்கிழங்கு (potato)', 'aliases': ['உருளைக்கிழங்கு', 'urulai', 'urulaikizhangu', 'potato', 'aloo'], 'unit': 'kg', 'price': 40, 'cost_price': 32, 'stock': 3, 'min_stock': 2},
    {'group': 'காய்கறிகள்', 'name': 'கேரட் (carrot)', 'aliases': ['கேரட்', 'carrot'], 'unit': 'kg', 'price': 55, 'cost_price': 45, 'stock': 2, 'min_stock': 1},
    {'group': 'காய்கறிகள்', 'name': 'பீன்ஸ் (beans)', 'aliases': ['பீன்ஸ்', 'beans'], 'unit': 'kg', 'price': 70, 'cost_price': 58, 'stock': 2, 'min_stock': 1},
    {'group': 'காய்கறிகள்', 'name': 'கத்திரிக்காய் (brinjal)', 'aliases': ['கத்திரிக்காய்', 'kathirikai', 'kathirikkai', 'brinjal', 'eggplant'], 'unit': 'kg', 'price': 45, 'cost_price': 36, 'stock': 2, 'min_stock': 1},
    {'group': 'காய்கறிகள்', 'name': 'வெண்டைக்காய் (ladies finger)', 'aliases': ['வெண்டைக்காய்', 'vendakkai', 'vendaikai', 'ladies finger', 'okra'], 'unit': 'kg', 'price': 50, 'cost_price': 40, 'stock': 2, 'min_stock': 1},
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
]

class ItemAddIn(BaseModel):
    name: str
    price: int = 0
    cost_price: int = -1   # -1 = theriyadhu
    qty: int = 0
    unit: str = "piece"
    min_stock: int = 5


@app.post("/item-add")
def item_add(body: ItemAddIn):
    """Stock tab-la pudhu item serkka (voice illama)."""
    name = body.name.strip()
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
    if missing:
        save_stock(data)
    return {"ok": True, "added": len(missing), "skipped": len(SAMPLE_CATALOG) - len(missing)}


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
    return load_stock()["settings"].get("shop", {"name": "", "address": "", "phone": "", "maps": ""})


@app.post("/shop-profile")
def set_shop_profile(body: ShopProfileIn):
    """Kadai vivaram (peyar, mugavari, phone, Google Maps link) - bill header-ku. Login illai."""
    name, addr = body.name.strip()[:60], body.address.strip()[:200]
    phone, maps = body.phone.strip()[:25], body.maps.strip()[:300]
    if phone and not re.fullmatch(r"[+\d][\d\s\-]{6,22}", phone):
        return JSONResponse({"error": "சரியான போன் எண் போடுங்கள்"}, status_code=400)
    if maps and not re.match(r"^https?://\S+$", maps):
        return JSONResponse({"error": "Maps இணைப்பு http அல்லது https என்று தொடங்க வேண்டும்"}, status_code=400)
    data = load_stock()
    data["settings"]["shop"] = {"name": name, "address": addr, "phone": phone, "maps": maps}
    save_stock(data)
    return {"ok": True, "shop": data["settings"]["shop"]}


@app.get("/history")
def history(customer: str = "", limit: int = 300):
    """Pazhaya sales records-ai (already saved) padikkirom. credit_to irundha andha customer, illai na walk-in."""
    data = load_stock()
    cust = customer.strip().lower()
    bills, people = [], {}
    for s in reversed(data["sales"]):
        who = (s.get("credit_to") or "").strip().lower()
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


@app.post("/wastage")
def wastage(body: WasteIn):
    """Veen/damage: stock kammi, loss = qty * cost_price (cost theriyalana loss 0, note mattum)."""
    data = load_stock()
    by_name = {i["name"]: i for i in data["items"]}
    recorded = []
    total_loss = 0
    unknown = []
    for it in body.items:   # veenaachu-vum stock-ai minus-ku konduvara koodadhu
        item = by_name.get(it.name)
        if item is not None and it.qty > max(item["stock"], 0):
            avail = max(item["stock"], 0)
            return JSONResponse({"error": f"{it.name} ஸ்டாக் உள்ளது: {avail} மட்டும். வீணானது சேமிக்கப்படவில்லை.",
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
               "ts": datetime.datetime.now().isoformat(timespec="seconds")}
        data["wastage"].append(rec)
        recorded.append(rec)
    save_stock(data)
    return {"ok": True, "recorded": recorded, "loss": total_loss,
            "cost_unknown": unknown,
            "stock": [i for i in data["items"]]}


@app.post("/expense")
def expense(body: ExpenseIn):
    data = load_stock()
    data["expenses"].append({"amount": body.amount, "note": body.note,
                             "ts": datetime.datetime.now().isoformat(timespec="seconds")})
    save_stock(data)
    return {"ok": True, "speech": f"செலவு {body.amount} ரூபாய் சேமிக்கப்பட்டது."}


@app.get("/expenses")
def expenses_list(period: str = "today"):
    """Selavu tab: expense + wastage-loss list, period filter."""
    if period not in ("today", "week", "month"):
        period = "today"
    today = datetime.date.today()
    if period == "week":
        start = today - datetime.timedelta(days=today.weekday())
    elif period == "month":
        start = today.replace(day=1)
    else:
        start = today
    start_s = start.isoformat()
    data = load_stock()
    entries = []
    for e in data["expenses"]:
        if str(e.get("ts", ""))[:10] >= start_s:
            entries.append({"kind": "selavu", "amount": e.get("amount", 0),
                            "note": e.get("note", ""), "ts": e.get("ts", "")})
    for w in data["wastage"]:
        if str(w.get("ts", ""))[:10] >= start_s and w.get("loss", 0):
            entries.append({"kind": "nashtam", "amount": w.get("loss", 0),
                            "note": f"{w.get('qty', 0)} {w.get('unit', '')} {w.get('name', '')} வீணானது",
                            "ts": w.get("ts", "")})
    entries.sort(key=lambda x: str(x.get("ts", "")), reverse=True)
    return {"period": period, "from": start_s, "to": today.isoformat(),
            "total": sum(e["amount"] for e in entries), "entries": entries}


@app.get("/dashboard")
def dashboard(period: str = "today"):
    if period not in ("today", "week", "month"):
        period = "today"
    return dashboard_data(load_stock(), period)


@app.get("/customers")
def customers():
    return load_stock()["customers"]


@app.post("/customer")
def customer(body: CustomerIn):
    """Customer peru -> WhatsApp number + kadan limit save."""
    name = body.name.strip().lower()
    if not name:
        return JSONResponse({"error": "பெயர் வேண்டும்"}, status_code=400)
    digits = re.sub(r"\D", "", body.phone)
    if body.phone and len(digits) < 10:
        return JSONResponse({"error": "10 இலக்க எண் போடுங்கள்"}, status_code=400)
    data = load_stock()
    cur = data["customers"].get(name, {"phone": "", "limit": 0})
    if digits:
        cur["phone"] = digits[-10:]
    if body.limit:
        cur["limit"] = body.limit
    data["customers"][name] = cur
    save_stock(data)
    return {"ok": True, "name": name, **cur}


@app.get("/summary")
def summary():
    return {"text": today_summary_text(load_stock())}
