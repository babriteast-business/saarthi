"""KAVACH: SAARTHI's scam shield for Indian families.

Two layers, so it stays useful even when no AI model answers:
1. Rules: known Indian scam scripts, red-flag words and link checks. Fast, offline, explainable.
2. AI: reads the message (or a screenshot), weighs the rule findings, and explains the verdict
   in Hinglish, English, Hindi or Odia.

The AI can raise the risk but never lower what the rules found. Kavach never says "safe":
the best verdict is "low risk, still verify".
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

import brain

HELP = {
    "helpline": "1930",
    "portal": "https://cybercrime.gov.in",
    "sanchar_saathi": "https://sancharsaathi.gov.in",  # report fraud calls/SMS (Chakshu)
}


@dataclass
class Rule:
    key: str
    weight: int  # 3 = a known scam script on its own, 2 = strong red flag, 1 = pressure signal
    label: str
    pattern: re.Pattern
    exclude: re.Pattern | None = None  # genuine-safety wording around the match ("never share your OTP")


def _r(key: str, weight: int, label: str, *patterns: str, exclude: str | None = None) -> Rule:
    return Rule(key, weight, label, re.compile("|".join(f"(?:{p})" for p in patterns), re.I | re.S),
                re.compile(exclude, re.I) if exclude else None)

SAFETY_WORDS = r"(do\s*not|don'?t|never|na\s*kare|mat|kabhi\s*nahi|kisi\s*ko\s*nahi)\s*(share|disclose|give|bata|batayen|de)"


RULES = [
    _r("digital_arrest", 3, "'Digital arrest' script: fake police/CBI/customs threatening arrest",
       r"digital\s*arrest", r"\b(cbi|ncb|narcotics|ed\b|enforcement directorate|cyber ?crime (branch|cell))\b.{0,80}\b(arrest|warrant|case|fir|parcel|video call)",
       r"money\s*laundering", r"arrest\s*warrant", r"(skype|video\s*call).{0,60}(police|officer|cbi|customs|court)",
       r"aadhaar.{0,40}(misused|linked).{0,60}(crime|parcel|drugs|illegal)", r"गिरफ्तार|मनी\s*लॉन्ड्रिंग|डिजिटल\s*अरेस्ट"),
    _r("kyc_block", 3, "Fake KYC/PAN/Aadhaar update threatening to block your account",
       r"\b(kyc|pan|aadhaar|aadhar)\b.{0,60}\b(update|expire[ds]?|block|suspend|deactivat|pending|verify)",
       r"account.{0,30}(will be|has been|is)\s*(blocked|suspended|frozen|deactivated|closed)",
       r"(khata|account).{0,20}band\s*(ho|kar)", r"केवाईसी|खाता\s*बंद"),
    _r("electricity", 3, "Fake electricity disconnection threat",
       r"(electricity|bijli|power|light)\b.{0,60}\b(disconnect|cut|kat|band)\w*.{0,60}(tonight|today|aaj|9[:.]?30|10[:.]?30|officer|call)",
       r"previous month bill (was )?not updated"),
    _r("courier", 3, "Fake courier/parcel problem (customs, drugs, address)",
       r"\b(parcel|courier|package|shipment|fedex|dhl|blue\s?dart|india\s*post|speed\s*post)\b.{0,80}\b(held|seized|stuck|customs|drugs|illegal|undeliver|redeliver|address (is )?(incomplete|wrong)|pay)"),
    _r("task_job", 3, "Part-time 'task' job scam (likes, reviews, prepaid tasks)",
       r"part[\s-]?time\b.{0,60}(job|work|earn|income)", r"(daily|per day)\s*(income|earning|salary).{0,20}(₹|rs\.?|inr)?\s*\d",
       r"(like|subscribe|rate|review)\s*(youtube\s*)?(videos?|hotels?|products?|movies?).{0,40}(earn|₹|rs|paid)",
       r"prepaid\s*task", r"telegram.{0,30}(task|job|group)", r"work\s*from\s*home.{0,60}(₹|rs\.?)\s*\d{3,}"),
    _r("investment", 3, "Investment/trading scam (guaranteed returns, VIP groups, fake IPO)",
       r"(guaranteed|assured|fixed)\s*(returns?|profit)", r"double\s*(your|the)\s*money", r"\b\d{2,3}\s*%\s*(returns?|profit).{0,20}(daily|weekly|monthly|guaranteed)",
       r"(vip|premium)\s*(trading|stock|investment)\s*group", r"ipo\s*allot", r"stock\s*tips?.{0,40}(whatsapp|telegram|group)",
       r"crypto.{0,40}(guaranteed|double|profit)"),
    _r("lottery", 3, "Lottery/prize/KBC win that asks for a fee",
       r"\b(lottery|lucky\s*draw|kbc|kaun\s*banega|jackpot)\b", r"(won|winner|selected).{0,40}(prize|car|₹|rs\.?|lakh|crore).{0,80}(fee|tax|charge|claim)"),
    _r("upi_trick", 3, "UPI trick: you never need your PIN or a QR scan to RECEIVE money",
       r"(enter|type|put)\s*(your\s*)?(upi\s*)?pin.{0,40}(receive|get|refund|credit)",
       r"scan.{0,30}(qr|code).{0,40}(receive|get|refund)", r"collect\s*request", r"(receive|get)\s*(the\s*)?money.{0,30}(pin|scan|approve)"),
    _r("otp_ask", 3, "Someone is asking for an OTP: never share it",
       r"(share|send|tell|forward|give|bata|bhej).{0,25}\botp\b", r"\botp\b.{0,25}(share|send|tell|bata|bhej|de do|dedo)", r"ओटीपी",
       exclude=SAFETY_WORDS),
    _r("remote_app", 3, "Asks you to install a screen-sharing/remote-control app",
       r"\b(anydesk|teamviewer|quick\s*support|rustdesk|airdroid|screen\s*share|alpemix)\b"),
    _r("apk", 3, "Asks you to install an app from a link (.apk), not the Play Store",
       r"\.apk\b", r"(download|install)\s*(this|the|our)?\s*app\s*(from|using|via)?\s*(this|the)?\s*link"),
    _r("sextortion", 3, "Threat to leak private photos/videos unless you pay",
       r"(video|photo|pics?).{0,40}(viral|leak|upload|send to).{0,60}(pay|money|family|contacts)",
       r"(private|nude|intimate|personal|obscene)\s*(video|photos?|pics?)",
       r"(send|share|leak|post|upload)\w*.{0,40}(contacts|family|friends|social media).{0,60}(pay|money|unless|otherwise)"),
    _r("sim_block", 3, "Fake TRAI/telecom threat to disconnect your mobile number",
       r"\b(trai|dot|telecom|sim|mobile number)\b.{0,80}\b(disconnect|block|deactivat|suspend|band)\w*",
       r"press\s*\d\s*to\s*(speak|talk)\s*to\s*(an?\s*)?(officer|executive)"),
    _r("emergency_money", 2, "Urgent money request for a 'relative in trouble' (hospital, accident, police)",
       r"(hospital|accident|police station|jail|operation|emergency).{0,80}(send|bhej|transfer|pay|upi|₹|rs\.?)\s*",
       r"(send|bhej|transfer).{0,40}(hospital|accident|emergency)"),
    _r("loan_app", 2, "Instant-loan offer with upfront fees",
       r"instant\s*loan", r"loan\s*(approved|sanctioned).{0,60}(fee|charge|pay)", r"no\s*cibil"),
    _r("wrong_transfer", 2, "'Sent money by mistake, please return' trick",
       r"(sent|transferred|credited).{0,30}(by mistake|galti se|wrongly).{0,60}(return|refund|wapas)"),
    _r("authority", 1, "Claims to be a bank, government or police body",
       r"\b(rbi|reserve bank|trai|dot|telecom department|income\s*tax|sebi|uidai|police|court|customs|epfo|npci)\b"),
    _r("urgency", 1, "Pressure to act immediately",
       r"\b(urgent\w*|immediately|within\s*(\d+\s*)?(hours?|minutes?)|today itself|last (warning|chance)|final notice|turant|abhi ke abhi|jaldi)\b"),
    _r("secrecy", 2, "Asks you to keep it secret or not tell family",
       r"(don'?t|do not|mat)\s*(tell|share|inform|batana).{0,30}(anyone|family|bank|police|kisi)", r"keep (this )?(confidential|secret)", r"kisi\s*ko\s*(bhi\s*)?mat\s*bata",
       exclude=r"\b(otp|pin|password|cvv)\b"),
    _r("payment_ask", 1, "Asks for money, a fee or a deposit",
       r"(pay|deposit|transfer|send)\s*(₹|rs\.?|inr)?\s*\d", r"(processing|registration|security|clearance)\s*(fee|charge|deposit)"),
]

SHORTENERS = {"bit.ly", "tinyurl.com", "cutt.ly", "rb.gy", "t.ly", "is.gd", "shorturl.at", "tiny.cc", "s.id", "rebrand.ly",
              "ow.ly", "goo.gl", "t.co", "shorturl.asia", "v.gd", "qr.ae"}
RISKY_TLDS = {"xyz", "top", "online", "site", "live", "click", "icu", "buzz", "info", "shop", "vip", "cfd", "sbs", "rest",
              "monster", "cam", "lol", "fun", "tk", "ml", "ga", "cf", "gq", "work", "support", "help"}
# Brand -> real domains. India's banks are moving to .bank.in (RBI), so that suffix counts as official.
BRANDS = {
    "sbi": ["sbi.co.in", "onlinesbi.sbi", "sbi.bank.in", "sbicard.com", "yonobusiness.sbi"],
    "hdfc": ["hdfcbank.com", "hdfc.bank.in", "hdfclife.com"], "icici": ["icicibank.com", "icici.bank.in"],
    "axis": ["axisbank.com", "axis.bank.in"], "kotak": ["kotak.com", "kotak.bank.in"], "pnb": ["pnbindia.in", "pnb.bank.in"],
    "paytm": ["paytm.com"], "phonepe": ["phonepe.com"], "google pay": ["pay.google.com", "google.com"],
    "amazon": ["amazon.in", "amazon.com"], "flipkart": ["flipkart.com"], "india post": ["indiapost.gov.in"],
    "uidai": ["uidai.gov.in"], "aadhaar": ["uidai.gov.in", "myaadhaar.uidai.gov.in"], "income tax": ["incometax.gov.in"],
    "epfo": ["epfindia.gov.in"], "irctc": ["irctc.co.in"], "npci": ["npci.org.in"], "fedex": ["fedex.com"],
    "dhl": ["dhl.com"], "blue dart": ["bluedart.com"], "tpcodl": ["tpcentralodisha.com"], "fastag": ["npci.org.in", "ihmcl.co.in"],
    "jio": ["jio.com"], "airtel": ["airtel.in"], "lic": ["licindia.in"],
}
URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"')]+|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|in|net|org|xyz|top|online|site|live|click|info|shop|vip|ly|me|io|co|cc|gl)(?:/[^\s<>\"')]*)?", re.I)


@dataclass
class Finding:
    key: str
    weight: int
    label: str
    evidence: str = ""


@dataclass
class RuleResult:
    score: int = 0
    findings: list[Finding] = field(default_factory=list)
    links: list[dict] = field(default_factory=list)

    @property
    def risk(self) -> str:
        strong = any(f.weight >= 3 for f in self.findings)
        if self.score >= 4 or (strong and self.score >= 3):
            return "high"
        if self.score >= 2:
            return "suspicious"
        return "low"


def _host(url: str) -> str:
    if not url.lower().startswith(("http://", "https://")):
        url = "http://" + url
    return (urlparse(url).hostname or "").lower().strip(".")


def _official(host: str, domains: list[str]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains) or host.endswith(".bank.in") or host.endswith(".gov.in")


def check_links(text: str) -> tuple[list[dict], list[Finding]]:
    links, findings = [], []
    lower = text.lower()
    for raw in dict.fromkeys(m.group(0).rstrip(".,!?;:") for m in URL_RE.finditer(text)):
        host = _host(raw)
        if not host or "." not in host:
            continue
        flags = []
        if host in SHORTENERS:
            flags.append("hidden destination (link shortener)")
        if host.rsplit(".", 1)[-1] in RISKY_TLDS:
            flags.append(f"cheap/risky domain ending .{host.rsplit('.', 1)[-1]}")
        if re.fullmatch(r"[\d.]+", host):
            flags.append("raw IP address instead of a name")
        if "xn--" in host:
            flags.append("disguised characters in the address")
        if "@" in raw:
            flags.append("'@' trick in the link")
        if raw.lower().startswith("http://"):
            flags.append("not secure (http)")
        if host.count("-") >= 2 or len(host) > 40:
            flags.append("long, hyphen-heavy address")
        for brand, domains in BRANDS.items():
            if (brand.replace(" ", "") in host.replace("-", "") or brand in lower) and not _official(host, domains):
                if brand.replace(" ", "") in host.replace("-", ""):
                    flags.append(f"looks like {brand.upper()} but is not their official site")
                    break
        if re.search(r"\b(govt|government|sarkari|yojana|ministry)\b", lower) and not host.endswith((".gov.in", ".nic.in")) and host.endswith((".com", ".in", ".org", ".net")) and "gov" in host:
            flags.append("claims to be government but isn't a .gov.in site")
        links.append({"url": raw[:200], "host": host, "flags": flags})
        if flags:
            w = 3 if any("official" in f or "government" in f or "IP" in f or "disguised" in f for f in flags) else 2
            findings.append(Finding("bad_link", w, f"Suspicious link: {host}", "; ".join(flags)))
    return links, findings


def run_rules(text: str) -> RuleResult:
    res = RuleResult()
    for rule in RULES:
        for m in rule.pattern.finditer(text):
            around = text[max(0, m.start() - 40): m.end() + 40]
            if rule.exclude and rule.exclude.search(around):
                continue  # e.g. "Do not share this OTP" is the bank warning you, not a scam
            res.findings.append(Finding(rule.key, rule.weight, rule.label, m.group(0)[:80]))
            break
    res.links, link_findings = check_links(text)
    res.findings += link_findings
    # pressure signals only count when something else looks wrong
    real = [f for f in res.findings if f.weight >= 2]
    res.score = sum(f.weight for f in res.findings if f.weight >= 2) + (sum(f.weight for f in res.findings if f.weight == 1) if real else 0)
    return res


LEVELS = {"low": 0, "suspicious": 1, "high": 2}
LANG_NAME = {"hinglish": "Hinglish in Roman script (Hindi-English mix, WhatsApp style)", "en-IN": "simple Indian English",
             "hi-IN": "simple Hindi in Devanagari", "or-IN": "simple Odia in Odia script"}

SYSTEM = """You are KAVACH, the scam-checking part of SAARTHI, protecting an Indian family.
You get a message (SMS, WhatsApp, email, call notes or text read from a screenshot) and the findings of a rule checker.
Decide how risky it is and explain simply, for someone who may be elderly and not technical.

Rules:
- Risk levels: "high" (scam or very likely scam), "suspicious" (red flags, verify first), "low" (no clear red flags, still verify).
- Never say a message is 100% safe. Genuine banks, police and government never ask for OTP, PIN, passwords, remote-control
  apps, or payment to "unblock", "release a parcel" or "avoid arrest", and never arrest anyone over a video call.
- If the rule checker found strong red flags, your risk must not be lower than it.
- Be specific: point at the exact words or link that give it away.
- Write everything for the user in {lang}.
Reply with JSON only:
{{"risk": "high|suspicious|low", "scam_type": "short name in English", "headline": "one short sentence verdict",
  "reasons": ["2-4 short reasons"], "do_now": ["2-4 short steps"], "family_warning": "a 1-2 line message the user can forward to family"}}"""


async def read_image(data_url: str) -> str:
    """Pull the words out of a screenshot with a vision model."""
    msgs = [{"role": "user", "content": [
        {"type": "text", "text": "This is a screenshot of a message, call log, website or payment screen. "
                                 "Copy out ALL the text you can see, exactly, including links, phone numbers and amounts. "
                                 "Then add one line starting 'SCENE:' describing what the screen is (e.g. WhatsApp chat from unknown number, UPI collect request). "
                                 "Output plain text only."},
        {"type": "image_url", "image_url": {"url": data_url}}]}]
    return await brain.complete(msgs, vision=True, max_tokens=1200)


def _parse_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON in reply")
    return json.loads(m.group(0))


def _fallback(rr: RuleResult, lang: str) -> dict:
    """Plain verdict from the rules alone, used when no AI answered."""
    hi = lang in ("hinglish", "hi-IN", "or-IN")
    head = {
        "high": "Yeh scam lag raha hai. Koi payment, OTP ya PIN mat dena." if hi else "This looks like a scam. Don't pay or share any OTP or PIN.",
        "suspicious": "Isme khatre ke nishaan hain. Pehle official number se verify karo." if hi else "This has red flags. Verify through the official number first.",
        "low": "Koi bada red flag nahi mila, phir bhi verify karke hi kuch karna." if hi else "No clear red flags, but still verify before acting.",
    }[rr.risk]
    return {"risk": rr.risk, "scam_type": (rr.findings[0].key.replace("_", " ") if rr.findings else "none found"),
            "headline": head, "reasons": [f.label for f in rr.findings[:4]] or ["No known scam pattern matched."],
            "do_now": (["Don't click links or call numbers given in the message.",
                        "Call the bank/company on the number printed on your card or their official website.",
                        "Money already sent? Call 1930 immediately."] if rr.risk != "low" else
                       ["If it asks for money, OTP or a link click, confirm with the person or company directly first."]),
            "family_warning": head}


async def check(text: str = "", image: str | None = None, lang: str = "hinglish") -> dict:
    extracted = ""
    if image:
        try:
            extracted = await read_image(image)
        except Exception as e:  # no vision model: ask for the text instead
            if not text.strip():
                return {"error": "Couldn't read the screenshot right now. Paste the message text instead.", "detail": str(e)[:200]}
    content = "\n".join(x for x in (text.strip(), extracted.strip()) if x)[:6000]
    if not content:
        return {"error": "Nothing to check. Paste the message, a link, or a screenshot."}
    rr = run_rules(content)
    findings = [{"rule": f.label, "weight": f.weight, "matched": f.evidence} for f in rr.findings]
    verdict, model_used = None, None
    if brain.has_brain() and not brain.MOCK:
        try:
            reply = await brain.complete([
                {"role": "system", "content": SYSTEM.format(lang=LANG_NAME.get(lang, LANG_NAME["hinglish"]))},
                {"role": "user", "content": f"MESSAGE:\n{content}\n\nRULE CHECKER: rule risk = {rr.risk}\n"
                                            + json.dumps(findings, ensure_ascii=False)},
            ], json_mode=True)
            verdict = _parse_json(reply)
            model_used = "ai"
        except Exception:
            verdict = None
    if not verdict or verdict.get("risk") not in LEVELS:
        verdict = _fallback(rr, lang)
        model_used = "rules"
    if LEVELS[rr.risk] > LEVELS[verdict["risk"]]:  # the AI may raise the risk, never lower it
        verdict["risk"] = rr.risk
    verdict.update({"rule_risk": rr.risk, "findings": findings, "links": rr.links, "help": HELP,
                    "checked_text": content[:1500], "source": model_used, "from_image": bool(image)})
    return verdict
