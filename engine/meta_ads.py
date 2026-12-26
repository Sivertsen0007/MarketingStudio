"""Ads Studio <-> Meta (Facebook + Instagram) Marketing API. The Meta side of Studio: no Editor in between,
so Studio reads Meta straight from the API (cached), keeps its own draft, previews with Meta's validate_only
and pushes live only when the user presses Push live and confirms.

Safety built in:
- new campaigns, ad sets and ads are always created PAUSED; nothing that existed before a push is ever deleted or
  archived. Only objects Studio created in a push are set to DELETED, and only when that push is rolled back or undone
- anything that can raise spend (activate, budget up, wider targeting) is flagged and needs an extra tick
- live values are read right before the push and stored, so every push can be undone
- Meta has no all-or-nothing batch: changes go one at a time and a failure rolls back the ones already done
- ad copy can't be edited in place on Meta: a new creative is made and the ad is pointed at it; undo points
  it back. The ad goes through Meta review again.

Token: META_ACCESS_TOKEN (system user, ads_management) and META_AD_ACCOUNT_ID from Setup (appconfig: Keychain / config.json).
"""
import base64, collections, datetime as dt, hashlib, html, json, re, sys, threading, time, urllib.error, urllib.parse, urllib.request, uuid
from pathlib import Path

import core
import datapolicy
import geo_countries  # country list + location rules (also served to the UI picker)
import meta_audiences  # [audiences] Audiences view + meta_audience change type
import meta_leadforms  # [leadforms] new lead forms + lead form ads (meta_leadform, meta_new_ad lead_form_id)
import progress

import appconfig  # noqa: E402  (keys + vendor_hub on sys.path)
import meta_api  # noqa: E402  (shared Meta connection: one GRAPH_VERSION for Studio, dashboard and scripts)

API = meta_api.API
KEY = "meta"
CACHE_MAX_AGE = 15 * 60
STATUS = {"active": "ACTIVE", "paused": "PAUSED"}
# Call to action buttons for website link ads (Meta's call_to_action type enum, the ones that take a website link).
# Served to the UI with state()["meta_config"]["ctas"] (value + label), so the dialog and the engine use one list.
CTA_LABELS = {"LEARN_MORE": "Learn more", "BOOK_NOW": "Book now", "BOOK_TRAVEL": "Book travel", "SHOP_NOW": "Shop now",
              "ORDER_NOW": "Order now", "BUY_NOW": "Buy now", "BUY_TICKETS": "Buy tickets", "GET_OFFER": "Get offer",
              "GET_QUOTE": "Get quote", "GET_PROMOTIONS": "Get promotions", "SEE_DETAILS": "See details", "SEE_MORE": "See more",
              "SEE_MENU": "See menu", "SIGN_UP": "Sign up", "SUBSCRIBE": "Subscribe", "APPLY_NOW": "Apply now",
              "CONTACT_US": "Contact us", "INQUIRE_NOW": "Enquire now", "REQUEST_TIME": "Request time", "DOWNLOAD": "Download",
              "WATCH_MORE": "Watch more", "LISTEN_NOW": "Listen now", "DONATE_NOW": "Donate now", "GET_DIRECTIONS": "Get directions",
              "NO_BUTTON": "No button"}
CTAS = list(CTA_LABELS)
AGE_LO, AGE_HI = 18, 65
ADV_AGE_MIN_MAX = 25  # Advantage+ audience: the age_min control can be at most 25 and the age_max control must be 65
NAME_WARN = 255  # names longer than this: a warning (Meta's exact limit is not confirmed by a validate_only check yet)
# Copy lengths Meta shows before it cuts the text ("... See more"). Warnings, never blocks.
COPY_LIMITS = {"primary_text": 125, "headline": 40, "description": 30, "card name": 40, "card description": 20,
               "bodies": 125, "titles": 40, "descriptions": 30}
_cache_lock = threading.Lock()


TOKEN = meta_api.TOKEN
DEFAULT_ACT = appconfig.get("META_AD_ACCOUNT_ID")
PAGE_ID = appconfig.get("META_PAGE_ID")


def _refresh():
    global TOKEN, DEFAULT_ACT, PAGE_ID
    meta_api._refresh()
    TOKEN, DEFAULT_ACT, PAGE_ID = meta_api.TOKEN, appconfig.get("META_AD_ACCOUNT_ID"), appconfig.get("META_PAGE_ID")


appconfig.on_change(_refresh)
SETTINGS = core.STUDIO_DIR / "settings.json"
_cur = threading.local()  # the Meta ad account this request/thread works on (set by use())


def settings():
    try:
        s = json.loads(SETTINGS.read_text())
    except (OSError, ValueError):
        s = {}
    s.setdefault("meta_accounts", [{"act": DEFAULT_ACT, "name": "Meta (Facebook + Instagram)"}] if DEFAULT_ACT else [])
    s.setdefault("views", [])
    return s


def save_settings(s):
    core.STUDIO_DIR.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=1, ensure_ascii=False))
    tmp.replace(SETTINGS)


def key_for(act_id):
    """UI/MCP key of an ad account. The .env account keeps the old key "meta" so drafts and logs carry over."""
    return KEY if act_id == DEFAULT_ACT else f"meta_{act_id.replace('act_', '')}"


def use(key):
    """Point this thread at the ad account behind a UI key ("meta" or "meta_<id>")."""
    key = key or KEY
    for a in settings()["meta_accounts"]:
        if key_for(a["act"]) == key:
            _cur.act = a["act"]
            return a["act"]
    raise ValueError(f"unknown Meta ad account {key!r}: add it in Studio Settings")


def act():
    return getattr(_cur, "act", None) or DEFAULT_ACT


def acct():
    """Draft / log file key of the current ad account."""
    return f"meta_{act().replace('act_', '')}"


def is_meta(acct_key):
    return str(acct_key or "").startswith("meta")


def accounts():
    if not TOKEN:
        return []
    out = []
    for a in settings()["meta_accounts"]:
        c = core.STUDIO_DIR / f"meta_cache_meta_{a['act'].replace('act_', '')}.json"
        try:
            fetched = json.loads(c.read_text()).get("fetched_at") if c.exists() else None
        except ValueError:
            fetched = None
        out.append({"id": f"meta_{a['act'].replace('act_', '')}", "key": key_for(a["act"]), "act": a["act"], "name": a["name"],
                    "channel": "meta", "last_download": fetched})
    return out


# ---------- API ----------
# The connection itself (version, token, retries, usage headers) lives in shared/dashboard/connectors/meta_api.py.
# These names stay here because other Studio files use meta_ads.get/post/get_all/MetaError.

MetaError = meta_api.MetaError


# Every call waits for a turn on the ad account's rate limiter (meta_api.pace: token bucket that slows down as
# Meta's usage headers climb), so calls run side by side (WORKERS) never outrun what Meta allows.

def get(path, **params):
    meta_api.pace(act())
    return meta_api.get(path, **params)


def post(path, params, validate=False, retry_rate=True):
    """POST with one patient retry when Meta rate-limits (a refused call changed nothing)."""
    meta_api.pace(act())
    return meta_api.post(path, params, validate=validate, retry_rate=retry_rate)


def get_all(path, **params):
    meta_api.pace(act())
    return meta_api.get_all(path, **params)


def delete(path):
    """DELETE one object (used only for audiences: undo of one Studio made, or a delete the user pushed)."""
    meta_api.pace(act())
    return meta_api.call("DELETE", path)


# ---------- reading (cached) ----------

F_CAMP = ("id,name,status,effective_status,objective,daily_budget,lifetime_budget,bid_strategy,start_time,stop_time,updated_time,"
          "special_ad_categories")
F_ADSET = ("id,name,campaign_id,status,effective_status,daily_budget,lifetime_budget,optimization_goal,bid_strategy,bid_amount,"
           "start_time,end_time,targeting,updated_time")
F_AD = ("id,name,adset_id,campaign_id,status,effective_status,updated_time,"
        "creative{id,name,object_type,object_story_spec,asset_feed_spec,object_story_id,thumbnail_url,image_url,url_tags,degrees_of_freedom_spec,"
        "body,title,link_url,call_to_action_type,effective_object_story_id}")
# effective_status filters for the list reads: everything except DELETED and ARCHIVED (Meta's own values per object),
# so a long-running account's archive isn't paged through on every Refresh.
LIVE_CAMP = ["ACTIVE", "PAUSED", "IN_PROCESS", "WITH_ISSUES"]
LIVE_ADSET = LIVE_CAMP + ["CAMPAIGN_PAUSED"]
LIVE_AD = LIVE_ADSET + ["ADSET_PAUSED", "PENDING_REVIEW", "DISAPPROVED", "PREAPPROVED", "PENDING_BILLING_INFO"]
F_AUD = ("id,name,subtype,approximate_count_lower_bound,approximate_count_upper_bound,time_updated,operation_status,"
         "description,retention_days,lookalike_spec,data_source")  # [audiences] rule is read per audience (too big for the list)
F_INS = "spend,impressions,reach,frequency,clicks,ctr,cpc,cpm,actions,conversions"
# Custom pixel events Meta reports under "conversions" (offsite_conversion.fb_pixel_custom.<Event>): our column key -> event name.
# SelectCabin is the website's cabin-selection event (one of ML's main conversions; it is a pixel event, not a saved custom conversion).
CUSTOM_EVENTS = {"select_cabin": "SelectCabin"}
RESULT_ACTIONS = ("offsite_conversion.fb_pixel_purchase", "offsite_conversion.fb_pixel_custom", "lead", "onsite_conversion.lead_grouped")


def _cache_file():
    core.STUDIO_DIR.mkdir(parents=True, exist_ok=True)
    return core.STUDIO_DIR / f"meta_cache_{acct()}.json"


def refresh():
    """Pull the whole account (5-8 paged calls) and cache it."""
    data = {"account": get(act(), fields="name,currency,timezone_name,account_status,min_daily_budget"),
            "campaigns": get_all(f"{act()}/campaigns", fields=F_CAMP, effective_status=LIVE_CAMP),
            "adsets": get_all(f"{act()}/adsets", fields=F_ADSET, effective_status=LIVE_ADSET),
            "ads": get_all(f"{act()}/ads", fields=F_AD, effective_status=LIVE_AD, limit=100),  # 500 with full creatives (carousels) is refused as too much data
            "audiences": get_all(f"{act()}/customaudiences", fields=F_AUD, limit=100),  # [audiences] Meta refuses big pages with these fields
            "insights": {}}
    for level in ("campaign", "adset", "ad"):
        rows = get_all(f"{act()}/insights", level=level, date_preset="last_7d", fields=f"{level}_id," + F_INS)
        data["insights"][level] = {r[f"{level}_id"]: r for r in rows}
    data["fetched_at"] = dt.datetime.now().isoformat(timespec="minutes")
    data["_at"] = time.time()
    f = _cache_file()
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False))
    tmp.replace(f)
    datapolicy.mark(_src())
    return data


def _src():
    """datapolicy source key of the current ad account."""
    return f"meta:{acct()}"


def refresh_account():
    """The Refresh menu, and after Push live / Undo: pull this ad account again and drop its insights and lead form
    copies made before now (each date range is fetched again, once, when next viewed). Read-only."""
    forget_links()  # landing pages are read again at the next check too
    t0 = time.time()
    _bg.add(act())
    try:
        with _cache_lock:
            data = refresh()
    finally:
        _bg.discard(act())
    for k in [k for k in _ins_mem if k[0] == acct()]:
        _ins_mem.pop(k, None)
    _lf_mem.clear()
    datapolicy.invalidate(_src(), at=t0)
    return data


def _filled(d):
    try:
        return d.get("_at") or dt.datetime.fromisoformat(d["fetched_at"]).timestamp()
    except (KeyError, TypeError, ValueError):
        return 0


_bg = set()  # ad accounts with a background refresh running


def _bg_refresh(act_id):
    _cur.act = act_id
    try:
        with _cache_lock:
            refresh()
    except Exception:  # noqa: BLE001 - the next load tries again
        pass
    finally:
        _bg.discard(act_id)


def _cached_copy(max_age):
    """(data, usable) from the cache file; (None, False) when there is none."""
    f = _cache_file()
    if not f.exists():
        return None, False
    try:
        d = json.loads(f.read_text())
    except ValueError:
        return None, False
    age = (dt.datetime.now() - dt.datetime.fromisoformat(d["fetched_at"])).total_seconds()
    return d, max_age is None or datapolicy.fresh(_src(), age, max_age, _filled(d))


def cached_account():
    """The ad account (currency, min_daily_budget, ...) from the cache file, without any network call; {} when unknown."""
    try:
        d, _ok = _cached_copy(None)
    except Exception:  # noqa: BLE001 - only used for formatting
        d = None
    return (d or {}).get("account") or {}


def load(max_age=CACHE_MAX_AGE, wait=False):
    """Cached account data. datapolicy decides when it is stale: in manual mode (the default) never, until the user
    refreshes. In auto mode a stale cache is served at once and refreshed in the background (a full pull takes ~20s).
    max_age=0 always pulls now."""
    d, ok = _cached_copy(max_age)
    if ok:
        return d
    if d is not None and not wait and datapolicy.background_ok() and _filled(d) >= datapolicy.refreshed_at(_src()):
        if act() not in _bg:
            _bg.add(act())
            threading.Thread(target=_bg_refresh, args=(act(),), daemon=True).start()
        return d
    with _cache_lock:
        if max_age != 0:  # another request may have pulled it while this one waited for the lock
            d, ok = _cached_copy(max_age)
            if ok:
                return d
        return refresh()


def refreshing():
    return act() in _bg


# Meta keeps money in the currency's smallest unit. These currencies have no minor unit on Meta (offset 1): an amount
# of 500 JPY is sent as 500, not 50000. Every other currency has offset 100.
OFFSET_1 = ("CLP", "COP", "CRC", "HUF", "ISK", "IDR", "JPY", "KRW", "PYG", "TWD", "VND")
MIN_BUDGET_FALLBACK = 1.0  # when the account's min_daily_budget is not known (older cache)


def _currency(d):
    return str(((d or {}).get("account") or {}).get("currency") or "").upper()


def _cur_factor(d):
    """Minor units per unit of the ad account's currency (100, or 1 for offset-1 currencies such as JPY and KRW)."""
    return 1 if _currency(d) in OFFSET_1 else 100


def _minor(v, d):
    """An amount in the account currency (40.5) -> what Meta takes (4050, or 41 in JPY)."""
    return int(round(float(v) * _cur_factor(d)))


def _min_budget(d):
    """The smallest daily budget the ad account takes, in its currency (Meta's min_daily_budget), else 1.00."""
    m = ((d or {}).get("account") or {}).get("min_daily_budget")
    try:
        return round(int(m) / _cur_factor(d), 2) if m not in (None, "", "0", 0) else MIN_BUDGET_FALLBACK
    except (TypeError, ValueError):
        return MIN_BUDGET_FALLBACK


def _amount(v, d):
    """Account-currency amount as text: 2 decimals, none for offset-1 currencies."""
    return f"{float(v):.0f}" if _cur_factor(d) == 1 else f"{float(v):.2f}"


def _has_budget(v):
    """Meta answers an unset budget with "0" (a string): that is no budget."""
    return v not in (None, "", "0", 0)


def _money(v, d):
    return round(int(v) / _cur_factor(d), 2) if _has_budget(v) else None


EXTRA = ("select_cabin", "cost_per_select_cabin", "purchases", "cost_per_purchase", "leads", "cost_per_lead")
INS_KEYS = ("spend_7d", "impr_7d", "reach_7d", "frequency_7d", "clicks_7d", "ctr_7d", "cpc_7d", "cpm_7d", "results_7d", "cost_per_result_7d") + EXTRA


INS_GENERIC = ("spend", "impressions", "reach", "frequency", "clicks", "ctr", "cpc", "cpm", "results", "cost_per_result") + EXTRA


def _ins_vals(r):
    """One insights row -> {spend, impressions, reach, frequency, clicks, ctr, cpc, cpm, results, cost_per_result}."""
    if not r:
        return dict.fromkeys(INS_GENERIC)
    results = sum(float(a["value"]) for a in r.get("actions", []) if a["action_type"] in RESULT_ACTIONS)
    spend = round(float(r.get("spend", 0)), 2)
    f = lambda k, n=2: round(float(r[k]), n) if r.get(k) not in (None, "") else None  # noqa: E731
    return {"spend": spend, "impressions": int(r.get("impressions", 0)), "reach": int(r["reach"]) if r.get("reach") else None,
            "frequency": f("frequency"), "clicks": int(r.get("clicks", 0)), "ctr": f("ctr"), "cpc": f("cpc"), "cpm": f("cpm"),
            "results": round(results) if results else None, "cost_per_result": round(spend / results, 2) if results else None,
            **_conv_vals(r, spend)}


def _conv_vals(r, spend):
    """Select Cabin (custom pixel event), purchases and leads, each with a cost per."""
    conv = {a["action_type"]: float(a["value"]) for a in r.get("conversions") or []}
    act_ = {a["action_type"]: float(a["value"]) for a in r.get("actions") or []}
    n = {k: conv.get(f"offsite_conversion.fb_pixel_custom.{ev}") for k, ev in CUSTOM_EVENTS.items()}
    n["purchases"] = act_.get("offsite_conversion.fb_pixel_purchase")
    n["leads"] = act_.get("lead")
    out = {}
    for k, v in n.items():
        out[k] = round(v) if v else None
        out["cost_per_" + k[:-1] if k in ("purchases", "leads") else "cost_per_" + k] = round(spend / v, 2) if v else None
    return out


def _ins(d, level, oid):
    v = _ins_vals(d["insights"].get(level, {}).get(oid))
    return dict(zip(INS_KEYS, (v[k] for k in INS_GENERIC)))


WINDOWS = {7: "last_7d", 14: "last_14d", 30: "last_30d", 90: "last_90d"}
_ins_mem = {}  # (acct, level, window key) -> (fetched epoch, data); also kept on disk


def _window(window=None, since=None, until=None):
    """-> (cache key, Meta params, label). window: 7, 14, 30, 90 (or "7d" etc.), or since/until YYYY-MM-DD."""
    if since or until:
        try:
            a, b = dt.date.fromisoformat(str(since)), dt.date.fromisoformat(str(until or dt.date.today()))
        except ValueError:
            raise ValueError("since and until must be YYYY-MM-DD") from None
        if a > b:
            raise ValueError("since must be on or before until")
        if b > dt.date.today():
            raise ValueError("until can't be in the future")
        if a < dt.date.today() - dt.timedelta(days=37 * 30):
            raise ValueError("Meta keeps insights for about 37 months")
        return f"{a}_{b}", {"time_range": {"since": str(a), "until": str(b)}}, f"{a:%d %b %Y} to {b:%d %b %Y}"
    w = int(str(window or 7).lower().rstrip("d"))
    if w not in WINDOWS:
        raise ValueError(f"window must be one of {', '.join(map(str, WINDOWS))} days, or since/until")
    return f"{w}d", {"date_preset": WINDOWS[w]}, f"last {w} days"


def insights_cached(level, window=7, since=None, until=None):
    """Is this window's insights already cached (so showing it pulls nothing)?"""
    key, _, _ = _window(window, since, until)
    hit = _ins_mem.get((acct(), level, key))
    if hit and datapolicy.fresh(_src(), time.time() - hit[0], CACHE_MAX_AGE, hit[0]):
        return True
    try:
        disk = json.loads((core.STUDIO_DIR / f"meta_ins_{acct()}_{level}_{key}.json").read_text())
        return datapolicy.fresh(_src(), time.time() - disk["at"], CACHE_MAX_AGE, disk["at"])
    except (OSError, ValueError, KeyError):
        return False


def insights(level, window=7, since=None, until=None):
    """{id: {spend, impressions, reach, frequency, clicks, ctr, cpc, cpm, results, cost_per_result}} for campaigns, ad sets
    or ads over a window. Cached per account + window (datapolicy: until a refresh in manual mode, 15 minutes in auto). Read-only."""
    if level not in LEVELS:
        raise ValueError("level must be campaign, adset or ad")
    key, params, _ = _window(window, since, until)
    mk = (acct(), level, key)
    hit = _ins_mem.get(mk)
    if hit and datapolicy.fresh(_src(), time.time() - hit[0], CACHE_MAX_AGE, hit[0]):
        return hit[1]
    f = core.STUDIO_DIR / f"meta_ins_{acct()}_{level}_{key}.json"
    try:
        disk = json.loads(f.read_text())
        if datapolicy.fresh(_src(), time.time() - disk["at"], CACHE_MAX_AGE, disk["at"]):
            _ins_mem[mk] = (disk["at"], disk["data"])
            return disk["data"]
    except (OSError, ValueError, KeyError):
        pass
    got = get_all(f"{act()}/insights", level=level, fields=f"{level}_id," + F_INS, **params)
    data = {r[f"{level}_id"]: _ins_vals(r) for r in got}
    now = time.time()
    _ins_mem[mk] = (now, data)
    core.STUDIO_DIR.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"at": now, "data": data}))
    tmp.replace(f)
    return data


def _st(s):
    return (s or "").replace("_", " ").title()


def creative_text(cr):
    """Primary text, headline, description, link, CTA and format of a creative, plus whether Studio can edit it."""
    cr = cr or {}
    oss, feed = cr.get("object_story_spec") or {}, cr.get("asset_feed_spec")
    ld, vd = oss.get("link_data") or {}, oss.get("video_data") or {}
    cta = ld.get("call_to_action") or vd.get("call_to_action") or {}
    out = {"primary_text": ld.get("message") or vd.get("message") or "", "headline": ld.get("name") or vd.get("title") or "",
           "description": ld.get("description") or vd.get("link_description") or "",
           "link": ld.get("link") or (cta.get("value") or {}).get("link") or "", "cta": cta.get("type") or "",
           "format": "Video" if vd else "Carousel" if ld.get("child_attachments") else "Image" if ld else (cr.get("object_type") or "").title(),
           "editable": bool(ld or vd) and not feed and not cr.get("object_story_id") and not ld.get("child_attachments"),
           "why_not": ""}
    for k, src in (("primary_text", "body"), ("headline", "title"), ("link", "link_url"), ("cta", "call_to_action_type")):
        out[k] = out[k] or cr.get(src) or ""
    # edit_type: the draft change type that edits this ad's copy ("" = none). "editable" stays the meta_copy flag.
    out["edit_type"] = "meta_copy" if out["editable"] else ""
    if feed:
        out["why_not"] = "Flexible / Advantage+ creative with several texts: edit the text lists (meta_feed_copy)"
        out["primary_text"] = out["primary_text"] or ((feed.get("bodies") or [{}])[0].get("text") or "")
        out["headline"] = out["headline"] or ((feed.get("titles") or [{}])[0].get("text") or "")
        out["link"] = out["link"] or ((feed.get("link_urls") or [{}])[0].get("website_url") or "")
        out.update(_feed_lists(feed))
        if cr.get("object_story_id") or not oss:
            out["why_not"] = "Flexible / Advantage+ creative made from a page post: edit in Ads Manager"
        elif feed.get("asset_customization_rules"):
            out["why_not"] = "Advantage+ creative with per-placement rules: edit in Ads Manager"
        else:
            out["edit_type"] = "meta_feed_copy"
    elif cr.get("object_story_id"):
        out["why_not"] = "Uses an existing page post: edit the post itself"
    elif ld.get("child_attachments"):
        out["cards"] = _cards(ld)
        out["why_not"] = f"Carousel ({len(ld['child_attachments'])} cards): edit the cards (meta_carousel_copy)"
        out["edit_type"] = "meta_carousel_copy"
    elif not (ld or vd):
        out["why_not"] = "Made from an existing Facebook or Instagram post: edit the post itself" if cr.get("effective_object_story_id") \
            else "This creative type can't be edited from Studio"
    return out


def _cards(ld):
    return [{"index": i, "link": ch.get("link", ""), "name": ch.get("name", ""), "description": ch.get("description", ""),
             "picture": ch.get("picture", ""), "image_hash": ch.get("image_hash", ""), "video_id": ch.get("video_id", ""),
             "cta": (ch.get("call_to_action") or {}).get("type", "")}
            for i, ch in enumerate(ld.get("child_attachments") or [])]


def _feed_lists(feed):
    return {"bodies": [b.get("text", "") for b in feed.get("bodies") or []],
            "titles": [b.get("text", "") for b in feed.get("titles") or []],
            "descriptions": [b.get("text", "") for b in feed.get("descriptions") or []],
            "link_urls": [b.get("website_url", "") for b in feed.get("link_urls") or []]}


PLACEMENT_KEYS = ("publisher_platforms", "facebook_positions", "instagram_positions", "audience_network_positions",
                  "messenger_positions", "threads_positions")
PLATFORMS = ("facebook", "instagram", "audience_network", "messenger", "threads")
FB_POS = ("feed", "right_hand_column", "marketplace", "video_feeds", "story", "search", "instream_video", "facebook_reels",
          "facebook_reels_overlay", "profile_feed", "notification", "biz_disco_feed")
IG_POS = ("stream", "story", "explore", "explore_home", "reels", "profile_feed", "ig_search", "profile_reels")


def _placements(t):
    t = t or {}
    if not t.get("publisher_platforms"):
        return "Advantage+ (automatic)"
    bits = []
    for p in t["publisher_platforms"]:
        pos = t.get(f"{p}_positions")
        bits.append(f"{p}: {', '.join(pos)}" if pos else f"{p}: all")
    return "; ".join(bits)


def _sets_ctry(c):
    """True when a meta_targeting change replaces the country list. An empty list changes nothing, unless it comes with
    "countries_clear": true (no countries: only the ad set's regions / cities stay)."""
    v = c.get("countries")
    if c.get("type") == "meta_targeting" and c.get("countries_clear") is True:
        return True
    return bool(v) if isinstance(v, (list, str)) else False


def _norm_ctry(c):
    """Country fields as the engine uses them, wherever the change came from (add, a synced draft, the plan)."""
    c = dict(c)
    if c.get("type") == "meta_new_adset":
        c["countries"] = geo_countries.clean(c.get("countries"))
    elif c.get("type") == "meta_targeting":
        if c.get("countries") is not None:
            c["countries"] = geo_countries.clean(c["countries"])
        if c.get("countries_clear") is True and not c.get("countries"):
            c["countries"] = []
    return c


def _geo_view(t):
    """Location targeting for the UI picker: countries, plus the regions / cities / ... it shows read-only."""
    geo, excl = t.get("geo_locations") or {}, t.get("excluded_geo_locations") or {}
    return {"countries": geo_countries.clean(geo.get("countries")), "country_groups": list(geo.get("country_groups") or []),
            "places": [{"kind": w, "name": n, "country": cc} for w, n, cc in geo_countries.sub_places(geo)],
            "excluded_countries": geo_countries.clean(excl.get("countries")),
            "excluded_places": [{"kind": w, "name": n, "country": cc} for w, n, cc in geo_countries.sub_places(excl)],
            "raw": {k: geo[k] for k in geo_countries.LOCATION_KEYS if geo.get(k)}}


def _targeting(t):
    t = t or {}
    geo = t.get("geo_locations") or {}
    adv = bool((t.get("targeting_automation") or {}).get("advantage_audience"))
    age = (f"{t['age_range'][0]}-{t['age_range'][1]} (suggestion)" if adv and isinstance(t.get("age_range"), list) and len(t["age_range"]) == 2
           else f"{t.get('age_min', '')}-{t.get('age_max', '')}")
    ctry = ", ".join(geo_countries.clean(geo.get("countries")))
    if not ctry and (geo.get("country_groups") or geo_countries.sub_places(geo)):
        ctry = f"None ({geo_countries.summary(geo)})"
    return {"countries": ctry, "locations": geo_countries.summary(geo),
            "geo": _geo_view(t), "age": age,
            "audiences": ", ".join(a.get("name", a.get("id", "")) for a in t.get("custom_audiences", [])),
            "excluded": ", ".join(a.get("name", a.get("id", "")) for a in t.get("excluded_custom_audiences", [])),
            "advantage_audience": bool((t.get("targeting_automation") or {}).get("advantage_audience")),
            # Advantage+ audience: "age" is the suggestion, "age_control" the hard limits (age_min / age_max)
            "age_control": f"{t.get('age_min', AGE_LO)}-{t.get('age_max', AGE_HI)}" if adv else "",
            "placements": _placements(t), "advantage_placements": not t.get("publisher_platforms")}


def rows(d, kind):
    camps = {c["id"]: c for c in d["campaigns"]}
    sets = {s["id"]: s for s in d["adsets"]}
    if kind == "campaigns":
        n_sets, n_ads = {}, {}
        for s in d["adsets"]:
            n_sets[s["campaign_id"]] = n_sets.get(s["campaign_id"], 0) + 1
        for a in d["ads"]:
            n_ads[a["campaign_id"]] = n_ads.get(a["campaign_id"], 0) + 1
        return [{"id": c["id"], "campaign_id": c["id"], "ad_group_id": None, "campaign": c["name"], "status": _st(c["status"]),
                 "delivery": _st(c["effective_status"]), "objective": _st(c.get("objective", "").replace("OUTCOME_", "")),
                 "budget": _money(c.get("daily_budget"), d), "lifetime_budget": _money(c.get("lifetime_budget"), d),
                 "budget_level": ("Campaign (CBO, lifetime)" if _has_budget(c.get("lifetime_budget")) else "Campaign (CBO)")
                 if _has_budget(c.get("daily_budget")) or _has_budget(c.get("lifetime_budget")) else "Ad sets",
                 "budget_type": "lifetime" if _has_budget(c.get("lifetime_budget")) else "daily" if _has_budget(c.get("daily_budget")) else None,
                 "bidding": _st(c.get("bid_strategy", "")), "ad_sets": n_sets.get(c["id"], 0), "ads": n_ads.get(c["id"], 0),
                 "updated": (c.get("updated_time") or "")[:10], **_ins(d, "campaign", c["id"])} for c in d["campaigns"]]
    if kind == "adsets":
        out = []
        for s in d["adsets"]:
            c = camps.get(s["campaign_id"], {})
            cbo = _has_budget(c.get("daily_budget")) or _has_budget(c.get("lifetime_budget"))
            out.append({"id": s["id"], "campaign_id": s["campaign_id"], "ad_group_id": s["id"], "campaign": c.get("name", "?"),
                        "ad_set": s["name"], "status": _st(s["status"]), "delivery": _st(s["effective_status"]),
                        "budget": None if cbo else _money(s.get("daily_budget"), d), "lifetime_budget": _money(s.get("lifetime_budget"), d),
                        "budget_type": None if cbo else "lifetime" if _has_budget(s.get("lifetime_budget")) else "daily",
                        "cbo": cbo, "optimisation": _st(s.get("optimization_goal", "")), "end": (s.get("end_time") or "")[:10],
                        "start": (s.get("start_time") or "")[:10],
                        **_targeting(s.get("targeting")), "updated": (s.get("updated_time") or "")[:10], **_ins(d, "adset", s["id"])})
        return out
    if kind == "ads":
        out = []
        for a in d["ads"]:
            s = sets.get(a["adset_id"], {})
            ct = creative_text(a.get("creative"))
            out.append({"id": a["id"], "campaign_id": a["campaign_id"], "ad_group_id": a["adset_id"],
                        "campaign": camps.get(a["campaign_id"], {}).get("name", "?"), "ad_set": s.get("name", "?"), "ad": a["name"],
                        "status": _st(a["status"]), "delivery": _st(a["effective_status"]), **ct,
                        "creative_id": (a.get("creative") or {}).get("id"), "thumbnail": (a.get("creative") or {}).get("thumbnail_url", ""),
                        "image": (a.get("creative") or {}).get("image_url") or (a.get("creative") or {}).get("thumbnail_url", ""),
                        "updated": (a.get("updated_time") or "")[:10], **_ins(d, "ad", a["id"])})
        return out
    if kind == "audiences":  # [audiences] honest sizes, retention, where used (meta_audiences.py)
        used = meta_audiences.users(d)
        return [{"id": a["id"], "campaign_id": None, "ad_group_id": None, "audience": a["name"],
                 "type": meta_audiences.SUBTYPE.get(a.get("subtype", ""), _st(a.get("subtype", ""))), "size": meta_audiences.size_text(a),
                 "retention": f"{a['retention_days']} days" if a.get("retention_days") else "",
                 "used_by": "; ".join(used.get(str(a["id"]), [])),
                 "status": (a.get("operation_status") or {}).get("description", ""),
                 "updated": dt.datetime.fromtimestamp(a["time_updated"]).strftime("%Y-%m-%d") if a.get("time_updated") else "",
                 "note": meta_audiences.NO_CUSTOMER_DATA if a.get("subtype") == "CUSTOM" else GDPR_NOTE}
                for a in d["audiences"]]
    if kind == "leadforms":
        return [{"id": f["id"], "campaign_id": None, "ad_group_id": None, "lead_form": f.get("name", ""), "status": _st(f.get("status", "")),
                 "leads": f.get("leads_count"), "created": (f.get("created_time") or "")[:10], "note": GDPR_NOTE}
                for f in lead_forms()]
    raise ValueError(f"unknown Meta kind {kind!r}; one of {', '.join(GRIDS)}")


GRIDS = ("campaigns", "adsets", "ads", "audiences", "leadforms")
GONE = ("Archived", "Deleted")
GDPR_NOTE = "Personal data: UK GDPR check needed before any upload/download. Studio reads names and counts only."
_lf_mem = {}


def _page_for_account(d=None):
    """The Facebook Page behind the current ad account: META_PAGE_ID for the .env account, else the page most ads use."""
    if act() == DEFAULT_ACT and PAGE_ID:
        return PAGE_ID
    pages = collections.Counter(((a.get("creative") or {}).get("object_story_spec") or {}).get("page_id")
                                for a in (d or load())["ads"])
    pages.pop(None, None)
    return pages.most_common(1)[0][0] if pages else PAGE_ID


def lead_forms():
    """Lead forms on the account's Page: id, name, status, leads count, created. READ ONLY and never the leads
    themselves (personal data). Needs a Page token, fetched in memory from the system user token and never stored."""
    page = _page_for_account()
    if not page:
        return []
    hit = _lf_mem.get(page)
    if hit and datapolicy.fresh(_src(), time.time() - hit[0], CACHE_MAX_AGE, hit[0]):
        return hit[1]
    ptoken = get(page, fields="access_token").get("access_token")
    if not ptoken:
        raise ValueError("the token can't act for the Page, so lead forms can't be listed")
    out, page_data = [], meta_api.call("GET", f"{page}/leadgen_forms", {"fields": "id,name,status,leads_count,created_time", "limit": 200},
                                       token=ptoken)
    while True:
        out += page_data.get("data", [])
        nxt = (page_data.get("paging") or {}).get("next")
        if not nxt:
            break
        page_data = meta_api.call("GET", nxt, token=ptoken)
    _lf_mem[page] = (time.time(), out)
    return out


def grid(kind, campaign_id=None, adset_id=None, status="active", search=None, limit=None, window=None, since=None, until=None):
    """Rows of one kind. window (7, 14, 30, 90) or since/until (YYYY-MM-DD) overlays that period's stats onto the generic keys
    spend, impressions, reach, frequency, clicks, ctr, cpc, cpm, results, cost_per_result (the *_7d keys stay as they are)."""
    d = load()
    out = rows(d, kind)
    if (window or since or until) and kind in ("campaigns", "adsets", "ads"):
        _, _, label = _window(window, since, until)
        ins = insights({"campaigns": "campaign", "adsets": "adset", "ads": "ad"}[kind], window, since, until)
        for r in out:
            r.update(ins.get(r["id"]) or dict.fromkeys(INS_GENERIC))
            r["window"] = label
    if adset_id:
        out = [r for r in out if r.get("ad_group_id") == str(adset_id)]
    elif campaign_id:
        out = [r for r in out if r.get("campaign_id") == str(campaign_id)]
    if status != "all":
        out = [r for r in out if r.get("status") not in GONE]
    if status == "enabled":
        out = [r for r in out if r.get("delivery") in ("Active", "") or kind == "audiences"]
    if search:
        n = search.lower()
        out = [r for r in out if any(n in str(v).lower() for k, v in r.items() if isinstance(v, str) and not k.endswith("_id"))]
    _overlay(kind, out, campaign_id, adset_id)
    return out[:limit] if limit else out


def tree(status="active"):
    d = load()
    sets = {}
    for s in d["adsets"]:
        sets.setdefault(s["campaign_id"], []).append(s)
    order = {"ACTIVE": 0, "PAUSED": 1}
    out = []
    for c in sorted(d["campaigns"], key=lambda c: (order.get(c["status"], 2), c["name"].lower())):
        if status != "all" and _st(c["status"]) in GONE:
            continue
        if status == "enabled" and c["effective_status"] != "ACTIVE":
            continue
        kids = [{"id": s["id"], "name": s["name"], "status": "Enabled" if s["effective_status"] == "ACTIVE" else "Paused"}
                for s in sorted(sets.get(c["id"], []), key=lambda s: s["name"].lower()) if status == "all" or _st(s["status"]) not in GONE]
        out.append({"id": c["id"], "name": c["name"], "status": "Enabled" if c["effective_status"] == "ACTIVE" else "Paused",
                    "type": _st(c.get("objective", "").replace("OUTCOME_", "")), "editor": "", "ad_groups": kids})
    if status != "enabled":  # new campaigns / ad sets in the draft (always Paused), id "d-<draft item id>"
        by_id = {c["id"]: c for c in out}
        news = []
        for it in core.draft(acct())["items"]:
            c = it["change"]
            if c.get("type") == "meta_new_campaign":
                n = {"id": f"d-{it['id']}", "name": c.get("name", ""), "status": "Paused", "draft": True,
                     "type": _st(str(c.get("objective", "")).replace("OUTCOME_", "")), "editor": "", "ad_groups": []}
                by_id[n["id"]] = n
                news.append(n)
        for it in core.draft(acct())["items"]:
            c = it["change"]
            if c.get("type") == "meta_new_adset" and str(c.get("campaign_id")) in by_id:
                by_id[str(c["campaign_id"])]["ad_groups"].append({"id": f"d-{it['id']}", "name": c.get("name", ""), "status": "Paused", "draft": True})
        out = news + out
    return out


def config(d=None):
    """Rules the Meta dialogs need from the engine (no network): call to action buttons, the account's currency and
    minimum budget, copy lengths and age limits. Served with GET /api/state as "meta_config"."""
    d = d or {}
    return {"ctas": [{"value": k, "label": v} for k, v in CTA_LABELS.items()],
            "currency": _currency(d) or None, "currency_factor": _cur_factor(d), "decimals": 0 if _cur_factor(d) == 1 else 2,
            "min_daily_budget": _min_budget(d), "copy_limits": dict(COPY_LIMITS), "name_warn": NAME_WARN,
            "age": {"min": AGE_LO, "max": AGE_HI, "advantage_control_min_max": ADV_AGE_MIN_MAX},
            "special_categories_restricted": list(geo_countries.RESTRICTED_CATS)}


def state():
    d = core.draft(acct())
    f = _cache_file()
    try:
        cached = json.loads(f.read_text()) if f.exists() else {}
    except ValueError:
        cached = {}
    return {"draft": d, "editor_pending": {}, "last_download": cached.get("fetched_at"), "editor_running": False, "channel": "meta",
            "pushing": False, "refreshing": refreshing(), "last_live_push": last_push(),
            "meta_config": config({"account": cached.get("account") or {}})}


# ---------- draft: Meta change types ----------

LEVELS = ("campaign", "adset", "ad")
LEVEL_WORD = {"campaign": "campaign", "adset": "ad set", "ad": "ad"}


def _find(d, level, oid):
    coll = {"campaign": "campaigns", "adset": "adsets", "ad": "ads"}[level]
    o = next((x for x in d[coll] if x["id"] == str(oid)), None)
    if not o:
        raise ValueError(f"{level} {oid} not found in Meta (refresh if it is new)")
    return o


def _name(d, level, oid):
    try:
        return _find(d, level, oid)["name"]
    except ValueError:
        return str(oid)


TYPES = ("meta_status", "meta_budget", "meta_end", "meta_rename", "meta_targeting", "meta_placements", "meta_copy",
         "meta_carousel_copy", "meta_feed_copy", "meta_new_campaign", "meta_new_adset", "meta_new_ad", "meta_boost_post",
         "meta_test_split", "meta_test_creative", "meta_test_end",  # tests: meta_tests.py
         "meta_audience",  # [audiences] meta_audiences.py
         "meta_leadform")  # [leadforms] meta_leadforms.py
TEST_TYPES = ("meta_test_split", "meta_test_creative", "meta_test_end")
NEW_TYPES = ("meta_new_campaign", "meta_new_adset", "meta_new_ad")
OBJECTIVES = {"traffic": "OUTCOME_TRAFFIC", "awareness": "OUTCOME_AWARENESS", "engagement": "OUTCOME_ENGAGEMENT",
              "leads": "OUTCOME_LEADS", "sales": "OUTCOME_SALES"}
# objective -> (default optimisation goal, other goals Studio allows). Billing is always IMPRESSIONS, bidding lowest cost.
GOALS = {"OUTCOME_TRAFFIC": ("LANDING_PAGE_VIEWS", ("LINK_CLICKS", "REACH", "IMPRESSIONS")),
         "OUTCOME_AWARENESS": ("REACH", ("IMPRESSIONS", "THRUPLAY")),
         "OUTCOME_ENGAGEMENT": ("POST_ENGAGEMENT", ("THRUPLAY",)),
         "OUTCOME_LEADS": ("OFFSITE_CONVERSIONS", ("LEAD_GENERATION", "LANDING_PAGE_VIEWS")),
         "OUTCOME_SALES": ("OFFSITE_CONVERSIONS", ("LANDING_PAGE_VIEWS", "LINK_CLICKS"))}
DEFAULT_EVENT = {"OUTCOME_LEADS": "LEAD", "OUTCOME_SALES": "PURCHASE"}
STD_EVENTS = ("PURCHASE", "LEAD", "COMPLETE_REGISTRATION", "ADD_TO_CART", "INITIATED_CHECKOUT", "CONTENT_VIEW", "SEARCH",
              "CONTACT", "SUBMIT_APPLICATION", "SCHEDULE", "ADD_PAYMENT_INFO", "ADD_TO_WISHLIST", "START_TRIAL", "SUBSCRIBE")
SPECIAL_CATS = ("EMPLOYMENT", "HOUSING", "FINANCIAL_PRODUCTS_SERVICES", "ISSUES_ELECTIONS_POLITICS", "ONLINE_GAMBLING_AND_GAMING")


def _ref(v):
    """'d-<draft item id>' (a new campaign / ad set in this draft) -> '<draft item id>', else None."""
    v = str(v or "")
    return v[2:] if v.startswith("d-") else None


def _items(extra=None):
    """Draft items by id (plus items being added right now), for references between new objects."""
    out = {it["id"]: it for it in core.draft(acct())["items"]}
    for it in extra or []:
        out[it["id"]] = it
    return out


def _camp_facts(cid, d, items):
    """-> {name, objective, cbo, new} for a real campaign id or a 'd-<id>' draft campaign."""
    r = _ref(cid)
    if r:
        it = items.get(r)
        if not it or it["change"].get("type") != "meta_new_campaign":
            raise ValueError(f"campaign {cid} is not a new campaign in this draft")
        c = it["change"]
        return {"name": c.get("name", ""), "objective": c.get("objective"), "cbo": bool(c.get("daily_budget")), "new": True,
                "special_ad_categories": c.get("special_ad_categories") or []}
    o = _find(d, "campaign", cid)
    return {"name": o["name"], "objective": o.get("objective"), "cbo": _has_budget(o.get("daily_budget")) or _has_budget(o.get("lifetime_budget")),
            "new": False,
            "special_ad_categories": o.get("special_ad_categories") or []}


def _adset_facts(sid, d, items):
    r = _ref(sid)
    if r:
        it = items.get(r)
        if not it or it["change"].get("type") != "meta_new_adset":
            raise ValueError(f"ad set {sid} is not a new ad set in this draft")
        c = it["change"]
        return {"name": c.get("name", ""), "campaign_id": str(c.get("campaign_id")), "new": True, "goal": c.get("optimization_goal")}
    o = _find(d, "adset", sid)
    return {"name": o["name"], "campaign_id": o["campaign_id"], "new": False, "goal": o.get("optimization_goal")}


def _pl_text(pl):
    pl = pl or {}
    if pl.get("advantage", not pl.get("publisher_platforms")):
        return "Advantage+ placements"
    return _placements(pl)


def summarise(c, d=None, items=None):
    d = d or load()
    t = c.get("type")
    lvl = c.get("level", "ad")
    if t in TEST_TYPES:
        import meta_tests  # noqa: PLC0415
        return meta_tests.summarise(c, d, items if items is not None else _items())
    if t == meta_audiences.TYPE:
        return meta_audiences.summarise(c, d)
    if t == meta_leadforms.TYPE:
        return meta_leadforms.summarise(c)
    if t == "meta_new_campaign":
        b = f"campaign budget {_amount(c['daily_budget'], d)}/day" if c.get("daily_budget") else "ad set budgets"
        return f'Meta new campaign "{c["name"]}" ({_st(str(c.get("objective", "")).replace("OUTCOME_", ""))}, {b}, Paused)'
    if t == "meta_new_adset":
        items = items if items is not None else _items()
        try:
            camp = _camp_facts(c["campaign_id"], d, items)["name"]
        except (KeyError, ValueError):
            camp = str(c.get("campaign_id"))
        b = f"daily {_amount(c['daily_budget'], d)}" if c.get("daily_budget") else "campaign budget"
        lo, hi = _ages(c)
        age = f"age {lo or AGE_LO}-{hi or AGE_HI}"
        rng = _age_range(c) if c.get("advantage_audience") else None
        if rng:
            age += f" (suggestion {rng[0]}-{rng[1]})"
        return (f'Meta new ad set "{c["name"]}" in campaign "{camp}" ({b}; {", ".join(c.get("countries") or [])}; {age}; '
                f'{_pl_text(c.get("placements"))}; Paused)')
    if t == "meta_new_ad":
        items = items if items is not None else _items()
        try:
            where = _adset_facts(c["adset_id"], d, items)["name"]
        except (KeyError, ValueError):
            where = str(c.get("adset_id"))
        src = []
        if c.get("cards"):
            src.append(f'carousel of {len(c["cards"])} uploaded images')
        if c.get("media_id"):
            m = _media_index().get(c["media_id"]) or {}
            src.append(f'uploaded {m.get("kind", "file")} "{m.get("name", c["media_id"][:8])}"')
        if c.get("media_id_vertical"):
            v = _media_index().get(c["media_id_vertical"]) or {}
            src.append(f'vertical {v.get("kind", "file")} "{v.get("name", str(c["media_id_vertical"])[:8])}" for Stories and Reels')
        if c.get("from_ad"):
            src.append(f'copy of "{_name(d, "ad", c["from_ad"])}"')
        if c.get("lead_form_id"):
            src.append(meta_leadforms.form_name(sys.modules[__name__], c["lead_form_id"], items))
        return f'Meta new ad "{c["name"]}" in ad set "{where}" ({", ".join(src)}, Paused)'
    if t == "meta_boost_post":
        items = items if items is not None else _items()
        try:
            where = _adset_facts(c["adset_id"], d, items)["name"]
        except (KeyError, ValueError):
            where = str(c.get("adset_id"))
        src = "Instagram" if c.get("channel") == "instagram" else "Facebook"
        return f'Meta new ad "{c.get("name")}" in ad set "{where}" from {src} post {c.get("post_id")} (boost, Paused)'
    who = f'{lvl} "{c.get("name") or _name(d, lvl, c.get("id"))}"'
    if t == "meta_status":
        return f"Meta {who}: {c['status']}"
    if t == "meta_budget":
        kind = "lifetime" if c.get("lifetime") else "daily"
        return f"Meta {who}: {kind} budget {_amount(c['budget'], d)}"
    if t == "meta_end":
        return f"Meta {who}: end date {c['end_date'] or 'none'}"
    if t == "meta_rename":
        return f"Meta {who}: rename to \"{c['new_name']}\""
    if t == "meta_targeting":
        c = _norm_ctry(c)
        lo, hi = _ages(c)
        rng = _age_range(c)
        age = (f"age {lo}-{hi}" if lo and hi else f"age from {lo}" if lo else f"age up to {hi}" if hi else "")
        bits = [f"countries {', '.join(c['countries']) or 'none (regions / cities only)'}" if _sets_ctry(c) else "",
                age, f"age suggestion {rng[0]}-{rng[1]}" if rng else "",
                meta_audiences.targeting_words(c, d)]
        return f"Meta {who}: " + "; ".join(b for b in bits if b)
    if t == "meta_placements":
        return f"Meta {who}: placements {_pl_text(c)}"
    if t == "meta_copy":
        fields = [k for k in ("primary_text", "headline", "description", "link", "cta") if c.get(k) is not None]
        return f"Meta {who}: new copy ({', '.join(fields)})"
    if t == "meta_carousel_copy":
        bits = [k for k in ("primary_text", "link") if c.get(k) is not None]
        if c.get("cards"):
            bits.append("cards " + ", ".join(str(int(x["index"]) + 1) for x in c["cards"]))
        return f"Meta {who}: new carousel copy ({'; '.join(bits)})"
    if t == "meta_feed_copy":
        bits = [f"{k} ({len(c[k])})" for k in ("bodies", "titles", "descriptions", "link_urls") if c.get(k) is not None]
        return f"Meta {who}: new text options ({', '.join(bits)})"
    return json.dumps(c, ensure_ascii=False)


# Taken out of the tests step (a04): Studio never creates anything Active through a test. Refused on every change type.
NOT_YET = {"from_adset": "copying an ad set (Duplicate with one change) is not available yet",
           "activate_with_test": "creating objects Active for a test is not available yet: new objects are always created Paused"}


def _not_yet(c):
    """NOT_YET keys set on a change, or on anything nested in it (e.g. a test's cells)."""
    found = [k for k in NOT_YET if c.get(k)]
    for x in c.get("cells") or []:
        if isinstance(x, dict):
            found += [k for k in NOT_YET if x.get(k) and k not in found]
    return found


PRICE = re.compile(r"(?:[$£€]\s?\d(?:[\d,.]*\d)?|\d(?:[\d,.]*\d)?\s?(?:USD|GBP|EUR))")
PCT = re.compile(r"\d{1,2}\s?%")


LINK_TTL = 600       # seconds a landing page read is reused (draft saves and checks stay fast)
LINK_TTL_ERR = 60    # ... when the page could not be read (network trouble): tried again sooner
LINK_TIMEOUT = 15    # seconds for one landing page to answer
LINK_MAX_BYTES = 3 * 1024 * 1024  # page bytes read for the price check
LINK_CACHE_MAX = 500
LINK_WORKERS = 6     # landing pages read side by side in one check
_link_cache = {}     # url -> (time.monotonic() when read, {"code", "text", "error"})
_link_busy = {}      # url -> threading.Event while one thread reads it (the others wait for that read)
_link_lock = threading.Lock()


def _fetch_link(url):
    """One GET of a landing page -> {"code": HTTP error code or None, "text": page text or None, "error": "" or why}."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Macintosh) AdsStudio/1.0"})
        with urllib.request.urlopen(req, timeout=LINK_TIMEOUT) as r:
            raw = r.read(LINK_MAX_BYTES).decode("utf-8", "replace")
    except urllib.error.HTTPError as ex:
        return {"code": ex.code, "text": None, "error": f"HTTP {ex.code}"}
    except Exception as ex:  # noqa: BLE001 - network trouble is reported by the caller, never raised
        return {"code": None, "text": None, "error": str(ex) or ex.__class__.__name__}
    raw = re.sub(r"(?s)<(script|style)[^>]*>.*?</\1>", " ", raw)
    return {"code": None, "text": html.unescape(re.sub(r"<[^>]+>", " ", raw)), "error": ""}


def _link(url):
    """The landing page read, cached per URL (LINK_TTL; LINK_TTL_ERR after network trouble). Two checks of the same URL at
    once share one read. Never holds the draft lock: only this module's own small lock, never during the read."""
    while True:
        with _link_lock:
            hit = _link_cache.get(url)
            if hit:
                ttl = LINK_TTL if (hit[1]["code"] or not hit[1]["error"]) else LINK_TTL_ERR
                if time.monotonic() - hit[0] < ttl:
                    return hit[1]
            ev = _link_busy.get(url)
            if ev is None:
                ev = _link_busy[url] = threading.Event()
                break
        if not ev.wait(LINK_TIMEOUT * 2 + 5):
            return _fetch_link(url)
    try:
        res = _fetch_link(url)
        with _link_lock:
            if len(_link_cache) >= LINK_CACHE_MAX:
                for k, _v in sorted(_link_cache.items(), key=lambda kv: kv[1][0])[:LINK_CACHE_MAX // 5]:
                    _link_cache.pop(k, None)
            _link_cache[url] = (time.monotonic(), res)
        return res
    finally:
        with _link_lock:
            _link_busy.pop(url, None)
        ev.set()


def forget_links():
    with _link_lock:
        _link_cache.clear()


def _page_text(url):
    r = _link(url)
    if r["code"]:
        raise urllib.error.HTTPError(url, r["code"], r["error"], None, None)
    if r["error"]:
        raise OSError(r["error"])
    return r["text"]


def link_problem(url):
    """A link that answers 404/410 would send every click to a missing page."""
    if not url or "{{" in url:
        return ""
    code = _link(url)["code"]
    return f"the link answers {code}: {url}" if code in (404, 410) else ""  # network trouble is not a dead link


def _warm_links(urls, copy):
    """Read every landing page of one check side by side (cached), so the checks after it answer from the cache."""
    prices = bool(PRICE.findall(copy or "") + PCT.findall(copy or ""))

    def one(u):
        try:
            link_problem(u)
            if prices and "{{" in u:
                _page_text(u.split("?")[0])
        except Exception as ex:  # noqa: BLE001 - only a speed-up: the check itself reports it
            return ex
        return None
    urls = sorted({u for u in urls if u})
    if len(urls) > 1:
        _pmap(one, urls, LINK_WORKERS)


def page_check(text, url):
    """Prices and percentages in the copy that are not on the linked page (ML ads must match the live page)."""
    found = PRICE.findall(text or "") + PCT.findall(text or "")
    if not found or not url:
        return []
    try:
        page = _page_text(url.split("?")[0] if "{{" in url else url)
    except Exception as ex:  # noqa: BLE001 - a dead link is reported by link_problem
        return [] if isinstance(ex, urllib.error.HTTPError) else [f"couldn't open the linked page to check prices ({ex})"]
    flat = re.sub(r"[\s,]", "", page)
    return [f'"{f.strip()}" is not on the linked page - check it is still true' for f in sorted(set(found))
            if re.sub(r"[\s,]", "", f) not in flat]


def _future_date(v, what, problems, after=None, end=False):
    """A start date may be today; an end date must be after today (one rule for new and existing ad sets)."""
    try:
        x = dt.date.fromisoformat(str(v))
    except ValueError:
        problems.append(f"{what} must be YYYY-MM-DD")
        return None
    if end and x <= dt.date.today():
        problems.append(f"{what} must be after today")
    elif x < dt.date.today():
        problems.append(f"{what} can't be in the past")
    if after and x <= after:
        problems.append(f"{what} must be after the start date")
    return x


def _future_moment(v, what, problems, after=None):
    """An exact start/end moment (start_at / end_at): ISO 8601 with a UTC offset, e.g. 2027-01-01T12:00+07:00.
    It must be in the future, and an end after its start. Returns the aware datetime, or None."""
    try:
        x = dt.datetime.fromisoformat(str(v))
    except ValueError:
        problems.append(f"{what} must be YYYY-MM-DDTHH:MM+HH:MM (a time with its UTC offset)")
        return None
    if x.tzinfo is None:
        problems.append(f"{what} needs its UTC offset, e.g. +07:00")
        return None
    if x <= dt.datetime.now(dt.timezone.utc):
        problems.append(f"{what} can't be in the past")
    if after and x <= after:
        problems.append(f"{what} must be after the start")
    return x


def _meta_moment(v):
    """start_at / end_at as Meta takes it: 2027-01-01T12:00:00+0700."""
    return dt.datetime.fromisoformat(str(v)).strftime("%Y-%m-%dT%H:%M:%S%z")


def _url_problem(url, what="link"):
    """A link Meta can open: http(s), a host, no spaces. '' when fine. ({{tags}} are allowed in the path / query.)"""
    u = str(url if url is not None else "").strip()
    if not u:
        return f"{what} can't be empty"
    if re.search(r"\s", u):
        return f"{what} has a space in it: {u}"
    p = urllib.parse.urlsplit(u)
    if p.scheme.lower() not in ("http", "https"):
        return f"{what} must start with https:// (or http://): {u}"
    host = p.hostname or ""
    if not host or "." not in host or "{" in host:
        return f"{what} needs a website address after https://: {u}"
    return ""


def _name_problems(v, what, problems, warnings):
    """Names: not empty (spaces only counts as empty); very long names get a warning."""
    v = v.strip() if isinstance(v, str) else v
    if not v:
        problems.append(f"{what} can't be empty")
    elif len(str(v)) > NAME_WARN:
        warnings.append(f"{what} is {len(str(v))} characters: Meta may refuse names over {NAME_WARN} characters")


def _age_val(v, what):
    """One age as a change gives it -> int, or None for 'not given' (None, "", 0: an emptied field in the panel)."""
    if v is None or v == "" or v == 0 or v == "0":
        return None
    if isinstance(v, bool):
        raise ValueError(f"{what} must be a whole number")
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{what} must be a whole number") from None
    if f != int(f):
        raise ValueError(f"{what} must be a whole number")
    return int(f) or None


def _ages(c):
    """(age_min, age_max) of a change, each an int or None (not given). check(), ops_for() and the views all read ages here."""
    return _age_val(c.get("age_min"), "age_min"), _age_val(c.get("age_max"), "age_max")


def _age_range(c):
    """The Advantage+ audience age suggestion of a change: [min, max], or None (not given)."""
    r = c.get("age_range")
    if r is None or r == "" or r == []:
        return None
    if not isinstance(r, (list, tuple)) or len(r) != 2:
        raise ValueError("age_range must be [min, max]")
    a, b = _age_val(r[0], "age_range"), _age_val(r[1], "age_range")
    if a is None or b is None:
        raise ValueError("age_range needs both ages, e.g. [25, 55]")
    return [a, b]


def _adv(tg):
    return bool(((tg or {}).get("targeting_automation") or {}).get("advantage_audience"))


def _age_text(tg):
    """Ages of a targeting object for a plan line: 'control 18-65, suggestion 25-55' on Advantage+ audience, else '25-55'."""
    tg = tg or {}
    ctl = f"{tg.get('age_min', AGE_LO)}-{tg.get('age_max', AGE_HI)}"
    if not _adv(tg):
        return ctl
    r = tg.get("age_range")
    sug = f"{r[0]}-{r[1]}" if isinstance(r, list) and len(r) == 2 else "none"
    return f"control {ctl}, suggestion {sug}"


def _restricted(cats):
    return any(str(x).upper() in geo_countries.RESTRICTED_CATS for x in cats or [])


def _age_problems(lo, hi, rng, tg0, adv, cats):
    """Age rules for an ad set, after merging the change (lo / hi / rng, None = not given) with its targeting tg0.
    18 <= min <= max <= 65; Advantage+ audience: the controls are hard limits Meta takes only up to 25 / at 65, the
    suggestion (age_range) sits inside them; special ad categories (housing, employment, credit): 18-65 only."""
    out = []
    tg0 = tg0 or {}
    mlo = lo if lo is not None else int(tg0.get("age_min") or AGE_LO)
    mhi = hi if hi is not None else int(tg0.get("age_max") or AGE_HI)
    if not AGE_LO <= mlo <= mhi <= AGE_HI:
        return [f"age must be {AGE_LO}-{AGE_HI} with min <= max (this makes {mlo}-{mhi})"]
    # only the side(s) the change sets: an untouched live value the user did not change never blocks the edit
    if adv and ((lo is not None and lo > ADV_AGE_MIN_MAX) or (hi is not None and hi < AGE_HI)):
        out.append(f"Advantage+ audience is on: age_min / age_max are hard limits Meta takes only up to {ADV_AGE_MIN_MAX} "
                   f"(min) and at {AGE_HI} (max); change the age suggestion (age_range) instead")
    if rng is not None:
        if not adv:
            out.append("age_range is the Advantage+ audience age suggestion and Advantage+ audience is off here: "
                       "use age_min / age_max")
        elif not AGE_LO <= rng[0] <= rng[1] <= AGE_HI:
            out.append(f"age suggestion must be {AGE_LO}-{AGE_HI} with min <= max")
        elif rng[0] < mlo or rng[1] > mhi:
            out.append(f"the age suggestion {rng[0]}-{rng[1]} must sit inside the hard limits {mlo}-{mhi}")
    if _restricted(cats) and ((lo is not None and lo != AGE_LO) or (hi is not None and hi != AGE_HI)
                              or (rng is not None and rng != [AGE_LO, AGE_HI])):
        out.append(f"special ad category (housing, employment or credit): Meta only allows age {AGE_LO}-{AGE_HI} in these ad sets")
    return out


def _lookalikes(ids, d):
    subs = {str(a.get("id")): a.get("subtype") for a in (d or {}).get("audiences") or []}
    return [str(x) for x in ids or [] if subs.get(str(x)) == "LOOKALIKE"]


def _placement_problems(pl):
    pl = pl or {}
    if pl.get("advantage", not pl.get("publisher_platforms")):
        return []
    out = []
    pubs = pl.get("publisher_platforms") or []
    if not pubs:
        out.append("placements: pick at least one platform, or set advantage true")
    bad = [p for p in pubs if p not in PLATFORMS]
    if bad:
        out.append(f"placements: unknown platform {', '.join(bad)} (one of {', '.join(PLATFORMS)})")
    side = [p for p in pubs if p in ("audience_network", "messenger")]
    if side and not {"facebook", "instagram"} & set(pubs):
        out.append(f"placements: Meta does not run ads on {' and '.join(p.replace('_', ' ').title() for p in side)} alone; "
                   "add Facebook or Instagram")
    for key, allowed, plat in (("facebook_positions", FB_POS, "facebook"), ("instagram_positions", IG_POS, "instagram")):
        bad = [p for p in pl.get(key) or [] if p not in allowed]
        if bad:
            out.append(f"{key}: unknown {', '.join(bad)} (one of {', '.join(allowed)})")
        if pl.get(key) and plat not in pubs:
            out.append(f"{key} given but {plat} is not in publisher_platforms")
    return out


def _placement_warnings(pl):
    """Placement mixes Meta may refuse, not confirmed by a validate_only check yet: warnings only."""
    pl = pl or {}
    if pl.get("advantage", not pl.get("publisher_platforms")):
        return []
    pubs = set(pl.get("publisher_platforms") or [])
    if "audience_network" in pubs and "instagram" in pubs and "facebook" not in pubs:
        return ["placements: Audience Network with Instagram but without Facebook may be refused by Meta; "
                "add Facebook if the preview says so"]
    return []


def _texts(c):
    """(field label, text) pairs of everything written in a change, for the copy rules."""
    out = [(k, c[k]) for k in ("primary_text", "headline", "description", "new_name", "name") if c.get(k)]
    for x in c.get("cards") or []:
        out += [(f"card {int(x.get('index', 0)) + 1} {k}", x[k]) for k in ("name", "description") if x.get(k)]
    for k in ("bodies", "titles", "descriptions"):
        out += [(f"{k} {i + 1}", v) for i, v in enumerate(c.get(k) or []) if isinstance(v, str) and v]
    return out


COPY_LABEL = re.compile(r"^(primary_text|headline|description|card \d+ (name|description)|(bodies|titles|descriptions) \d+)$")


JOB_WORDS = re.compile(r"\b(hiring|hire|jobs?|careers?|recruit\w*|vacanc\w*|apply now|we'?re hiring|join (our|the) team)\b", re.I)
HOUSING_WORDS = re.compile(r"\b(rent(al)?s?|apartments?|flats? (to|for) (let|rent)|real estate|mortgages?|property for sale)\b", re.I)
CREDIT_WORDS = re.compile(r"\b(loans?|credit cards?|financing|finance offer|mortgages?)\b", re.I)


def _category_warnings(cats, texts):
    """Words that suggest a special ad category the campaign does not declare (Meta refuses or removes those ads)."""
    cats = [str(x).upper() for x in cats or []]
    txt = " ".join(v for v in texts if isinstance(v, str))
    out = []
    if "EMPLOYMENT" not in cats and JOB_WORDS.search(txt):
        out.append('this looks like a job ad: job ads must use special_ad_categories ["EMPLOYMENT"]')
    if "HOUSING" not in cats and HOUSING_WORDS.search(txt):
        out.append('this looks like a housing ad: housing ads must use special_ad_categories ["HOUSING"]')
    if not {"FINANCIAL_PRODUCTS_SERVICES", "CREDIT"} & set(cats) and CREDIT_WORDS.search(txt):
        out.append('this looks like a credit or finance ad: these must use special_ad_categories ["FINANCIAL_PRODUCTS_SERVICES"]')
    return out


def _copy_warnings(c):
    """Every text field against COPY_LIMITS (what Meta shows before it cuts the text). Always run, whatever else is wrong."""
    out = []
    for k in ("primary_text", "headline", "description"):
        v = c.get(k)
        if isinstance(v, str) and len(v) > COPY_LIMITS[k]:
            out.append(f"{k}: {len(v)} chars - Meta cuts it after about {COPY_LIMITS[k]}")
    for pos, x in enumerate(c.get("cards") or []):
        if not isinstance(x, dict):
            continue
        n = int(x["index"]) + 1 if isinstance(x.get("index"), int) else pos + 1  # copy edits name their card; new carousels go by position
        for k in ("name", "description"):
            v, lim = x.get(k), COPY_LIMITS[f"card {k}"]
            if isinstance(v, str) and len(v) > lim:
                out.append(f"card {n} {k}: {len(v)} chars - Meta cuts it after about {lim}")
    for k in ("bodies", "titles", "descriptions"):
        for i, v in enumerate(c.get(k) or []):
            if isinstance(v, str) and len(v) > COPY_LIMITS[k]:
                out.append(f"{k} {i + 1}: {len(v)} chars - Meta cuts it after about {COPY_LIMITS[k]}")
    return out


def _cta_problems(c):
    out = []
    if c.get("cta") and c["cta"] not in CTAS:
        out.append(f"cta must be one of {', '.join(CTAS)}")
    for x in c.get("cards") or []:
        if isinstance(x, dict) and x.get("cta") and x["cta"] not in CTAS:
            out.append(f"card cta must be one of {', '.join(CTAS)}")
    return out


def _new_ad_goal_problems(c, aset):
    """Lead form ad sets (optimisation LEAD_GENERATION) need ads with a lead form: lead_form_id (a form on the Page or a
    new form in the draft), or a copy of an ad that already has one. A lead form only works in such an ad set."""
    lead = aset.get("goal") == "LEAD_GENERATION"
    if c.get("lead_form_id"):
        if aset and not lead:
            return ["lead_form_id: a lead form only works in an ad set that collects leads with an instant form "
                    "(optimization_goal LEAD_GENERATION in a Leads campaign)"]
        if c.get("cards"):
            return ["a carousel can't carry a lead form in Studio yet: use one image or video"]
        if c.get("cta") and c["cta"] not in meta_leadforms.LEAD_CTAS:
            return [f"cta for a lead form ad: one of {', '.join(meta_leadforms.LEAD_CTAS)}"]
        return []
    if not lead:
        return []
    if c.get("cards") or (c.get("media_id") and not c.get("from_ad")):
        return ["this ad set collects leads with an instant form (Lead generation): give lead_form_id (a lead form, or a new "
                "one in the draft), or copy an ad that already has a form (from_ad)"]
    return []


def _budget_problems(c, o, d):
    """meta_budget on a campaign or ad set: the right owner (CBO or not), the right budget type, at least the minimum."""
    lvl = c["level"]
    if lvl == "ad":
        return ["ads have no budget"]
    cur, mn = _currency(d), _min_budget(d)
    try:
        b = float(c.get("budget"))
    except (TypeError, ValueError):
        return ["budget must be a number"]
    out = []
    if b < mn or b <= 0:
        out.append(f"budget must be at least {_amount(mn, d)}{' ' + cur if cur else ''} (the ad account's minimum)")
    if lvl == "adset":
        camp = _find(d, "campaign", o["campaign_id"])
        if _has_budget(camp.get("daily_budget")) or _has_budget(camp.get("lifetime_budget")):
            return out + ["this campaign uses a campaign budget (CBO): change the campaign's budget instead"]
    elif not (_has_budget(o.get("daily_budget")) or _has_budget(o.get("lifetime_budget"))):
        return out + ["this campaign has ad set budgets: change the ad sets instead"]
    key, other = ("lifetime_budget", "daily_budget") if c.get("lifetime") else ("daily_budget", "lifetime_budget")
    word = key.split("_")[0]
    if not _has_budget(o.get(key)):
        if _has_budget(o.get(other)):
            out.append(f"this {LEVEL_WORD[lvl]} has a {other.split('_')[0]} budget, not a {word} budget: "
                       f"set lifetime {'false' if c.get('lifetime') else 'true'} to change it")
        else:
            out.append(f"this {LEVEL_WORD[lvl]} has no {word} budget to change")
    return out


def _end_problems(c, o, d):
    """meta_end on an ad set: after today; a lifetime budget needs an end date; the end comes after the start."""
    out, warns = [], []
    camp = next((x for x in d.get("campaigns") or [] if x.get("id") == o.get("campaign_id")), {})
    lifetime = _has_budget(o.get("lifetime_budget")) or _has_budget(camp.get("lifetime_budget"))
    if not c.get("end_date"):
        if lifetime:
            out.append("this ad set spends a lifetime budget, which needs an end date: it can't be removed")
        return out, warns
    x = _future_date(c["end_date"], "end date", out, end=True)
    start = str(o.get("start_time") or "")[:10]
    if x and start:
        try:
            s = dt.date.fromisoformat(start)
        except ValueError:
            s = None
        if s and x < s:
            out.append(f"end date must be after the ad set's start date ({start})")
        elif s and lifetime and x == s:
            warns.append("a lifetime budget ad set usually needs to run at least 24 hours: Meta may refuse an end on the start day")
    return out, warns


def check(c, d=None, items=None):
    """-> (problems that block, warnings). items: draft items by id (for 'd-<id>' references to new objects)."""
    d = d or load()
    if c.get("type") in ("meta_targeting", "meta_new_adset"):  # a copy only for these: other checks compare the change itself
        c = _norm_ctry(c)
    t = c.get("type")
    problems, warnings = [], []
    links = []  # (link, copy text) pairs to check for dead pages and prices
    try:
        if t not in TYPES:
            return [f"unknown Meta change type {t!r}"], []
        items = items if items is not None else _items()
        if t in TEST_TYPES:
            import meta_tests  # noqa: PLC0415
            p_, w_ = meta_tests.check(c, d, items)
            problems += p_
            warnings += w_
        elif t == meta_audiences.TYPE:
            p_, w_ = meta_audiences.check(c, d)
            problems += p_
            warnings += w_
        elif t == meta_leadforms.TYPE:
            p_, w_ = meta_leadforms.check(c, sys.modules[__name__])
            problems += p_
            warnings += w_
        elif t == "meta_new_campaign":
            _name_problems(c.get("name"), "the new campaign's name", problems, warnings)
            if c.get("objective") not in OBJECTIVES.values():
                problems.append(f"objective must be one of {', '.join(OBJECTIVES)}")
            if c.get("daily_budget") is not None and float(c["daily_budget"]) < _min_budget(d):
                problems.append(f"budget must be at least {_amount(_min_budget(d), d)} (the ad account's minimum)")
            bad = [x for x in c.get("special_ad_categories") or [] if x not in SPECIAL_CATS]
            if bad:
                problems.append(f"special_ad_categories: unknown {', '.join(bad)} (one of {', '.join(SPECIAL_CATS)})")
            warnings += _category_warnings(c.get("special_ad_categories"), [c.get("name")])
        elif t == "meta_new_adset":
            _name_problems(c.get("name"), "the new ad set's name", problems, warnings)
            camp = _camp_facts(c.get("campaign_id"), d, items)
            if camp["cbo"]:
                if c.get("daily_budget") is not None:
                    problems.append("the campaign has a campaign budget (CBO): leave the ad set budget out")
            elif c.get("daily_budget") is None or float(c["daily_budget"]) < _min_budget(d):
                problems.append(f"the ad set needs a daily budget of at least {_amount(_min_budget(d), d)} "
                                "(the campaign has no campaign budget)")
            obj = camp["objective"]
            if obj in GOALS and c.get("optimization_goal") and c["optimization_goal"] != GOALS[obj][0] and c["optimization_goal"] not in GOALS[obj][1]:
                problems.append(f"optimization_goal for {obj}: one of {', '.join((GOALS[obj][0],) + GOALS[obj][1])}")
            if not c.get("countries"):
                problems.append("the new ad set needs at least one country")
            else:
                problems += geo_countries.code_problems(c["countries"])
                warnings += geo_countries.special_warnings(camp.get("special_ad_categories"), None, c["countries"])
            lo, hi = _ages(c)
            problems += _age_problems(lo, hi, _age_range(c), {}, bool(c.get("advantage_audience")), camp.get("special_ad_categories"))
            start = _future_date(c["start_date"], "start date", problems) if c.get("start_date") else None
            if c.get("end_date"):
                _future_date(c["end_date"], "end date", problems, after=start, end=True)
            for day, at in (("start_date", "start_at"), ("end_date", "end_at")):
                if c.get(day) and c.get(at):
                    problems.append(f"give {day} or {at}, not both")
            begin = _future_moment(c["start_at"], "start_at", problems) if c.get("start_at") else None
            if c.get("end_at"):
                _future_moment(c["end_at"], "end_at", problems, after=begin)
            problems += _placement_problems(c.get("placements"))
            warnings += _placement_warnings(c.get("placements"))
        elif t == "meta_new_ad":
            aset = _adset_facts(c.get("adset_id"), d, items)
            _name_problems(c.get("name"), "the new ad's name", problems, warnings)
            if c.get("cards"):  # a new carousel: every card is an uploaded image (Studio can't copy carousels)
                problems += _carousel_problems(c)
            elif not c.get("from_ad") and not c.get("media_id"):
                problems.append("a new ad needs from_ad (copy an ad's image/video), media_id (an uploaded file) or cards (a carousel)")
            problems += _new_ad_goal_problems(c, aset)
            problems += meta_leadforms.form_problems(c, sys.modules[__name__], items)
            problems += _vertical_problems(c)
            src = None
            if c.get("from_ad"):
                src = _find(d, "ad", c["from_ad"])
                ct = creative_text(src.get("creative"))
                if not ct["editable"]:
                    problems.append(f"can't copy that ad: {ct['why_not']}")
            if c.get("media_id") or c.get("cards"):  # size / aspect / length per placement of the ad set (M23)
                tg_ = _adset_targeting(c.get("adset_id"), d, items)
                vert = c.get("media_id_vertical") in _media_index() and not _vertical_problems(c)
                if c.get("media_id") and c["media_id"] in _media_index():  # with a vertical file it is not in Stories / Reels
                    warnings += media_warnings(c["media_id"], tg_, skip=("story", "reels") if vert else ())
                if vert:
                    warnings += _vertical_warnings(c, tg_)
                for i, x in enumerate(c.get("cards") or []):
                    if isinstance(x, dict) and x.get("media_id") in _media_index():
                        warnings += media_warnings(x["media_id"], tg_, f"card {i + 1}")
            if c.get("media_id"):
                if c["media_id"] not in _media_index():
                    problems.append("media_id not found: upload the file again")
                if not src:
                    for k in (("primary_text", "headline") if c.get("lead_form_id") else ("link", "primary_text", "headline")):
                        if not c.get(k):
                            problems.append(f"a new ad from an uploaded file needs {k}")
            if c.get("link"):
                problems += [p for p in [_url_problem(c["link"])] if p]
            elif c.get("link") is not None and src:
                problems.append("link can't be empty (leave it out to keep the copied ad's link)")
            link = c.get("link") or (creative_text(src.get("creative"))["link"] if src else "")
            links.append((link, c.get("primary_text")))
            for i, x in enumerate(c.get("cards") or []):
                if isinstance(x, dict) and x.get("link"):
                    problems += [p for p in [_url_problem(x["link"], f"card {i + 1} link")] if p]
                    links.append((x["link"], " ".join(x.get(k) or "" for k in ("name", "description"))))
        elif t == "meta_boost_post":
            aset = _adset_facts(c.get("adset_id"), d, items)
            _name_problems(c.get("name"), "the boost ad's name", problems, warnings)
            if c.get("channel") not in ("facebook", "instagram"):
                problems.append("channel must be facebook or instagram")
            elif c["channel"] == "facebook" and not re.fullmatch(r"\d+_\d+", str(c.get("post_id") or "")):
                problems.append("post_id must be a Facebook Page post id (<page id>_<post id>)")
            elif c["channel"] == "instagram" and not re.fullmatch(r"\d+", str(c.get("post_id") or "")):
                problems.append("post_id must be an Instagram media id")
            if aset.get("goal") == "LEAD_GENERATION":
                warnings.append("this ad set collects leads with a lead form: a boosted post has no form, so Meta may refuse it")
        else:
            if c.get("level") not in LEVELS:
                return ["level must be campaign, adset or ad"], []
            if _ref(c.get("id")):
                return ["this is a new object in the draft: edit that draft item instead"], []
            o = _find(d, c["level"], c["id"])
            if t == "meta_status" and c.get("status") not in STATUS:
                problems.append("status must be active or paused (Studio never deletes on Meta)")
            if t == "meta_budget":
                problems += _budget_problems(c, o, d)
            if t in ("meta_end", "meta_targeting", "meta_placements") and c["level"] != "adset":
                problems.append("only ad sets have an end date, targeting and placements")
            elif t == "meta_targeting":  # [audiences] attach / detach audiences on the ad set
                problems += meta_audiences.targeting_problems(c, d)
                lo, hi = _ages(c)
                rng = _age_range(c)
                tg0 = o.get("targeting") or {}
                camp = next((x for x in d["campaigns"] if x["id"] == o.get("campaign_id")), {})
                cats = camp.get("special_ad_categories")
                same_ctry = _sets_ctry(c) and bool(c["countries"]) and sorted(c["countries"]) == sorted(geo_countries.clean((tg0.get("geo_locations") or {}).get("countries")))
                if not _sets_ctry(c) and lo is None and hi is None and rng is None and not any(c.get(k) for k in meta_audiences.AUD_KEYS):
                    problems.append("nothing to change: give countries, age_min / age_max, age_range (Advantage+ audience) "
                                    "or audiences_add / _remove, excluded_add / _remove")
                elif same_ctry and lo is None and hi is None and rng is None and not any(c.get(k) for k in meta_audiences.AUD_KEYS):
                    problems.append("nothing to change: these are already the ad set's countries (only the order differs); "
                                    "remove this item")
                if c.get("countries_clear") is True and c.get("countries"):
                    problems.append('countries_clear goes with an empty countries list ("countries": [])')
                elif _sets_ctry(c) and not same_ctry:  # countries replace the list; regions / cities stay as they are
                    problems += geo_countries.geo_problems(c["countries"], tg0)
                    warnings += geo_countries.geo_warnings(c["countries"], tg0)
                    old = set(geo_countries.clean((tg0.get("geo_locations") or {}).get("countries")))
                    warnings += geo_countries.special_warnings(cats, tg0, [x for x in c["countries"] if x not in old])
                if lo is not None or hi is not None or rng is not None:
                    problems += _age_problems(lo, hi, rng, tg0, _adv(tg0), cats)
                if _restricted(cats):
                    lal = _lookalikes(c.get("audiences_add"), d) + _lookalikes(c.get("excluded_add"), d)
                    if lal:
                        problems.append("special ad category (housing, employment or credit): Meta does not allow lookalike "
                                        "audiences in these ad sets")
                    if tg0.get("genders") and (lo is not None or hi is not None or rng is not None or _sets_ctry(c)):
                        warnings.append("special ad category (housing, employment or credit): this ad set targets a gender, "
                                        "which Meta does not allow; fix it in Ads Manager or the change may be refused")
            if t == "meta_end" and c["level"] == "adset":
                p_, w_ = _end_problems(c, o, d)
                problems += p_
                warnings += w_
            if t == "meta_rename":
                _name_problems(c.get("new_name"), "new_name", problems, warnings)
            if t == "meta_placements" and c["level"] == "adset":
                problems += _placement_problems(c)
                warnings += _placement_warnings(c)
            if t in ("meta_copy", "meta_carousel_copy", "meta_feed_copy"):
                if c["level"] != "ad":
                    problems.append("copy changes are per ad")
                else:
                    ct = creative_text(o.get("creative"))
                    if c.get("link") is not None:
                        problems += [p for p in [_url_problem(c["link"])] if p]
                    if ct["edit_type"] != t:
                        problems.append(ct["why_not"] or f"this ad's copy is edited with {ct['edit_type']}, not {t}")
                    elif t == "meta_copy":
                        links.append((c.get("link") or ct["link"], c.get("primary_text")))
                    elif t == "meta_carousel_copy":
                        n = len(ct["cards"])
                        links.append((c.get("link") or ct["link"], c.get("primary_text")))
                        if not c.get("cards") and c.get("primary_text") is None and c.get("link") is None:
                            problems.append("nothing to change: give primary_text, link or cards")
                        for x in c.get("cards") or []:
                            if not isinstance(x.get("index"), int) or not 0 <= x["index"] < n:
                                problems.append(f"card index must be 0-{n - 1}")
                                continue
                            for k in ("name", "link"):
                                if k in x and not (x[k].strip() if isinstance(x[k], str) else x[k]):
                                    problems.append(f"card {x['index'] + 1}: {k} can't be empty")
                            if x.get("link"):
                                problems += [p for p in [_url_problem(x["link"], f"card {x['index'] + 1} link")] if p]
                            links.append((x.get("link") or ct["cards"][x["index"]]["link"],
                                          " ".join(x.get(k) or "" for k in ("name", "description"))))
                    else:
                        lists = [k for k in ("bodies", "titles", "descriptions", "link_urls") if c.get(k) is not None]
                        if not lists:
                            problems.append("nothing to change: give bodies, titles, descriptions or link_urls")
                        for k in lists:
                            if not isinstance(c[k], list) or not c[k] or any(not isinstance(v, str) or not v.strip() for v in c[k]):
                                problems.append(f"{k}: a list of non-empty texts")
                            elif len(c[k]) > 5:
                                warnings.append(f"{k}: {len(c[k])} options - Meta allows up to 5 for most formats")
                        if isinstance(c.get("link_urls"), list):
                            problems += [p for i, u in enumerate(c["link_urls"]) if isinstance(u, str) and u.strip()
                                         for p in [_url_problem(u, f"link_urls {i + 1}")] if p]
                        urls = c.get("link_urls") or ct["link_urls"] or [ct["link"]]
                        for i, u in enumerate(urls):
                            links.append((u, " ".join((c.get("bodies") or [])[:1] if i == 0 else [])))
        problems += _cta_problems(c)
    except (KeyError, TypeError, ValueError) as ex:
        problems.append(f"invalid change: {ex}")
    problems += [f"{k}: {NOT_YET[k]}" for k in _not_yet(c)]
    if c.get("with_end") and (t != "meta_status" or c.get("status") != "paused"):
        problems.append("with_end is only for pausing (meta_status paused) together with End test")
    try:
        warnings += _copy_warnings(c)  # every text field, whatever else is wrong (M18)
    except (TypeError, ValueError):
        pass
    texts = _texts(c)
    try:
        import team_settings  # noqa: PLC0415 - copy rules (key copy_rules, area "meta_ads")
        rules = team_settings.copy_rules("meta_ads")
    except Exception:  # noqa: BLE001
        rules = []
    for k, v in texts:
        for level, rx, msg in rules:
            if level == "block" and rx.search(v):
                problems.append(f"{k}: {msg}")
            elif level == "warn" and COPY_LABEL.match(k) and rx.search(v):
                warnings.append(f"{k}: {msg}")
    if links and not problems:
        bodies = [("primary_text", c.get("primary_text"))] + [(f"bodies {i + 1}", v) for i, v in enumerate(c.get("bodies") or [])]
        main = next((u for u, _ in links if u), "")
        for k, pt in bodies:
            if pt is not None and main and not pt.rstrip().endswith(main.split("?")[0].rstrip("/")) and not pt.rstrip().endswith(main):
                warnings.append(f"{k}: end with a blank line and the link (drives more link clicks)")
            if pt and re.search(r"[$£€]\d{1,3},\d{3}", pt):
                warnings.append(f"{k}: remove the comma in prices ($1155 not $1,155) - Meta misreads it")
        copy = " ".join(v for k, v in texts if COPY_LABEL.match(k))
        _warm_links([u for u, _ in links], copy)
        for link in sorted({u for u, _ in links if u}):
            dead = link_problem(link)
            if dead:
                problems.append(dead)
            else:
                warnings += page_check(copy, link)
    return problems, sorted(set(warnings))


def _normalise(c):
    c = dict(c)
    if c.get("type") in TEST_TYPES:
        import meta_tests  # noqa: PLC0415
        c = meta_tests.normalise(c)
    if c.get("type") == meta_audiences.TYPE:
        c = meta_audiences.normalise(c)
    if c.get("type") == meta_leadforms.TYPE:
        c = meta_leadforms.normalise(c)
    if c.get("type") == "meta_new_ad" and c.get("lead_form_draft"):
        c["lead_form_id"] = "d-" + str(c.pop("lead_form_draft"))
    if c.get("type") == "meta_new_ad" and "lead_form_id" in c and not c["lead_form_id"]:
        c.pop("lead_form_id")
    for k in meta_audiences.AUD_KEYS:
        if c.get(k):
            c[k] = [str(x) for x in c[k]]
    if c.get("status"):
        c["status"] = c["status"].lower().replace("enabled", "active")
    for k in ("age_min", "age_max"):  # null / "" / 0 (an emptied field) = not given; numbers become int
        if k in c:
            try:
                v = _age_val(c[k], k)
            except ValueError:
                continue  # left as given: check() says what is wrong
            if v is None:
                c.pop(k)
            else:
                c[k] = v
    if "age_range" in c:
        try:
            r = _age_range(c)
        except ValueError:
            r = c["age_range"]
        if r is None:
            c.pop("age_range")
        else:
            c["age_range"] = r
    for k in ("name", "new_name"):  # names: no stray spaces at either end
        if isinstance(c.get(k), str):
            c[k] = c[k].strip()
    for k in ("link",):
        if isinstance(c.get(k), str):
            c[k] = c[k].strip()
    if c.get("type") == "meta_new_campaign":
        o = str(c.get("objective") or "").strip()
        c["objective"] = OBJECTIVES.get(o.lower().replace("outcome_", ""), o.upper())
        c.setdefault("special_ad_categories", [])
    c = _norm_ctry(c)
    if c.get("type") == "meta_new_adset" and c.get("campaign_draft"):
        c["campaign_id"] = "d-" + str(c.pop("campaign_draft"))
    if c.get("type") == "meta_new_ad" and isinstance(c.get("cards"), list):
        c["cards"] = [{**x, "index": i} if isinstance(x, dict) else x for i, x in enumerate(c["cards"])]
    if c.get("type") in ("meta_new_ad", "meta_boost_post") and c.get("adset_draft"):
        c["adset_id"] = "d-" + str(c.pop("adset_draft"))
    if c.get("type") == "meta_boost_post":
        c["channel"] = str(c.get("channel") or "facebook").lower()
        c["post_id"] = str(c.get("post_id") or "")
    for k in ("campaign_id", "adset_id", "from_ad", "id", "lead_form_id"):
        if c.get(k) is not None and not isinstance(c[k], str):
            c[k] = str(c[k])
    return c


def add(changes, by="you", note=None):
    """Add changes. New objects can point at each other in one call: give a change "ref":"x" and refer to it
    with "campaign_id":"d-x" / "adset_id":"d-x" (or campaign_draft / adset_draft = "x" or an existing draft item id)."""
    if isinstance(changes, dict):
        changes = [changes]
    d = load()
    refused = meta_audiences.refusals([_normalise(c) for c in changes], d)  # [audiences] an audience in use can't be removed
    if refused:
        raise ValueError("Not added to the draft. " + "; ".join(refused))
    items = []
    for c in changes:
        c = _normalise(c)
        items.append({"id": uuid.uuid4().hex[:8], "change": c, "by": by, "note": note or "",
                      "ts": dt.datetime.now().isoformat(timespec="seconds")})
    refs = {it["change"].pop("ref"): it["id"] for it in items if it["change"].get("ref")}
    for it in items:
        for k in ("campaign_id", "adset_id", "lead_form_id"):
            r = _ref(it["change"].get(k))
            if r in refs:
                it["change"][k] = "d-" + refs[r]
        ch = it["change"]
        for cell in ch.get("cells") or [] if ch.get("type") in TEST_TYPES else []:
            cell["ids"] = ["d-" + refs[_ref(o)] if _ref(o) in refs else o for o in cell.get("ids") or []]
        if ch.get("type") in TEST_TYPES and ch.get("ads"):
            ch["ads"] = ["d-" + refs[_ref(o)] if _ref(o) in refs else o for o in ch["ads"]]
    pool = _items(items)
    for it, (probs, warns) in zip(items, _checks([it["change"] for it in items], d, pool)):
        c = it["change"]
        it["problems"], it["warnings"] = probs, warns
        try:
            it["summary"] = summarise(c, d, pool)
        except (KeyError, TypeError, ValueError):
            it["summary"] = json.dumps(c, ensure_ascii=False)
    with core._locked(acct()) as dr:  # no network inside the lock: the checks (landing pages too) ran above
        dr["items"].extend(items)
    return items


CHECK_WORKERS = 4  # draft items checked side by side (each reads its landing pages, cached per URL)


def _checks(changes, d, pool):
    """check() of several changes side by side -> [(problems, warnings)] in order. Raises what check() raised."""
    def one(c):
        try:
            return check(c, d, pool)
        except Exception as ex:  # noqa: BLE001 - raised again below, on the calling thread
            return ex
    out = _pmap(one, changes, CHECK_WORKERS)
    for r in out:
        if isinstance(r, BaseException):
            raise r
    return out


def validate():
    """Re-check every draft item against the cached Meta data (the local checks; Meta's own check, on live data, runs in
    the live preview). In auto mode the cache is first re-pulled when older than a minute."""
    d = load(max_age=60, wait=True)
    forget_links()  # an explicit Check reads the landing pages again (they may have changed)
    snap = core.draft(acct())["items"]  # checked outside the draft lock (landing pages are read over the network)
    pool = {it["id"]: it for it in snap}
    got = {it["id"]: (json.dumps(it["change"], sort_keys=True, default=str), r)
           for it, r in zip(snap, _checks([it["change"] for it in snap], d, pool))}
    results = []
    with core._locked(acct()) as dr:
        for it in dr["items"]:
            g = got.get(it["id"])
            if g and g[0] == json.dumps(it["change"], sort_keys=True, default=str):
                it["problems"], it["warnings"] = g[1]
            else:  # added or edited while the checks ran: its own check (from add) stays
                it.setdefault("problems", [])
                it.setdefault("warnings", [])
            results.append({"id": it["id"], "summary": it["summary"], "ok": not it["problems"], "problems": it["problems"], "warnings": it["warnings"]})
    return results


def _overlay(kind, out, campaign_id, adset_id):
    items = core.draft(acct())["items"]
    if not items:
        return
    by_id = {r["id"]: r for r in out}
    col_level = {"campaigns": "campaign", "adsets": "adset", "ads": "ad"}.get(kind)
    pool = {it["id"]: it for it in items}
    d = load()
    ad_rows = None
    for it in items:
        c, t = it["change"], it["change"].get("type")
        mark = {"draft_id": it["id"], "by": it["by"]}
        try:
            if t == meta_leadforms.TYPE:  # [leadforms] a new form shows in the Lead forms grid until it is pushed
                if kind == "leadforms":
                    out.insert(0, {"id": f"d-{it['id']}", "campaign_id": None, "ad_group_id": None, "lead_form": c.get("name"),
                                   "status": "Draft", "delivery": "draft", "leads": None, "created": "", "_new": mark,
                                   "questions": len(c.get("questions") or []), "note": GDPR_NOTE})
                continue
            if t == "meta_new_campaign":
                if kind == "campaigns" and not campaign_id and not adset_id:
                    out.insert(0, {"id": f"d-{it['id']}", "campaign_id": f"d-{it['id']}", "ad_group_id": None, "campaign": c.get("name"),
                                   "status": "Paused", "delivery": "draft", "objective": _st(str(c.get("objective", "")).replace("OUTCOME_", "")),
                                   "budget": float(c["daily_budget"]) if c.get("daily_budget") else None, "lifetime_budget": None,
                                   "budget_level": "Campaign (CBO)" if c.get("daily_budget") else "Ad sets", "bidding": "Lowest Cost Without Cap",
                                   "ad_sets": sum(1 for x in items if x["change"].get("campaign_id") == f"d-{it['id']}"), "ads": 0,
                                   "_new": mark, **dict.fromkeys(INS_KEYS)})
                continue
            if t == "meta_new_adset":
                if kind == "adsets" and (not campaign_id or str(campaign_id) == c.get("campaign_id")) and not adset_id:
                    camp = _camp_facts(c["campaign_id"], d, pool)
                    lo, hi = _ages(c)
                    tg = _apply_placements({"geo_locations": {"countries": c.get("countries") or []}, "age_min": lo or AGE_LO,
                                            "age_max": hi or AGE_HI}, c.get("placements") or {})
                    if c.get("advantage_audience"):
                        tg["targeting_automation"] = {"advantage_audience": 1}
                        if _age_range(c):
                            tg["age_range"] = _age_range(c)
                    out.insert(0, {"id": f"d-{it['id']}", "campaign_id": c["campaign_id"], "ad_group_id": f"d-{it['id']}",
                                   "campaign": camp["name"], "ad_set": c.get("name"), "status": "Paused", "delivery": "draft",
                                   "budget": None if camp["cbo"] else c.get("daily_budget"), "lifetime_budget": None, "cbo": camp["cbo"],
                                   "optimisation": _st(c.get("optimization_goal") or GOALS.get(camp["objective"], ("",))[0]),
                                   "end": c.get("end_date") or "", **_targeting(tg), "advantage_audience": bool(c.get("advantage_audience")),
                                   "_new": mark, **dict.fromkeys(INS_KEYS)})
                continue
            if t == "meta_new_ad":
                if kind == "ads" and (not adset_id or str(adset_id) == c["adset_id"]):
                    if ad_rows is None:
                        ad_rows = {r["id"]: r for r in rows(d, "ads")}
                    src = ad_rows.get(str(c.get("from_ad")), {})
                    aset = _adset_facts(c["adset_id"], d, pool)
                    camp_id = aset["campaign_id"]
                    if campaign_id and camp_id != str(campaign_id):
                        continue
                    m = _media_index().get(c.get("media_id") or "") or {}
                    row = {**{k: src.get(k) for k in ("format", "cta", "link", "headline", "description", "primary_text", "image", "thumbnail")},
                           "campaign": _camp_facts(camp_id, d, pool)["name"], "ad_set": aset["name"], "campaign_id": camp_id,
                           "ad_group_id": c["adset_id"], "id": f"d-{it['id']}", "ad": c["name"], "status": "Paused", "delivery": "draft",
                           "_new": mark, **{k: c[k] for k in ("primary_text", "headline", "description", "link", "cta") if c.get(k) is not None}}
                    if m:
                        row.update({"format": m["kind"].title(), "media_id": c["media_id"], "image": "", "thumbnail": ""})
                    v = _media_index().get(c.get("media_id_vertical") or "") or {}
                    if v:  # the 9:16 file for Stories and Reels
                        row.update({"media_id_vertical": c["media_id_vertical"], "media_vertical_name": v.get("name", ""),
                                    "media_name": m.get("name", "")})
                    if c.get("cards"):
                        row.update({"format": "Carousel", "media_id": c["cards"][0].get("media_id"), "image": "", "thumbnail": "",
                                    "cards": [{"index": i, **{k: x.get(k, "") for k in ("name", "description", "link", "media_id")}}
                                              for i, x in enumerate(c["cards"])]})
                    out.insert(0, row)
                continue
        except (KeyError, TypeError, ValueError):
            continue
        if c.get("level") != col_level or str(c.get("id")) not in by_id:
            continue
        r = by_id[str(c["id"])]
        r.setdefault("_draft", {})
        if t == "meta_status":
            r["_draft"]["status"] = {**mark, "value": c["status"].title()}
        elif t == "meta_budget":
            r["_draft"]["lifetime_budget" if c.get("lifetime") else "budget"] = {**mark, "value": float(c["budget"])}
        elif t == "meta_end":
            r["_draft"]["end"] = {**mark, "value": c["end_date"] or ""}
        elif t == "meta_rename":
            r["_draft"][{"campaign": "campaign", "adset": "ad_set", "ad": "ad"}[c["level"]]] = {**mark, "value": c["new_name"]}
        elif t == "meta_targeting":
            if any(c.get(k) for k in meta_audiences.AUD_KEYS):
                r["_draft"]["audiences"] = {**mark, "value": meta_audiences.targeting_words(c, d)}
            c = _norm_ctry(c)
            if _sets_ctry(c) and sorted(c["countries"]) != sorted((r.get("geo") or {}).get("countries") or []):
                r["_draft"]["countries"] = {**mark, "value": ", ".join(c["countries"]) or "None (regions / cities only)"}
                geo = dict((r.get("geo") or {}).get("raw") or {})
                geo["countries"] = c["countries"]
                r["_draft"]["locations"] = {**mark, "value": geo_countries.summary(geo)}
            try:
                lo, hi = _ages(c)
                rng = _age_range(c)
            except ValueError:
                lo = hi = rng = None
            if lo or hi:  # the side left out keeps its live value (never "-55" or "0-55")
                key = "age_control" if r.get("advantage_audience") else "age"
                m = re.match(r"\s*(\d*)\s*-\s*(\d*)", str(r.get(key) or ""))
                cur = (m.group(1), m.group(2)) if m else ("", "")
                r["_draft"][key] = {**mark, "value": f"{lo or cur[0] or AGE_LO}-{hi or cur[1] or AGE_HI}"}
            if rng:
                r["_draft"]["age"] = {**mark, "value": f"{rng[0]}-{rng[1]} (suggestion)"}
        elif t == "meta_placements":
            r["_draft"]["placements"] = {**mark, "value": _pl_text(c)}
        elif t == "meta_copy":
            for k in ("primary_text", "headline", "description", "link", "cta"):
                if c.get(k) is not None:
                    r["_draft"][k] = {**mark, "value": c[k]}
        elif t == "meta_carousel_copy":
            for k in ("primary_text", "link"):
                if c.get(k) is not None:
                    r["_draft"][k] = {**mark, "value": c[k]}
            if c.get("cards"):
                cards = json.loads(json.dumps(r.get("cards") or []))
                for x in c["cards"]:
                    if 0 <= int(x["index"]) < len(cards):
                        cards[x["index"]].update({k: v for k, v in x.items() if k in ("name", "description", "link", "cta")})
                r["_draft"]["cards"] = {**mark, "value": cards}
        elif t == "meta_feed_copy":
            for k in ("bodies", "titles", "descriptions", "link_urls"):
                if c.get(k) is not None:
                    r["_draft"][k] = {**mark, "value": c[k]}


# ---------- live: plan (validate_only) / push / undo ----------

# Speed (preview / push of hundreds of changes), safety unchanged:
# - live reads: one GET /?ids=a,b,c per level (campaign / ad set / ad, the ad's creative read inline with it) for the
#   whole plan, BATCH_IDS ids at a time, cached for that one plan only. Push still plans from scratch, so every item is
#   read live again right before it is sent. An id the batched read can't return falls back to its own GET (so a deleted
#   object still gets its own error, on its own item).
# - Meta's validate_only checks run WORKERS at a time on a thread pool. A pool rather than Graph batch requests
#   (POST / batch=[...]): every check stays its own call with its own answer and error, execution_options=validate_only
#   is passed exactly as before (not proven inside a batch), and a batch counts each request against the rate limit anyway.
# - push: phases stay in order (audiences -> campaigns -> ad sets -> ads -> edits -> tests); inside a phase the
#   independent writes run WORKERS at a time. Steps on the same Meta object (e.g. two budget edits on one ad set) and
#   media uploads stay in order, one at a time. A refusal stops new writes, waits for those already sent and rolls
#   back everything made, as before.
WORKERS = 8
BATCH_IDS = 50
LIVE_FIELDS = {"campaign": "name,status,objective,daily_budget,lifetime_budget,special_ad_categories",
               "adset": "name,status,daily_budget,lifetime_budget,end_time,targeting,campaign_id",
               "ad": "name,status,adset_id,creative{id,object_story_spec,asset_feed_spec,object_story_id,url_tags,degrees_of_freedom_spec}"}
EDIT_TYPES = ("meta_status", "meta_budget", "meta_end", "meta_rename", "meta_targeting", "meta_placements", "meta_copy",
              "meta_carousel_copy", "meta_feed_copy")
_plan_tls = threading.local()  # .live: {(level, id): live object} for the plan running on this thread, else None


def _copy(o):
    return json.loads(json.dumps(o))


def _seen(key, obj):
    """Note a live read for the item being planned (what a reused check is compared against)."""
    reads = getattr(_plan_tls, "reads", None)
    if reads is not None:
        reads[key] = json.dumps(obj, sort_keys=True, default=str)


def _live(level, oid):
    cache = getattr(_plan_tls, "live", None)
    key = (level, str(oid))
    if cache is None:
        return get(str(oid), fields=LIVE_FIELDS[level])
    if key not in cache:
        cache[key] = get(str(oid), fields=LIVE_FIELDS[level])
    _seen(key, cache[key])
    return _copy(cache[key])


def _live_reads(c):
    """(level, id) pairs ops_for(c) reads live."""
    t = c.get("type")
    if t == "meta_new_adset" and c.get("campaign_id") and not _ref(c["campaign_id"]):
        return [("campaign", str(c["campaign_id"]))]
    if t == "meta_new_ad" and c.get("from_ad"):
        return [("ad", str(c["from_ad"]))]
    if t in EDIT_TYPES and c.get("level") in LIVE_FIELDS and c.get("id") is not None:
        return [(c["level"], str(c["id"]))]
    return []


def _batched_reads(jobs, workers=None):
    """[(level, [ids], fields)] -> one GET /?ids=... per job, run side by side (WORKERS at a time; each still waits for
    its turn on the account's pacing). -> [answer dict, or the MetaError / exception it raised], in job order."""
    def one(job):
        _lvl, chunk, fields = job
        try:
            return get("", ids=",".join(chunk), fields=fields) or {}
        except Exception as ex:  # noqa: BLE001 - handed back to the caller, which decides
            return ex
    return _pmap(one, jobs, workers)


def _prefetch(changes, workers=None, touched=False):
    """Fill this plan's live cache: one GET /?ids=... per level and BATCH_IDS ids, the levels side by side.
    touched: also the objects each step touches (_touches), for reusing a preview's checks. Returns the reads made."""
    cache = _plan_tls.live
    want = {}
    for c in changes:
        for lvl, oid in _live_reads(c) + ((_touches(c) or []) if touched else []):
            if (lvl, oid) not in cache and oid not in want.setdefault(lvl, []):
                want[lvl].append(oid)
    jobs = []
    for lvl, ids in want.items():
        for i in range(0, len(ids), BATCH_IDS):
            chunk = ids[i:i + BATCH_IDS]
            if len(chunk) >= 2:  # one id: its own GET costs the same, and keeps its own error
                jobs.append((lvl, chunk, LIVE_FIELDS[lvl]))
    for (lvl, chunk, _f), got in zip(jobs, _batched_reads(jobs, workers)):
        if isinstance(got, BaseException):
            if isinstance(got, MetaError):
                continue  # Meta refuses the whole read when one id is gone: each item then reads on its own
            raise got
        for oid in chunk:
            if isinstance(got, dict) and isinstance(got.get(oid), dict):
                cache[(lvl, oid)] = got[oid]
    return len(jobs)


def _live_campaigns():
    """Active and paused campaigns (stand-ins for checking new ad sets in new campaigns), read once per plan."""
    cache = getattr(_plan_tls, "live", None)
    key = ("__campaigns", act())
    if cache is not None and key in cache:
        _seen(key, cache[key])
        return _copy(cache[key])
    got = get_all(f"{act()}/campaigns", fields="id,name,objective,daily_budget,lifetime_budget,special_ad_categories",
                  effective_status=["ACTIVE", "PAUSED"])
    if cache is not None:
        cache[key] = got
        _seen(key, got)
    return _copy(got)


def _in_account(fn):
    """fn for a worker thread: same ad account as the calling thread (use() is per thread)."""
    a = getattr(_cur, "act", None)

    def run(*args):
        if a:
            _cur.act = a
        return fn(*args)
    return run


def _pmap(fn, seq, workers=None, on_done=None):
    """[fn(x) for x in seq], `workers` at a time (1 = in order on this thread). on_done(i, result) runs on the calling
    thread as each one finishes. fn must not raise (return the exception instead)."""
    seq = list(seq)
    n = WORKERS if workers is None else max(1, int(workers))
    out = [None] * len(seq)
    if n == 1 or len(seq) < 2:
        for i, x in enumerate(seq):
            out[i] = fn(x)
            if on_done:
                on_done(i, out[i])
        return out
    import concurrent.futures as cf  # noqa: PLC0415
    run = _in_account(fn)
    with cf.ThreadPoolExecutor(max_workers=min(n, len(seq))) as ex:
        futs = {ex.submit(run, x): i for i, x in enumerate(seq)}
        for f in cf.as_completed(futs):
            out[futs[f]] = f.result()
            if on_done:
                on_done(futs[f], out[futs[f]])
    return out


def _money_txt(v, d=None):
    """A budget as Meta keeps it (minor units) -> account-currency text."""
    return _amount(int(v) / _cur_factor(d), d) if v not in (None, "") else "none"


def _clean_oss(oss):
    """Drop read-back fields Meta refuses when they are sent next to the field they were derived from."""
    ld, vd = oss.get("link_data"), oss.get("video_data")
    if ld:
        if ld.get("image_hash"):
            ld.pop("picture", None)  # picture is the read-back URL of image_hash; sending both is refused
        for ch in ld.get("child_attachments") or []:
            if ch.get("image_hash"):
                ch.pop("picture", None)
    if vd and vd.get("image_hash"):
        vd.pop("image_url", None)
    return oss


def _new_spec(cr, c):
    """A new object_story_spec from an existing creative with the draft's copy applied."""
    oss = json.loads(json.dumps(cr["object_story_spec"]))
    if "link_data" in oss:
        ld = oss["link_data"]
        for k, src in (("message", "primary_text"), ("name", "headline"), ("description", "description"), ("link", "link")):
            if c.get(src) is not None:
                ld[k] = c[src]
        if c.get("cta") or c.get("link"):
            cta = ld.setdefault("call_to_action", {"type": "LEARN_MORE"})
            if c.get("cta"):
                cta["type"] = c["cta"]
            if c.get("link") and "value" in cta:
                cta["value"]["link"] = c["link"]
        for x in c.get("cards") or []:  # carousel cards (meta_carousel_copy)
            ch = ld["child_attachments"][int(x["index"])]
            for k in ("name", "description", "link"):
                if x.get(k) is not None:
                    ch[k] = x[k]
            if x.get("cta") or x.get("link"):
                cta = ch.setdefault("call_to_action", {"type": (ld.get("call_to_action") or {}).get("type", "LEARN_MORE")})
                if x.get("cta"):
                    cta["type"] = x["cta"]
                if x.get("link"):
                    cta.setdefault("value", {})["link"] = x["link"]
    else:
        vd = oss["video_data"]
        for k, src in (("message", "primary_text"), ("title", "headline"), ("link_description", "description")):
            if c.get(src) is not None:
                vd[k] = c[src]
        cta = vd.setdefault("call_to_action", {"type": "LEARN_MORE", "value": {}})
        if c.get("cta"):
            cta["type"] = c["cta"]
        if c.get("link"):
            cta.setdefault("value", {})["link"] = c["link"]
    return _clean_oss(oss)


def _new_feed(feed, c):
    """asset_feed_spec with the draft's text lists (meta_feed_copy). Extra fields on each entry (e.g. adlabels) are kept."""
    f = json.loads(json.dumps(feed))
    for k, field in (("bodies", "text"), ("titles", "text"), ("descriptions", "text"), ("link_urls", "website_url")):
        if c.get(k) is None:
            continue
        old = f.get(k) or []
        f[k] = [{**(old[i] if i < len(old) else {}), field: v} for i, v in enumerate(c[k])]
    if f.get("images"):
        f["images"] = [{k: v for k, v in im.items() if k in ("hash", "adlabels")} for im in f["images"]]
    if f.get("videos"):
        f["videos"] = [{k: v for k, v in vi.items() if k in ("video_id", "thumbnail_hash", "thumbnail_url", "adlabels")}
                       for vi in f["videos"]]
    return f


# ---------- Marketing API v27: say every new default out loud, so nothing turns on without the user ----------
# v27.0 (Meta, 4 November 2026) turns two things on when a request leaves them out. Studio always sends them:
#  - ad sets: "Reach more people across other mobile devices" (targeting_automation.individual_setting.device) turns on
#    for eligible ad sets that leave it out. Studio sends 0, or keeps what the ad set already has.
#  - creatives: Meta may switch Product showcase on (product_extensions) for a creative that leaves it out. Studio sends
#    OPT_OUT, or keeps what the source creative already has.
# advantage_audience is still always set on new ad sets (0 or 1, from the draft).

def _pin_device(tg):
    """A copy of targeting with targeting_automation.individual_setting.device and targeting_automation
    .advantage_audience set: each kept as it is, else 0 (off)."""
    tg = json.loads(json.dumps(tg or {}))
    ta = tg.get("targeting_automation") if isinstance(tg.get("targeting_automation"), dict) else {}
    ind = ta.get("individual_setting") if isinstance(ta.get("individual_setting"), dict) else {}
    if ind.get("device") is None:
        ind["device"] = 0
    tg["targeting_automation"] = {**ta, "advantage_audience": ta.get("advantage_audience") or 0, "individual_setting": ind}
    return tg


def _pin_showcase(p):
    """Creative params with degrees_of_freedom_spec.creative_features_spec.product_extensions set: kept as it is,
    else OPT_OUT (Product showcase off, as before v27). Returns p (changed in place on a deep copy of the spec)."""
    dof = json.loads(json.dumps(p.get("degrees_of_freedom_spec") or {}))
    cfs = dof.get("creative_features_spec") if isinstance(dof.get("creative_features_spec"), dict) else {}
    if not cfs.get("product_extensions"):
        cfs["product_extensions"] = {"enroll_status": "OPT_OUT"}
    dof["creative_features_spec"] = cfs
    p["degrees_of_freedom_spec"] = dof
    return p


def _creative_params(cr, c, name):
    if cr.get("asset_feed_spec"):  # the texts live in the feed spec; the story spec only carries page, media and link
        p = {"name": name[:100], "object_story_spec": _clean_oss(json.loads(json.dumps(cr["object_story_spec"]))),
             "asset_feed_spec": _new_feed(cr["asset_feed_spec"], c)}
    else:
        p = {"name": name[:100], "object_story_spec": _new_spec(cr, c)}
    if cr.get("url_tags"):
        p["url_tags"] = cr["url_tags"]
    if cr.get("degrees_of_freedom_spec"):
        p["degrees_of_freedom_spec"] = cr["degrees_of_freedom_spec"]
    return _pin_showcase(p)


def _identity(src_cr=None, need_ig=False):
    """page_id (+ instagram_user_id) for a new creative: from the source ad, else the pair most ads in the account use.
    need_ig: only pairs with an Instagram account count (an Instagram boost), even when most ads have none."""
    if src_cr and src_cr.get("object_story_spec", {}).get("page_id"):
        o = src_cr["object_story_spec"]
        return {k: o[k] for k in ("page_id", "instagram_user_id") if o.get(k)}
    pairs = collections.Counter()
    igs = collections.defaultdict(collections.Counter)  # page -> the Instagram accounts its ads use
    for a in load()["ads"]:
        o = (a.get("creative") or {}).get("object_story_spec") or {}
        if o.get("page_id") and o.get("instagram_user_id"):
            igs[o["page_id"]][o["instagram_user_id"]] += 1
        if o.get("page_id") and (o.get("instagram_user_id") or not need_ig):
            pairs[(o["page_id"], o.get("instagram_user_id"))] += 1
    if pairs:
        page, ig = pairs.most_common(1)[0][0]
        # a new ad runs on Instagram placements too, and Meta refuses it at create without an Instagram account
        # ("Instagram account is missing"), even when most older ads in the account carry none: use the one the
        # page's other ads use
        ig = ig or (igs[page].most_common(1)[0][0] if igs[page] else None)
        return {"page_id": page, **({"instagram_user_id": ig} if ig else {})}
    return {"page_id": _page_for_account()}


def _set_media(p, kind, ref):
    oss = p["object_story_spec"]
    if kind == "image":
        oss["link_data"]["image_hash"] = ref["hash"]
    else:
        vd = oss["video_data"]
        vd["video_id"] = ref["video_id"]
        vd.pop("image_hash", None)
        vd.pop("image_url", None)
        if ref.get("image_hash"):
            vd["image_hash"] = ref["image_hash"]
        elif ref.get("image_url"):
            vd["image_url"] = ref["image_url"]
    return p


def _media_creative(c, src_cr, kind, name):
    """Creative params for a new ad built from an uploaded file (media filled in by _set_media)."""
    base = creative_text(src_cr) if src_cr else {}
    txt = {k: c[k] if c.get(k) is not None else base.get(k, "") for k in ("primary_text", "headline", "description", "link", "cta")}
    cta = {"type": txt["cta"] or "LEARN_MORE", "value": {"link": txt["link"]}}
    oss = _identity(src_cr)
    if kind == "image":
        oss["link_data"] = {k: v for k, v in (("link", txt["link"]), ("message", txt["primary_text"]), ("name", txt["headline"]),
                                              ("description", txt["description"]), ("call_to_action", cta)) if v}
    else:
        oss["video_data"] = {k: v for k, v in (("message", txt["primary_text"]), ("title", txt["headline"]),
                                               ("link_description", txt["description"]), ("call_to_action", cta)) if v}
    p = {"name": name[:100], "object_story_spec": oss}
    for k in ("url_tags", "degrees_of_freedom_spec"):
        if src_cr and src_cr.get(k):
            p[k] = src_cr[k]
    return _pin_showcase(p)


# ---------- placement asset customisation: a main file (4:5) for feeds, a vertical file (9:16) for Stories and Reels ----------
# meta_new_ad with media_id + media_id_vertical -> ONE ad whose creative carries both files in an asset_feed_spec, with
# asset_customization_rules choosing the file per placement (Meta's placement asset customisation, as Ads Manager's
# "Customise by placement"). Rules, in priority order: the vertical file in Stories and Reels; the main file in the
# feed-type placements; a catch-all rule (empty customization_spec) with the main file everywhere else (Audience Network,
# Messenger, anything Meta adds later). The ad set keeps its (Advantage+) placements. Without media_id_vertical none
# of this runs.
VERT_LABEL, MAIN_LABEL = "studio_vertical", "studio_main"
VERTICAL_SPEC = {"publisher_platforms": ["facebook", "instagram"], "facebook_positions": ["story", "facebook_reels"],
                 "instagram_positions": ["story", "reels", "profile_reels"]}
MAIN_POSITIONS = {"facebook": ["feed", "marketplace", "video_feeds", "search"],
                  "instagram": ["stream", "explore", "profile_feed", "ig_search"]}
MAIN_IMAGE_EXTRA = {"facebook": ["right_hand_column"], "instagram": ["explore_home"]}  # placements that take images only
VERTICAL_RATIO = (0.54, 0.59)  # 9:16 is 0.5625


def _main_spec(kind):
    extra = MAIN_IMAGE_EXTRA if kind == "image" else {"facebook": [], "instagram": []}
    return {"publisher_platforms": ["facebook", "instagram"],
            "facebook_positions": MAIN_POSITIONS["facebook"] + extra["facebook"],
            "instagram_positions": MAIN_POSITIONS["instagram"] + extra["instagram"]}


def _placement_creative(c, kind, name):
    """Creative params for a new ad with a main and a vertical file (media filled in by _set_feed_media). A lead ad
    (lead_form_id) gets its form in the feed's call_to_actions (meta_leadforms.set_feed_form, via _with_form)."""
    lab = "image_label" if kind == "image" else "video_label"
    cta = c.get("cta") or (meta_leadforms.DEFAULT_CTA if c.get("lead_form_id") else "LEARN_MORE")
    feed = {"ad_formats": ["SINGLE_IMAGE" if kind == "image" else "SINGLE_VIDEO"], "optimization_type": "PLACEMENT",
            ("images" if kind == "image" else "videos"): [{"adlabels": [{"name": MAIN_LABEL}]}, {"adlabels": [{"name": VERT_LABEL}]}],
            "bodies": [{"text": c.get("primary_text") or ""}], "titles": [{"text": c.get("headline") or ""}],
            "link_urls": [{"website_url": c.get("link") or meta_leadforms.PLACEHOLDER_LINK}], "call_to_action_types": [cta],
            "asset_customization_rules": [
                {"customization_spec": json.loads(json.dumps(VERTICAL_SPEC)), lab: {"name": VERT_LABEL}, "priority": 1},
                {"customization_spec": _main_spec(kind), lab: {"name": MAIN_LABEL}, "priority": 2},
                {"customization_spec": {}, lab: {"name": MAIN_LABEL}, "priority": 3}]}
    if c.get("description"):
        feed["descriptions"] = [{"text": c["description"]}]
    return _pin_showcase({"name": name[:100], "object_story_spec": _identity(), "asset_feed_spec": feed})


def _set_feed_media(p, kind, label, ref):
    """Put an uploaded file (or a stand-in) into the asset_feed_spec entry with that adlabel. Returns p."""
    for e in p["asset_feed_spec"]["images" if kind == "image" else "videos"]:
        if any(x.get("name") == label for x in e.get("adlabels") or []):
            for k in ("hash", "video_id", "thumbnail_hash", "thumbnail_url"):
                e.pop(k, None)
            if kind == "image":
                e["hash"] = ref["hash"]
            else:
                e["video_id"] = ref["video_id"]
                if ref.get("image_hash"):
                    e["thumbnail_hash"] = ref["image_hash"]
                elif ref.get("image_url"):
                    e["thumbnail_url"] = ref["image_url"]
            return p
    raise ValueError(f"the creative has no {kind} labelled {label}")


def _vertical_problems(c):
    """media_id_vertical on a new ad: only with media_id (no copy, no carousel), in the media index, the same kind."""
    if not c.get("media_id_vertical"):
        return []
    if c.get("from_ad") or c.get("cards"):
        return ["media_id_vertical (a 9:16 file for Stories and Reels) works only with media_id: leave out from_ad and cards"]
    if not c.get("media_id"):
        return ["media_id_vertical needs media_id too (the main 4:5 file for feeds)"]
    idx = _media_index()
    v, m = idx.get(c["media_id_vertical"]), idx.get(c["media_id"])
    if not v:
        return ["media_id_vertical not found: upload the file again"]
    if m and m.get("kind") != v.get("kind"):
        return [f"media_id_vertical must be the same kind as media_id (both images or both videos), "
                f"not {m.get('kind')} + {v.get('kind')}"]
    return []


def _vertical_warnings(c, tg):
    """Size / aspect / length of the vertical file in Stories and Reels, and whether the ad set shows there at all."""
    vid = c["media_id_vertical"]
    out = media_warnings(vid, tg, "vertical file", skip=("feed",))
    try:
        f, kind = media_facts(vid), media_info(vid)["kind"]
    except Exception:  # noqa: BLE001 - warnings only
        return out
    w, h = f.get("width"), f.get("height")
    if w and h and not VERTICAL_RATIO[0] <= w / h <= VERTICAL_RATIO[1] and not any("full screen is 9:16" in x for x in out):
        out.append(f"vertical file: the {kind} is {w}x{h}, not 9:16 (e.g. 1080x1920), so Stories and Reels crop it "
                   "or show it with space around it")
    groups = _groups(tg)
    if groups is not None and not groups & {"story", "reels"}:
        out.append("the ad set does not show in Stories or Reels, so the vertical file is never shown: "
                   "use Advantage+ placements (or turn on Stories and Reels) on the ad set")
    return out


CAROUSEL_CARDS = (2, 10)


def _carousel_problems(c):
    """A new carousel (meta_new_ad with cards): 2-10 cards, each an uploaded image with a headline and a link."""
    out = []
    cards = c.get("cards")
    if not isinstance(cards, list) or not CAROUSEL_CARDS[0] <= len(cards) <= CAROUSEL_CARDS[1]:
        return [f"a carousel needs {CAROUSEL_CARDS[0]}-{CAROUSEL_CARDS[1]} cards"]
    if c.get("from_ad") or c.get("media_id"):
        out.append("a carousel takes its images from cards: leave out from_ad and media_id")
    for k in ("link", "primary_text"):
        if not c.get(k):
            out.append(f"a new carousel needs {k} (the ad's text and its 'see more' link)")
    idx = _media_index()
    for i, x in enumerate(cards):
        if not isinstance(x, dict):
            out.append(f"card {i + 1}: must be an object")
            continue
        m = idx.get(x.get("media_id") or "")
        if not m:
            out.append(f"card {i + 1}: media_id not found: upload the file again")
        elif m.get("kind") != "image":
            out.append(f"card {i + 1}: carousel cards are images only (videos not available yet)")
        for k in ("name", "link"):
            if not x.get(k):
                out.append(f"card {i + 1}: needs {k}")
    return out


def _carousel_creative(c, name):
    """Creative params for a new carousel; each card's image_hash is filled in at push (or by a stand-in to check).
    The cards stay in the order given (multi_share_optimized off) and Meta adds no end card."""
    cta_type = c.get("cta") or "LEARN_MORE"
    kids = []
    for x in c["cards"]:
        ch = {"link": x["link"], "name": x["name"],
              "call_to_action": {"type": x.get("cta") or cta_type, "value": {"link": x["link"]}}}
        if x.get("description"):
            ch["description"] = x["description"]
        kids.append(ch)
    oss = _identity()
    oss["link_data"] = {"link": c["link"], "message": c["primary_text"], "child_attachments": kids,
                        "multi_share_optimized": False, "multi_share_end_card": False,
                        "call_to_action": {"type": cta_type, "value": {"link": c["link"]}}}
    return _pin_showcase({"name": name[:100], "object_story_spec": oss})


_stand_in_mem = {}  # (account, "video") -> the verified stand-in (or None): one round of GETs per account, not per ad


def _stand_in_media(kind):
    """An image hash / video already in the account, used only to let Meta validate a creative before the upload.
    A video is verified with one GET first: an old ad's video may be gone from Meta (source post deleted, permission
    lost), and a dead stand-in fails the check for an ad whose own upload is fine. The first live one is kept per
    account; none alive -> None, and the caller skips the check (Meta still checks the real creative at push)."""
    if kind == "image":  # image hashes live in the ad account's own library and do not go away
        for a in load()["ads"]:
            o = (a.get("creative") or {}).get("object_story_spec") or {}
            ld = o.get("link_data") or {}
            if ld.get("image_hash") and not ld.get("child_attachments"):
                return {"hash": ld["image_hash"]}
        return None
    key = (act(), kind)
    if key not in _stand_in_mem:
        _stand_in_mem[key] = next((ref for ref in _stand_in_videos() if _video_alive_mem(ref["video_id"])), None)
    return _stand_in_mem[key]


def _media_key(kind, ref):
    return (ref or {}).get("hash") if kind == "image" else (ref or {}).get("video_id")


def _stand_ins(kind, n, exclude=()):
    """Up to n DIFFERENT stand-ins of this kind (see _stand_in_media), none of them in exclude. Fewer when the
    account has fewer: the caller then skips Meta's check for that ad (Meta still checks it at push)."""
    out, seen = [], set(exclude)
    if n <= 0:
        return out
    if kind == "image":
        for a in load()["ads"]:
            o = (a.get("creative") or {}).get("object_story_spec") or {}
            ld = o.get("link_data") or {}
            h = ld.get("image_hash")
            if h and not ld.get("child_attachments") and h not in seen:
                seen.add(h)
                out.append({"hash": h})
                if len(out) == n:
                    break
        return out
    first = _stand_in_media(kind)
    if first and first["video_id"] not in seen:
        seen.add(first["video_id"])
        out.append(first)
    if len(out) < n:
        tried = 0
        for ref in _stand_in_videos():
            if ref["video_id"] in seen:
                continue
            seen.add(ref["video_id"])
            if _video_alive_mem(ref["video_id"]):
                out.append(ref)
                if len(out) == n:
                    break
            tried += 1
            if tried >= STAND_IN_TRIES:  # never walk the whole account: Meta's check is then skipped for this ad
                break
    return out


STAND_IN_TRIES = 8   # candidate videos looked up per ad at most (the answers are remembered, see _video_alive_mem)
_alive_mem = {}      # (ad account, video id) -> alive, for this process: one GET per video, not one per ad per plan


def _video_alive_mem(video_id):
    key = (act(), str(video_id))
    if key not in _alive_mem:
        _alive_mem[key] = _video_alive(video_id)  # a rate limit raises and is not remembered
    return _alive_mem[key]


def _stand_in_videos():
    seen = set()  # many ads share one video: each video once
    for a in load()["ads"]:
        vd = ((a.get("creative") or {}).get("object_story_spec") or {}).get("video_data") or {}
        if vd.get("video_id") and (vd.get("image_hash") or vd.get("image_url")) and vd["video_id"] not in seen:
            seen.add(vd["video_id"])
            yield {"video_id": vd["video_id"], "image_hash": vd.get("image_hash"), "image_url": vd.get("image_url")}


def _video_alive(video_id):
    """One GET: False when the video is gone from Meta or not visible to this token (never guessed from the cache)."""
    try:
        st = get(str(video_id), fields="status").get("status") or {}
    except MetaError as ex:
        if ex.transient or ex.rate_limited:
            raise
        return False
    return st.get("video_status") != "error"


def _any_creative(adset_id):
    """A creative id already used in the ad set (or the account), only for Meta's validate_only check of a new ad."""
    ads = load()["ads"]
    for a in [x for x in ads if x.get("adset_id") == str(adset_id)] + ads:
        if (a.get("creative") or {}).get("id"):
            return a["creative"]["id"]
    return None


_pixel_mem = {}


def _pixel():
    if act() not in _pixel_mem:
        px = get_all(f"{act()}/adspixels", fields="id,name")
        if not px:
            raise ValueError("this ad account has no Meta pixel: pick a non-conversion optimisation goal")
        _pixel_mem[act()] = px[0]["id"]
    return _pixel_mem[act()]


def _apply_placements(tg, pl):
    """Merge placement settings into a targeting object. Advantage+ placements = no platform/position lists."""
    tg = json.loads(json.dumps(tg or {}))
    if pl.get("advantage", not pl.get("publisher_platforms")):
        for k in PLACEMENT_KEYS + ("device_platforms",):
            tg.pop(k, None)
        return tg
    for k in PLACEMENT_KEYS:
        tg.pop(k, None)
    tg["publisher_platforms"] = list(pl["publisher_platforms"])
    for k in PLACEMENT_KEYS[1:]:
        if pl.get(k):
            tg[k] = list(pl[k])
    return tg


def _wider(old_tg, new_tg):
    """Do the new placements reach places the old ones did not?"""
    if not new_tg.get("publisher_platforms"):
        return bool(old_tg.get("publisher_platforms"))
    if not old_tg.get("publisher_platforms"):
        return False
    if set(new_tg["publisher_platforms"]) - set(old_tg["publisher_platforms"]):
        return True
    for k in PLACEMENT_KEYS[1:]:
        if old_tg.get(k) and (not new_tg.get(k) or set(new_tg[k]) - set(old_tg[k])):
            return True
    return False


def _media_slot(m):
    """The upload of a stored file to this ad account, fit to fill a creative now (a video needs its thumbnail), else None."""
    have = (m.get("uploads") or {}).get(act())
    slot = have if have and (m["kind"] == "image" or have.get("image_url") or have.get("image_hash")) else None
    if slot and m["kind"] == "video" and slot.get("video_id") and not slot.get("image_hash"):
        try:  # the saved thumbnail URL may have expired: Meta's check gets a fresh one (push reads it again too)
            slot = {**slot, "image_url": _thumb_url(slot["video_id"])}
        except Exception:  # noqa: BLE001 - only for the check: the saved URL is tried as before
            pass
    return slot


def _placement_step(c, base, where, aref):
    """The push step of a new ad with a main (feeds) and a vertical (Stories and Reels) file. Both are uploaded at push
    (or reused when already in the ad account's library); Meta's check uses a stand-in for a file not uploaded yet."""
    m, v = media_info(c["media_id"]), media_info(c["media_id_vertical"])
    kind = m["kind"]
    cr = _placement_creative(c, kind, c["name"] + " (Studio)")
    line = (f'new ad "{c["name"]}" (Paused) in {where} with {kind} "{m["name"]}" in feeds and vertical {kind} "{v["name"]}" '
            "in Stories and Reels (one ad, a file per placement)")
    check_creative, used_stand_in, pending = True, None, 0
    # Meta refuses an asset_feed_spec that holds the same image twice ("Duplicates of ad asset values are not
    # allowed"), so the two files need two DIFFERENT stand-ins (and never the same one as an uploaded file).
    slots = [_media_slot(f) for f in (m, v)]
    taken = {_media_key(kind, s) for s in slots if s}
    spare = iter(_stand_ins(kind, len([s for s in slots if not s]), exclude=taken))
    for label, slot in ((MAIN_LABEL, slots[0]), (VERT_LABEL, slots[1])):
        if slot:
            _set_feed_media(cr, kind, label, slot)
            continue
        pending += 1
        stand_in = next(spare, None)
        if stand_in:
            used_stand_in = kind
            _set_feed_media(cr, kind, label, stand_in)
        else:
            check_creative = False
    if not pending:
        line += " (both already in the ad account's media library)"
    elif check_creative:
        line += (f"; {'both files are' if pending == 2 else 'a file is'} uploaded to the ad account's media library at push "
                 f"(an upload can't be test-run, so Meta checked the ad with a stand-in {kind} from the account)")
    else:
        line += f"; the {kind}s are uploaded at push and Meta checks the creative then"
    if kind == "video" and pending:
        line += ". Video: Studio waits for Meta to finish processing each one (up to 10 minutes each)"
    return {**base, "line": line, "creative": cr, "media_id": c["media_id"], "media_kind": kind,
            "media_id_vertical": c["media_id_vertical"], "check_creative": check_creative, "stand_in": used_stand_in,
            "source_creative": None if aref else _any_creative(c["adset_id"])}


def _with_form(step, c, items):
    """[leadforms] A new ad that opens a lead form: the creative's button points at the form. A form that is new in this
    draft does not exist yet, so Meta checks the creative with a form already on the Page as a stand-in and the push
    fills in the new form's id (lead_form_ref)."""
    fid = c.get("lead_form_id")
    if not fid:
        return step
    me = sys.modules[__name__]
    cr = step["creative"]
    if step.get("media_id_vertical"):  # a main + vertical pair: the form goes in the feed's call_to_actions
        return _with_feed_form(step, c, items, fid, me)
    if cr.get("asset_feed_spec"):
        raise ValueError("this ad has several texts (a feed spec): Studio can't add a lead form to it yet; use an uploaded file")
    if "object_story_spec" not in cr:
        raise ValueError("this ad's format can't carry a lead form")
    fref = _ref(fid)
    cta = c.get("cta") or (None if c.get("from_ad") else meta_leadforms.DEFAULT_CTA)  # a copy keeps its button when it fits
    if fref:
        stand = meta_leadforms.stand_in(me)
        meta_leadforms.set_form(cr["object_story_spec"], stand or "0", cta)
        step["lead_form_ref"] = fref
        if stand and step.get("check_creative", True):
            step["stand_in"] = step.get("stand_in") or "lead form"
            step["line"] += "; opens the new lead form (Meta checked the ad with a form already on the Page as a stand-in)"
        else:
            step["check_creative"] = False
            step["line"] += "; opens the new lead form (Meta checks the ad at push, once the form exists)"
    else:
        meta_leadforms.set_form(cr["object_story_spec"], fid, cta)
        step["line"] += "; opens " + meta_leadforms.form_name(me, fid, items if items is not None else _items())
    return step


def _with_feed_form(step, c, items, fid, me):
    feed = step["creative"]["asset_feed_spec"]
    cta = c.get("cta") or meta_leadforms.DEFAULT_CTA
    fref = _ref(fid)
    if fref:
        stand = meta_leadforms.stand_in(me)
        meta_leadforms.set_feed_form(feed, stand or "0", cta)
        step["lead_form_ref"] = fref
        if stand and step.get("check_creative", True):
            step["stand_in"] = step.get("stand_in") or "lead form"
            step["line"] += "; opens the new lead form (Meta checked the ad with a form already on the Page as a stand-in)"
        else:
            step["check_creative"] = False
            step["line"] += "; opens the new lead form (Meta checks the ad at push, once the form exists)"
    else:
        meta_leadforms.set_feed_form(feed, fid, cta)
        step["line"] += "; opens " + meta_leadforms.form_name(me, fid, items if items is not None else _items())
    return step


RECHECK = ("meta_audience", "meta_targeting", "meta_placements")  # [audiences] re-checked at preview / push
PHASE = {"audience": -1, "leadform": -1, "new_campaign": 0, "new_adset": 1, "new_ad": 2, "study": 4, "study_end": 5, "audience_delete": 6}  # edits: 3


def ops_for(c, items=None):
    """Draft change -> list of steps. Each step: {line, kind, ...} with what to do, how to check it and how to undo it.
    Steps that create objects carry "refs" ({param: draft item id}) that the push fills with ids made earlier in it."""
    t = c["type"]
    if t in ("meta_targeting", "meta_new_adset"):
        c = _norm_ctry(c)  # the plan sends exactly what check() saw (string or lower-case codes too)
    for k in _not_yet(c):  # never Active through a test, never a copy: refused here too, whatever the draft says
        raise ValueError(f"{k}: {NOT_YET[k]}")
    if t in TEST_TYPES:
        import meta_tests  # noqa: PLC0415
        steps = meta_tests.ops_for(c, items if items is not None else _items())
        for s in steps:
            s["needs"] = meta_tests.refs(c)
        return steps
    if t == meta_audiences.TYPE:  # [audiences] reads only here; nothing reaches Meta before Push live
        return meta_audiences.ops_for(c, sys.modules[__name__])
    if t == meta_leadforms.TYPE:  # [leadforms] no Meta call here; the form is made at push
        bad = meta_leadforms.check(c, sys.modules[__name__])[0]
        if bad:  # checked again: a synced or merged draft never went through add()
            raise ValueError("; ".join(bad))
        return meta_leadforms.ops_for(c, sys.modules[__name__])
    if t == "meta_new_campaign":
        d = load()
        p = {"name": c["name"], "objective": c["objective"], "status": "PAUSED", "special_ad_categories": c.get("special_ad_categories") or []}
        if c.get("daily_budget"):
            p.update(daily_budget=_minor(c["daily_budget"], d), bid_strategy="LOWEST_COST_WITHOUT_CAP")
            b = f"campaign budget {_amount(c['daily_budget'], d)}/day"
        else:
            p["is_adset_budget_sharing_enabled"] = False
            b = "budgets on the ad sets"
        return [{"kind": "create", "phase": "new_campaign", "edge": "campaigns", "params": p, "refs": {},
                 "line": f'new campaign "{c["name"]}" ({_st(c["objective"].replace("OUTCOME_", ""))}, {b}), created Paused',
                 "spend": f"new campaign budget {_amount(c['daily_budget'], d)}/day (Paused until you switch it on)" if c.get("daily_budget") else ""}]
    if t == "meta_new_adset":
        items = items if items is not None else _items()
        d = load()
        cref = _ref(c["campaign_id"])
        if cref:
            camp = _camp_facts(c["campaign_id"], d, items)
        else:
            lc = _live("campaign", c["campaign_id"])
            camp = {"name": lc["name"], "objective": lc.get("objective"),
                    "cbo": _has_budget(lc.get("daily_budget")) or _has_budget(lc.get("lifetime_budget")),
                    "special_ad_categories": lc.get("special_ad_categories") or []}
        obj = camp["objective"]
        bad = (["the new ad set needs at least one country"] if not c["countries"] else []) + geo_countries.code_problems(c["countries"])
        if bad:  # checked again here: a synced or merged draft never went through add()
            raise ValueError("; ".join(bad))
        goal = c.get("optimization_goal") or GOALS.get(obj, ("LINK_CLICKS",))[0]
        lo, hi = _ages(c)  # read exactly as check() reads them (None, "" and 0 = the default)
        rng = _age_range(c)
        bad = _age_problems(lo, hi, rng, {}, bool(c.get("advantage_audience")), camp.get("special_ad_categories"))
        if bad:
            raise ValueError("; ".join(bad))
        tg = {"geo_locations": {"countries": c["countries"]}, "age_min": lo or AGE_LO, "age_max": hi or AGE_HI,
              "targeting_automation": {"advantage_audience": 1 if c.get("advantage_audience") else 0}}
        if rng and c.get("advantage_audience"):
            tg["age_range"] = rng
        tg = _pin_device(_apply_placements(tg, c.get("placements") or {}))
        p = {"name": c["name"], "status": "PAUSED", "billing_event": "IMPRESSIONS", "optimization_goal": goal, "targeting": tg}
        if not cref:
            p["campaign_id"] = str(c["campaign_id"])
        if goal == "OFFSITE_CONVERSIONS":
            ev = c.get("conversion_event") or DEFAULT_EVENT.get(obj, "PURCHASE")
            px = c.get("pixel_id") or _pixel()
            p["promoted_object"] = ({"pixel_id": px, "custom_event_type": ev.upper()} if ev.upper() in STD_EVENTS
                                    else {"pixel_id": px, "custom_event_type": "OTHER", "custom_event_str": ev})
        elif goal == "LEAD_GENERATION":  # instant form ad set: the form opens on the ad itself
            p["promoted_object"] = {"page_id": _page_for_account(d)}
            p["destination_type"] = "ON_AD"
        if c.get("start_date") and dt.date.fromisoformat(c["start_date"]) > dt.date.today():
            p["start_time"] = f"{c['start_date']}T00:00:00+0000"
        if c.get("end_date"):
            p["end_time"] = f"{c['end_date']}T23:59:00+0000"
        if c.get("start_at"):  # an exact moment with its offset (e.g. a sale that opens at noon Bangkok time)
            p["start_time"] = _meta_moment(c["start_at"])
        if c.get("end_at"):
            p["end_time"] = _meta_moment(c["end_at"])
        spend = ""
        if not camp["cbo"]:
            p.update(daily_budget=_minor(c["daily_budget"], d), bid_strategy="LOWEST_COST_WITHOUT_CAP")
            spend = f"new ad set budget {_amount(c['daily_budget'], d)}/day (Paused until you switch it on)"
        line = (f'new ad set "{c["name"]}" in campaign "{camp["name"]}" ({_st(goal)}, '
                f'{"campaign budget" if camp["cbo"] else "daily " + _amount(c["daily_budget"], d)}, '
                f'{", ".join(c["countries"])}, age {_age_text(tg)}, {_pl_text(c.get("placements"))}'
                f'{", runs " + (c.get("start_at") or c.get("start_date") or "now") + " to " + (c.get("end_at") or c.get("end_date") or "no end") if any(c.get(k) for k in ("start_at", "end_at", "start_date", "end_date")) else ""}), created Paused')
        step = {"kind": "create", "phase": "new_adset", "edge": "adsets", "params": p, "refs": {"campaign_id": cref} if cref else {},
                "line": line, "spend": spend}
        if cref:  # Meta can only check an ad set against a campaign that exists: borrow a similar one for the check
            cats = sorted(items[cref]["change"].get("special_ad_categories") or [])
            live_camps = _live_campaigns()
            twin = next((x for x in live_camps if x.get("objective") == obj and sorted(x.get("special_ad_categories") or []) == cats
                         and (_has_budget(x.get("daily_budget")) or _has_budget(x.get("lifetime_budget"))) == camp["cbo"]), None)
            if twin:
                step["check_params"] = {**p, "campaign_id": twin["id"]}
                step["line"] += f' (Meta checked it against campaign "{twin["name"]}" as a stand-in, as the new campaign does not exist yet)'
            else:
                step["check_params"] = None
                step["line"] += " (Meta can only check it once the new campaign exists, so at push)"
        return [step]
    if t == "meta_new_ad":
        try:
            aset = _adset_facts(c["adset_id"], load(), items if items is not None else _items())
        except ValueError:
            aset = {}
        bad = _new_ad_goal_problems(c, aset)
        if bad:
            raise ValueError("; ".join(bad))
        src_cr = _live("ad", c["from_ad"])["creative"] if c.get("from_ad") else None
        aref = _ref(c["adset_id"])
        if aref:
            where = f'new ad set "{(items if items is not None else _items()).get(aref, {}).get("change", {}).get("name", c["adset_id"])}"'
        else:
            where = f"ad set {c['adset_id']}"
        base = {"kind": "new_ad", "phase": "new_ad", "adset": None if aref else str(c["adset_id"]), "adset_ref": aref, "name": c["name"]}
        if c.get("cards"):
            cr = _carousel_creative(c, c["name"] + " (Studio)")
            mids = [x["media_id"] for x in c["cards"]]
            have = [(media_info(m).get("uploads") or {}).get(act()) for m in mids]
            line = f'new carousel ad "{c["name"]}" (Paused) in {where} with {len(mids)} cards'
            check_creative, used_stand_in = True, None
            if all(h and h.get("hash") for h in have):
                for ch, h in zip(cr["object_story_spec"]["link_data"]["child_attachments"], have):
                    ch["image_hash"] = h["hash"]
                line += " (images already in the ad account's media library)"
            else:
                stand_in = _stand_in_media("image")
                if stand_in:
                    used_stand_in = "image"
                    for ch, h in zip(cr["object_story_spec"]["link_data"]["child_attachments"], have):
                        ch["image_hash"] = h["hash"] if h and h.get("hash") else stand_in["hash"]
                    line += ("; the images are uploaded to the ad account's media library at push (an upload can't be test-run, "
                             "so Meta checked the carousel with a stand-in image from the account)")
                else:
                    check_creative = False
                    line += "; the images are uploaded at push and Meta checks the creative then"
            return [{**base, "line": line, "creative": cr, "card_media": mids, "check_creative": check_creative,
                     "stand_in": used_stand_in, "source_creative": None if aref else _any_creative(c["adset_id"])}]
        if not c.get("media_id"):
            return [_with_form({**base, "line": f'new ad "{c["name"]}" (Paused) in {where}, copy of ad {c["from_ad"]}',
                                "creative": _creative_params(src_cr, c, c["name"] + " (Studio)"), "source_creative": src_cr["id"]}, c, items)]
        if c.get("media_id_vertical"):  # a main + a vertical file: placement asset customisation (only on this path)
            bad = _vertical_problems(c)
            if bad:
                raise ValueError("; ".join(bad))
            return [_with_form(_placement_step(c, base, where, aref), c, items)]
        m = media_info(c["media_id"])
        have = (m.get("uploads") or {}).get(act())
        cr = _media_creative(c, src_cr, m["kind"], c["name"] + " (Studio)")
        slot = have if have and (m["kind"] == "image" or have.get("image_url") or have.get("image_hash")) else None
        line = f'new ad "{c["name"]}" (Paused) in {where} with {m["kind"]} "{m["name"]}"'
        check_creative, used_stand_in = True, None
        if slot and m["kind"] == "video" and slot.get("video_id") and not slot.get("image_hash"):
            try:  # the saved thumbnail URL may have expired: Meta's check gets a fresh one (push reads it again too)
                slot = {**slot, "image_url": _thumb_url(slot["video_id"])}
            except Exception:  # noqa: BLE001 - only for the check: the saved URL is tried as before
                pass
        if slot:
            _set_media(cr, m["kind"], slot)
            line += " (already in the ad account's media library)"
        else:
            stand_in = _stand_in_media(m["kind"])
            if stand_in:
                used_stand_in = m["kind"]
                _set_media(cr, m["kind"], stand_in)
                line += (f"; the {m['kind']} is uploaded to the ad account's media library at push (an upload can't be test-run, "
                         f"so Meta checked the ad with a stand-in {m['kind']} from the account)")
            else:
                check_creative = False
                line += f"; the {m['kind']} is uploaded at push and Meta checks the creative then"
        if m["kind"] == "video" and not slot:
            line += ". Video: Studio waits for Meta to finish processing it (up to 10 minutes)"
        return [_with_form({**base, "line": line, "creative": cr, "media_id": c["media_id"], "media_kind": m["kind"],
                            "check_creative": check_creative, "stand_in": used_stand_in,
                            "source_creative": (src_cr or {}).get("id") or (None if aref else _any_creative(c["adset_id"]))}, c, items)]
    if t == "meta_boost_post":
        aref = _ref(c["adset_id"])
        if aref:
            where = f'new ad set "{(items if items is not None else _items()).get(aref, {}).get("change", {}).get("name", c["adset_id"])}"'
        else:
            where = f"ad set {c['adset_id']}"
        if c["channel"] == "instagram":  # an existing Instagram post as the ad (Meta: source_instagram_media_id)
            ident = _identity(need_ig=True)
            if not ident.get("instagram_user_id"):
                raise ValueError("no Instagram account found on the ads in this ad account")
            cr = _pin_showcase({"name": c["name"][:100] + " (Studio boost)", "object_id": ident["page_id"],
                                "instagram_user_id": ident["instagram_user_id"], "source_instagram_media_id": c["post_id"]})
        else:  # an existing Page post as the ad (object_story_id): likes and comments stay on the post
            cr = _pin_showcase({"name": c["name"][:100] + " (Studio boost)", "object_story_id": c["post_id"]})
        src = "Instagram" if c["channel"] == "instagram" else "Facebook"
        return [{"kind": "new_ad", "phase": "new_ad", "adset": None if aref else str(c["adset_id"]), "adset_ref": aref, "name": c["name"],
                 "line": f'new ad "{c["name"]}" (Paused) in {where}, boosting {src} post {c["post_id"]}', "creative": cr,
                 "check_creative": True, "source_creative": None}]
    lvl, oid = c["level"], str(c["id"])
    cur = _live(lvl, oid)
    nm = cur.get("name", oid)
    if t == "meta_status":
        new = STATUS[c["status"]]
        if c.get("with_end"):  # paused together with End test: the test is over, so undo never switches it back on
            return [{"kind": "update", "id": oid, "params": {"status": new}, "undo": None, "permanent": True,
                     "final": "the test has ended; switch it on by hand if you want",
                     "line": f'{lvl} "{nm}": status {cur["status"].title()} -> {new.title()} (with End test; not undone by undo: '
                             "the test has ended, switch it on by hand if you want)"}]
        return [{"kind": "update", "id": oid, "params": {"status": new}, "undo": {"status": cur["status"]},
                 "line": f'{lvl} "{nm}": status {cur["status"].title()} -> {new.title()}',
                 "spend": f"activates {lvl}" if new == "ACTIVE" and cur["status"] != "ACTIVE" else ""}]
    if t == "meta_budget":
        d = load()
        key, other = ("lifetime_budget", "daily_budget") if c.get("lifetime") else ("daily_budget", "lifetime_budget")
        new = _minor(c["budget"], d)
        try:
            old = int(cur.get(key) or 0)  # Meta answers an unset budget with "0"
        except (TypeError, ValueError):
            old = 0
        if old <= 0:
            if _has_budget(cur.get(other)):
                raise ValueError(f"{LEVEL_WORD[lvl]} has a {other.split('_')[0]} budget, not a {key.split('_')[0]} budget: "
                                 f"set lifetime {'false' if c.get('lifetime') else 'true'} to change it")
            raise ValueError(f"{LEVEL_WORD[lvl]} has no {key.replace('_', ' ')} to change")
        if new <= 0:
            raise ValueError("budget must be more than 0")
        pct = (new - old) / old * 100
        return [{"kind": "update", "id": oid, "params": {key: new}, "undo": {key: old}, "budget": True,
                 "line": f'{lvl} "{nm}": {key.replace("_", " ")} {_money_txt(old, d)} -> {_money_txt(new, d)} ({pct:+.0f}%)',
                 "spend": f"budget up {pct:.0f}%" if new > old else ""}]
    if t == "meta_end":
        if not c.get("end_date") and _has_budget(cur.get("lifetime_budget")):
            raise ValueError("this ad set spends a lifetime budget, which needs an end date: it can't be removed")
        if c.get("end_date"):
            bad = []
            _future_date(c["end_date"], "end date", bad, end=True)
            if bad:
                raise ValueError("; ".join(bad))
        new = f"{c['end_date']}T23:59:00+0000" if c.get("end_date") else 0
        return [{"kind": "update", "id": oid, "params": {"end_time": new}, "undo": {"end_time": cur.get("end_time") or 0},
                 "line": f'ad set "{nm}": end {(cur.get("end_time") or "none")[:10]} -> {c.get("end_date") or "none"}',
                 "spend": "runs longer" if not c.get("end_date") or (cur.get("end_time") and c["end_date"] > cur["end_time"][:10]) else ""}]
    if t == "meta_rename":
        return [{"kind": "update", "id": oid, "params": {"name": c["new_name"]}, "undo": {"name": nm},
                 "line": f'{lvl} "{nm}": rename -> "{c["new_name"]}"'}]
    if t == "meta_targeting":
        tg = json.loads(json.dumps(cur.get("targeting") or {}))
        before = _targeting(tg)
        spend = []
        if _sets_ctry(c):
            bad = geo_countries.geo_problems(c["countries"], tg)  # against the live targeting, right before it is sent
            if bad:
                raise ValueError("; ".join(bad))
            geo = tg.setdefault("geo_locations", {})  # only the country list changes: regions, cities, ... stay
            old = set(geo.get("countries") or [])
            new = geo_countries.clean(c["countries"])
            if set(new) == old and old:
                pass  # the same countries in another order: the live list (and its order) stays as it is
            elif new:
                geo["countries"] = new
            else:
                geo.pop("countries", None)
            if set(new) - old:
                spend.append("more countries")
        lo, hi = _ages(c)  # read exactly as check() reads them; the side left out keeps its live value
        rng = _age_range(c)
        tg_old = cur.get("targeting") or {}
        if lo is not None or hi is not None or rng is not None:
            camp = next((x for x in load().get("campaigns") or [] if x.get("id") == str(cur.get("campaign_id"))), {})
            bad = _age_problems(lo, hi, rng, tg_old, _adv(tg_old), camp.get("special_ad_categories"))
            if bad:  # against the live targeting, right before it is sent
                raise ValueError("; ".join(bad))
        if lo is not None:
            if lo < int(tg.get("age_min", AGE_LO)):
                spend.append("wider age")
            tg["age_min"] = lo
        if hi is not None:
            if hi > int(tg.get("age_max", AGE_HI)):
                spend.append("wider age")
            tg["age_max"] = hi
        if rng is not None:  # Advantage+ audience: only the suggestion changes, the hard limits stay
            tg["age_range"] = rng
        undo_wider = []
        if _sets_ctry(c) and set(tg_old.get("geo_locations", {}).get("countries") or []) - {x.upper() for x in c["countries"]}:
            undo_wider.append("brings back countries")
        if (lo is not None and lo > int(tg_old.get("age_min", AGE_LO))) or (hi is not None and hi < int(tg_old.get("age_max", AGE_HI))):
            undo_wider.append("widens the age range again")
        if any(c.get(k) for k in meta_audiences.AUD_KEYS):  # [audiences] include / exclude custom audiences
            tg, wider, narrower = meta_audiences.apply_targeting(tg, c, load())
            if wider:
                spend.append("wider audience (more people can see the ads)")
            if narrower:
                undo_wider.append("widens the audience again")
        after = _targeting(tg)
        aud = (f'; audiences {before["audiences"] or "none"} -> {after["audiences"] or "none"}; excluded {before["excluded"] or "none"} -> '
               f'{after["excluded"] or "none"}') if any(c.get(k) for k in meta_audiences.AUD_KEYS) else ""
        return [{"kind": "update", "id": oid, "params": {"targeting": _pin_device(tg)}, "undo": {"targeting": _pin_device(cur.get("targeting"))},
                 "line": f'ad set "{nm}": locations {before["locations"] or "none"} -> {after["locations"] or "none"}; '
                         f'age {_age_text(cur.get("targeting"))} -> {_age_text(tg)}' + aud,
                 # conservative: undoing any targeting change puts the old targeting back, which can reach more people
                 "spend": ", ".join(spend), "undo_spend": ", ".join(undo_wider) or "puts the ad set's old targeting back (can reach more people)"}]
    if t == "meta_placements":
        old_tg = cur.get("targeting") or {}
        tg = _apply_placements(old_tg, c)
        return [{"kind": "update", "id": oid, "params": {"targeting": _pin_device(tg)}, "undo": {"targeting": _pin_device(old_tg)},
                 "line": f'ad set "{nm}": placements {_placements(old_tg)} -> {_placements(tg)}',
                 "spend": "more placements" if _wider(old_tg, tg) else "",
                 "undo_spend": "puts the ad set's old placements back (can reach more people)"}]
    if t in ("meta_copy", "meta_carousel_copy", "meta_feed_copy"):
        cr = cur["creative"]
        ct = creative_text(cr)
        if ct["edit_type"] != t or not cr.get("object_story_spec"):
            raise ValueError(ct["why_not"] or "this ad's creative can't be edited from Studio")
        if t == "meta_copy":
            diff = [f"{k}: {ct[k]!r} -> {c[k]!r}" for k in ("primary_text", "headline", "description", "link", "cta")
                    if c.get(k) is not None and c[k] != ct[k]]
        elif t == "meta_carousel_copy":
            diff = [f"{k}: {ct[k]!r} -> {c[k]!r}" for k in ("primary_text", "link") if c.get(k) is not None and c[k] != ct[k]]
            for x in c.get("cards") or []:
                old = ct["cards"][int(x["index"])]
                diff += [f"card {int(x['index']) + 1} {k}: {old[k]!r} -> {x[k]!r}" for k in ("name", "description", "link", "cta")
                         if x.get(k) is not None and x[k] != old[k]]
        else:
            diff = [f"{k}: {len(ct[k])} -> {len(c[k])} options" + ("" if ct[k] != c[k] else " (unchanged)")
                    for k in ("bodies", "titles", "descriptions", "link_urls") if c.get(k) is not None]
        return [{"kind": "copy", "id": oid, "creative": _creative_params(cr, c, f"{nm} (Studio {dt.date.today():%d %b})"),
                 "old_creative": cr["id"], "line": f'ad "{nm}": new copy, goes back to Meta review. ' + "; ".join(diff)}]
    raise ValueError(f"'{t}' can't be pushed live")


CHECK_BUSY_WAIT = 20  # seconds the whole ad account pauses when Meta answers a check with "too many calls"
BUSY = "Meta is busy and could not check this change; try again in a few minutes"


def _validate(s):
    """Meta's own validate_only for one step. Returns an error string or '' (MetaError raised)."""
    if s["kind"] in ("study", "study_end"):  # reads only: /ad_studies has no validate_only (meta_tests.py)
        import meta_tests  # noqa: PLC0415
        return meta_tests.check_step(s)
    if s["kind"] in meta_audiences.STEP_KINDS:  # [audiences] no validate_only POST for audiences (not proven on Meta)
        return meta_audiences.check_step(s)
    if s["kind"] in meta_leadforms.STEP_KINDS:  # [leadforms] no validate_only for lead forms: a POST would make a real one
        return meta_leadforms.check_step(s)
    if s["kind"] == "update":
        post(s["id"], s["params"], validate=True, retry_rate=False)
    elif s["kind"] == "create":
        params = s.get("check_params") if s.get("refs") else s["params"]
        if params:
            post(f"{act()}/{s['edge']}", params, validate=True, retry_rate=False)
    elif s["kind"] in ("copy", "new_ad"):
        if s.get("check_creative", True):
            post(f"{act()}/adcreatives", s["creative"], validate=True, retry_rate=False)
        if s["kind"] == "new_ad" and s.get("adset") and s.get("source_creative"):
            post(f"{act()}/ads", {"name": s["name"], "adset_id": s["adset"], "status": "PAUSED",
                                "creative": {"creative_id": s["source_creative"]}}, validate=True, retry_rate=False)
    return ""


NO_ANSWER = "Couldn't reach Meta, nothing was checked"


class _Unchecked(str):
    """A check that got no answer from Meta (network / Meta down): not a problem of the change itself."""


def _no_answer(ex):
    """True when Meta did not answer at all (timeout, DNS, connection reset) or answered with a server hiccup (5xx /
    is_transient): the change was never checked, so it is a connection problem, not something to fix or undo."""
    if not isinstance(ex, MetaError):
        return isinstance(ex, (ConnectionError, TimeoutError))  # never a file error (OSError) or a refusal
    if ex.rate_limited:
        return False
    return (getattr(ex, "status", None) is None and str(ex).startswith("no answer from Meta")) or bool(ex.transient)


def _check_step(s):
    """Meta's own validate_only for one step. Returns an error string or ''. A rate-limited check pauses the whole
    ad account (shared hold) and is tried once more; still rate-limited, it is a problem (BUSY): a push never sends
    a change Meta did not check. No answer at all: an _Unchecked string (plan() reports it as a connection problem)."""
    for attempt in (1, 2):
        try:
            return _validate(s)
        except MetaError as ex:
            if _no_answer(ex):
                return _Unchecked(f"no answer from Meta: {ex}")
            if not ex.rate_limited:
                if s.get("stand_in"):
                    return (f"Meta: {ex} (the check ran with a stand-in {s['stand_in']} already in the ad account, "
                            f"not this ad's own {s['stand_in']}: the refusal may be about the stand-in, not the ad)")
                return f"Meta: {ex}"
            if attempt == 2:
                return BUSY
            meta_api.limiter(str(act() or "_")).hold(CHECK_BUSY_WAIT)
    return BUSY


def _only(only):
    """The draft items in this push: all, or (team approvals / push by person) only the ids in `only`."""
    items = core.draft(acct())["items"]
    if only is None:
        return items
    return [i for i in items if (only.admits(i) if hasattr(only, "admits") else i["id"] in only)]


def _activate(s):
    """enable_new: a new ad is created Active (its ad set / campaign decide whether it delivers). Raises spend."""
    s["status"] = "ACTIVE"
    s["line"] = s["line"].replace("(Paused)", "(Active)", 1)
    s["spend"] = f'new ad "{s["name"]}" is created Active and starts delivering once Meta approves it'


def _refusal(entry, ex, rechecked):
    """A change that could not be planned: always a problem on its own item, never a crash of the whole preview / push
    (one broken draft item must not stop the others from being shown). Only an interrupt (not an Exception) goes on."""
    if isinstance(ex, (MetaError, ValueError, KeyError)):
        entry["problems"].append(str(ex))
    elif isinstance(ex, Exception):
        why = str(ex).strip().splitlines()[0][:120] if str(ex).strip() else "something in it is not in the expected shape"
        entry["problems"].append(f"Studio couldn't read this change ({why}); edit or remove it and check again")
    else:
        raise ex


def _checked(s):
    """_check_step for the pool: never raises, returns the exception instead."""
    try:
        return _check_step(s)
    except Exception as ex:  # noqa: BLE001 - handed back to plan(), which treats it as before
        return ex


# ---------- a push reuses the checks of the preview just before it ----------
# A preview remembers which steps passed Meta's validate_only check. The push that follows (it plans again from scratch
# and re-reads every object live, as always) skips the check of a step only when ALL hold: same Meta ad account, the
# preview finished less than REUSE_MAX_AGE seconds ago, the step's exact params are identical (hash of the whole step),
# and the live state of every object the step touches, read again by this push, is identical to what the preview read.
# Anything else is checked again. Only passes are remembered (a check that found a problem, failed or was rate-limited is
# never reused), only for change types whose touched objects are known (_touches), and the memory is per process,
# bounded, thread-safe and emptied after every push. Off by default (REUSE_CHECKS = False): the push then checks every
# step again, so a fresh refusal still stops the whole push before anything is written. True switches reuse on.
REUSE_CHECKS = False
REUSE_MAX_AGE = 120.0  # seconds since the preview finished
REUSE_MAX = 5000       # remembered passes at most (oldest dropped first)
REUSE_KINDS = ("update", "create", "copy", "new_ad")  # validate_only POSTs; reads-only checks always run
_reuse = collections.OrderedDict()  # (act, step hash, live hash) -> (act, time.monotonic() the preview finished)
_reuse_lock = threading.Lock()


def _touches(c):
    """(level, id) pairs of the existing Meta objects a change's steps touch, all read live by the plan, or None when
    that is not known for this change type (its checks are then never reused)."""
    t = c.get("type")
    if t in EDIT_TYPES:
        return [(c["level"], str(c["id"]))] if c.get("level") in LIVE_FIELDS and c.get("id") is not None else None
    if t == "meta_new_campaign":
        return []
    if t == "meta_new_adset":
        return [] if _ref(c.get("campaign_id")) else [("campaign", str(c["campaign_id"]))] if c.get("campaign_id") else None
    if t == "meta_new_ad":
        out = [] if _ref(c.get("adset_id")) else [("adset", str(c["adset_id"]))] if c.get("adset_id") else None
        if out is not None and c.get("from_ad"):
            out.append(("ad", str(c["from_ad"])))
        return out
    return None


def _digest(o):
    return hashlib.sha256(json.dumps(o, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def _who():
    """A hash of the Meta token in use (who the checks ran as). The token itself is never stored."""
    return hashlib.sha256(("meta-token:" + str(meta_api.TOKEN or "")).encode()).hexdigest()[:16]


def _reuse_key(s, live):
    """The memory key of one step's check: ad account, Meta token (hashed), the whole step (its exact params), the live
    state it was planned on."""
    return (str(act()), _who(), _digest({k: v for k, v in s.items() if k != "item"}), live)


def _reused(key):
    """True when a preview's pass for exactly this key can stand in for the check (see above)."""
    if not REUSE_CHECKS or key is None:
        return False
    with _reuse_lock:
        hit = _reuse.get(key)
    return bool(hit and hit[0] == key[0] == str(act()) and key[1] == _who()
                and 0 <= time.monotonic() - hit[1] < REUSE_MAX_AGE)


def _remember(keys):
    """Store the passes of a finished preview, stamped with the time it finished."""
    if not REUSE_CHECKS or not keys:
        return
    now = time.monotonic()
    with _reuse_lock:
        for key in keys:
            _reuse.pop(key, None)
            _reuse[key] = (key[0], now)
        while len(_reuse) > REUSE_MAX:
            _reuse.popitem(last=False)


def forget_checks():
    """Empty the memory of preview checks (after every push)."""
    with _reuse_lock:
        _reuse.clear()


def plan(tick=False, only=None, enable_new=False, workers=None, on_check=None, checks=None, on_phase=None):
    """Every draft item -> steps, each checked by Meta (validate_only). Live values are read for this plan only:
    batched per level, then cached until the plan returns. on_check(done, total, line, item id) after each check.
    workers: checks at a time (default WORKERS; 1 = one after the other, as before).
    checks: None (check every step), "store" (a preview: remember the passes) or "reuse" (a push: skip a step's check
    when the preview just before passed exactly it on the same live state, see REUSE_CHECKS)."""
    reuse = checks in ("store", "reuse") and REUSE_CHECKS
    items = _only(only)
    pool = {it["id"]: it for it in items}
    steps, per_item, touched = [], [], {}
    staged = []  # (item, entry, rechecked, steps that passed the local rules, error that stopped the item)
    _plan_tls.live = {}
    if on_phase:  # the live reads come first: say so (a big draft takes a few seconds before the first check)
        try:
            on_phase("Reading the live values from Meta")
        except Exception:  # noqa: BLE001
            pass
    if tick:
        progress.phase(acct(), "checking", "Reading the live values from Meta")
    try:
        try:
            _prefetch([it["change"] for it in items if not it.get("problems") and isinstance(it.get("change"), dict)], workers,
                      touched=reuse)
        except Exception:  # noqa: BLE001 - only a speed-up: each item then reads (and fails) on its own
            pass
        for it in items:
            entry = {"id": it.get("id"), "summary": it.get("summary") or "", "by": it.get("by", ""), "lines": [], "spend": [],
                     "permanent": [], "problems": list(it.get("problems") or []), "unchecked": []}
            if not isinstance(it.get("change"), dict):
                entry["problems"].append("invalid change: the draft item has no change")
                staged.append((it, entry, False, [], None, None))
                continue
            rechecked = it["change"].get("type") in RECHECK
            if rechecked:  # [audiences] never trust stored problems: a synced or merged draft never went through add()
                try:
                    c0 = _normalise(it["change"])
                    entry["problems"] += [p for p in check(c0, load(), pool)[0] + meta_audiences.refusals([c0], load())
                                          if p not in entry["problems"]]
                except Exception as ex:  # noqa: BLE001 - a broken change is a refusal, never a crash
                    entry["problems"].append(f"invalid change: {ex}")
            ok_steps, stop, live = [], None, None
            if not entry["problems"]:
                _plan_tls.reads = {} if reuse else None
                try:
                    its = list(ops_for(it["change"], pool))
                    live = _live_digest(it["change"], its) if reuse else None
                    if tick:
                        progress.totals(acct(), {it["id"]: len(its)})
                        progress.mark(acct(), it["id"], "checking")
                    for s in its:
                        if enable_new and s.get("kind") == "new_ad":
                            _activate(s)
                        key = (s.get("id"), tuple(sorted(s.get("params", {}))))
                        if s["kind"] == "update" and key in touched:
                            raise ValueError(f"the same field is changed twice in this draft (also in: {touched[key]})")
                        if s["kind"] == "update":
                            touched[key] = it["summary"]
                        for ref in (list((s.get("refs") or {}).values()) + ([s["adset_ref"]] if s.get("adset_ref") else [])
                                    + ([s["lead_form_ref"]] if s.get("lead_form_ref") else []) + list(s.get("needs") or [])):
                            if ref not in pool:
                                raise ValueError("it belongs to a new campaign / ad set that is no longer in the draft (or not in this push)")
                        ok_steps.append(s)
                except Exception as ex:  # noqa: BLE001 - any error in one item is that item's refusal, never a crash (M1)
                    stop = ex
                finally:
                    _plan_tls.reads = None
            staged.append((it, entry, rechecked, ok_steps, stop, live))
    finally:
        _plan_tls.live = None
        _plan_tls.reads = None
    if tick:
        progress.phase(acct(), "checking", "Meta is checking each change")
    jobs = [(it["id"], s) for it, _e, _r, ok_steps, _s, _l in staged for s in ok_steps]
    keys = [_reuse_key(s, live) if live and s.get("kind") in REUSE_KINDS else None
            for _it, _e, _r, ok_steps, _s, live in staged for s in ok_steps]
    done = [0]

    def ticked(i, _res):
        done[0] += 1
        if tick:
            progress.checked(acct(), jobs[i][0])
        if on_check:
            try:
                on_check(done[0], len(jobs), jobs[i][1]["line"], jobs[i][0])
            except Exception:  # noqa: BLE001 - a progress report never stops a preview or push
                pass
    reused = [checks == "reuse" and _reused(key) for key in keys]
    _plan_tls.reused = sum(1 for r in reused if r)

    def run_check(j):
        return "" if reused[j] else _checked(jobs[j][1])
    results = _pmap(run_check, range(len(jobs)), workers, ticked)
    if checks == "store":
        _remember([key for key, res in zip(keys, results) if key is not None and res == ""])
    k = 0
    for it, entry, rechecked, ok_steps, stop, _live_h in staged:
        res, k = results[k:k + len(ok_steps)], k + len(ok_steps)
        for s, err in zip(ok_steps, res):
            if isinstance(err, BaseException):  # as before: the item stops at the step whose check broke
                stop = err
                break
            if isinstance(err, _Unchecked):
                entry["unchecked"].append(f'{s["line"]}: {err}')
            elif err:
                entry["problems"].append(err)
            s["item"] = it["id"]
            steps.append(s)
            entry["lines"].append(s["line"])
            if s.get("spend"):
                entry["spend"].append(s["spend"])
            if s.get("undo_spend"):  # its undo, or a rollback after a failed push, can widen targeting again
                entry["spend"].append(f"undo or rollback: {s['undo_spend']}")
            if s.get("permanent"):
                entry["permanent"].append(s["line"])
        if stop is not None and _no_answer(stop):  # a live read got no answer: not the change's fault
            entry["unchecked"].append(f"no answer from Meta: {stop}")
        elif stop is not None:
            _refusal(entry, stop, rechecked)
        per_item.append(entry)
    steps.sort(key=lambda s: PHASE.get(s.get("phase"), 3))  # campaign -> ad set -> ad -> edits; stable within a phase
    conn = any(e["unchecked"] for e in per_item)
    return {"items": per_item, "steps": steps, "ok": bool(steps) and not conn and not any(e["problems"] for e in per_item),
            "spend": any(e["spend"] for e in per_item), "permanent": any(e["permanent"] for e in per_item), "channel": "meta",
            "checks_reused": sum(1 for r in reused if r),
            # one banner for the dialog instead of a problem on every item (M16): nothing is wrong with the changes
            "connection": (NO_ANSWER + ". Check the internet connection and try again; the draft is unchanged.") if conn else None}


def _live_digest(c, steps):
    """Hash of the live state the item's steps were planned on (every object read for it, after reading each object its
    steps touch), or None when that is not fully known: its checks are then never reused."""
    want = _touches(c)
    if want is None:
        return None
    for lvl, oid in want:
        if (lvl, oid) not in _plan_tls.reads:
            try:
                _live(lvl, oid)
            except MetaError:
                return None
    reads = _plan_tls.reads
    for s in steps:
        if s.get("kind") in ("update", "copy") and not any(k[1] == str(s.get("id")) for k in reads):
            return None  # the object this step changes was not read live: check it
    return _digest(sorted(reads.items()))


def preview(enable_new=False, only=None, progress=None, workers=None):
    """progress(done, total, label, item_key, "checked") after each of Meta's checks (optional). The steps that pass
    are remembered for a push right after it (REUSE_CHECKS)."""
    p = plan(only=only, enable_new=enable_new, workers=workers, checks="store",
             on_check=(lambda n, tot, line, key: _notify(progress, n, tot, line, key, "checked")) if progress else None,
             on_phase=(lambda label: _notify(progress, None, None, label, None, "reading")) if progress else None)
    return {k: v for k, v in p.items() if k != "steps"}


def _log():
    core.STUDIO_DIR.mkdir(parents=True, exist_ok=True)
    return core.STUDIO_DIR / f"live_{acct()}.jsonl"


def _do(s, ctx=None):
    """Apply one step for real. Returns the record needed to undo it. ctx: {draft item id: Meta id} made in this push."""
    ctx = {} if ctx is None else ctx
    if s["kind"] == "update":
        post(s["id"], s["params"])
        return {"line": s["line"], "id": s["id"], "undo": s["undo"], "pushed": s["params"], **({"final": s["final"]} if s.get("final") else {}),
                **({"undo_spend": s["undo_spend"]} if s.get("undo_spend") else {})}
    if s["kind"] == "copy":
        new = post(f"{act()}/adcreatives", s["creative"])["id"]
        post(s["id"], {"creative": {"creative_id": new}})
        return {"line": s["line"], "id": s["id"], "undo": {"creative": {"creative_id": s["old_creative"]}}, "created_creative": new}
    if s["kind"] == "create":
        params = dict(s["params"])
        for field, ref in (s.get("refs") or {}).items():
            params[field] = ctx[ref]
        new = post(f"{act()}/{s['edge']}", params)["id"]
        ctx[s["item"]] = new
        # created by Studio in this push: undo / rollback sets it to DELETED (never done to anything that existed before)
        return {"line": s["line"], "id": new, "undo": {"status": "DELETED"}, "created": s["edge"][:-1],
                "parent": params.get("campaign_id")}
    if s["kind"] == "new_ad":
        creative = json.loads(json.dumps(s["creative"]))
        rec = {}
        if s.get("media_id_vertical"):  # a main + a vertical file: both into the asset_feed_spec (video wait for each)
            for mid, label, key in ((s["media_id"], MAIN_LABEL, "uploaded"), (s["media_id_vertical"], VERT_LABEL, "uploaded_vertical")):
                fresh = act() not in (media_info(mid).get("uploads") or {})
                ref = upload_media(mid, _step_report(ctx, s))
                ctx["__uploaded"] = ctx.get("__uploaded") or fresh
                _set_feed_media(creative, s["media_kind"], label, ref)
                rec[key] = {"media_id": mid, **ref}
        elif s.get("media_id"):
            fresh = act() not in (media_info(s["media_id"]).get("uploads") or {})
            ref = upload_media(s["media_id"], _step_report(ctx, s))
            ctx["__uploaded"] = ctx.get("__uploaded") or fresh
            _set_media(creative, s["media_kind"], ref)
            rec["uploaded"] = {"media_id": s["media_id"], **ref}
        if s.get("card_media"):
            kids = creative["object_story_spec"]["link_data"]["child_attachments"]
            ups = []
            for ch, mid in zip(kids, s["card_media"]):
                fresh = act() not in (media_info(mid).get("uploads") or {})
                ref = upload_media(mid, _step_report(ctx, s))
                ctx["__uploaded"] = ctx.get("__uploaded") or fresh
                ch["image_hash"] = ref["hash"]
                ch.pop("picture", None)
                ups.append({"media_id": mid, **ref})
            rec["uploaded_cards"] = ups
        if s.get("lead_form_ref") and s.get("media_id_vertical"):  # [leadforms] the form made earlier in this push
            feed = creative["asset_feed_spec"]
            meta_leadforms.set_feed_form(feed, ctx[s["lead_form_ref"]], (feed.get("call_to_action_types") or [None])[0])
        elif s.get("lead_form_ref"):  # [leadforms] the form made earlier in this push
            oss = creative["object_story_spec"]
            cta = ((oss.get("link_data") or oss.get("video_data") or {}).get("call_to_action") or {}).get("type")
            meta_leadforms.set_form(oss, ctx[s["lead_form_ref"]], cta)
        adset = ctx[s["adset_ref"]] if s.get("adset_ref") else s["adset"]
        new_cr = post(f"{act()}/adcreatives", creative)["id"]
        ad = post(f"{act()}/ads", {"name": s["name"], "adset_id": adset, "status": s.get("status", "PAUSED"),
                                   "creative": {"creative_id": new_cr}})["id"]
        if s.get("item"):
            ctx[s["item"]] = ad  # a creative test in this push can point at it
        return {"line": s["line"], "id": ad, "undo": {"status": "DELETED"}, "created": "ad", "created_ad": ad, "created_creative": new_cr,
                "parent": adset, **rec}
    if s["kind"] in ("study", "study_end"):
        import meta_tests  # noqa: PLC0415
        return meta_tests.do(s, ctx)
    if s["kind"] in meta_audiences.STEP_KINDS:
        return meta_audiences.do(s, sys.modules[__name__])
    if s["kind"] in meta_leadforms.STEP_KINDS:
        return meta_leadforms.do(s, sys.modules[__name__], ctx)
    raise ValueError(s["kind"])


def _step_report(ctx, s):
    """report(label, status, pct) for uploads inside a step -> the push's progress callback (ctx["__report"])."""
    r = ctx.get("__report")
    return (lambda label, status, pct=None: r(s.get("item"), label, status)) if r else None


def _keep(done):
    """After a refusal: (kept, to reverse). A test made in this push can't be removed, so it stays, and so does every
    object it uses: its cells' ad sets / campaigns / ads, the new campaign above a used ad set, the new ads inside a used
    ad set or campaign. Everything else made in the push is reversed as usual."""
    used = {str(x) for r in done if r.get("created") == "study" for x in r.get("uses") or []}
    made = {str(r["id"]) for r in done if r.get("created")}
    keep = {id(r) for r in done if r.get("undo") is None}  # tests made or ended: final
    grew = True
    while grew:
        grew = False
        for r in done:
            if id(r) in keep or not r.get("created"):
                continue
            rid, parent = str(r["id"]), str(r.get("parent") or "")
            if rid in used or parent in used:
                keep.add(id(r))
                for x in (rid, parent if parent in made else ""):  # an existing parent does not pull in its other children
                    if x and x not in used:
                        used.add(x)
                grew = True
    return [r for r in done if id(r) in keep], [r for r in done if id(r) not in keep]


_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:?\d{2}|Z)?$")


def _num(v):
    try:
        return float(v) if not isinstance(v, bool) else None
    except (TypeError, ValueError):
        return None


def _when(v):
    if isinstance(v, str) and _ISO.match(v):
        try:
            x = dt.datetime.fromisoformat(re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", v.replace("Z", "+00:00")))
            return x if x.tzinfo else x.replace(tzinfo=dt.timezone.utc)
        except ValueError:
            return None
    return None


def _blank(v):
    return v in (None, "", 0, "0", [], {})


META_ADDS = {"targeting_automation", "brand_safety_content_filter_levels", "targeting_relaxation_types", "location_types",
             "targeting_optimization"}  # keys Meta adds to targeting on write: not a change made since the push


def _same(live, pushed, whole=True):
    """Is the value read now still the value the push wrote? Lenient only where Meta reshapes what it stores: numbers
    as text, dates in another offset format, lists of plain values in another order, the few keys Meta adds on write
    (META_ADDS), and names Meta adds to list entries such as {"id": ..} audiences. Any other key that is in the live
    object but was not pushed (a city added in Ads Manager, an exclusion) means it was changed since."""
    if _blank(pushed):
        return _blank(live)
    if isinstance(pushed, dict):
        if not isinstance(live, dict) or not all(_same(live.get(k), v) for k, v in pushed.items()):
            return False
        return not whole or all(k in pushed or k in META_ADDS or _blank(v) for k, v in live.items())
    if isinstance(pushed, (list, tuple)):
        if not isinstance(live, (list, tuple)) or len(live) != len(pushed):
            return False
        if all(not isinstance(x, (dict, list)) for x in pushed):
            return sorted(str(x) for x in pushed) == sorted(str(x) for x in live)
        return all(any(_same(y, x, whole=False) for y in live) for x in pushed)
    a, b = _when(pushed), _when(live)
    if a and b:
        return a == b
    a, b = _num(pushed), _num(live)
    if a is not None and b is not None:
        return a == b
    return str(pushed) == str(live)


def _undo_guard(r):
    """Before undo writes old values back: read the object now. -> (params to write, [fields left as they are]).
    A field that no longer holds what the push wrote was changed since (Ads Manager, another push): it is skipped, so
    undo never overwrites a newer change. A copied creative is pointed back only while the ad still uses Studio's one.
    Raises MetaError when the object can't be read (then nothing is written for it)."""
    u = r.get("undo")
    if not isinstance(u, dict) or r.get("created"):
        return u, []  # objects Studio made in that push are deleted as before; audiences: their own rules
    if r.get("created_creative") and "creative" in u:
        now = str(((get(str(r["id"]), fields="creative{id}") or {}).get("creative") or {}).get("id") or "")
        if now and now != str(r["created_creative"]):
            return {}, [f"{r['line']}: the ad uses another creative now ({now}), so it was left as it is"]
        return u, []
    pushed = r.get("pushed")
    if not isinstance(pushed, dict):
        return u, []  # a push logged before Studio kept what it wrote: written back as before
    keys = [k for k in u if k in pushed]
    if not keys:
        return u, []
    live = get(str(r["id"]), fields=",".join(sorted(keys))) or {}
    out, skipped = dict(u), []
    for k in keys:
        if not _same(live.get(k), pushed[k]):
            out.pop(k)
            shown = live.get(k)
            shown = "changed" if isinstance(shown, (dict, list)) else f"now {shown if not _blank(shown) else 'empty'}"
            skipped.append(f"{r['line']}: {k} was changed after the push ({shown}), so it was left as it is")
    return out, skipped


def _reverse(done, tick=None, guard=False, skipped=None, untouched=None):
    """tick(record, ok) after each reversal (for the progress list). guard (undo): read each object first and leave
    fields changed since the push as they are (_undo_guard); those go to `skipped`, and records left wholly as they
    are go to `untouched` (not counted as reversed)."""
    errors = []
    for r in reversed(done):
        if r.get("undo") is None:  # a test made or ended on Meta: nothing can reverse it (meta_tests.py)
            errors.append(f"{r['line']}: {r.get('final') or 'this can not be undone'}")
            if tick:
                tick(r, False)
            continue
        try:
            if r["undo"] == "delete-audience":  # [audiences] an audience Studio made in that push
                delete(r["id"])
            elif r["undo"] == meta_leadforms.UNDO:  # [leadforms] a form Studio made: archived (Meta can't delete forms)
                meta_leadforms.archive(r, sys.modules[__name__])
            else:
                params = r["undo"]
                if guard:
                    try:
                        params, left = _undo_guard(r)
                    except MetaError as ex:
                        errors.append(f"{r['line']}: couldn't read it first to check it was not changed since ({ex}); "
                                      "not undone")
                        if tick:
                            tick(r, False)
                        continue
                    if skipped is not None:
                        skipped += left
                    if not params and left and untouched is not None:
                        untouched.append(r)
                if params:
                    post(r["id"], params)
            ok = True
        except MetaError as ex:
            ok = False
            if r["undo"] == {"status": "DELETED"}:  # can't delete it: at least stop it spending
                try:
                    post(r["id"], {"status": "PAUSED"})
                    errors.append(f"{r['line']}: could not delete it ({ex}), so it was set to Paused instead; delete it in Ads Manager")
                except MetaError as ex2:
                    errors.append(f"{r['line']}: could not delete it ({ex}) or pause it ({ex2}); check it in Ads Manager now")
            else:
                errors.append(f"{r['line']}: {ex}")
        if tick:
            tick(r, ok)
    return errors


PARALLEL_KINDS = ("create", "new_ad", "update", "copy")  # other steps (tests, audiences) keep one lane per phase


def _lanes(phase_steps):
    """[(index, step)] of one phase -> lanes that may run side by side; each lane runs in order. Steps on the same
    Meta object share a lane (so budget edits on one ad set stay one after the other), and so do all media uploads
    (they share the local media index)."""
    lanes = collections.OrderedDict()
    for i, s in phase_steps:
        if s.get("kind") not in PARALLEL_KINDS:
            key = "serial"
        elif s.get("media_id") or s.get("card_media"):
            key = "media"
        elif s.get("kind") in ("update", "copy"):
            key = ("object", str(s.get("id")))
        else:
            key = ("step", i)
        lanes.setdefault(key, []).append((i, s))
    return list(lanes.values())


def _execute(steps, ctx, workers=None, on_step=None):
    """Apply the (phase-sorted) steps: phases in order, lanes of one phase side by side (workers at a time, 1 = one
    step at a time as before). A refusal stops new steps; steps already sent finish. on_step(index, record or None,
    error or None) may run on a worker thread. Returns ({index: record}, {index: refusal}, [unexpected exceptions]).
    Refusals are MetaError, KeyError, ValueError, OSError. Either kind stops the push once its phase has stopped."""
    recs, fails, odd = {}, {}, []
    lock = threading.Lock()
    stop = threading.Event()

    def lane(steps_):
        for i, s in steps_:
            if stop.is_set():
                return None
            if s.get("media_id") or s.get("card_media"):
                progress.phase(acct(), "sending", "Uploading to Meta. A video can take several minutes while Meta processes it")
            try:
                rec_ = _do(s, ctx)
                rec_["item"] = s["item"]
            except (MetaError, KeyError, ValueError, OSError) as ex:
                with lock:
                    fails[i] = ex
                stop.set()
                if on_step:
                    on_step(i, None, ex)
                return None
            except Exception as ex:  # noqa: BLE001 - raised after the phase, as before (nothing is rolled back)
                with lock:
                    odd.append(ex)
                stop.set()
                return None
            with lock:
                recs[i] = rec_
            if on_step:
                on_step(i, rec_, None)
        return None
    groups = collections.OrderedDict()
    for i, s in enumerate(steps):
        groups.setdefault(PHASE.get(s.get("phase"), 3), []).append((i, s))
    one = (WORKERS if workers is None else int(workers)) <= 1
    for rank in sorted(groups):
        _pmap(lane, [groups[rank]] if one else _lanes(groups[rank]), workers)
        if stop.is_set():
            break
    return recs, fails, odd


def _ids(rec):
    """Meta ids a push record made or changed: campaign_id / adset_id / ad_id / creative_id / study_id ..., object_id."""
    out = {}
    if rec.get("created"):
        out[f'{rec["created"]}_id'] = rec["id"]
    elif rec.get("id") is not None:
        out["object_id"] = rec["id"]
    if rec.get("created_ad"):
        out["ad_id"] = rec["created_ad"]
    if rec.get("created_creative"):
        out["creative_id"] = rec["created_creative"]
    return out


def _results(entries, kept=(), back=(), failed=None, why=""):
    """Per draft item: {key, label, status: ok|failed|skipped, ids, error, rolled_back}.
    failed: {item id: error}. why: the reason for items that were not sent."""
    failed = failed or {}
    live, reversed_ = collections.defaultdict(dict), set()
    for r in kept:
        live[r.get("item")].update(_ids(r))
    for r in back:
        reversed_.add(r.get("item"))
    out = []
    for e in entries:
        k = e["id"]
        if e.get("problems"):
            st, err = "failed", "; ".join(e["problems"])
        elif k in failed:
            st, err = "failed", failed[k]
        elif k in live and k not in reversed_:
            st, err = "ok", None
        else:
            st, err = "skipped", ("reversed: another change in this push was refused" if k in reversed_ else why or "not sent")
        out.append({"key": k, "label": e.get("summary", ""), "status": st, "ids": dict(live.get(k, {})) if st == "ok" else {},
                    "error": err, "rolled_back": k in reversed_})
    return out


_progress = progress  # the progress module (push's `progress` argument is the caller's callback)
ITEM_STATUS = {"ok": "done", "failed": "error"}  # results status -> items status (background jobs, jobs.py)


def _job_items(results):
    """results -> the background-job shape: {key, label, status: done|error|reversed|skipped, ids, error}."""
    return [{"key": r["key"], "label": r["label"], "ids": r["ids"], "error": r["error"],
             **{k: r[k] for k in ("level", "live_status", "configured_status", "review", "link") if k in r},
             "status": ITEM_STATUS.get(r["status"]) or ("reversed" if r.get("rolled_back") else "skipped")} for r in results]


# ---------- what is really live after a push: one batched read-back, Ads Manager links, honest summary ----------

NEW_LEVEL = {"meta_new_campaign": "campaign", "meta_new_adset": "adset", "meta_new_ad": "ad"}
STATUS_FIELDS = {"ad": "effective_status,configured_status,ad_review_feedback,issues_info,name",
                 "campaign": "effective_status,configured_status,issues_info,name",
                 "adset": "effective_status,configured_status,issues_info,name"}
IN_REVIEW = ("PENDING_REVIEW", "IN_PROCESS")
ADS_MANAGER = "https://adsmanager.facebook.com/adsmanager/manage"
_LINK_EDGE = {"ad": ("ads", "selected_ad_ids"), "adset": ("adsets", "selected_adset_ids"), "campaign": ("campaigns", "selected_campaign_ids")}


def ads_manager_link(level, oid, act_id=None):
    """Ads Manager page with this campaign / ad set / ad selected, or None for other objects."""
    if level not in _LINK_EDGE or not oid:
        return None
    edge, sel = _LINK_EDGE[level]
    digits = re.sub(r"\D", "", str(act_id or act() or ""))
    return f"{ADS_MANAGER}/{edge}?act={digits}&{sel}={urllib.parse.quote(str(oid))}"


def _review_text(o):
    """Meta's review feedback and delivery issues as one readable line ('' when there are none)."""
    out = []

    def walk(v):
        if isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif v not in (None, ""):
            out.append(str(v))
    walk(o.get("ad_review_feedback"))
    for i in o.get("issues_info") or []:
        if isinstance(i, dict):
            t = i.get("error_summary") or i.get("error_message")
            if t:
                out.append(str(t))
    seen = []
    for t in out:
        if t not in seen:
            seen.append(t)
    return "; ".join(seen)


def _status_row(level, oid, o=None):
    o = o if isinstance(o, dict) else None
    row = {"id": str(oid), "level": level, "name": (o or {}).get("name"), "live_status": "unknown",
           "configured_status": None, "effective_status": None, "review": None, "link": ads_manager_link(level, oid)}
    if o:
        eff = o.get("effective_status")
        row.update(configured_status=o.get("configured_status"), effective_status=eff, live_status=eff or "unknown",
                   review=_review_text(o) or None)
    return row


def read_status(pairs):
    """[(level, id)] -> {id: status row}: one GET /?ids=... per level and BATCH_IDS ids. Read-only. A refused or
    failed read leaves its ids at live_status "unknown" (never raises)."""
    want = collections.OrderedDict()
    for level, oid in pairs:
        if level in STATUS_FIELDS and oid and str(oid) not in want.setdefault(level, []):
            want[level].append(str(oid))
    jobs = [(level, ids[i:i + BATCH_IDS], STATUS_FIELDS[level]) for level, ids in want.items()
            for i in range(0, len(ids), BATCH_IDS)]
    out = {}
    for (level, chunk, _f), got in zip(jobs, _batched_reads(jobs)):  # levels side by side
        if not isinstance(got, dict):  # a failed read-back never fails a push
            got = {}
        for oid in chunk:
            out[oid] = _status_row(level, oid, got.get(oid))
    return out


STATUS_MAX_IDS = 200


def status(ids, level="ad"):
    """GET /api/meta/status: the live status of Meta objects (read-only), e.g. to refresh review status after a push.
    ids: list or "a,b,c" of Meta ids, all of one level (ad, the default; adset; campaign).
    -> {"statuses": [{id, level, name, live_status, configured_status, effective_status, review, link}]} in the
    order asked; live_status "unknown" when Meta did not answer."""
    level = str(level or "ad").lower()
    if level not in STATUS_FIELDS:
        raise ValueError("level must be ad, adset or campaign")
    ids = [x.strip() for x in (ids.split(",") if isinstance(ids, str) else ids or []) if str(x).strip()]
    if not ids:
        raise ValueError("ids is missing")
    if len(ids) > STATUS_MAX_IDS:
        raise ValueError(f"at most {STATUS_MAX_IDS} ids at a time")
    bad = [x for x in ids if not re.fullmatch(r"\d{1,30}", str(x))]
    if bad:
        raise ValueError(f"not a Meta id: {bad[0][:40]}")
    got = read_status([(level, x) for x in ids])
    return {"statuses": [got.get(x) or _status_row(level, x) for x in dict.fromkeys(ids)]}


def _primary(entry, ids):
    """(level, Meta id) a pushed draft item is about, or (None, None) (tests, audiences)."""
    c = entry.get("change") or {}
    for key, level in (("ad_id", "ad"), ("adset_id", "adset"), ("campaign_id", "campaign")):
        if ids.get(key):
            return level, str(ids[key])
    if ids.get("object_id") and c.get("level") in STATUS_FIELDS and c.get("type") not in NEW_LEVEL:
        return c["level"], str(ids["object_id"])
    return None, None


def _plural(n, word, many=None):
    return f"{n} {word if n == 1 else (many or word + 's')}"


def _nice(st):
    return str(st or "unknown").replace("_", " ").capitalize()


def summarise_push(results, entries=None):
    """Honest one-line summary of a push from its per-item results (after the read-back), e.g.
    "3 ads created (Paused), 2 in review, 1 edit applied". "Everything is live" only when every ad read back is
    ACTIVE with no review feedback or issues, and nothing failed or is unknown."""
    by_key = {e["id"]: e for e in entries or []}
    ok = [r for r in results if r.get("status") == "ok"]
    if not ok:
        return "Nothing was pushed to Meta"
    made = collections.OrderedDict((lvl, []) for lvl in ("campaign", "adset", "ad"))
    edits = other = 0
    for r in ok:
        t = ((by_key.get(r["key"]) or {}).get("change") or {}).get("type")
        if t in NEW_LEVEL:
            made[NEW_LEVEL[t]].append(r.get("configured_status") or "unknown")
        elif r.get("level"):
            edits += 1
        else:
            other += 1
    parts = []
    for lvl, sts in made.items():
        if sts:
            word = {"campaign": "campaign", "adset": "ad set", "ad": "ad"}[lvl]
            cnt = collections.Counter(sts)
            how = _nice(sts[0]) if len(cnt) == 1 else ", ".join(f"{n} {_nice(s)}" for s, n in cnt.items())
            parts.append(f"{_plural(len(sts), word)} created ({'status unknown' if how == 'Unknown' else how})")
    ads = [r for r in ok if r.get("level") == "ad"]
    review = sum(1 for r in ads if r.get("live_status") in IN_REVIEW)
    bad = sum(1 for r in ads if r.get("live_status") == "DISAPPROVED")
    issues = sum(1 for r in ok if r.get("live_status") == "WITH_ISSUES" or (r.get("review") and r.get("live_status") not in IN_REVIEW + ("DISAPPROVED",)))
    unknown = sum(1 for r in ok if r.get("level") and r.get("live_status") == "unknown")
    if review:
        parts.append(f"{review} in review")
    if bad:
        parts.append(f"{bad} disapproved")
    if issues:
        parts.append(f"{issues} with issues")
    if edits:
        parts.append(f"{_plural(edits, 'edit')} applied")
    if other:
        parts.append(f"{_plural(other, 'other change')} applied")
    if unknown:
        parts.append(f"{unknown} with status unknown (Meta did not answer the check)")
    failed = len(results) - len(ok)
    if failed:
        parts.append(f"{failed} not pushed")
    line = ", ".join(parts)
    read = [r for r in ok if r.get("level")]
    if (ads and not failed and all(r.get("live_status") == "ACTIVE" and not r.get("review") for r in read)):
        return f"Everything is live: {line}"
    return line


def _live_check(results, entries, report=None):
    """After a push: read back what each pushed item made or changed (one batched GET per level) and add level,
    live_status, configured_status, review and link to its result. -> summary line. Never raises."""
    by_key = {e["id"]: e for e in entries}
    want = {}
    for r in results:
        r.setdefault("live_status", None)
        r.setdefault("review", None)
        r.setdefault("link", None)
        if r.get("status") != "ok":
            continue
        level, oid = _primary(by_key.get(r["key"]) or {}, r.get("ids") or {})
        if level:
            want[r["key"]] = (level, oid)
    if want:
        _notify(report, len(results), len(results), "Checking what is live on Meta", None, "checking")
        try:
            got = read_status(want.values())
        except Exception:  # noqa: BLE001
            got = {}
        for r in results:
            if r["key"] in want:
                level, oid = want[r["key"]]
                row = got.get(oid) or _status_row(level, oid)
                r.update(level=level, live_status=row["live_status"], configured_status=row["configured_status"],
                         review=row["review"], link=row["link"])
    return summarise_push(results, entries)


def push(enable_new=False, accept_spend=False, accept_permanent=False, only=None, progress=None, refresh=True, workers=None,
         progress_cb=None):
    """Push the draft live. progress(done, total, label, item_key, status) is called per step: status "checked" while
    Meta checks (done/total over steps), then "ok" / "failed" while sending (done/total over steps), then "reversed" /
    "not_reversed" for each rollback. progress_cb: deprecated name for progress. refresh=False skips the trailing
    refresh_account() (the caller runs it later). workers: Meta calls at a time (default WORKERS; 1 = strictly one
    after the other). Returns the same keys as before plus "refreshed", and the per-item list twice:
    "results" ({key, label, status: ok|failed|skipped, ids, error, rolled_back}) and "items" (same, status
    done|error|reversed|skipped, for the background-job layer). After anything went live, each pushed item is read
    back from Meta (_live_check: one batched GET per level) and gets level, live_status (ACTIVE, PAUSED,
    PENDING_REVIEW, DISAPPROVED, WITH_ISSUES, IN_PROCESS, ... or "unknown"), configured_status, review and link
    (Ads Manager); "summary" is an honest line such as "3 ads created (Paused), 2 in review, 1 edit applied".
    While a video uploads, progress also gets status "uploading" / "processing" for that item.
    "checks_reused": how many steps' checks came from the preview just before (REUSE_CHECKS; 0 when off)."""
    cb = progress or progress_cb
    a = acct()
    _progress.start(a, "push", [(i["id"], i["summary"], 1) for i in _only(only)], "checking", "Meta is checking each change")
    res = None
    try:
        _plan_tls.reused = 0
        res = _push(enable_new, accept_spend, accept_permanent, only, cb, refresh, workers)
        res["checks_reused"] = getattr(_plan_tls, "reused", 0) or 0  # steps whose check came from the preview (0 when off)
        if "results" in res:
            res["items"] = _job_items(res["results"])
        return res
    finally:
        forget_checks()  # a later push checks everything again (or reuses a newer preview)
        _progress.finish(a, bool(res and res.get("ok")), (res or {}).get("message", "Stopped with an error"))


def _notify(cb, *args):
    if cb:
        try:
            cb(*args)
        except Exception:  # noqa: BLE001 - a progress report never stops a push
            pass


def _push(enable_new=False, accept_spend=False, accept_permanent=False, only=None, progress_cb=None, refresh=True, workers=None):
    p = plan(tick=True, only=only, enable_new=enable_new, workers=workers, checks="reuse",
             on_check=lambda n, tot, line, key: _notify(progress_cb, n, tot, line, key, "checked"),
             on_phase=lambda label: _notify(progress_cb, None, None, label, None, "reading"))
    for e in p["items"]:
        if e["problems"]:
            progress.mark(acct(), e["id"], "failed")
    pub = {k: v for k, v in p.items() if k != "steps"}
    if p.get("connection") and not any(e["problems"] for e in p["items"]):
        why = f"Not pushed - {NO_ANSWER}. Nothing was sent; try again when Meta answers."
        return {"ok": False, "connection": p["connection"], "message": why, "preview": pub, "results": _results(p["items"], why=why),
                "summary": "Not pushed"}
    for why, cond in (("Not pushed - fix the problems in the preview first.", not p["ok"]),
                      ("Not pushed - this push can raise spend; tick the box to accept.", p["spend"] and not accept_spend),
                      ("Not pushed - this push has changes that can't be undone (tests); tick the box to accept.",
                       p["permanent"] and not accept_permanent)):
        if cond:
            return {"ok": False, "message": why, "preview": pub, "results": _results(p["items"], why=why), "summary": "Not pushed"}
    steps = p["steps"]
    progress.phase(acct(), "sending", "Sending to Meta" + (", one change at a time" if workers == 1 else ""))
    sent = [0]
    lock = threading.Lock()
    ctx = {"__report": lambda item, label, status: _notify(progress_cb, sent[0], len(steps), label, item, status)}

    def on_step(i, rec_, ex):
        s = steps[i]
        with lock:
            sent[0] += 1
            n = sent[0]
        if ex is None:
            progress.sent(acct(), s["item"])
        else:
            progress.mark(acct(), s["item"], "failed")
        _notify(progress_cb, n, len(steps), s["line"], s["item"], "ok" if ex is None else "failed")
    recs, fails, odd = _execute(steps, ctx, workers, on_step)
    if odd and not fails:
        raise odd[0]  # an unexpected error alone: raised as before (nothing rolled back)
    done = [recs[i] for i in sorted(recs)]  # step order, as if sent one at a time
    first = min(fails) if fails else None
    error = f"{steps[first]['line']}: {fails[first]}" if fails else None
    stamp = dt.datetime.now()
    items = [i for i in core.draft(acct())["items"] if i["id"] in {s["item"] for s in steps}]
    kept, back = _keep(done) if error else (done, [])
    if error and back:
        progress.phase(acct(), "reversing", "Meta refused a change: reversing the ones already made")

    def on_reverse(r, ok):
        progress.mark(acct(), r.get("item"), "reversed")
        _notify(progress_cb, sent[0], len(steps), r["line"], r.get("item"), "reversed" if ok else "not_reversed")
    rolled = _reverse(back, on_reverse) if error else []
    kept_items = {r.get("item") for r in kept}
    rec = {"id": f"{stamp:%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}", "ts": stamp.isoformat(timespec="seconds"), "ok": not error,
           "partial": bool(error and kept), "items": [i for i in items if i["id"] in kept_items] if error else items,
           "ops": kept, "error": error, "rolled_back": [d["line"] for d in back], "rollback_errors": rolled}
    with open(_log(), "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    if not error:
        core.remove(acct(), [i["id"] for i in items])
    elif kept:  # what is live now is no longer a draft (pushing it again would make it twice)
        core.remove(acct(), [i for i in kept_items if i])
    refreshed = False
    if refresh:
        try:
            refresh_account()  # only this ad account
            refreshed = True
        except MetaError:
            pass
    if odd:  # a refusal and an unexpected error in one phase: rolled back and logged above, now raised
        raise odd[0]
    results = _results(p["items"], kept, back, {steps[i]["item"]: f"{steps[i]['line']}: {ex}" for i, ex in fails.items()})
    summary = _live_check(results, items, progress_cb) if kept else summarise_push(results, items)  # draft items: their changes
    uploaded = ctx.get("__uploaded")
    lib = " Uploaded images and videos stay in the ad account's media library (also after an undo)." if uploaded else ""
    if error and kept:
        msg = (f"Meta refused a change: {error}. Kept on Meta: {len(kept)} change(s), because a test made in this push "
               f"can't be removed and keeps what it uses: {'; '.join(r['line'] for r in kept)}.")
        if back:
            msg += f" Reversed: {len(back) - len(rolled)} of {len(back)} other change(s)" + \
                (f"; these could not be reversed: {'; '.join(rolled)}" if rolled else "") + "."
        return {"ok": False, "partial": True, "push_id": rec["id"], "kept": len(kept), "message": msg + lib, "errors": None,
                "results": results, "refreshed": refreshed, "summary": summary}
    if error:
        msg = (f"Meta refused a change, so nothing was kept: {error}" if not rolled
               else f"Meta refused a change: {error}. Not everything made before it could be removed")
        if done:
            msg += f" ({len(done) - len(rolled)} change(s) already made were reversed" + (f"; these could not be reversed: {'; '.join(rolled)}" if rolled else "") + ")"
        return {"ok": False, "push_id": rec["id"], "message": msg + lib, "errors": None, "results": results, "refreshed": refreshed,
                "summary": summary}
    return {"ok": True, "push_id": rec["id"], "applied": len(done), "message": f"Pushed to Meta: {summary}.{lib}", "errors": None,
            "results": results, "refreshed": refreshed, "summary": summary}


def history(limit=20):
    f = _log()
    if not f.exists():
        return []
    recs = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    undone = {r["undo_of"] for r in recs if r.get("undo_of")}
    out = []
    for r in reversed(recs):
        out.append({"id": r["id"], "ts": r["ts"], "ok": r["ok"], "undo_of": r.get("undo_of"), "undone": r["id"] in undone,
                    "summaries": [i["summary"] for i in r.get("items", [])] + ([f"Failed: {r['error']}"] if r.get("error") else [])
                    + ([f"Kept on Meta: {len(r['ops'])} change(s) a test uses"] if r.get("partial") else []),
                    "lines": [o["line"] for o in r.get("ops", [])], "partial": bool(r.get("partial")),
                    "undo_spend": undo_spend(r.get("ops") or []),
                    "can_undo": (r["ok"] or bool(r.get("partial"))) and not r.get("undo_of") and r["id"] not in undone
                    and any(o.get("undo") is not None for o in r.get("ops") or [])})
    return out[:limit]


def undo_spend(ops):
    """Undo steps that would switch something back on (status ACTIVE) or widen targeting again: they can raise spend, like Push live."""
    return [o["line"] for o in ops if (isinstance(o.get("undo"), dict) and str(o["undo"].get("status") or "").upper() == "ACTIVE")
            or o.get("undo_spend")]


def undo(push_id, accept_spend=False):
    recs = [json.loads(l) for l in _log().read_text().splitlines() if l.strip()]
    rec = next((r for r in recs if r["id"] == push_id), None)
    if not rec or not (rec["ok"] or rec.get("partial")):
        raise ValueError("push not found")
    if any(r.get("undo_of") == push_id for r in recs):
        raise ValueError("already undone")
    a = acct()
    ops = rec["ops"]
    on = undo_spend(ops)
    if on and not accept_spend:  # nothing is sent: the UI asks, then calls again with accept_spend
        return {"ok": False, "needs_spend": True, "spend": on, "not_undone": [], "errors": None,
                "message": f"Not undone - this undo can raise spend ({len(on)} change(s): switched back on or wider targeting); accept to undo."}
    refused = meta_audiences.delete_refusal(ops, sys.modules[__name__])  # [audiences] never delete an audience an ad set now uses
    if refused:
        return {"ok": False, "message": refused, "not_undone": [refused], "errors": None}
    progress.start(a, "undo", [(n, "Undo: " + o["line"], 1) for n, o in enumerate(ops)], "sending", "Reversing on Meta, one change at a time")
    idx = {id(o): n for n, o in enumerate(ops)}
    skipped, untouched = [], []
    try:
        errors = _reverse(ops, lambda r, ok: progress.sent(a, idx[id(r)]) if ok else progress.mark(a, idx[id(r)], "failed"),
                          guard=True, skipped=skipped, untouched=untouched)
    except Exception:
        progress.finish(a, False, "Stopped with an error")
        raise
    progress.finish(a, not errors, "Undone" if not errors else "Partly undone")
    stamp = dt.datetime.now()
    with open(_log(), "a") as f:
        f.write(json.dumps({"id": f"{stamp:%Y%m%d-%H%M%S}-undo", "ts": stamp.isoformat(timespec="seconds"), "ok": not errors,
                            "undo_of": push_id, "items": [], "ops": [], "error": "; ".join(errors) or None}, ensure_ascii=False) + "\n")
    try:
        refresh_account()  # only this ad account
    except MetaError:
        pass
    n = len(rec["ops"]) - len(errors) - len(untouched)  # a change whose every field was changed since: not reversed
    msg = f"Undone: {n} change(s) reversed." if not errors else f"Partly undone ({n} of {len(rec['ops'])})."
    if skipped:
        msg += (f" Left as they are, because they were changed after the push: {len(skipped)} field(s) "
                f"({'; '.join(skipped)}).")
    return {"ok": not errors, "message": msg, "not_undone": errors, "skipped": skipped, "errors": None}


def last_push():
    h = [r for r in history(200) if r["ok"]]
    return h[0]["ts"] if h else None


CHANGE_REFERENCE = """Meta (account "meta") draft changes. ids are Meta ids from list_entities (kinds campaigns, adsets, ads, audiences, leadforms).
  {"type":"meta_status","level":"campaign|adset|ad","id":"120..","status":"active|paused"}
  {"type":"meta_budget","level":"campaign|adset","id":"..","budget":40.0}          (account currency, daily; "lifetime":true for lifetime)
     CBO campaigns: change the campaign; otherwise the ad set. The budget type must match the object's (budget_type in
     list_entities); at least the ad account's minimum daily budget. JPY, KRW and other zero-decimal currencies: whole numbers.
  {"type":"meta_end","level":"adset","id":"..","end_date":"2026-12-31"}             (after today; null = no end, refused for a
     lifetime budget)
  {"type":"meta_rename","level":"campaign|adset|ad","id":"..","new_name":".."}
  {"type":"meta_targeting","level":"adset","id":"..","countries":["GB","DE"],"age_min":25,"age_max":65}  (ages 18-65, min <= max;
     one side alone keeps the other's live value. Advantage+ audience ad sets: age_min / age_max are hard limits (min at most
     25, max 65); change the age suggestion with "age_range":[25,55] instead. Special ad categories (housing, employment,
     credit): age 18-65 only and no lookalike audiences. Replaces the country list;
     the ad set's regions / cities stay. ISO 2-letter codes; [] alone changes nothing; "countries":[],"countries_clear":true
     removes every country, only when a region or city remains. Refused:
     countries Meta doesn't serve (CU, IR, KP, SY, RU), a country that overlaps a region / city of the ad set in that country,
     a country the ad set excludes)
  {"type":"meta_placements","level":"adset","id":"..","advantage":true}             (Advantage+ placements: Meta picks)
  {"type":"meta_placements","level":"adset","id":"..","advantage":false,"publisher_platforms":["facebook","instagram"],
   "facebook_positions":["feed","story"],"instagram_positions":["stream","story","reels"]}   (merged into the ad set's targeting)
  {"type":"meta_copy","level":"ad","id":"..","primary_text":"..","headline":"..","description":"..","link":"https://..","cta":"LEARN_MORE"}
     (only the fields given change; single image/video ads (edit_type meta_copy); the ad goes back to Meta review)
  {"type":"meta_carousel_copy","level":"ad","id":"..","primary_text":"..","link":"..",
   "cards":[{"index":0,"name":"..","description":"..","link":"..","cta":".."}]}   (carousel ads, edit_type meta_carousel_copy;
     index is 0-based from the ad's "cards"; only the cards and fields given change; images stay)
  {"type":"meta_feed_copy","level":"ad","id":"..","bodies":[".."],"titles":[".."],"descriptions":[".."],"link_urls":["https://.."]}
     (flexible / Advantage+ creative, edit_type meta_feed_copy; each list given replaces that list; up to 5 options)
  {"type":"meta_new_campaign","ref":"c1","name":"..","objective":"traffic|awareness|engagement|leads|sales",
   "daily_budget":50.0,"special_ad_categories":[]}     (daily_budget = campaign budget (CBO), leave it out for ad set budgets;
     job ads need ["EMPLOYMENT"]. Always created Paused, lowest-cost bidding)
  {"type":"meta_new_adset","ref":"s1","campaign_id":"<id> or d-c1","name":"..","daily_budget":20.0,"countries":["GB"],
   "age_min":25,"age_max":65,"start_date":"2026-12-01","end_date":"2027-01-31","optimization_goal":"(optional)",
   "conversion_event":"PURCHASE|LEAD|<custom event>","advantage_audience":false,"age_range":[25,55] (Advantage+ audience
   only: the age suggestion),"placements":{"advantage":true}}   (placements: Audience Network or Messenger need Facebook or
     Instagram too)
     (daily_budget only when the campaign has no campaign budget. Defaults per objective: traffic LANDING_PAGE_VIEWS,
      awareness REACH, engagement POST_ENGAGEMENT, leads OFFSITE_CONVERSIONS (pixel, LEAD), sales OFFSITE_CONVERSIONS
      (pixel, PURCHASE); billing IMPRESSIONS. Always created Paused. An exact moment instead of a date:
      "start_at":"2027-01-01T12:00+07:00","end_at":"2027-01-17T12:00+07:00" (with its UTC offset; not both forms))
  {"type":"meta_new_ad","adset_id":"<id> or d-s1","name":"..","from_ad":"<ad id to copy image/video and texts from>",
   "media_id":"<from an upload, instead of or as well as from_ad>","primary_text":"..","headline":"..","description":"..",
   "link":"..","cta":".."}   (always created Paused. With media_id and no from_ad, link, primary_text and headline are needed.
     The file is uploaded to the ad account's media library only at Push live; undo deletes the ad, the library file stays)
  {"type":"meta_new_ad","adset_id":"..","name":"..","media_id":"<4:5 upload>","media_id_vertical":"<9:16 upload>",
   "primary_text":"..","headline":"..","link":"..","cta":".."}   (optional media_id_vertical: a second upload of the same
     kind (image + image or video + video), ideally 9:16 (1080x1920). One ad: Meta shows media_id in feeds and the other
     placements, media_id_vertical in Facebook / Instagram Stories and Reels (placement asset customisation). Keep the ad
     set on Advantage+ placements. Works with lead_form_id too; not with from_ad or cards. Both files upload at Push live)
  {"type":"meta_new_ad","adset_id":"<id> or d-s1","name":"..","primary_text":"..","link":"<see more link>","cta":"..",
   "cards":[{"media_id":"<uploaded image>","name":"<card headline>","description":"..","link":"..","cta":"(optional)"}, ..]}
     (a new carousel: 2-10 cards, each an uploaded image; no from_ad / media_id. Cards keep their order and Meta adds
      no end card. Images are uploaded at Push live. Always created Paused. A carousel can't carry a lead form)
  Lead ads (instant forms), all in one add_to_draft call:
  {"type":"meta_leadform","ref":"f1","name":"..","locale":"en_GB","intro":{"headline":"..","text":"..","button":".."},
   "questions":[{"type":"FULL_NAME"},{"type":"EMAIL"},{"type":"PHONE"},
                {"type":"CUSTOM","label":"Which destination?","options":["Egypt","Maldives"]},{"type":"CUSTOM","label":"Anything else?"}],
   "privacy_url":"https://../privacy-policy/","privacy_text":"Privacy policy",
   "thank_you":{"title":"..","body":"..","button":"..","url":"https://.."},"higher_intent":true}
     (a new lead form on the ad account's Facebook Page. Standard question types: FULL_NAME, FIRST_NAME, LAST_NAME, EMAIL,
      PHONE, CITY, COUNTRY, STATE, ZIP, STREET_ADDRESS, DATE_OF_BIRTH, GENDER, JOB_TITLE, COMPANY_NAME, WORK_EMAIL,
      WORK_PHONE_NUMBER; CUSTOM with 2-15 options = multiple choice, without = short answer. higher_intent false = "More
      volume" (no review screen). Meta has no test run for forms: Studio checks it, Meta checks it at push. A form can't be
      deleted on Meta, so undo archives it. Studio never reads the leads themselves)
  then a Leads campaign ("objective":"leads"), an ad set with "optimization_goal":"LEAD_GENERATION" (the form opens on the ad;
  Page from the ad account) and ads with "lead_form_id":"<form id from list_entities leadforms> or d-f1":
  {"type":"meta_new_ad","adset_id":"d-s1","name":"..","media_id":"..","primary_text":"..","headline":"..","cta":"SIGN_UP",
   "lead_form_id":"d-f1"}   (no link needed; cta for lead ads: SIGN_UP, LEARN_MORE, APPLY_NOW, GET_QUOTE, SUBSCRIBE,
     DOWNLOAD, GET_OFFER, BOOK_TRAVEL, CONTACT_US, INQUIRE_NOW, REQUEST_TIME; from_ad + lead_form_id copies an ad and points
     it at the form. A lead form ad set needs a form on every new ad; a form only works in such an ad set)
  Links: https:// (or http://) with a website address, no spaces. cta: one of the call to action types in meta_config
  (LEARN_MORE, BOOK_NOW, SHOP_NOW, GET_QUOTE, SEE_DETAILS, ...). Names can't be empty.
  "ref" names a new campaign / ad set inside one add_to_draft call; "d-<ref or draft item id>" points at it.
  Push order: new campaigns, then new ad sets, then new ads, then edits. Rollback and undo set to DELETED only what that
  push created; anything that existed before only gets its old values back.
  {"type":"meta_targeting","level":"adset","id":"..","audiences_add":["<audience id>"],"audiences_remove":[..],
   "excluded_add":[..],"excluded_remove":[..]}   (include / exclude custom audiences on an ad set; leaving one out widens reach)
Audiences (meta_audience; created / changed on Meta only at Push live, never checked on Meta before it; see audience_add_to_draft):
  {"type":"meta_audience","action":"create","kind":"website","name":"..","retention_days":30 (1-180),
   "rules":[{"field":"url","op":"contains|equals|not_contains","value":"/egypt"},{"field":"event","value":"SelectCabin"}],
   "match":"any|all","exclude":[..],"prefill":true}
  {"type":"meta_audience","action":"create","kind":"engagement","name":"..","source":"page|instagram|lead_form",
   "event":"page: engaged|visited|messaged|cta|saved|post; instagram: engaged|all|visited|messaged;
   lead_form: opened|not_submitted|submitted","retention_days":365 (page / instagram 1-730, lead_form 1-90),
   "form_ids":[..] (lead_form: lead form ids)}   (video viewer audiences: not available yet)
  {"type":"meta_audience","action":"create","kind":"lookalike","name":"..","seed_id":"<audience id>","ratio":1 (1-10 %)}
     or "from":1,"to":3 for a 1-3% band. Never a country: the ad set's location decides. Seed needs 100+ people.
  {"type":"meta_audience","action":"edit","id":"..","name":"..","description":".."}   (name and description only: rules,
     retention and sources can't be changed on an existing audience; create a new one)
  {"type":"meta_audience","action":"remove","id":".."}   (final; refused while an ad set or lookalike uses it)
Customer lists (subtype CUSTOM) and lead forms are read only. Personal data: UK GDPR check needed before any upload/download.
  Studio never uploads customer lists and never downloads leads.
Rules: primary text ends with a blank line + the link; no commas in prices; no em dash, Bahamas, cabins, yacht,
guarantees, Expeditions, emojis; prices and % in the copy must be on the linked page; dead links block."""


PREVIEW_FORMATS = {"facebook": "MOBILE_FEED_STANDARD", "instagram": "INSTAGRAM_STANDARD", "stories": "INSTAGRAM_STORY",
                   "desktop": "DESKTOP_FEED_STANDARD", "reels": "INSTAGRAM_REELS"}


# Previews are cached on disk per ad + creative + placement: a new creative (copy change) gets a new key, so a cached
# preview never shows old copy. Meta's iframe links carry a short-lived token, so entries expire after PREVIEW_TTL.
PREVIEW_TTL = 6 * 3600
PREVIEW_FILE = core.STUDIO_DIR / "meta_preview_cache.json"
_pv_lock = threading.Lock()
_pv = None


def _pv_load():
    global _pv
    if _pv is None:
        try:
            _pv = json.loads(PREVIEW_FILE.read_text())
        except (OSError, ValueError):
            _pv = {}
    return _pv


def ad_preview(ad_id, placement="facebook", creative_id=None):
    """Meta's own rendering of the ad (an iframe from Meta), as people see it. Read-only. Cached (see PREVIEW_TTL)."""
    fmt = PREVIEW_FORMATS.get(placement, "MOBILE_FEED_STANDARD")
    key = f"{ad_id}|{creative_id or ''}|{fmt}"
    now = time.time()
    with _pv_lock:
        hit = _pv_load().get(key)
    if hit and now - hit["at"] < PREVIEW_TTL:
        return {"placement": placement, "html": hit["html"], "cached": True}
    data = get(f"{ad_id}/previews", ad_format=fmt).get("data") or []
    out = data[0]["body"] if data else ""
    if out:
        with _pv_lock:
            pv = _pv_load()
            pv[key] = {"at": now, "html": out}
            for k in [k for k, v in pv.items() if now - v["at"] >= PREVIEW_TTL]:
                del pv[k]
            try:
                core.STUDIO_DIR.mkdir(parents=True, exist_ok=True)
                tmp = PREVIEW_FILE.with_suffix(".tmp")
                tmp.write_text(json.dumps(pv))
                tmp.replace(PREVIEW_FILE)
            except OSError:
                pass
    return {"placement": placement, "html": out}


# ---------- media: stored locally first, uploaded to Meta only by Push live ----------

MEDIA_DIR = core.STUDIO_DIR / "meta_media"
MEDIA_TYPES = {"jpg": ("image", "image/jpeg"), "png": ("image", "image/png"), "mp4": ("video", "video/mp4"), "mov": ("video", "video/quicktime")}
MEDIA_MAX = {"image": 30 * 1024 * 1024, "video": 250 * 1024 * 1024}
VIDEO_WAIT = 600  # seconds Studio waits for Meta to finish processing an uploaded video
_media_lock = threading.Lock()


def _media_index():
    try:
        return json.loads((MEDIA_DIR / "index.json").read_text())
    except (OSError, ValueError):
        return {}


def _media_save(fn):
    """Read-modify-write the media index under a lock (server and MCP are separate processes)."""
    import fcntl
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    with _media_lock, open(MEDIA_DIR / ".index.lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        idx = _media_index()
        out = fn(idx)
        tmp = MEDIA_DIR / "index.tmp"
        tmp.write_text(json.dumps(idx, indent=1, ensure_ascii=False))
        tmp.replace(MEDIA_DIR / "index.json")
        return out


def _sniff(ext, data):
    if ext == "jpg":
        return data[:3] == b"\xff\xd8\xff"
    if ext == "png":
        return data[:8] == b"\x89PNG\r\n\x1a\n"
    return data[4:8] in (b"ftyp", b"moov", b"wide", b"mdat", b"free", b"skip")


# ---------- media facts: size, length and aspect read from the file headers (warnings per placement, never blocks) ----------

HEAD_MAX = 2 * 1024 * 1024      # bytes of an image read to find its size (JPEG: the frame header after EXIF)
MOOV_MAX = 64 * 1024 * 1024     # biggest MP4 / MOV index (moov box) read to find the video's size and length
_SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def _png_size(b):
    if b[:8] == b"\x89PNG\r\n\x1a\n" and b[12:16] == b"IHDR" and len(b) >= 24:
        return int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big")
    return None


def _jpeg_size(b):
    i = 2
    while i + 9 < len(b):
        if b[i] != 0xFF:
            i += 1
            continue
        mk = b[i + 1]
        if mk == 0xFF:
            i += 1
            continue
        if mk in (0xD8, 0x01) or 0xD0 <= mk <= 0xD7:
            i += 2
            continue
        seg = int.from_bytes(b[i + 2:i + 4], "big")
        if mk in _SOF:
            h, w = int.from_bytes(b[i + 5:i + 7], "big"), int.from_bytes(b[i + 7:i + 9], "big")
            return (w, h) if w and h else None
        if seg < 2:
            return None
        i += 2 + seg
    return None


def _boxes(b, start=0, end=None):
    """(type, payload start, payload end) of the ISO-BMFF boxes in b[start:end]."""
    end = len(b) if end is None else end
    i = start
    while i + 8 <= end:
        size, typ, hdr = int.from_bytes(b[i:i + 4], "big"), b[i + 4:i + 8], 8
        if size == 1 and i + 16 <= end:
            size, hdr = int.from_bytes(b[i + 8:i + 16], "big"), 16
        elif size == 0:
            size = end - i
        if size < hdr or i + size > end:
            return
        yield typ, i + hdr, i + size
        i += size


def _fix(b, o):
    return int.from_bytes(b[o:o + 4], "big", signed=True) / 65536.0


def _moov_facts(b):
    """From a moov box payload: {"width", "height", "duration"} of the first video track (rotation applied)."""
    out = {}
    for typ, s0, e0 in _boxes(b):
        if typ == b"mvhd" and e0 - s0 >= 32:
            v = b[s0]
            ts, du = ((int.from_bytes(b[s0 + 12:s0 + 16], "big"), int.from_bytes(b[s0 + 16:s0 + 20], "big")) if v == 0 else
                      (int.from_bytes(b[s0 + 20:s0 + 24], "big"), int.from_bytes(b[s0 + 24:s0 + 32], "big")))
            if ts:
                out["duration"] = round(du / ts, 2)
        elif typ == b"trak" and "width" not in out:
            for t2, s1, e1 in _boxes(b, s0, e0):
                if t2 != b"tkhd" or s1 >= e1:  # an empty or cut-off tkhd: no size in it
                    continue
                w_at = 76 if b[s1] == 0 else 88
                if e1 - s1 < w_at + 8:
                    continue
                w, h = _fix(b, s1 + w_at), _fix(b, s1 + w_at + 4)
                if w > 0 and h > 0:
                    m0 = s1 + w_at - 36
                    a, bb = _fix(b, m0), _fix(b, m0 + 4)
                    if abs(a) < 0.01 and abs(bb) > 0.5:  # turned 90 or 270 degrees: shown portrait / landscape the other way
                        w, h = h, w
                    out["width"], out["height"] = int(round(w)), int(round(h))
    return out


def _video_facts(f, size):
    pos = 0
    while pos + 8 <= size:
        f.seek(pos)
        hd = f.read(16)
        if len(hd) < 8:
            break
        n, typ, hdr = int.from_bytes(hd[:4], "big"), hd[4:8], 8
        if n == 1:
            n, hdr = int.from_bytes(hd[8:16], "big"), 16
        elif n == 0:
            n = size - pos
        if n < hdr:
            break
        if typ == b"moov":
            if n - hdr > MOOV_MAX:
                return {}
            f.seek(pos + hdr)
            return _moov_facts(f.read(n - hdr))
        pos += n
    return {}


def _facts_of(path, kind):
    """{"width", "height"} (+ "duration" in seconds for a video) from the file headers; {} when they can't be read."""
    try:
        size = path.stat().st_size
        with open(path, "rb") as f:
            if kind == "video":
                return _video_facts(f, size)
            head = f.read(HEAD_MAX)
    except OSError:
        return {}
    except Exception:  # noqa: BLE001 - a broken header is "size unknown", never a failed upload or check
        return {}
    try:
        wh = _png_size(head) or _jpeg_size(head)
    except Exception:  # noqa: BLE001
        return {}
    return {"width": wh[0], "height": wh[1]} if wh else {}


def media_facts(media_id):
    """The stored file's facts (read once, then kept in the media index)."""
    m = media_info(media_id)
    if isinstance(m.get("facts"), dict):
        return m["facts"]
    facts = _facts_of(MEDIA_DIR / m["file"], m["kind"])

    def upd(idx):
        if media_id in idx:
            idx[media_id]["facts"] = facts
    _media_save(upd)
    return facts


FEED_POS = {"facebook": {"feed", "marketplace", "video_feeds", "search", "profile_feed", "biz_disco_feed", "notification"},
            "instagram": {"stream", "explore", "explore_home", "profile_feed", "ig_search"}, "messenger": set(),
            "audience_network": {"classic"}, "threads": {"threads_stream"}}
STORY_POS = {"facebook": {"story"}, "instagram": {"story"}, "messenger": {"story"}}
REELS_POS = {"facebook": {"facebook_reels", "facebook_reels_overlay"}, "instagram": {"reels", "profile_reels"}}
IMG_MIN = 600         # px: below this on the short side Meta's own guide calls the image too small (1080 recommended)
VID_MIN = 600         # px, the same for video
FEED_RATIO = (0.8, 1.91)  # 4:5 .. 1.91:1: wider or taller is cropped in feeds
FULL_RATIO = 0.65     # Stories / Reels fill the screen at 9:16 (0.5625); wider than this shows with space around it
STORY_MAX = 120       # seconds: Facebook Stories ads (Instagram Stories cut longer videos into 60 s cards)
REELS_MAX = 15 * 60   # seconds: Reels ads
FEED_MAX = 241 * 60   # seconds: Feed videos


def _groups(tg):
    """Placement groups an ad set shows in: feed / story / reels (None = Advantage+ placements: Meta picks, all three)."""
    tg = tg or {}
    plats = tg.get("publisher_platforms")
    if not plats:
        return None
    out = set()
    for p in plats:
        pos = tg.get(f"{p}_positions")
        for g, table in (("feed", FEED_POS), ("story", STORY_POS), ("reels", REELS_POS)):
            if (set(pos) & table.get(p, set())) if pos else table.get(p):
                out.add(g)
    return out


def _adset_targeting(sid, d, items):
    """The targeting a new ad lands in: the live ad set's, or a new draft ad set's placements. {} when not known."""
    r = _ref(sid)
    if r:
        it = (items or {}).get(r) or {}
        ch = it.get("change") or {}
        pl = ch.get("placements") or {}
        return _apply_placements({}, pl) if pl else {}
    try:
        return _find(d, "adset", sid).get("targeting") or {}
    except (ValueError, KeyError, TypeError):
        return {}


def media_warnings(media_id, targeting=None, label="", skip=()):
    """Warnings for an uploaded file per placement (resolution, aspect, length). Never blocks: Meta decides.
    targeting: the ad set's (placements); None or no placement lists = Advantage+ placements (every group).
    skip: placement groups ("feed", "story", "reels") this file is not shown in (a main + vertical pair)."""
    try:
        m = media_info(media_id)
        f = media_facts(media_id)
    except Exception:  # noqa: BLE001 - warnings only: never break a check or an upload
        return []
    w, h = f.get("width"), f.get("height")
    groups = _groups(targeting)
    auto = groups is None
    groups = ({"feed", "story", "reels"} if auto else groups) - set(skip)
    pre = f"{label}: " if label else ""
    out = []
    kind = m["kind"]
    if not w or not h:
        return [f"{pre}Studio couldn't read the {kind}'s size; check it in Meta's preview"] if kind == "video" or m["ext"] in ("jpg", "png") else []
    r = w / h
    if min(w, h) < (IMG_MIN if kind == "image" else VID_MIN):
        out.append(f"{pre}the {kind} is {w}x{h} px: small for Meta (1080 px recommended), it can look blurry")
    if "feed" in groups and not FEED_RATIO[0] - 0.01 <= r <= FEED_RATIO[1] + 0.01:
        out.append(f"{pre}Feed{' (if Meta shows it there)' if auto else ''}: the {kind} is {w}x{h}, Feed shows 1.91:1 to 4:5, "
                   "so it is cropped")
    full = sorted(groups & {"story", "reels"})
    if full and r > FULL_RATIO:
        where = " and ".join({"story": "Stories", "reels": "Reels"}[g] for g in full)
        out.append(f"{pre}{where}{' (if Meta shows it there)' if auto else ''}: the {kind} is {w}x{h}, full screen is 9:16 "
                   "(e.g. 1080x1920), so it shows smaller with space around it")
    dur = f.get("duration")
    if kind == "video" and isinstance(dur, (int, float)):
        if dur < 1:
            out.append(f"{pre}the video is {dur:g} s long: Meta needs at least 1 second")
        if "story" in groups and dur > STORY_MAX:
            out.append(f"{pre}Stories: the video is {round(dur)} s; Stories ads take up to {STORY_MAX} s (Instagram cuts it into 60 s cards)")
        elif "story" in groups and dur > 60:
            out.append(f"{pre}Instagram Stories: the video is {round(dur)} s, longer than 60 s is shown in parts")
        if "reels" in groups and dur > REELS_MAX:
            out.append(f"{pre}Reels: the video is {round(dur / 60)} min; Reels ads take up to {REELS_MAX // 60} minutes")
        if "feed" in groups and dur > FEED_MAX:
            out.append(f"{pre}Feed: the video is {round(dur / 60)} min; Feed videos can be up to {FEED_MAX // 60} minutes")
    return out


def _media_name(filename):
    name = Path(str(filename or "upload")).name[:120]
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    ext = {"jpeg": "jpg"}.get(ext, ext)
    if ext not in MEDIA_TYPES:
        raise ValueError("only .jpg, .png, .mp4 and .mov files")
    return name, ext, MEDIA_TYPES[ext][0]


def _media_keep(name, ext, kind, sha, size, part):
    """A stored upload (already at `part`) -> its place in the library + index entry + the reply."""
    path = MEDIA_DIR / f"{sha}.{ext}"
    if path.exists():
        part.unlink(missing_ok=True)  # the same file is already in the library
    else:
        part.replace(path)
    facts = _facts_of(path, kind)

    def upd(idx):
        e = idx.setdefault(sha, {"uploads": {}, "stored": dt.datetime.now().isoformat(timespec="seconds")})
        e.update(name=name, ext=ext, kind=kind, size=size, file=path.name, facts=facts)
        return e
    _media_save(upd)
    return {"media_id": sha, "kind": kind, "name": name, "size": size, **{k: facts[k] for k in ("width", "height", "duration") if k in facts},
            "warnings": media_warnings(sha)}


def store_media(filename, data):
    """Keep an image (jpg/png, up to 30 MB) or video (mp4/mov, up to 250 MB) on this Mac for a new ad. Nothing goes to
    Meta here: the file is uploaded to the ad account by Push live. data: bytes, or a base64 string (a big file is better
    sent with store_media_stream: raw bytes, never held in memory).
    -> {media_id, kind, name, size, width, height, duration (video), warnings (per placement, never blocking)}.
    Use media_id in a meta_new_ad change."""
    if isinstance(data, str):
        try:
            data = base64.b64decode(data.split(",", 1)[1] if data.startswith("data:") else data, validate=True)
        except ValueError:
            raise ValueError("the file is not valid base64") from None
    name, ext, kind = _media_name(filename)
    if not data:
        raise ValueError("the file is empty")
    if len(data) > MEDIA_MAX[kind]:
        raise ValueError(f"{kind}s can be up to {MEDIA_MAX[kind] // (1024 * 1024)} MB")
    if not _sniff(ext, data):
        raise ValueError(f"the file does not look like a .{ext}")
    sha = hashlib.sha256(data).hexdigest()
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = MEDIA_DIR / f"{sha}.part"
    if not (MEDIA_DIR / f"{sha}.{ext}").exists():
        tmp.write_bytes(data)
    return _media_keep(name, ext, kind, sha, len(data), tmp)


STREAM_PIECE = 1024 * 1024


def store_media_stream(filename, stream, length):
    """store_media for raw bytes read from `stream` (the request body, application/octet-stream): written to disk piece
    by piece while hashing, never held whole in memory, no base64. length: Content-Length (required, checked first)."""
    name, ext, kind = _media_name(filename)
    try:
        length = int(length)
    except (TypeError, ValueError):
        raise ValueError("the upload needs its length") from None
    if length <= 0:
        raise ValueError("the file is empty")
    if length > MEDIA_MAX[kind]:
        raise ValueError(f"{kind}s can be up to {MEDIA_MAX[kind] // (1024 * 1024)} MB")
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = MEDIA_DIR / f"in-{uuid.uuid4().hex}.part"
    sha, left, head = hashlib.sha256(), length, b""
    try:
        with open(tmp, "wb") as out:
            while left > 0:
                b = stream.read(min(STREAM_PIECE, left))
                if not b:
                    raise ValueError("the upload stopped before the whole file arrived")
                if len(head) < 16:
                    head += b[:16]
                    if len(head) >= 16 and not _sniff(ext, head):
                        raise ValueError(f"the file does not look like a .{ext}")
                sha.update(b)
                out.write(b)
                left -= len(b)
        if not _sniff(ext, head):
            raise ValueError(f"the file does not look like a .{ext}")
        return _media_keep(name, ext, kind, sha.hexdigest(), length, tmp)
    finally:
        if tmp.exists():
            tmp.unlink()


def media_info(media_id):
    if not re.fullmatch(r"[0-9a-f]{64}", str(media_id or "")):
        raise ValueError("media_id is not valid")
    m = _media_index().get(media_id)
    if not m or not (MEDIA_DIR / m["file"]).exists():
        raise ValueError("media_id not found: upload the file again")
    return m


def media_file(media_id):
    """-> (path, content type) of a stored file, so the UI can show it before it is on Meta."""
    m = media_info(media_id)
    return MEDIA_DIR / m["file"], MEDIA_TYPES[m["ext"]][1]


def list_media():
    return [{"media_id": k, "name": v["name"], "kind": v["kind"], "size": v["size"], "stored": v.get("stored"),
             "on_meta": act() in (v.get("uploads") or {})} for k, v in sorted(_media_index().items(), key=lambda kv: kv[1].get("stored", ""), reverse=True) if v.get("source") != "social"]


CHUNK_TRIES = 4  # tries per chunk of a resumable video upload (the first + 3 retries)
CHUNK_BACKOFF = (2, 5, 15)  # seconds before each retry of a chunk
CHUNK_TIMEOUT = 300  # seconds for one chunk to reach Meta
CHUNK_READ_MAX = 8 * 1024 * 1024  # bytes read from disk at once; a larger chunk Meta asks for is streamed in pieces
POLL_EVERY = 10  # seconds between checks while Meta processes a video
_upload_locks = {}  # (ad account, media id) -> lock: one upload of a file at a time (push and Prepare for Meta)


def _upload_lock(a, media_id):
    with _media_lock:
        return _upload_locks.setdefault((a, media_id), threading.Lock())


class _FileSlice:
    """Bytes start .. start+length of an open file, read on demand at most CHUNK_READ_MAX at a time (a chunk Meta asks
    for that is too big to hold in memory is streamed from disk instead)."""

    def __init__(self, f, start, length):
        self.f, self.start, self.length, self.pos = f, int(start), int(length), 0

    def __len__(self):
        return self.length

    def read(self, n=-1):
        left = self.length - self.pos
        n = left if n is None or n < 0 else min(n, left)
        n = min(n, CHUNK_READ_MAX)
        if n <= 0:
            return b""
        self.f.seek(self.start + self.pos)
        b = self.f.read(n)
        if not b:
            raise OSError("the video file got shorter while it was uploading")
        self.pos += len(b)
        return b


class _Body:
    """A request body made of bytes and _FileSlice parts, read in pieces (http.client sends objects with read())."""

    def __init__(self, parts):
        self.parts = list(parts)

    def __len__(self):
        return sum(len(p) for p in self.parts)

    def read(self, n=-1):
        while self.parts:
            p = self.parts[0]
            if isinstance(p, (bytes, bytearray)):
                if not p:
                    self.parts.pop(0)
                    continue
                n2 = len(p) if n is None or n < 0 else n
                out, rest = bytes(p[:n2]), p[n2:]
                if rest:
                    self.parts[0] = rest
                else:
                    self.parts.pop(0)
                return out
            b = p.read(n if n is not None and n >= 0 else CHUNK_READ_MAX)
            if b:
                return b
            self.parts.pop(0)
        return b""


def _post_multipart(edge, params, field, filename, chunk, timeout=CHUNK_TIMEOUT):
    """multipart/form-data POST of one chunk of a file (the transfer phase of Meta's resumable advideos upload).
    chunk: bytes, or a _FileSlice streamed from disk (at most CHUNK_READ_MAX in memory). Not retried here:
    _upload_video retries a chunk."""
    meta_api.pace(act())
    boundary = uuid.uuid4().hex
    head = b"".join(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                    for k, v in {**(params or {}), "access_token": meta_api.TOKEN}.items())
    head += (f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
             f'Content-Type: application/octet-stream\r\n\r\n').encode()
    tail = f"\r\n--{boundary}--\r\n".encode()
    hdrs = {"Content-Type": f"multipart/form-data; boundary={boundary}", "Accept": "application/json"}
    if isinstance(chunk, (bytes, bytearray)):
        data = head + bytes(chunk) + tail
    else:
        data = _Body([head, chunk, tail])
        hdrs["Content-Length"] = str(len(data))
    req = urllib.request.Request(f"{meta_api.API}/{edge}", data=data, method="POST", headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read())["error"]
        except (ValueError, KeyError, TypeError, OSError):
            err = {"message": f"HTTP {e.code}"}
        raise MetaError(err, status=e.code) from None
    except (urllib.error.URLError, OSError) as e:
        raise MetaError({"message": f"no answer from Meta ({getattr(e, 'reason', None) or e.__class__.__name__})",
                         "is_transient": True}) from None


def _resume_at(ex):
    """(start, end) offsets Meta asks for in a refused chunk's error_data, else None."""
    d = ex.err.get("error_data") if isinstance(getattr(ex, "err", None), dict) else None
    if isinstance(d, str):
        try:
            d = json.loads(d)
        except ValueError:
            d = None
    if isinstance(d, dict) and d.get("start_offset") is not None and d.get("end_offset") is not None:
        try:
            return int(d["start_offset"]), int(d["end_offset"])
        except (TypeError, ValueError):
            return None
    return None


def _say(report, label, status, pct=None):
    if report:
        try:
            report(label, status, pct)
        except Exception:  # noqa: BLE001 - a progress report never stops an upload
            pass


def _upload_video(path, name, report=None):
    """Meta's resumable upload (act_<id>/advideos, upload_phase start / transfer / finish). The file is read from disk
    one chunk at a time (Meta says which bytes it wants next); a chunk that fails is sent again (CHUNK_TRIES), from
    where Meta says to resume. report(label, status, pct) gets "uploading" byte progress. -> video id."""
    path = Path(path)
    size = path.stat().st_size
    edge = f"{act()}/advideos"
    st = post(edge, {"upload_phase": "start", "file_size": size})
    sid, vid = st.get("upload_session_id"), st.get("video_id")
    if not sid or not vid:
        raise MetaError({"message": "Meta did not start the video upload (no upload session)"})
    start, end = int(st.get("start_offset") or 0), int(st.get("end_offset") or 0)
    _say(report, "Uploading video 0%", "uploading", 0)
    with open(path, "rb") as f:
        while start < end:
            tries = 0
            while True:
                f.seek(start)
                # Meta says how many bytes it wants next; above CHUNK_READ_MAX they are streamed, never read at once
                chunk = f.read(end - start) if end - start <= CHUNK_READ_MAX else _FileSlice(f, start, end - start)
                try:
                    r = _post_multipart(edge, {"upload_phase": "transfer", "upload_session_id": sid, "start_offset": start},
                                        "video_file_chunk", path.name, chunk)
                    break
                except MetaError as ex:
                    tries += 1
                    at = _resume_at(ex)
                    if tries >= CHUNK_TRIES or not (at or ex.transient or ex.rate_limited):
                        raise MetaError({"message": f"the video upload stopped at {start * 100 // max(size, 1)}%: {ex}"}) from None
                    if at:
                        start, end = at
                    time.sleep(CHUNK_BACKOFF[min(tries, len(CHUNK_BACKOFF)) - 1])
            del chunk
            nxt, nend = int(r.get("start_offset", end)), int(r.get("end_offset", end))
            if nxt <= start and nxt < nend:
                raise MetaError({"message": "Meta did not move the video upload on; try again"})
            start, end = nxt, nend
            pct = min(100, start * 100 // max(size, 1))
            _say(report, f"Uploading video {pct}%", "uploading", pct)
    fin = post(edge, {"upload_phase": "finish", "upload_session_id": sid, "title": name, "name": name})
    if fin.get("success") is False:
        raise MetaError({"message": "Meta did not accept the finished video upload"})
    return str(vid)


def _wait_video(video_id, limit=None, report=None, first=None):
    """Wait (bounded) until Meta has processed an uploaded video, reporting status.processing_progress as
    "processing". first: a status already read (saves one GET). -> a thumbnail URL for the creative."""
    limit = VIDEO_WAIT if limit is None else limit
    t0 = time.time()
    st = first
    while True:
        if st is None:
            st = (get(str(video_id), fields="status").get("status") or {})
        vs = st.get("video_status")
        if vs == "ready":
            break
        if vs == "error":
            raise MetaError({"message": f"Meta could not process the video ({(st.get('processing_progress') or '')})".replace(" ()", "")})
        pp = (st.get("processing_phase") or {}).get("status") if isinstance(st.get("processing_phase"), dict) else None
        pct = st.get("processing_progress")
        if isinstance(pct, (int, float)):
            _say(report, f"Meta is processing the video {int(pct)}%", "processing", int(pct))
        else:
            _say(report, "Meta is processing the video" + (f" ({pp})" if pp else ""), "processing")
        if time.time() - t0 > limit:
            raise MetaError({"message": f"the video was still processing after {limit // 60} minutes: nothing was kept, "
                                        "push again in a while (the upload is reused)"})
        time.sleep(POLL_EVERY)
        st = None
    return _thumb_url(video_id)


def _thumb_url(video_id):
    """A fresh thumbnail URL of a processed video (Meta's thumbnail URLs are signed and expire, so one saved at an earlier
    upload is never sent again: it is read here, right before the creative is made)."""
    th = get(f"{video_id}/thumbnails", fields="uri,is_preferred").get("data") or []
    pick = next((x for x in th if x.get("is_preferred")), th[0] if th else None)
    if not pick or not pick.get("uri"):
        raise MetaError({"message": "Meta made no thumbnail for the video"})
    return pick["uri"]


def upload_media(media_id, report=None):
    """Put a stored file into the ad account's media library (Push live, or Prepare for Meta).
    -> {"hash"} or {"video_id", "image_url"}. An earlier upload to the same ad account is reused; a reused video is
    checked once (one GET) and waited for if Meta is still processing it, and its thumbnail URL is always read again
    (Meta's thumbnail URLs expire). Library media are not deleted by undo.
    report(label, status, pct): "uploading" / "processing" progress."""
    a = act()
    with _upload_lock(a, media_id):
        m = media_info(media_id)
        ref = dict((m.get("uploads") or {}).get(a) or {})
        path = MEDIA_DIR / m["file"]
        if m["kind"] == "image":
            if ref.get("hash"):
                return ref
            _say(report, "Uploading image", "uploading")
            r = post(f"{a}/adimages", {"bytes": base64.b64encode(path.read_bytes()).decode(), "name": m["name"]})
            img = next(iter((r.get("images") or {}).values()), None)
            if not img or not img.get("hash"):
                raise MetaError({"message": "Meta did not return an image hash for the upload"})
            ref = {"hash": img["hash"]}
            _remember_upload(media_id, ref)
            return ref
        first = None
        if ref.get("video_id"):
            try:
                first = get(str(ref["video_id"]), fields="status").get("status") or {}
            except MetaError as ex:
                if ex.transient or ex.rate_limited:
                    raise
                ref, first = {}, None  # gone from the ad account's library: upload it again
            if first and first.get("video_status") == "error":
                ref, first = {}, None  # Meta could not process the saved upload: treat it as missing, upload it again
            if first and first.get("video_status") == "ready":  # reused: a fresh thumbnail URL, the saved one may have expired
                ref["image_url"] = _thumb_url(ref["video_id"])
                _remember_upload(media_id, ref)
                return ref
        if not ref.get("video_id"):
            ref = {"video_id": _upload_video(path, m["name"], report)}
            _remember_upload(media_id, ref)  # keep the id even if processing times out, so the next push reuses it
        ref["image_url"] = _wait_video(ref["video_id"], report=report, first=first)
        _remember_upload(media_id, ref)
        return ref


def _remember_upload(media_id, ref):
    a = act()

    def upd(idx):
        idx[media_id].setdefault("uploads", {})[a] = {**ref, "at": dt.datetime.now().isoformat(timespec="seconds")}
    _media_save(upd)


def resolve_media(path=None, media_id=None):
    """A file in Studio's media library -> its media id. path: the media id, the stored file name, or a path to that
    file inside the library folder. Anything else is refused (Prepare for Meta never reads other files)."""
    v = str(media_id or path or "").strip()
    if re.fullmatch(r"[0-9a-f]{64}", v):
        media_info(v)
        return v
    if not v:
        raise ValueError("path is missing: pick a file from the media library")
    p = Path(v)
    if p.is_absolute() or len(p.parts) > 1:
        try:
            p.resolve().relative_to(MEDIA_DIR.resolve())
        except (ValueError, OSError):
            raise ValueError("only files in Studio's media library can be prepared for Meta") from None
    name = p.name
    hit = next((k for k, e in _media_index().items() if e.get("file") == name), None)
    if not hit:
        raise ValueError("not a file in Studio's media library: add it there first")
    media_info(hit)
    return hit


def prepare_media(media_id, progress=None):
    """Prepare for Meta: upload a library file to the current ad account now (video: resumable upload + Meta's
    processing), so a later Push live reuses it. Nothing is created on Meta besides the library media.
    progress(done, total, label, item_key, status) as push's. -> {ok, media_id, kind, video_id | hash, image_url,
    message, items}."""
    m = media_info(media_id)

    def report(label, status, pct=None):
        _notify(progress, pct if pct is not None else 0, 100, label, media_id, status)
    ref = upload_media(media_id, report)
    _notify(progress, 100, 100, "Ready for Meta", media_id, "done")
    ids = {k: ref[k] for k in ("video_id", "hash") if ref.get(k)}
    what = "video is uploaded and processed" if m["kind"] == "video" else "image is uploaded"
    return {"ok": True, "media_id": media_id, "kind": m["kind"], **ids, "image_url": ref.get("image_url"), "ready": True,
            "message": f"Ready for Meta: the {what}; Push live reuses it", "summary": f"Ready for Meta: the {what}",
            "items": [{"key": media_id, "label": m["name"], "status": "done", "ids": ids, "error": None}]}


# ---------- preview of drafted copy (Meta renders it, nothing is created) ----------

def draft_preview(ad_id=None, placement="facebook", overrides=None, draft_id=None):
    """Meta's rendering of DRAFTED copy, via act_<id>/generatepreviews (read-only: nothing is created on Meta).
    - ad_id + overrides: an existing ad with these fields changed (meta_copy fields, "cards" for a carousel,
      bodies/titles/descriptions/link_urls for flexible creative). overrides may carry "type".
    - draft_id (or ad_id "d-<draft item id>"): a meta_copy / meta_carousel_copy / meta_feed_copy / meta_new_ad in the draft."""
    fmt = PREVIEW_FORMATS.get(placement, "MOBILE_FEED_STANDARD")
    if not draft_id and _ref(ad_id):
        draft_id = _ref(ad_id)
    if draft_id:
        it = _items().get(draft_id)
        if not it:
            raise ValueError("draft item not found")
        c = dict(it["change"])
    else:
        ov = dict(overrides or {})
        o = _find(load(), "ad", ad_id)
        c = {"type": ov.pop("type", None) or creative_text(o.get("creative"))["edit_type"] or "meta_copy", "level": "ad", "id": str(ad_id), **ov}
    t = c.get("type")
    if t not in ("meta_copy", "meta_carousel_copy", "meta_feed_copy", "meta_new_ad"):
        raise ValueError("only copy changes and new ads have a draft preview")
    step = ops_for(c)[0]
    out = {"placement": placement, "draft": True, "html": "",
           "note": "Meta's rendering of the drafted copy. Nothing is created and nothing is live until you push."}
    if t == "meta_new_ad" and c.get("cards"):
        pending = [x["media_id"] for x in c["cards"] if act() not in (media_info(x["media_id"]).get("uploads") or {})]
        if pending:
            return {**out, "media_id": c["cards"][0]["media_id"], "media_kind": "image", "cards": c["cards"],
                    "note": "The card images are only uploaded to Meta at push, so Meta can't render this carousel yet. "
                            "Showing the text with the first card's image from this Mac.",
                    **{k: c.get(k) for k in ("primary_text", "headline", "description", "link", "cta")}}
    if t == "meta_new_ad" and c.get("media_id") and c.get("media_id_vertical"):  # a main + a vertical file
        mid = c["media_id_vertical"] if placement in ("stories", "reels") else c["media_id"]
        if any(act() not in (media_info(x).get("uploads") or {}) for x in (c["media_id"], c["media_id_vertical"])):
            m = media_info(mid)
            return {**out, "media_id": mid, "media_kind": m["kind"], "media_id_vertical": c["media_id_vertical"],
                    "note": f"The {m['kind']}s are only uploaded to Meta at push, so Meta can't render this ad yet. "
                            f"Showing the text with the {'vertical' if mid != c['media_id'] else 'main'} file from this Mac.",
                    **{k: c.get(k) for k in ("primary_text", "headline", "description", "link", "cta")}}
    elif t == "meta_new_ad" and c.get("media_id"):
        m = media_info(c["media_id"])
        if act() not in (m.get("uploads") or {}):
            return {**out, "media_id": c["media_id"], "media_kind": m["kind"],
                    "note": f"The {m['kind']} is only uploaded to Meta at push, so Meta can't render this ad yet. "
                            "Showing the text with the file from this Mac.",
                    **{k: c.get(k) for k in ("primary_text", "headline", "description", "link", "cta")}}
    spec = {k: v for k, v in step["creative"].items() if k in ("object_story_spec", "asset_feed_spec", "url_tags")}
    data = get(f"{act()}/generatepreviews", creative=spec, ad_format=fmt).get("data") or []
    return {**out, "html": data[0]["body"] if data else ""}


def visible_accounts():
    """Ad accounts the token can reach, so Settings can offer them."""
    have = {a["act"] for a in settings()["meta_accounts"]}
    return [{"act": a["id"], "name": a.get("name", ""), "currency": a.get("currency", ""), "added": a["id"] in have,
             "active": a.get("account_status") == 1}
            for a in get_all("me/adaccounts", fields="name,account_id,currency,account_status")]


def add_account(act_id, name=None):
    act_id = str(act_id).strip()
    if not act_id.startswith("act_"):
        act_id = "act_" + re.sub(r"\D", "", act_id)
    info = get(act_id, fields="name,currency,account_status")  # proves the token can reach it
    s = settings()
    if any(a["act"] == act_id for a in s["meta_accounts"]):
        raise ValueError(f"{act_id} is already in Studio")
    s["meta_accounts"].append({"act": act_id, "name": (name or "").strip() or f"{info.get('name', act_id)} (Meta)"})
    save_settings(s)
    return {"act": act_id, "key": key_for(act_id), "name": s["meta_accounts"][-1]["name"], "currency": info.get("currency")}


def remove_account(act_id):
    s = settings()
    s["meta_accounts"] = [a for a in s["meta_accounts"] if a["act"] != act_id]
    save_settings(s)
    return {"removed": act_id}


def rename_account(act_id, name):
    s = settings()
    for a in s["meta_accounts"]:
        if a["act"] == act_id:
            a["name"] = name.strip() or a["name"]
    save_settings(s)
    return {"ok": True}
