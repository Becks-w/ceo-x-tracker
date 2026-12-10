#!/usr/bin/env python3
"""One-shot public screen of Fortune 1000 CEOs on X.

Not used by CI. Reads Fortune pages already saved under /tmp/research,
looks up handles via Wikidata, Wikipedia external links, and a short list
of widely published handles, then reads public profile and timeline data
from the FxTwitter API (https://api.fxtwitter.com). Writes data/screen.json,
config/universe.json, data/snapshots/<sgt date>.json and the Chinese report.

Numbers are whatever those endpoints return. Failures stay null.
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ceox.ir import ir_reasons  # noqa: E402
from ceox.qualify import qualify_company, qualify_person, weekly_average  # noqa: E402
from ceox.snapshot import SCHEMA_VERSION, validate_snapshot  # noqa: E402
from ceox.timeutil import iso_sgt, to_sgt  # noqa: E402

UA = "ceo-x-tracker/1.0 (+https://github.com/Becks-w/ceo-x-tracker)"
FORTUNE_PARTIAL = Path("/tmp/research/companies_partial.json")
CKPT = Path("/tmp/research/collect_ckpt.json")
FX = "https://api.fxtwitter.com/2/profile"
WINDOW_DAYS = 90
SGT = timezone(timedelta(hours=8))

SKIP_HANDLES = {
    "share", "intent", "home", "search", "hashtag", "i", "privacy", "tos",
    "login", "signup", "settings", "explore", "notifications", "messages",
    "compose", "jobs", "about", "download", "features", "privacy", "widgets",
}

# Widely published personal handles. Accepted only after the live profile
# name/bio matches the CEO. This is a lead list, not a source of counts.
SEEDS: dict[tuple[str, str], list[str]] = {
    ("Tesla", "musk"): ["elonmusk"],
    ("Alphabet", "pichai"): ["sundarpichai"],
    ("Microsoft", "nadella"): ["satyanadella"],
    ("Amazon", "jassy"): ["ajassy"],
    ("Meta Platforms", "zuckerberg"): ["finkd", "zuck"],
    ("Nvidia", "huang"): ["JensenHuang"],
    ("Salesforce", "benioff"): ["Benioff"],
    ("Dell Technologies", "dell"): ["MichaelDell"],
    ("Uber Technologies", "khosrowshahi"): ["dkhos"],
    ("Ford Motor", "farley"): ["jimfarley98"],
    ("Pfizer", "bourla"): ["AlbertBourla"],
    ("International Business Machines", "krishna"): ["ArvindKrishna"],
    ("Cisco Systems", "robbins"): ["ChuckRobbins"],
    ("DoorDash", "xu"): ["t_xu"],
    ("Hewlett Packard Enterprise", "neri"): ["AntonioNeri_HPE"],
    ("CrowdStrike Holdings", "kurtz"): ["George_Kurtz"],
    ("Advanced Micro Devices", "su"): ["LisaSu"],
    ("Block", "dorsey"): ["jack"],
    ("Airbnb", "chesky"): ["bchesky"],
    ("Coinbase Global", "armstrong"): ["brian_armstrong", "BrianArmstrong"],
    ("Robinhood Markets", "tenev"): ["vladtenev"],
    ("Roblox", "baszucki"): ["davidbaszucki"],
    ("Affirm Holdings", "levchin"): ["mlevchin"],
    ("Palantir Technologies", "karp"): ["alexkarp"],
    ("Intel", "tan"): ["LipBuTan"],
    ("Broadcom", "tan"): ["HockTan"],
    ("ServiceNow", "mcdermott"): ["BillRMcDermott"],
    ("Starbucks", "niccol"): ["BrianNiccol"],
    ("General Motors", "barra"): ["mtbarra"],
    ("JPMorgan Chase", "dimon"): ["JamieDimon"],
    ("BlackRock", "fink"): ["LarryFink"],
    ("Blackstone", "schwarzman"): ["Schwarzman"],
    ("Netflix", "sarandos"): ["tedsarandos"],
    ("Netflix", "peters"): ["gregpeters"],
    ("Apple", "ternus"): ["JohnTernus", "jternus"],
    ("Walt Disney", "amaro"): ["JoshDAmaro"],
    ("Nike", "hill"): ["ElliottHill"],
    ("PayPal Holdings", "lores"): ["EnriqueLores"],
    ("Qualcomm", "amon"): ["cristianoamon"],
    ("Palo Alto Networks", "arora"): ["nikesharora"],
    ("Snowflake", "ramaswamy"): ["sridharramaswamy"],
    ("Datadog", "pomel"): ["olivierpomel"],
    ("Okta", "mckinnon"): ["toddmckinnon"],
    ("SoFi Technologies", "noto"): ["anthonynoto"],
    ("Super Micro Computer", "liang"): ["charlesliang"],
    ("Fortinet", "xie"): ["kenxie"],
    ("Electronic Arts", "wilson"): ["AndrewWilson"],
    ("Workday", "bhusri"): ["aneelbhusri"],
    ("Goldman Sachs Group", "solomon"): ["DavidMSolomon"],
    ("Citigroup", "fraser"): ["JaneFraser"],
    ("Bank of America", "moynihan"): ["BrianMoynihan"],
    ("Morgan Stanley", "pick"): ["TedPick"],
    ("Wells Fargo", "scharf"): ["CharlesWScharf"],
    ("AT&T", "stankey"): ["JohnStankey"],
    ("Verizon Communications", "schulman"): ["dan_schulman"],
    ("Walmart", "furner"): ["JohnFurner"],
    ("Berkshire Hathaway", "abel"): ["GregAbel"],
    ("Exxon Mobil Holdings", "woods"): ["DarrenWoods"],
    ("Chevron", "wirth"): ["MikeWirth"],
    ("Comcast", "roberts"): ["BrianRoberts"],
    ("Target", "fiddelke"): ["MikeFiddelke"],
    ("Costco Wholesale", "vachris"): ["RonVachris"],
    ("Boeing", "ortberg"): ["RobertOrtberg"],
    ("Delta Air Lines", "bastian"): ["edbastian"],
    ("Chipotle Mexican Grill", "boatwright"): ["ScottBoatwright"],
    ("McDonald's", "kempczinski"): ["ChrisKempczinski"],
    ("Trade Desk", "green"): ["JeffGreen"],
    ("Pinterest", "ready"): ["billready"],
    ("Strategy", "saylor"): ["saylor"],
    ("MicroStrategy", "saylor"): ["saylor"],
}


class Limiter:
    def __init__(self, rps: float):
        self.interval = 1.0 / rps
        self.lock = threading.Lock()
        self.next_at = 0.0

    def wait(self) -> None:
        with self.lock:
            now = time.monotonic()
            delay = max(0.0, self.next_at - now)
            self.next_at = max(now, self.next_at) + self.interval
        if delay:
            time.sleep(delay)


WIKI_LIMIT = Limiter(4)
FX_LIMIT = Limiter(3)


def get_json(url: str, limiter: Limiter, timeout: int = 40) -> tuple[int, dict | list | None, str]:
    limiter.wait()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, json.loads(raw) if raw else None, ""
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:240]
        return exc.code, None, body
    except Exception as exc:  # noqa: BLE001 — recorded, not invented
        return 0, None, f"{type(exc).__name__}: {exc}"


def norm_space(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def name_parts(ceo: str) -> list[str]:
    parts = [p for p in re.split(r"[^A-Za-z]+", ceo) if p]
    return [p for p in parts if p.lower() not in {"jr", "sr", "ii", "iii", "iv", "v"}]


def has_word(word: str, text: str) -> bool:
    return re.search(rf"(?<![a-z]){re.escape(word.lower())}(?![a-z])", text.lower()) is not None


def company_tokens(company: str) -> list[str]:
    stop = {"holdings", "holding", "group", "company", "corporation", "technologies", "technology", "international", "incorporated", "the"}
    return [t for t in re.findall(r"[a-z0-9]+", company.lower()) if len(t) >= 4 and t not in stop]


NICKNAMES = {
    "andrew": ["andy"],
    "anthony": ["tony"],
    "charles": ["chuck", "charlie"],
    "christopher": ["chris"],
    "daniel": ["dan"],
    "david": ["dave"],
    "edward": ["ted", "ed"],
    "elizabeth": ["liz", "beth"],
    "gregory": ["greg"],
    "james": ["jim", "jimmy", "jamie"],
    "jennifer": ["jen"],
    "jonathan": ["jon"],
    "joseph": ["joe"],
    "kathleen": ["kathy"],
    "lawrence": ["larry"],
    "laurence": ["larry"],
    "michael": ["mike"],
    "nicholas": ["nick"],
    "richard": ["rick"],
    "robert": ["bob", "rob"],
    "samuel": ["sam"],
    "stephen": ["steve"],
    "steven": ["steve"],
    "theodore": ["ted"],
    "thomas": ["tom"],
    "timothy": ["tim"],
    "william": ["bill", "will", "liam"],
}


def given_names(first: str) -> list[str]:
    names = [first.lower()]
    names.extend(NICKNAMES.get(first.lower(), []))
    return names


def identity_ok(profile: dict, ceo: str, company: str, source: str | None = None) -> bool:
    parts = name_parts(ceo)
    if len(parts) < 2 and not (parts and len(parts[0]) >= 4):
        return False
    first = parts[0].lower()
    last = parts[-1].lower()
    pname = profile.get("name") or ""
    bio = profile.get("description") or ""
    handle = profile.get("screen_name") or ""
    blob = f"{pname} {bio} {handle}"
    first_ok = any(has_word(n, blob) or n in handle.lower() for n in given_names(first))
    last_ok = has_word(last, f"{pname} {bio}") or (len(last) >= 4 and last in handle.lower())
    comp_ok = any(tok in bio.lower() for tok in company_tokens(company))
    followers = profile.get("followers") if isinstance(profile.get("followers"), int) else 0
    # A different job in the bio (editor, journalist, …) without the company
    # name is a different person who happens to share the CEO's name.
    if re.search(r"not the official", bio, re.I):
        return False
    if re.search(r"\bi am not\b", bio, re.I) and followers < 1000:
        return False
    if re.search(r"\b(editor|journalist|reporter|anchor|columnist|professor)\b", bio, re.I) and not comp_ok:
        return False
    # A famous namesake (novelist Dan Brown, "not the official" fan accounts).
    if not comp_ok and re.search(
        r"official twitter page|official x account|novelist|bestselling author|best-selling author|not the official",
        bio,
        re.I,
    ):
        return False
    executive = bool(re.search(r"\b(ceo|chief executive|founder|co-founder|chairman|chairwoman|chair)\b", bio, re.I))
    if last_ok and comp_ok and (first_ok or executive):
        return True
    # Large accounts: full name match is enough when nothing in the bio contradicts.
    if last_ok and first_ok and followers >= 200_000:
        return True
    # Smaller accounts need the company or an executive title, not just a shared name.
    if last_ok and first_ok and executive and followers >= 10_000:
        return True
    # Mononyms (Jack Dorsey's display name is "jack") when the handle itself
    # came from Wikidata or the curated seed list and the account is large.
    if source in {"seed", "wikidata"} and followers >= 1_000_000:
        if pname.strip().lower() in {first, handle.lower()}:
            return True
    return False


def seeds_for(company: str, ceo: str) -> list[str]:
    last = (name_parts(ceo) or [""])[-1].lower()
    return list(SEEDS.get((company, last), []))


def wikidata_handles(ceo: str, company: str) -> tuple[list[str], str]:
    parts = name_parts(ceo)
    queries = [ceo]
    if len(parts) >= 2:
        simple = f"{parts[0]} {parts[-1]}"
        if simple.lower() not in ceo.lower():
            queries.append(simple)
    hits = []
    errors = []
    seen_ids = set()
    for query_text in queries:
        query = urllib.parse.urlencode({
            "action": "wbsearchentities",
            "search": query_text,
            "language": "en",
            "format": "json",
            "limit": "6",
        })
        status, doc, err = get_json("https://www.wikidata.org/w/api.php?" + query, WIKI_LIMIT)
        if not isinstance(doc, dict):
            errors.append(f"wikidata search HTTP {status} {err}")
            continue
        for hit in doc.get("search") or []:
            qid = hit.get("id")
            if not qid or qid in seen_ids:
                continue
            seen_ids.add(qid)
            hits.append(hit)
    scored = []
    tokens = company_tokens(company)
    last = (parts[-1].lower() if parts else "")
    firsts = given_names(parts[0]) if parts else []
    reject_words = ("podcast", "episode", "article", "album", "song", "film", "scandal", "jacket")
    for hit in hits:
        label = (hit.get("label") or "")
        desc = (hit.get("description") or "")
        blob = f"{label} {desc}".lower()
        if last and last not in blob:
            continue
        if firsts and not any(n in blob for n in firsts):
            continue
        if any(word in blob for word in reject_words) and "ceo" not in blob:
            continue
        score = 1
        score += sum(2 for tok in tokens if tok in blob)
        if "chief executive" in blob or re.search(r"\bceo\b", blob):
            score += 3
        if any(word in blob for word in ("business", "entrepreneur", "executive", "founder")):
            score += 1
        scored.append((score, hit.get("id")))
    scored.sort(reverse=True)
    handles = []
    for _score, qid in scored[:2]:
        if not qid:
            continue
        url = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode({
            "action": "wbgetentities",
            "ids": qid,
            "props": "claims",
            "format": "json",
        })
        st, ent, e2 = get_json(url, WIKI_LIMIT)
        if not isinstance(ent, dict):
            errors.append(f"{qid} HTTP {st} {e2}")
            continue
        claims = (((ent.get("entities") or {}).get(qid) or {}).get("claims") or {})
        for claim in claims.get("P2002") or []:
            value = (((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value"))
            if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_]{1,15}", value):
                handles.append(value)
    return handles, "; ".join(errors)


_HANDLE_RE = re.compile(r"https?://(?:www\.)?(?:twitter|x)\.com/([A-Za-z0-9_]{1,15})", re.I)


def wikipedia_handles(ceo: str, company: str) -> tuple[list[str], str]:
    short = " ".join(company_tokens(company)[:2]) or company
    query = urllib.parse.urlencode({
        "action": "query",
        "list": "search",
        "srsearch": f"\"{ceo}\" {short}",
        "srlimit": "3",
        "format": "json",
    })
    status, doc, err = get_json("https://en.wikipedia.org/w/api.php?" + query, WIKI_LIMIT)
    if not isinstance(doc, dict):
        return [], f"wikipedia search HTTP {status} {err}"
    last = (name_parts(ceo) or [""])[-1].lower()
    handles = []
    for hit in (doc.get("query") or {}).get("search") or []:
        title = hit.get("title") or ""
        if last and last.lower() not in title.lower():
            continue
        url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query",
            "prop": "extlinks",
            "titles": title,
            "ellimit": "500",
            "format": "json",
            "redirects": "1",
        })
        st, page, e2 = get_json(url, WIKI_LIMIT)
        if not isinstance(page, dict):
            continue
        pages = (page.get("query") or {}).get("pages") or {}
        for body in pages.values():
            for link in body.get("extlinks") or []:
                raw = link.get("*") or ""
                match = _HANDLE_RE.search(raw)
                if not match:
                    continue
                handle = match.group(1)
                if handle.lower() in SKIP_HANDLES:
                    continue
                handles.append(handle)
    return handles, ""


def fetch_profile(handle: str) -> tuple[dict | None, str]:
    """FxTwitter often answers 404 for accounts that exist. Try both paths."""
    quoted = urllib.parse.quote(handle)
    urls = [f"{FX}/{quoted}", f"https://api.fxtwitter.com/{quoted}"]
    last = "profile not requested"
    for attempt in range(6):
        url = urls[attempt % len(urls)]
        status, doc, err = get_json(url, FX_LIMIT)
        if status == 200 and isinstance(doc, dict) and isinstance(doc.get("user"), dict):
            return doc["user"], ""
        last = f"profile HTTP {status} {err}"[:180]
        time.sleep(0.35 * (attempt + 1))
    return None, last


def classify(status: dict, handle: str) -> str:
    author = ((status.get("author") or {}).get("screen_name") or "")
    if status.get("reposted_by") or (author and author.lower() != handle.lower()):
        return "repost"
    if isinstance(status.get("quote"), dict):
        return "quote"
    if status.get("replying_to"):
        return "reply"
    return "original"


def own_ir(shaped: list[dict], incomplete: bool) -> bool | None:
    """IR only counts on the CEO's own original, quote, or reply text."""
    if not shaped:
        return None if incomplete else False
    return any(p.get("ir") and p.get("kind") != "repost" for p in shaped)


def fetch_timeline(handle: str, cutoff_ts: int) -> tuple[list[dict], bool, str]:
    posts: list[dict] = []
    cursor = None
    incomplete = False
    error = ""
    quoted = urllib.parse.quote(handle)
    for _page in range(8):
        base_urls = [
            f"{FX}/{quoted}/statuses",
            f"https://api.fxtwitter.com/{quoted}/statuses",
        ]
        status = 0
        doc = None
        err = ""
        for attempt in range(6):
            url = base_urls[attempt % len(base_urls)]
            if cursor:
                url += "?" + urllib.parse.urlencode({"cursor": cursor})
            status, doc, err = get_json(url, FX_LIMIT, timeout=45)
            if status == 200 and isinstance(doc, dict) and doc.get("results"):
                break
            time.sleep(0.4 * (attempt + 1))
        else:
            doc = doc if isinstance(doc, dict) else None
        results = doc.get("results") if isinstance(doc, dict) else None
        if not results:
            if posts and status == 200:
                # Empty page after real posts. If we already walked past the
                # cutoff this is the end; otherwise the API truncated.
                incomplete = True
                error = "empty page before window start"
                break
            if posts:
                incomplete = True
                error = f"timeline stopped HTTP {status} {err}"[:180]
                break
            return [], True, f"timeline HTTP {status} {err}"[:180]
        page_posts = [item for item in results if item.get("type") == "status"]
        posts.extend(page_posts)
        oldest = min((p.get("created_timestamp") or cutoff_ts) for p in page_posts) if page_posts else cutoff_ts
        cursor = (doc.get("cursor") or {}).get("bottom")
        if oldest < cutoff_ts:
            incomplete = False
            break
        if not cursor:
            incomplete = True
            error = "no cursor before window start"
            break
    else:
        incomplete = True
    kept = []
    for post in posts:
        ts = post.get("created_timestamp")
        if isinstance(ts, int) and ts < cutoff_ts:
            continue
        kept.append(post)
    return kept, incomplete, error


def posts_from_timeline(raw_posts: list[dict], handle: str, ticker: str | None) -> list[dict]:
    out = []
    for post in raw_posts:
        text = post.get("text") or ""
        kind = classify(post, handle)
        reasons = ir_reasons(text, ticker)
        created = post.get("created_timestamp")
        created_at = None
        if isinstance(created, int):
            created_at = iso_sgt(datetime.fromtimestamp(created, timezone.utc))
        out.append({
            "id": str(post.get("id") or ""),
            "url": post.get("url") or (f"https://x.com/{handle}/status/{post.get('id')}" if post.get("id") else None),
            "created_at": created_at or post.get("created_at") or "",
            "text": text[:500],
            "kind": kind,
            "ir": bool(reasons),
            "ir_reasons": reasons,
        })
    out.sort(key=lambda p: p.get("created_at") or "", reverse=True)
    return out


def screen_person(task: dict, cutoff_ts: int, collected_at: str) -> dict:
    ceo = task["ceo"]
    company = task["company"]
    notes = []
    rejected = []
    candidates: list[tuple[str, str]] = []
    for handle in seeds_for(company, ceo):
        candidates.append(("seed", handle))
    wd_handles, wd_err = wikidata_handles(ceo, company)
    if wd_err:
        notes.append(wd_err)
    for handle in wd_handles:
        candidates.append(("wikidata", handle))
    def take_profiles(cands: list[tuple[str, str]]) -> tuple[dict | None, str | None]:
        seen_local = {h.lower() for _, h in ordered}
        for source, handle in cands:
            key = handle.lower()
            if key in seen_local or key in SKIP_HANDLES:
                continue
            seen_local.add(key)
            ordered.append((source, handle))
            profile, err = fetch_profile(handle)
            if not profile:
                rejected.append({"handle": handle, "source": source, "reason": err or "no profile"})
                continue
            if identity_ok(profile, ceo, company, source):
                return profile, source
            rejected.append({
                "handle": handle,
                "source": source,
                "reason": "name/bio did not match this CEO",
                "profile_name": profile.get("name"),
                "followers": profile.get("followers"),
            })
            if len(ordered) >= 8:
                break
        return None, None

    ordered: list[tuple[str, str]] = []
    chosen, chosen_source = take_profiles(candidates)
    wiki_used = False
    if not chosen:
        wiki_used = True
        wiki_handles, wiki_err = wikipedia_handles(ceo, company)
        if wiki_err:
            notes.append(wiki_err)
        chosen, chosen_source = take_profiles([("wikipedia", h) for h in wiki_handles])
    net_fail = any(("429" in n) or ("HTTP 0" in n) or ("timed out" in n.lower()) or ("URLError" in n) for n in notes)
    person = {
        "ceo": ceo,
        "fortune_ceo": task.get("fortune_ceo") or ceo,
        "ceo_source": task.get("ceo_source"),
        "ceo_source_updated": task.get("ceo_source_updated"),
        "ceo_override": task.get("ceo_override"),
        "eligible": task.get("eligible", True),
        "eligibility_note": task.get("eligibility_note"),
        "search_completed": not (net_fail and not chosen),
        "search_channels": ["seed", "wikidata"] + (["wikipedia"] if wiki_used else []),
        "rejected_handles": rejected[:8],
        "notes": notes,
        "followers_collected_at": collected_at,
    }
    if not chosen:
        person.update({
            "handle": "none found",
            "handle_url": None,
            "handle_source": None,
            "followers": None,
            "weekly_avg": None,
            "ir_linked": None,
            "bio": None,
            "verified": None,
            "posts_incomplete": None,
            "original_posts": None,
            "quote_posts": None,
            "reply_posts": None,
            "repost_posts": None,
            "posts": [],
            "metrics_source": None,
        })
        return person

    handle = chosen.get("screen_name") or ""
    followers = chosen.get("followers")
    if not isinstance(followers, int):
        followers = None
    person.update({
        "handle": handle,
        "handle_url": chosen.get("url") or f"https://x.com/{handle}",
        "handle_source": f"{chosen_source} + FxTwitter profile match",
        "profile_source": f"https://api.fxtwitter.com/2/profile/{handle}",
        "user_id": chosen.get("id"),
        "x_name": chosen.get("name"),
        "bio": chosen.get("description"),
        "verified": bool((chosen.get("verification") or {}).get("verified")),
        "followers": followers,
        "following": chosen.get("following") if isinstance(chosen.get("following"), int) else None,
        "statuses_count": chosen.get("statuses") if isinstance(chosen.get("statuses"), int) else None,
        "metrics_source": "fxtwitter",
    })
    raw, incomplete, err = fetch_timeline(handle, cutoff_ts)
    person["posts_collected_at"] = iso_sgt()
    person["posts_source"] = f"https://api.fxtwitter.com/2/profile/{handle}/statuses"
    if err and not raw:
        person.update({
            "weekly_avg": None,
            "ir_linked": None,
            "posts_incomplete": True,
            "original_posts": None,
            "quote_posts": None,
            "reply_posts": None,
            "repost_posts": None,
            "posts": [],
            "timeline_note": err,
        })
        return person
    shaped = posts_from_timeline(raw, handle, task.get("ticker"))
    counts = {"original": 0, "quote": 0, "reply": 0, "repost": 0}
    for post in shaped:
        counts[post["kind"]] = counts.get(post["kind"], 0) + 1
    ir_linked = own_ir(shaped, incomplete)
    weekly = weekly_average(counts["original"], counts["quote"], WINDOW_DAYS)
    ir_posts = [p for p in shaped if p["ir"]]
    rest = [p for p in shaped if not p["ir"]]
    person.update({
        "original_posts": counts["original"],
        "quote_posts": counts["quote"],
        "reply_posts": counts["reply"],
        "repost_posts": counts["repost"],
        "weekly_avg": None if weekly is None else round(weekly, 4),
        "ir_linked": ir_linked,
        "posts_incomplete": incomplete,
        "timeline_note": err or None,
        "posts": (ir_posts + rest)[:25],
        "ir_evidence": None,
    })
    own_posts = [p for p in ir_posts if p.get("kind") != "repost"]
    if ir_linked and own_posts:
        sample = own_posts[0]
        person["ir_evidence"] = f"{sample.get('url')} :: {(sample.get('text') or '')[:180]}"
    return person


def load_tasks() -> list[dict]:
    raw = json.loads(FORTUNE_PARTIAL.read_text(encoding="utf-8"))
    rows = list(raw.values())
    rows.sort(key=lambda r: (r.get("rank") or 9999, r.get("name") or ""))
    tasks = []
    for row in rows:
        company = row["name"]
        fortune_ceo = norm_space(row.get("ceo"))
        ceo_source = row.get("fortune_url")
        updated = row.get("info_updated")
        override = OVERRIDES.get(company)
        people = []
        if override:
            people.append({
                "ceo": override["ceo"],
                "fortune_ceo": fortune_ceo,
                "ceo_override": override,
                "eligible": override.get("eligible", True),
                "eligibility_note": override.get("eligibility_note"),
            })
        else:
            parts = [norm_space(p) for p in fortune_ceo.split("/") if norm_space(p)]
            if not parts:
                parts = [fortune_ceo or "未知"]
            for part in parts:
                blocked = ELIGIBILITY.get(company)
                people.append({
                    "ceo": part,
                    "fortune_ceo": fortune_ceo,
                    "ceo_override": None,
                    "eligible": False if blocked else True,
                    "eligibility_note": blocked,
                })
        for index, person in enumerate(people):
            tasks.append({
                "key": f"{row['slug']}|{index}|{person['ceo']}",
                "rank": row.get("rank"),
                "company": company,
                "slug": row.get("slug"),
                "ticker": row.get("ticker") or None,
                "company_type": row.get("company_type"),
                "sector": row.get("sector"),
                "industry": row.get("industry"),
                "hq_city": row.get("hq_city"),
                "state": row.get("state"),
                "revenue_m_list": row.get("revenue_m_list"),
                "founder_is_ceo": row.get("founder_is_ceo"),
                "female_ceo": row.get("female_ceo"),
                "fortune_url": row.get("fortune_url"),
                "website": row.get("website"),
                "info_updated": updated,
                "ceo": person["ceo"],
                "fortune_ceo": person["fortune_ceo"],
                "ceo_source": ceo_source,
                "ceo_source_updated": updated,
                "ceo_override": person["ceo_override"],
                "eligible": person["eligible"],
                "eligibility_note": person["eligibility_note"],
                "person_index": index,
            })
    return tasks


OVERRIDES = {
    "Apple": {
        "ceo": "John Ternus",
        "eligible": True,
        "note": "Fortune 公司页 2026-10-06 仍写 Timothy D. Cook。Apple Newsroom 2026-04-20 宣布 John Ternus 于 2026-09-01 出任 CEO，Cook 改任执行董事长。2026-12-10 其 X 简介为 Apple Executive Chairman。",
        "sources": [
            "https://www.apple.com/newsroom/2026/04/tim-cook-to-become-apple-executive-chairman-john-ternus-to-become-apple-ceo/",
            "https://www.apple.com/leadership/tim-cook/",
        ],
    },
    "Nvidia": {
        "ceo": "Jensen Huang",
        "eligible": True,
        "note": "Fortune 公司页 2026-10-21 写 Colette M. Kress。她在 2026-11-12 至 11-23 任临时 CEO。NVIDIA 2026-11-23 新闻稿及 Form 8-K：董事会立即恢复 Jen-Hsun (Jensen) Huang 为总裁兼 CEO，Kress 继续任 CFO。筛选日 2026-12-10 的现任 CEO 是 Huang。",
        "sources": [
            "https://investor.nvidia.com/news/press-release-details/2026/NVIDIA-Board-Reinstates-Jensen-Huang-as-President-CEO-and-Board-Director/default.aspx",
            "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000090/nvda-20261122.htm",
        ],
    },
}

ELIGIBILITY = {
    "LKQ": "Fortune 公司页（更新 2026-06-03）写 Salvatore A. Abbate。Fortune Power Moves 2026-10-30 称其 CEO 任命于 2026-12-15 生效，此前为 interim office of the CEO。筛选日 2026-12-10 他尚未到任，因此即使找到账号也不判达标。",
}


def assemble(tasks: list[dict], people: dict[str, dict], collected_at: str, side_notes: list[str]) -> dict:
    by_slug: dict[str, dict] = {}
    order = []
    for task in tasks:
        slug = task["slug"]
        if slug not in by_slug:
            by_slug[slug] = {
                "rank": task["rank"],
                "company": task["company"],
                "ticker": task["ticker"],
                "company_type": task["company_type"],
                "sector": task["sector"],
                "industry": task["industry"],
                "hq_city": task["hq_city"],
                "state": task["state"],
                "revenue_m_list": task["revenue_m_list"],
                "founder_is_ceo": task["founder_is_ceo"],
                "female_ceo": task["female_ceo"],
                "fortune_url": task["fortune_url"],
                "website": task["website"],
                "fortune_profile_updated": task["info_updated"],
                "people": [],
            }
            order.append(slug)
        person = dict(people[task["key"]])
        if task.get("ceo_override"):
            person["ceo_override_note"] = task["ceo_override"].get("note")
            person["ceo_override_sources"] = task["ceo_override"].get("sources")
        profile_view = {
            "name": person.get("x_name") or "",
            "description": person.get("bio") or "",
            "screen_name": person.get("handle") or "",
            "followers": person.get("followers"),
        }
        source = "seed" if "seed" in (person.get("handle_source") or "") else (
            "wikidata" if "wikidata" in (person.get("handle_source") or "") else "wikipedia"
        )
        suspended = next((r for r in (person.get("rejected_handles") or []) if "suspended" in (r.get("reason") or "")), None)
        if (not person.get("handle") or person.get("handle") == "none found") and suspended:
            person["handle"] = suspended["handle"]
            person["handle_url"] = f"https://x.com/{suspended['handle']}"
            person["followers"] = None
            person["weekly_avg"] = None
            person["ir_linked"] = None
            person["posts_incomplete"] = True
            person["account_status"] = "suspended"
            person["x_name"] = None
            person["bio"] = None
            person["notes"] = (person.get("notes") or []) + [
                "FxTwitter 返回该用户名已停用（suspended）。没有主页可核对，粉丝和帖子都未知，不能当成 0。"
            ]
        elif person.get("handle") and person["handle"] != "none found" and not identity_ok(profile_view, person.get("ceo") or "", task["company"], source):
            person["rejected_handles"] = (person.get("rejected_handles") or []) + [{
                "handle": person["handle"],
                "reason": "dropped on identity re-check",
                "profile_name": person.get("x_name"),
                "followers": person.get("followers"),
            }]
            person["handle"] = "none found"
            person["handle_url"] = None
            person["followers"] = None
            person["weekly_avg"] = None
            person["ir_linked"] = None
            person["bio"] = None
            person["notes"] = (person.get("notes") or []) + ["主页姓名对上了，但简介与公司对不上，已丢弃"]
        if not person.get("search_completed", True):
            person["qualify"] = "unknown"
            person["near_miss"] = False
            person["near_miss_reason"] = None
            person["qualify_detail"] = person.get("qualify_detail") or "检索失败，不能当成没有账号"
        elif not task.get("eligible", True):
            person["qualify"] = "no"
            person["near_miss"] = False
            person["near_miss_reason"] = None
            person["qualify_detail"] = task.get("eligibility_note") or "筛选日不是现任 CEO"
        else:
            person.update(qualify_person(person))
        if person.get("account_status") == "suspended":
            person["qualify"] = "unknown"
            person["near_miss"] = False
            person["near_miss_reason"] = None
            person["qualify_detail"] = "FxTwitter 返回该用户名已停用（suspended），没有粉丝数和帖子，不能当成 0，也不判达标"
        by_slug[slug]["people"].append(person)
    companies = []
    for slug in order:
        row = by_slug[slug]
        row["qualify"] = qualify_company(row["people"])
        row["near_miss"] = any(p.get("near_miss") for p in row["people"])
        companies.append(row)
    return {
        "schema_version": 1,
        "list_name": "2026 Fortune 1000（Fortune 2026 美国收入排名，含第 501–1000 名）",
        "list_year": 2026,
        "list_source": "https://fortune.com/ranking/fortune500/2026",
        "list_note": "官方页面标题为 Fortune 500（第 72 届，2026）。页面 JSON 的 franchiseSearch.items 含 1000 家公司，字段含 Change in Rank (Full 1000)。排名发布 dateGmt 2026-06-03 09:10:22 UTC，页面 modifiedGmt 2026-10-05 19:37:51。名次 160、350、785 各有两家并列，因此没有 161、351、786。CEO 默认取 Fortune 公司页 companyInfo.CEO 及该页 Updated 日期；与更新的公司/SEC 原文冲突时以原文为准，并写在该行 ceo_override。",
        "collected_at": collected_at,
        "window_days": WINDOW_DAYS,
        "company_count": len(companies),
        "notes": side_notes,
        "companies": companies,
    }


def snapshot_from_screen(screen: dict, collected_at: str) -> dict:
    now = datetime.now(timezone.utc)
    end = to_sgt(now)
    start = end - timedelta(days=WINDOW_DAYS)
    accounts = []
    seen = set()
    for company in screen["companies"]:
        for person in company["people"]:
            handle = person.get("handle") or ""
            if not handle or handle == "none found":
                continue
            # Track accounts that cleared a bar or have enough followers to matter daily.
            followers = person.get("followers")
            weekly = person.get("weekly_avg")
            interesting = (
                person.get("qualify") in {"yes", "borderline", "unknown"}
                or person.get("near_miss")
                or (isinstance(followers, int) and followers >= 50000)
                or (isinstance(weekly, (int, float)) and weekly >= 1)
            )
            if not interesting:
                continue
            key = handle.lower()
            if key in seen:
                continue
            seen.add(key)
            posts = []
            for post in person.get("posts") or []:
                if post.get("kind") not in {"original", "quote", "reply", "repost"}:
                    continue
                posts.append(post)
            accounts.append({
                "handle": handle,
                "user_id": person.get("user_id"),
                "name": person.get("x_name"),
                "description": person.get("bio") or "",
                "verified": person.get("verified"),
                "followers": person.get("followers"),
                "following": person.get("following"),
                "statuses_count": person.get("statuses_count"),
                "profile_url": person.get("handle_url"),
                "followers_collected_at": person.get("followers_collected_at") or collected_at,
                "posts_collected_at": person.get("posts_collected_at"),
                "posts_incomplete": bool(person.get("posts_incomplete")),
                "original_posts": person.get("original_posts"),
                "quote_posts": person.get("quote_posts"),
                "reply_posts": person.get("reply_posts"),
                "repost_posts": person.get("repost_posts"),
                "weekly_avg": person.get("weekly_avg"),
                "ir_linked": person.get("ir_linked"),
                "posts": posts[:40],
            })
    as_of = end.strftime("%Y-%m-%d")
    doc = {
        "schema_version": SCHEMA_VERSION,
        "as_of": as_of,
        "collected_at": collected_at,
        "source": "fxtwitter",
        "source_note": "Initial screen via https://api.fxtwitter.com/2/profile/{handle} and /statuses. Public X profile data, not the paid X API. Retweets are posts whose author is not the handle or reposted_by is set. weekly_avg = (original+quote) * 7 / 90. Null means the endpoint did not return a usable count.",
        "window_days": WINDOW_DAYS,
        "window_start": start.strftime("%Y-%m-%d"),
        "window_end": as_of,
        "accounts": accounts,
    }
    validate_snapshot(doc, as_of)
    return doc


def universe_from_snapshot(snap: dict, screen: dict) -> dict:
    meta = {}
    for company in screen["companies"]:
        for person in company["people"]:
            handle = (person.get("handle") or "").lower()
            if handle and handle != "none found":
                meta[handle] = {
                    "handle": person["handle"],
                    "ceo": person["ceo"],
                    "company": company["company"],
                    "ticker": company.get("ticker"),
                    "rank": company.get("rank"),
                }
    accounts = []
    for acc in snap["accounts"]:
        row = dict(meta.get(acc["handle"].lower()) or {"handle": acc["handle"]})
        accounts.append(row)
    return {
        "description": "每日刷新的 X 账号。含达标、临界、接近门槛，以及粉丝≥5万或周均≥1的已核实个人号。没有个人号的公司只留在 data/screen.json。",
        "accounts": accounts,
    }


def write_report(screen: dict, path: Path) -> None:
    companies = screen["companies"]
    qualifiers = []
    near = []
    unknown = []
    found = 0
    for company in companies:
        for person in company["people"]:
            if person.get("handle") and person["handle"] != "none found":
                found += 1
            item = (company, person)
            if person.get("qualify") == "yes":
                qualifiers.append(item)
            elif person.get("near_miss") or person.get("qualify") == "borderline":
                near.append(item)
            elif person.get("qualify") == "unknown":
                unknown.append(item)
    qualifiers.sort(key=lambda it: -(it[1].get("followers") or 0))
    near.sort(key=lambda it: -(it[1].get("followers") or 0))
    lines = []
    lines.append(f"# 财富1000 CEO X 账号筛选 {screen['collected_at'][:10]}")
    lines.append("")
    lines.append(f"- 名单：{screen['list_name']}")
    lines.append(f"- 来源：{screen['list_source']}")
    lines.append(f"- 采集时间：{screen['collected_at']}（新加坡时间）")
    lines.append(f"- 公司数：{screen['company_count']}")
    lines.append(f"- 找到并核实身份的个人号：{found}")
    lines.append(f"- 达标：{len(qualifiers)}")
    lines.append(f"- 接近门槛：{len(near)}")
    lines.append(f"- 有账号但关键数字未知、不能下结论：{len(unknown)}")
    lines.append("")
    lines.append("## 名单说明")
    lines.append("")
    lines.append(screen["list_note"])
    lines.append("")
    lines.append("粉丝与帖子来自 FxTwitter 公开接口（`api.fxtwitter.com/2/profile/...`），它读取 X 的公开主页和时间线。每个数字旁边的采集时间在 `data/screen.json` 的对应字段。接口失败时该格为 null，报告写「未知」，不当作 0。")
    lines.append("")
    lines.append("周均 =（窗口内原创帖 + 引用帖）× 7 / 90。纯转发不计入周均，也不单独当成 IR 证据。IR 只看 CEO 自己的原创、引用或回复正文。单独出现 shareholders 不算。")
    lines.append("")
    lines.append("## 达标")
    lines.append("")
    if not qualifiers:
        lines.append("没有同时满足粉丝和发帖/IR 条件的现任 CEO。")
    else:
        lines.append("| 排名 | 公司 | 代码 | CEO | 账号 | 粉丝 | 周均 | IR | 采集时间 |")
        lines.append("|---:|---|---|---|---|---:|---:|---|---|")
        for company, person in qualifiers:
            followers = person.get("followers")
            weekly = person.get("weekly_avg")
            lines.append(
                f"| {company['rank']} | {company['company']} | {company.get('ticker') or '—'} | {person['ceo']} "
                f"| @{person['handle']} | {followers if followers is not None else '未知'} "
                f"| {weekly if weekly is not None else '未知'} | {'是' if person.get('ir_linked') else '否' if person.get('ir_linked') is False else '未知'} "
                f"| {person.get('followers_collected_at') or ''} |"
            )
    lines.append("")
    lines.append("## 接近门槛")
    lines.append("")
    if not near:
        lines.append("无。")
    else:
        lines.append("| 排名 | 公司 | 代码 | CEO | 账号 | 粉丝 | 周均 | 原因 |")
        lines.append("|---:|---|---|---|---|---:|---:|---|")
        for company, person in near:
            lines.append(
                f"| {company['rank']} | {company['company']} | {company.get('ticker') or '—'} | {person['ceo']} "
                f"| @{person['handle']} | {person.get('followers') if person.get('followers') is not None else '未知'} "
                f"| {person.get('weekly_avg') if person.get('weekly_avg') is not None else '未知'} | {person.get('qualify_detail') or ''} |"
            )
    lines.append("")
    lines.append("## 数字未知、不能判达标")
    lines.append("")
    if not unknown:
        lines.append("无。")
    else:
        for company, person in unknown:
            lines.append(f"- {company['rank']} {company['company']} / {person['ceo']} @{person['handle']}：{person.get('qualify_detail')} {person.get('timeline_note') or ''}")
    lines.append("")
    lines.append("## 已知的 CEO 校正")
    lines.append("")
    for company in companies:
        for person in company["people"]:
            if person.get("ceo_override_note"):
                lines.append(f"- **{company['company']}**：现任按 {person['ceo']} 计。{person['ceo_override_note']} 来源：{', '.join(person.get('ceo_override_sources') or [])}")
            if person.get("eligibility_note"):
                lines.append(f"- **{company['company']}**：{person['eligibility_note']}")
    lines.append("")
    lines.append("## 局限")
    lines.append("")
    for note in screen.get("notes") or []:
        lines.append(f"- {note}")
    lines.append("- 未在 Wikidata、维基百科外链或上述种子名单中出现、且主页姓名对不上的账号，记为「未找到」。这不是「确认没有账号」。")
    lines.append("- Fortune 公司页的 CEO 对大部分公司没有逐家用 8-K 复核。只改了有更新原文、且会影响「现任」的案例。")
    lines.append("- 参考账号 George Kurtz（CrowdStrike）按同一规则处理，不单独放宽。")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def needs_rescreen(person: dict) -> bool:
    if person.get("handle") not in (None, "", "none found"):
        return False
    notes = " ".join(person.get("notes") or [])
    if "429" in notes or "HTTP 0" in notes or "timed out" in notes.lower():
        return True
    rejected = person.get("rejected_handles") or []
    if any(r.get("source") == "seed" and "404" in (r.get("reason") or "") for r in rejected):
        return True
    if "wikipedia" not in (person.get("search_channels") or []) and rejected:
        return True
    return False


def side_account(handle: str, collected_at: str, cutoff_ts: int, closing: str) -> str:
    profile, err = fetch_profile(handle)
    if not profile:
        return f"@{handle} 未能读取公开主页（{err}）。"
    raw, incomplete, terr = fetch_timeline(handle, cutoff_ts)
    shaped = posts_from_timeline(raw, handle, None) if raw else []
    counts = {"original": 0, "quote": 0}
    for post in shaped:
        if post["kind"] in counts:
            counts[post["kind"]] += 1
    weekly = None if (not shaped and (incomplete or terr)) else weekly_average(counts["original"], counts["quote"], WINDOW_DAYS)
    followers = profile.get("followers")
    weekly_s = "未知" if weekly is None else f"{weekly:.2f}"
    return (
        f"@{handle}（{profile.get('name')}，简介「{profile.get('description')}」）"
        f"粉丝 {followers if isinstance(followers, int) else '未知'}，"
        f"近 90 天原创+引用周均 {weekly_s}。"
        f"采集 {collected_at}，来源 https://api.fxtwitter.com/2/profile/{handle} 。"
        f"{closing}"
    )


def main() -> None:
    if not FORTUNE_PARTIAL.exists():
        raise SystemExit(f"missing {FORTUNE_PARTIAL}")
    tasks = load_tasks()
    print(f"tasks {len(tasks)} companies {len({t['slug'] for t in tasks})}", flush=True)
    ckpt: dict = {}
    if CKPT.exists():
        ckpt = json.loads(CKPT.read_text(encoding="utf-8"))
    lock = threading.Lock()
    collected_at = ckpt.get("collected_at") or iso_sgt()
    ckpt["collected_at"] = collected_at
    cutoff_dt = datetime.fromisoformat(collected_at)
    cutoff_ts = int((cutoff_dt - timedelta(days=WINDOW_DAYS)).timestamp())
    if os.environ.get("CEOX_REPAIR") == "1":
        WIKI_LIMIT.interval = 1.25
        dropped = [key for key, person in list(ckpt.get("people", {}).items()) if needs_rescreen(person)]
        for key in dropped:
            del ckpt["people"][key]
        print(f"repair rescreen {len(dropped)}", flush=True)
    pending = [t for t in tasks if t["key"] not in ckpt.get("people", {})]
    ckpt.setdefault("people", {})
    print(f"pending {len(pending)} cached {len(ckpt['people'])}", flush=True)

    def work(task: dict) -> tuple[str, dict]:
        try:
            person = screen_person(task, cutoff_ts, collected_at)
        except Exception as exc:  # noqa: BLE001
            person = {
                "ceo": task["ceo"],
                "handle": "none found",
                "followers": None,
                "weekly_avg": None,
                "ir_linked": None,
                "search_completed": False,
                "notes": [f"{type(exc).__name__}: {exc}"],
                "qualify_detail": "检索过程出错，不能当成没找到",
            }
        return task["key"], person

    done = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(work, task) for task in pending]
        for fut in as_completed(futures):
            key, person = fut.result()
            with lock:
                ckpt["people"][key] = person
                done += 1
                if done % 20 == 0:
                    CKPT.write_text(json.dumps(ckpt), encoding="utf-8")
                    print(f"progress {done}/{len(pending)} {person.get('ceo')} {person.get('handle')} {person.get('followers')}", flush=True)
    CKPT.write_text(json.dumps(ckpt), encoding="utf-8")
    def timeline_needs_refill(person: dict) -> bool:
        handle = person.get("handle")
        if not handle or handle == "none found":
            return False
        if person.get("weekly_avg") is None and person.get("original_posts") is None:
            return True
        weekly = person.get("weekly_avg")
        return person.get("ir_linked") is True and isinstance(weekly, (int, float)) and weekly < 1

    for person in ckpt["people"].values():
        posts = person.get("posts") or []
        ir_posts = [p for p in posts if p.get("ir")]
        own = [p for p in ir_posts if p.get("kind") != "repost"]
        if ir_posts and not own and person.get("ir_linked"):
            person["ir_linked"] = False
            person["ir_evidence"] = None
            person["notes"] = (person.get("notes") or []) + ["仅转发命中 IR 关键词，不计入"]
        elif own and person.get("ir_linked"):
            sample = own[0]
            person["ir_evidence"] = f"{sample.get('url')} :: {(sample.get('text') or '')[:180]}"

    refill = [t for t in tasks if timeline_needs_refill(ckpt["people"].get(t["key"]) or {})]
    print(f"refill timelines {len(refill)}", flush=True)
    for task in refill:
        person = ckpt["people"][task["key"]]
        handle = person["handle"]
        raw, incomplete, err = fetch_timeline(handle, cutoff_ts)
        if err and not raw:
            person["timeline_note"] = err
            continue
        shaped = posts_from_timeline(raw, handle, task.get("ticker"))
        counts = {"original": 0, "quote": 0, "reply": 0, "repost": 0}
        for post in shaped:
            counts[post["kind"]] = counts.get(post["kind"], 0) + 1
        ir_linked = own_ir(shaped, incomplete)
        weekly = weekly_average(counts["original"], counts["quote"], WINDOW_DAYS)
        ir_posts = [p for p in shaped if p.get("ir") and p.get("kind") != "repost"]
        old_weekly = person.get("weekly_avg")
        keep_counts = (
            incomplete
            and person.get("posts_incomplete") is False
            and isinstance(old_weekly, (int, float))
            and isinstance(weekly, (int, float))
            and weekly + 0.05 < old_weekly
        )
        update = {
            "ir_linked": ir_linked,
            "posts_incomplete": False if keep_counts else incomplete,
            "timeline_note": err or None,
            "posts_collected_at": iso_sgt(),
            "posts": (ir_posts + [p for p in shaped if not p.get("ir") or p.get("kind") == "repost"])[:25],
        }
        if keep_counts:
            person["notes"] = (person.get("notes") or []) + ["重拉时间线不完整，周均沿用第一次完整计数"]
        else:
            update.update({
                "original_posts": counts["original"],
                "quote_posts": counts["quote"],
                "reply_posts": counts["reply"],
                "repost_posts": counts["repost"],
                "weekly_avg": None if weekly is None else round(weekly, 4),
            })
        person.update(update)
        if ir_linked and ir_posts:
            sample = ir_posts[0]
            person["ir_evidence"] = f"{sample.get('url')} :: {(sample.get('text') or '')[:180]}"
        else:
            person["ir_evidence"] = None
        print(f"refilled {handle} wk={person.get('weekly_avg')} ir={ir_linked}", flush=True)
    CKPT.write_text(json.dumps(ckpt), encoding="utf-8")
    side = [
        "Tim Cook 已不是 Apple CEO。" + side_account("tim_cook", collected_at, cutoff_ts, "该账号不是筛选日的现任 CEO，不进入达标表。"),
        "George Kurtz 是方法上的参照样本，也是 CrowdStrike 现任 CEO，按同一门槛计入下表。" + side_account("George_Kurtz", collected_at, cutoff_ts, "数字与达标表里的同一条记录一致。"),
        "多数公司的 CEO 姓名来自 Fortune 公司页，页内 Updated 日期存在 data/screen.json。2026-09 至 12 月的 Fortune Power Moves 里，生效日晚于 2026-12-10 的任命（General Mills 的 Dana McNabb 2027-01-01、HP 的 Emma Walmsley 2027-01-04、Halliburton 的 Jeffrey Slocum 2027-02-10 等）没有改写现任。Home Depot 的 Richard McPhail 于 2026-11-23 生效，Fortune 页已写他的名字。",
        "双 CEO 的公司（例如 Netflix、Comcast、Oracle、KKR）拆成两个人分别检索，公司级判定取更高的一档（达标 > 临界 > 未知 > 未达标）。",
        "X 官方 API 令牌没有放进仓库。这份初始快照来自 FxTwitter 公开接口。之后的每日更新走 X_BEARER_TOKEN 或外部推送的快照。",
    ]
    screen = assemble(tasks, ckpt["people"], collected_at, side)
    out = ROOT / "data" / "screen.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(screen, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    snap = snapshot_from_snapshot_safe(screen, collected_at)
    snap_path = ROOT / "data" / "snapshots" / f"{snap['as_of']}.json"
    snap_path.parent.mkdir(parents=True, exist_ok=True)
    snap_path.write_text(json.dumps(snap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    uni = universe_from_snapshot(snap, screen)
    (ROOT / "config" / "universe.json").write_text(json.dumps(uni, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    day = snap["as_of"]
    write_report(screen, ROOT / "reports" / f"screen_{day}.md")
    print(f"wrote screen companies={screen['company_count']} snapshot_accounts={len(snap['accounts'])}", flush=True)


def snapshot_from_snapshot_safe(screen: dict, collected_at: str) -> dict:
    try:
        return snapshot_from_screen(screen, collected_at)
    except Exception as exc:
        print("snapshot validation issue", exc, flush=True)
        raise


if __name__ == "__main__":
    main()
