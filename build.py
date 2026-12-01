#!/usr/bin/env python3
"""
Build the Cyberhelp Dashboard (submissions + pay package margins for Cyberhelp LLC).

Data lives in one JSON document:
    data/cyberhelp.json   plain copy, NEVER committed (.gitignore)
    data/records.enc      the same document encrypted with the dashboard password (committed),
                          so the data can be restored and updated in any later session.

Usage:
    python3 build.py --password "DASHBOARD-PASSWORD"              # build from data/cyberhelp.json (or records.enc)
    python3 build.py --password "..." --export data/cyberhelp.json  # decrypt records.enc to edit it
    (or set DASHBOARD_PASSWORD)

Method (same rules as the Cyberhelp pay package calculator, Prashant 11/5/2026 and 12/1/2026):
    Load            = 9.5% on W2 pay only (regular + OT + NBO), not on stipend
    Onboarding cost = $300 per initial contract (not on extensions)
    Gross revenue   = Bill rate x Guaranteed hrs/wk x Weeks
    Net revenue     = Gross revenue x (1 - MSP %)
    Regular         = Weeks x min(G,40) x W2 x (1 + load)
    OT              = Weeks x max(G-40,0) x OT rate x (1 + load)
    Stipend         = Weekly stipend x Weeks
    NBO             = NBO hrs x W2 x (1 + load)
    Net profit      = Net revenue - (Regular + OT + Stipend + NBO + Onboarding)
    Net margin      = Net profit / Net revenue, target 10% minimum
    Weeks           = round((End - Start) / 7)
Missing inputs are flagged, never estimated.
"""
import argparse, base64, datetime as dt, json, os, secrets, sys
from zoneinfo import ZoneInfo
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

HERE = os.path.dirname(os.path.abspath(__file__))
ET = ZoneInfo("America/New_York")
ITER = 310000
LOAD, TARGET, ONBOARDING = 0.095, 0.10, 300.0
VERSION = "Cyberhelp method v1 (9.5% load, $300 onboarding, 10% target)"

b64e = lambda b: base64.b64encode(b).decode()
b64d = base64.b64decode
def kdf(pw, salt, it=ITER):
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=it).derive(pw.encode())
def encrypt(data: bytes, pw):
    salt, iv = secrets.token_bytes(16), secrets.token_bytes(12)
    return {"v": 1, "kdf": "PBKDF2-SHA256", "iter": ITER, "salt": b64e(salt), "iv": b64e(iv),
            "ct": b64e(AESGCM(kdf(pw, salt)).encrypt(iv, data, None))}
def decrypt(blob, pw):
    try: return AESGCM(kdf(pw, b64d(blob["salt"]), blob["iter"])).decrypt(b64d(blob["iv"]), b64d(blob["ct"]), None)
    except Exception: sys.exit("Wrong password for data/records.enc")

def tstat(m):
    if m is None: return None
    r = round(m * 100, 1)
    return "above" if r > TARGET * 100 else "at" if r == TARGET * 100 else "below"

def calc(r, dq, fees):
    who, sheet, row = r.get("candidate"), r.get("sheet"), r.get("row")
    f = fees.get(r.get("client"), {})
    if r.get("msp") is None: r["msp"] = f.get("msp")
    if r.get("nbo") is None: r["nbo"] = 0.0 if r.get("kind") == "Extension" else f.get("nbo")
    if r.get("kind") == "Extension": r["nbo"] = 0.0
    wk = None
    if r.get("start") and r.get("end"):
        d = (dt.date.fromisoformat(r["end"]) - dt.date.fromisoformat(r["start"])).days
        wk = round(d / 7)
    r["weeks"] = wk
    G, W2, OT, stip, bill, msp, nbo = (r.get(k) for k in ("guarHrs", "w2", "ot", "stipend", "bill", "msp", "nbo"))
    if G is not None and W2 is not None:
        r["weeklyTaxable"] = min(G, 40) * W2 + max(G - 40, 0) * (OT or 0)
        r["weeklyGross"] = r["weeklyTaxable"] + (stip or 0)
        r["contractGrossPay"] = r["weeklyGross"] * wk if wk else None
    if G is not None and bill is not None: r["weeklyBill"] = G * bill
    need = {"Bill rate": bill, "Guaranteed hrs/wk": G, "Start/end dates": wk, "W2 rate": W2, "Weekly stipend": stip, "MSP fee %": msp, "NBO hours": nbo}
    if G is not None and G > 40: need["OT rate"] = OT
    missing = [k for k, v in need.items() if v is None]
    c = {"burden": LOAD, "target": TARGET, "missing": missing}
    if missing or not (G and wk and bill):
        dq.append({"sev": "error", "sheet": sheet, "row": row, "who": who,
                   "msg": "Not calculated: missing " + (", ".join(missing) or "positive hours, weeks and bill rate") + "."})
        r.update({"netProfit": None, "marginPct": None, "weeklyProfit": None, "cfo": c, "targetStatus": None})
        return
    gross = bill * G * wk; net = gross * (1 - msp)
    reg = wk * min(G, 40) * W2 * (1 + LOAD); ot = wk * max(G - 40, 0) * (OT or 0) * (1 + LOAD)
    stp = stip * wk; nbo_c = nbo * W2 * (1 + LOAD)
    onb = 0.0 if r.get("kind") == "Extension" else ONBOARDING
    bonus = r.get("bonus") or 0
    fees_c = onb + bonus
    profit = net - (reg + ot + stp + nbo_c + fees_c); margin = profit / net if net else None
    c.update({"gross": gross, "net": net, "mspFee": gross - net, "regular": reg, "ot": ot, "stipend": stp, "nbo": nbo_c,
              "onboarding": onb, "oneTime": 0, "bonus": bonus, "clientFees": fees_c, "targetProfit": TARGET * net,
              "gapToTarget": profit - TARGET * net, "variance": margin - TARGET if margin is not None else None})
    r.update({"grossRev": gross, "netRev": net, "netProfit": profit, "marginPct": margin, "weeklyProfit": profit / wk,
              "cfo": c, "targetStatus": tstat(margin)})
    if profit < 0 and r.get("status") != "Cancelled":
        dq.append({"sev": "error", "sheet": sheet, "row": row, "who": who, "msg": "Negative net profit."})

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--password", default=os.environ.get("DASHBOARD_PASSWORD"))
    ap.add_argument("--data", default=os.path.join(HERE, "data", "cyberhelp.json"))
    ap.add_argument("--export", help="decrypt data/records.enc to this path and stop")
    a = ap.parse_args()
    if not a.password: sys.exit("--password (or DASHBOARD_PASSWORD) is required")
    enc_path = os.path.join(HERE, "data", "records.enc")
    if a.export:
        open(a.export, "wb").write(decrypt(json.load(open(enc_path)), a.password)); print("Exported", a.export); return
    if os.path.exists(a.data): raw = open(a.data, "rb").read()
    elif os.path.exists(enc_path): raw = decrypt(json.load(open(enc_path)), a.password)
    else: sys.exit("No data: create data/cyberhelp.json")
    src = json.loads(raw)
    json.dump(encrypt(json.dumps(src, indent=1).encode(), a.password), open(enc_path, "w"))

    fees = src.get("fees", {}); dq = []
    recs = [dict(r) for r in src.get("placements", [])]
    for i, r in enumerate(recs, 1):
        r.setdefault("row", i); r.setdefault("sheet", "Placements"); r.setdefault("extra", {})
        calc(r, dq, fees)
    subs = src.get("submissions", [])
    for x in subs:
        mw = x["bill"] * (1 - (x.get("msp") or 0)) * (1 - TARGET) / (1 + LOAD) if x.get("bill") is not None else None
        if x.get("expected") is not None and mw is not None and x["expected"] > mw:
            dq.append({"sev": "warn", "sheet": "Submissions", "row": 0, "who": x["candidate"],
                       "msg": f"Expected rate ${x['expected']:.2f}/hr is above ${mw:.2f}, the highest all-W2 pay that keeps a 10% margin at the ${x['bill']:.2f} bill rate."})
        for p in x.get("docsPending") or []:
            pass
        if x.get("docsPending"):
            dq.append({"sev": "info", "sheet": "Submissions", "row": 0, "who": x["candidate"], "msg": "Documents still needed: " + ", ".join(x["docsPending"]) + "."})
    D = {"records": recs, "submissions": subs, "fees": fees, "feeNotes": src.get("feeNotes", []), "quality": dq,
         "sheets": [{"name": "Placements", "rows": len(recs), "role": "offers, active, completed, cancelled"},
                    {"name": "Submissions", "rows": len(subs), "role": "submission log"}],
         "method": {"version": VERSION, "burden": LOAD, "target": TARGET, "onboarding": ONBOARDING, "oneTimeIncluded": False},
         "source": {"builtAt": None}, "builtAt": dt.datetime.now(ET).strftime("%a %m/%d/%Y %I:%M %p ET")}
    html = open(os.path.join(HERE, "template.html"), encoding="utf-8").read()
    html = html.replace("/*__ENCRYPTED_DATA__*/null", json.dumps(encrypt(json.dumps(D, default=str).encode(), a.password)))
    open(os.path.join(HERE, "index.html"), "w", encoding="utf-8").write(html)
    print(f"Built index.html: {len(recs)} placements, {len(subs)} submissions, {len([q for q in dq if q['sev']!='info'])} flags")

if __name__ == "__main__":
    main()
