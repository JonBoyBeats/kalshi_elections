"""Append-ready public posts. Set SORSA_API_KEY for metered Sorsa reads instead of TWITTERAPI_IO_KEY."""
import json, os, urllib.parse, urllib.request

API = "https://api.twitterapi.io/twitter/user/last_tweets"
PAGES = 15   # 20 tweets/page; caps the first backfill and any catch-up after downtime


def _slim(t):
    q, rt = t.get("quoted_tweet") or {}, t.get("retweeted_tweet") or {}
    return {"id": str(t["id"]), "created_at": t.get("createdAt"), "url": t.get("url"),
            "text": t.get("text", ""), "is_reply": t.get("isReply", False),
            "quoted": q.get("text"), "retweeted": rt.get("text"), "likes": t.get("likeCount")}


def _sorsa_page(user, cur, key):
    payload = {"username": user.lstrip("@"), "type": "posts", "with_replies": True}
    if cur:
        payload["next_cursor"] = cur
    req = urllib.request.Request("https://api.sorsa.io/v3/user-tweets",
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    req.add_unredirected_header("ApiKey", key)
    with urllib.request.urlopen(req, timeout=60) as response:
        data = json.load(response)
    if not isinstance(data, dict) or not isinstance(data.get("tweets"), list):
        raise ValueError("Unexpected Sorsa timeline format")
    page = []
    for t in data["tweets"]:
        tid = str(t["id"])
        if not tid.isdigit():
            raise ValueError("Invalid tweet ID")
        handle = (t.get("user") or {}).get("username") or user.lstrip("@")
        page.append({"id": tid, "created_at": t.get("created_at"),
                     "url": f"https://x.com/{handle}/status/{tid}",
                     "text": t.get("full_text") or "", "is_reply": bool(t.get("is_reply")),
                     "quoted": (t.get("quoted_status") or {}).get("full_text"),
                     "retweeted": (t.get("retweeted_status") or {}).get("full_text"),
                     "likes": t.get("likes_count")})
    return page, data.get("next_cursor")


def fetch_new(user, seen):
    """Newest-first pages until we hit a tweet we already have."""
    new, cur = [], ""
    key = os.environ.get("SORSA_API_KEY", "").strip()
    added, cursors = set(), set()
    for _ in range(PAGES):
        if key:
            page, cur = _sorsa_page(user, cur, key)
        else:
            qs = urllib.parse.urlencode({"userName": user, "includeReplies": "true", **({"cursor": cur} if cur else {})})
            req = urllib.request.Request(f"{API}?{qs}", headers={"X-API-Key": os.environ["TWITTERAPI_IO_KEY"]})
            d = json.load(urllib.request.urlopen(req, timeout=60))
            body = d.get("data") or d   # docs show tweets both nested under data and top level
            page = [_slim(t) for t in body.get("tweets", [])]
            cur = d.get("next_cursor") or body.get("next_cursor")
        reached_history = False
        for t in page:
            if t["id"] in seen:
                reached_history = True
            elif t["id"] not in added:
                new.append(t)
                added.add(t["id"])
        if reached_history or not page or not cur or cur in cursors:
            break
        cursors.add(cur)
    return new
