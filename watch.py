#!/usr/bin/env python3
"""Cloud NYE dorm watcher (GitHub Actions). Read-only: checks Hostelworld availability
for Kraków party hostels on 31 Dec -> 2 Jan / 31 Dec -> 1 Jan and pushes hits to ntfy.
State is kept in state.json, committed back by the workflow so alerts aren't repeated."""

import json, os, sys, time, urllib.error, urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Warsaw")
STOP_AT = datetime(2026, 12, 31, 12, 0, tzinfo=TZ)
TOPIC = os.environ.get("NTFY_TOPIC", "")
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")

HOSTELS = [  # priority order
    (71484, "Greg & Tom Beer House", "Greg-and-Tom-Beer-House-Hostel"),
    (96090, "Little Havana Party Hostel", "The-Little-Havana-Party-Hostel"),
    (29686, "Let's Rock Party Hostel", "Lets-Rock-Party-Hostel"),
]
RANGES = [("2026-12-31", 2, "2027-01-02", "31 Dec → 2 Jan (2 nights)"),
          ("2026-12-31", 1, "2027-01-01", "31 Dec → 1 Jan (1 night)")]
API = ("https://prod.apigee.hostelworld.com/legacy-hwapi-service/2.2/properties/{id}/availability/"
       "?guests=1&num-nights={n}&date-start={start}&show-rate-restrictions=true&application=web&currency=EUR")
HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
           "Accept": "application/json", "Origin": "https://www.hostelworld.com",
           "Referer": "https://www.hostelworld.com/"}


def push(title, msg, url=None, priority="high"):
    print(f"PUSH: {title} | {msg} | {url}")
    if not TOPIC:
        return
    h = {"Title": title.encode("utf-8"), "Priority": priority, "Tags": "bed"}
    if url:
        h["Click"] = url
    req = urllib.request.Request(f"https://ntfy.sh/{TOPIC}", data=msg.encode("utf-8"), headers=h, method="POST")
    urllib.request.urlopen(req, timeout=20).read()


def link(slug, hid, start, end):
    return f"https://www.hostelworld.com/pwa/hosteldetails.php/{slug}/Krakow/{hid}?from={start}&to={end}&guests=1"


def fetch(hid, start, n):
    req = urllib.request.Request(API.format(id=hid, n=n, start=start), headers=HEADERS)
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.load(r)


def analyse(data):
    """Dorms with free beds and a rate plan without rule violations (e.g. minimum stay)."""
    out, mins = [], []
    for room in (data.get("rooms") or {}).get("dorms") or []:
        if not room.get("totalBedsAvailable"):
            continue
        prices = {p["ratePlan"]: float(p["price"]["value"]) for p in room.get("totalPrice") or []}
        best = None
        for rp in room.get("ratePlans") or []:
            for v in rp.get("rateRuleViolations") or []:
                m = (v.get("NightsStay") or {}).get("Min")
                if m:
                    mins.append(int(m))
            if not rp.get("rateRuleViolations") and rp["id"] in prices:
                best = min(prices[rp["id"]], best or 1e9)
        if best is not None:
            out.append((room["name"], room["totalBedsAvailable"], best))
    return sorted(out, key=lambda r: r[2]), (min(mins) if mins else None)


def main():
    global RANGES
    probe = os.environ.get("PROBE_START", "").strip()
    if probe:  # end-to-end test on a date with free beds; never touches the real state
        d = datetime.strptime(probe, "%Y-%m-%d")
        end = (d + timedelta(days=2)).strftime("%Y-%m-%d")
        RANGES = [(probe, 2, end, f"TEST {probe} → {end} (2 nights)")]
        global STATE
        STATE = STATE + ".probe"
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    now = datetime.now(TZ)
    if "--test" in sys.argv:
        push("NYE watcher connected ✅", "Phone alerts work. You'll hear from me when a bed opens.", priority="default")
    if now >= STOP_AT and not probe:
        if not state.get("stopped"):
            push("NYE watcher finished", "Reached 31 Dec 12:00. You can delete the repo.", priority="default")
            state["stopped"] = True
            json.dump(state, open(STATE, "w"), indent=1)
        return
    fails, summary = 0, []
    for hid, name, slug in HOSTELS:
        for start, n, end, label in RANGES:
            key = f"{hid}:{n}"
            try:
                rooms, min_n = analyse(fetch(hid, start, n))
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as e:
                fails += 1
                summary.append(f"{name}: {n}n error ({e})")
                time.sleep(2)
                continue
            if rooms:
                sig = [[r[0], round(r[2])] for r in rooms]
                if state.get(key) != sig:
                    room, beds, price = rooms[0]
                    push(f"🎉 NYE bed: {name}", f"{label}: {room}, {beds} left, from €{price:.2f} total. "
                         "Book it, THEN cancel Bresson.", link(slug, hid, start, end), priority="urgent")
                state[key] = sig
                summary.append(f"{name}: {n}n OPEN")
            else:
                state[key] = None
                summary.append(f"{name}: {n}n " + (f"min {min_n} nights" if min_n else "full"))
            time.sleep(2)
    state["fail_streak"] = state.get("fail_streak", 0) + 1 if fails == len(HOSTELS) * len(RANGES) else 0
    if state["fail_streak"] == 3:
        push("NYE watcher problem", "Hostelworld didn't answer 3 checks in a row (maybe blocking GitHub). "
             "Check by hand.", priority="default")
    state["last_check"] = now.strftime("%a %d %b %H:%M")
    state["last_summary"] = summary
    print("\n".join(summary))
    if not probe:
        json.dump(state, open(STATE, "w"), indent=1)


if __name__ == "__main__":
    main()
