"""Trips for the story link picker ("Link to a trip"): a product feed in Google / Meta catalog format (RSS 2.0 with the
g: namespace), e.g. the trip feed of a WordPress site. The feed's address is a setting (Setup > Advanced >
SOCIAL_TRIP_FEED_URL), so nothing here knows about one site.

Studio's data rule: the feed is fetched once and kept (social_cache_trips.json in the SoMe data folder). It is fetched
again only when there is no copy, on the picker's own Refresh, or (in automatic mode only) after a day. Read-only: Studio
never writes to the site.

Per item: id, title, url, price and sale_price (amounts) with currency, image, destination (the last part of
g:product_type, e.g. "Liveaboard Diving > Truk Lagoon" -> "Truk Lagoon"), and, from a title like
"Truk Lagoon - 30 Dec 2026 | Pacific Master", the vessel and the departure date.
"""
import datetime as dt
import json
import re
import time
import urllib.request
import xml.etree.ElementTree as ET

from . import _social_store as store

DEFAULT_FEED = "https://masterliveaboards.com/feeds/meta-catalog.xml/"
CACHE = "social_cache_trips.json"
SOURCE = "social.trips"  # datapolicy: a SoMe source of its own (a SoMe or global Refresh also makes it stale)
TTL = 24 * 3600  # automatic mode only; manual mode keeps the copy until a Refresh
MAX_BYTES = 20 * 1024 * 1024
G = "{http://base.google.com/ns/1.0}"


def feed_url():
    try:
        import appconfig  # noqa: PLC0415 - not there in some tests / the VPS job
        url = (appconfig.get("SOCIAL_TRIP_FEED_URL") or "").strip()
    except Exception:  # noqa: BLE001
        url = ""
    return url or DEFAULT_FEED


def _amount(v):
    """'10400.00 USD' -> (10400.0, 'USD'); '' -> (None, '')."""
    m = re.match(r"\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([A-Za-z]{3})?", v or "")
    if not m:
        return None, ""
    return float(m.group(1).replace(",", "")), (m.group(2) or "").upper()


def _date(text):
    """The first '30 Dec 2026' in the text -> '2026-12-30', else ''."""
    m = re.search(r"\b(\d{1,2}) ([A-Z][a-z]{2})[a-z]* (\d{4})\b", text or "")
    if not m:
        return ""
    try:
        return dt.datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%d %b %Y").date().isoformat()
    except ValueError:
        return ""


def parse(data):
    """Feed bytes -> [trip dicts], in feed order. Refuses documents with a DTD or entities (no entity expansion)."""
    raw = data if isinstance(data, bytes) else data.encode()
    if b"<!DOCTYPE" in raw[:4096].upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("the trip feed has a DTD or entities: refused")
    root = ET.fromstring(raw)
    out = []
    for it in root.iter():
        if it.tag not in ("item", "{http://www.w3.org/2005/Atom}entry"):
            continue
        g = lambda k: (it.findtext(G + k) or it.findtext(k) or "").strip()  # noqa: E731
        url = g("link")
        if not url.startswith("https://"):
            continue
        title = g("title")
        price, cur = _amount(g("price"))
        sale, cur2 = _amount(g("sale_price"))
        pt = g("product_type")
        vessel = title.rsplit(" | ", 1)[1].strip() if " | " in title else ""
        out.append({"id": g("id") or url, "title": title, "url": url, "image": g("image_link"),
                    "price": price, "sale_price": sale if sale is not None and price is not None and sale < price else None,
                    "currency": cur or cur2, "destination": pt.split(">")[-1].strip() if pt else "",
                    "vessel": vessel, "date": _date(title) or _date(g("description")),
                    "available": g("availability") in ("", "in stock")})
    return out


def _dp():
    try:
        import datapolicy  # noqa: PLC0415
        return datapolicy
    except ImportError:
        return None


def _read_cache():
    try:
        return json.loads((store.data_dir() / CACHE).read_text())
    except (OSError, ValueError):
        return None


def fetch(url=None):
    """Read the feed now (the user's Refresh, or no copy yet) and keep it. -> the cache dict."""
    url = url or feed_url()
    if not url.startswith("https://"):
        raise ValueError("the trip feed address must start with https:// (Setup > Advanced)")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Marketing Studio trip picker)",
                                               "Accept": "application/rss+xml, application/xml, text/xml"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("the trip feed is larger than 20 MB")
    c = {"ts": time.time(), "url": url, "trips": parse(data)}
    (store.data_dir() / CACHE).write_text(json.dumps(c, ensure_ascii=False))
    dp = _dp()
    if dp:
        dp.mark(SOURCE)
    return c


def trips(refresh=False, fetcher=None):
    """The trips for the picker. Uses the kept copy; fetches only when there is none, it is stale under Studio's data
    policy, or refresh=True (the picker's Refresh). fetcher: tests pass a fake. -> {trips, fetched_at, url, error}."""
    url = feed_url()
    c = _read_cache()
    dp = _dp()
    if c and c.get("url") != url:
        c = None  # the setting changed: the old copy is another feed
    age = time.time() - c["ts"] if c else None
    fresh = c is not None and (dp.fresh(SOURCE, age, TTL, c["ts"]) if dp else True)
    err = ""
    if refresh or not fresh:
        if refresh and dp:
            dp.invalidate(SOURCE)
        try:
            c = (fetcher or fetch)(url)
        except Exception as ex:  # noqa: BLE001 - keep showing the old copy, say why it was not refreshed
            err = f"could not read the trip feed: {str(ex)[:200]}"
    c = c or {"ts": None, "url": url, "trips": []}
    at = dt.datetime.fromtimestamp(c["ts"], dt.timezone.utc).astimezone().isoformat(timespec="seconds") if c.get("ts") else None
    return {"trips": c.get("trips") or [], "fetched_at": at, "url": url, "error": err}
