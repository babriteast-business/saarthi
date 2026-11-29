"""SAARTHI Ghar: the Maa-Papa loop.

At each medicine time SAARTHI asks on the parent's phone ("BP tablet khaileni ki?") with two buttons on the
notification. A gentle second nudge after 45 minutes. If a dose stays unanswered for 2 hours it counts as missed,
and two misses in a row for the same medicine alert the owner. "Not feeling well" alerts the owner at once.
Only yes/no and times are stored. Nothing is shared until the family member has agreed (consent screen).

The clock: Render's free plan sleeps, so a free scheduler (cron-job.org) calls /api/cron every 5 minutes.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import push
import store

TZ = ZoneInfo("Asia/Kolkata")
NUDGE_AFTER = 45 * 60
MISSED_AFTER = 2 * 3600
LATE_LIMIT = 3 * 3600  # if the clock was asleep longer than this past a dose time, don't send a stale reminder

# What SAARTHI says on the family member's phone, in their language.
T = {
    "or-IN": {"ask": "{name}, {label} ଖାଇଲେଣି କି?", "nudge": "{name}, {label} ଖାଇବାକୁ ମନେ ଅଛି ତ?",
              "yes": "✓ ଖାଇଲି", "later": "ପରେ ଖାଇବି", "title": "ଔଷଧ ସମୟ"},
    "hi-IN": {"ask": "{name}, {label} ले ली क्या?", "nudge": "{name}, {label} लेना याद है न?",
              "yes": "✓ ले ली", "later": "थोड़ी देर में", "title": "दवाई का समय"},
    "hinglish": {"ask": "{name}, {label} le li kya?", "nudge": "{name}, {label} lena yaad hai na?",
                 "yes": "✓ Le li", "later": "Thodi der mein", "title": "Dawai ka time"},
    "en-IN": {"ask": "{name}, have you taken your {label}?", "nudge": "{name}, a gentle reminder: {label}.",
              "yes": "✓ Taken", "later": "Later", "title": "Medicine time"},
}


def lang_of(uid: int) -> str:
    l = store.uget(uid, "lang") or "or-IN"
    return l if l in T else "or-IN"


def consented(uid: int) -> bool:
    return bool(store.uget(uid, "consent"))


def _now() -> datetime:
    return datetime.now(TZ)


def _ask(d: dict, uid: int, label: str, nudge: bool) -> int:
    t = T[lang_of(uid)]
    name = (store.q("SELECT name FROM users WHERE id = ?", (uid,), one=True) or {}).get("name", "")
    return push.send_to_user(
        uid, t["title"], t["nudge" if nudge else "ask"].format(name=name, label=label), url=f"/?care={d['token']}",
        actions=[{"action": "taken", "title": t["yes"]}, {"action": "later", "title": t["later"]}],
        data={"care": d["token"]}, tag=f"care-{d['med_id']}")


def tick() -> dict:
    """Run every few minutes: send due reminders, nudge, mark missed, alert the owner when it matters."""
    now = _now()
    ts, day = int(now.timestamp()), now.date().isoformat()
    out = {"asked": 0, "nudged": 0, "missed": 0, "alerts": 0}
    for m in store.meds():
        if not consented(m["user_id"]):
            continue
        h, mi = map(int, m["at"].split(":"))
        due = now.replace(hour=h, minute=mi, second=0, microsecond=0)
        if now < due or store.dose(m["id"], day):
            continue
        late = (now - due).total_seconds() > LATE_LIMIT
        token = secrets.token_urlsafe(18)
        store.new_dose(m["user_id"], m["id"], day, token, status="unknown" if late else "sent")
        if not late:
            _ask({"token": token, "med_id": m["id"]}, m["user_id"], m["label"], nudge=False)
            out["asked"] += 1
    for d in store.open_doses():
        age = ts - d["sent_at"]
        if age >= MISSED_AFTER:
            store.set_dose(d["id"], "missed")
            out["missed"] += 1
            last = store.last_doses(d["med_id"], 2)
            if len(last) == 2 and all(x["status"] == "missed" for x in last):
                out["alerts"] += push.send_to_owner(f"{d['name']} missed {d['label']} twice",
                                                    f"No answer for the last two doses of {d['label']}. A quick call?",
                                                    url="/?alerts=1")
        elif age >= NUDGE_AFTER and not d["nudged"]:
            store.set_dose(d["id"], "sent", nudged=1)
            _ask(d, d["user_id"], d["label"], nudge=True)
            out["nudged"] += 1
    return out


def answer(token: str, what: str) -> dict:
    d = store.dose_by_token(token)
    if not d:
        return {"ok": False}
    if what == "taken":
        store.set_dose(d["id"], "taken")
    elif what == "later" and d["status"] == "sent":  # ask again in 45 minutes
        store.set_dose(d["id"], "sent", nudged=0, sent_at=int(_now().timestamp()))
    return {"ok": True, "label": d["label"], "status": "taken" if what == "taken" else d["status"]}


def taken_latest(uid: int) -> dict:
    """The big 'I took my medicine' button: marks today's most recent unanswered dose."""
    pend = [d for d in store.open_doses() if d["user_id"] == uid]
    if not pend:
        return {"ok": False}
    d = max(pend, key=lambda x: x["sent_at"])
    store.set_dose(d["id"], "taken")
    return {"ok": True, "label": d["label"]}


def unwell(user: dict) -> int:
    return push.send_to_owner(f"{user['name']} isn't feeling well",
                              f"{user['name']} pressed 'Not feeling well' in SAARTHI. Please call.", url="/?alerts=1")


def today(uid: int) -> list[dict]:
    day = _now().date().isoformat()
    log = {r["label"] + r["at"]: r["status"] for r in store.care_log(uid, day)}
    return [{"label": m["label"], "at": m["at"], "status": log.get(m["label"] + m["at"], "upcoming")} for m in store.meds(uid)]


def summary(days: int = 1) -> list[dict]:
    """For the owner's brief: per family member, doses taken vs missed."""
    since = (_now().date() - timedelta(days=days - 1)).isoformat()
    by: dict[str, dict] = {}
    for r in store.care_log(None, since):
        s = by.setdefault(r["name"], {"name": r["name"], "taken": 0, "missed": 0, "pending": 0, "missed_items": []})
        if r["status"] == "taken":
            s["taken"] += 1
        elif r["status"] == "missed":
            s["missed"] += 1
            s["missed_items"].append(f"{r['label']} ({r['day']} {r['at']})")
        elif r["status"] == "sent":
            s["pending"] += 1
    return [v for v in by.values() if v["taken"] or v["missed"] or v["pending"]]
