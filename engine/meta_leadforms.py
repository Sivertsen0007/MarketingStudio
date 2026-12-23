"""Lead forms (Meta instant forms) in the draft: create a new form on the ad account's Facebook Page, and point new ads at
a form (meta_new_ad lead_form_id). Wired into meta_ads.py like meta_audiences.py.

Change shape (draft item):
  {"type": "meta_leadform", "name": "..", "locale": "en_GB",
   "intro": {"headline": "..", "text": "..", "button": ".."}                (optional: the first screen people see)
   "questions": [{"type": "FULL_NAME"}, {"type": "EMAIL"},
                 {"type": "CUSTOM", "label": "Which destination?", "options": ["Egypt", "Maldives"]},   (multiple choice)
                 {"type": "CUSTOM", "label": "Anything we should know?"}],                             (short answer)
   "privacy_url": "https://..", "privacy_text": "Privacy policy",
   "thank_you": {"title": "..", "body": "..", "button": "..", "url": "https://.."},
   "higher_intent": true,         (Meta's "Higher intent": a review screen before submit; default true)
   "ref": "x"}                    (optional: a new ad in the same add can use "lead_form_id": "d-x")

Nothing reaches Meta before Push live. Meta has no validate_only for lead forms, so Studio checks the form itself and
Meta checks it at push. A lead form can't be deleted on Meta: undo (and a rollback after a failed push) archives it.
Studio never reads or downloads the leads themselves (personal data).
"""
import json
import re

TYPE = "meta_leadform"
STEP_KINDS = ("leadform_create",)
UNDO = "archive-leadform"

STANDARD = {"FULL_NAME": "Full name", "FIRST_NAME": "First name", "LAST_NAME": "Last name", "EMAIL": "Email",
            "PHONE": "Phone number", "CITY": "City", "COUNTRY": "Country", "STATE": "State / county", "ZIP": "Post code",
            "STREET_ADDRESS": "Street address", "DATE_OF_BIRTH": "Date of birth", "GENDER": "Gender",
            "JOB_TITLE": "Job title", "COMPANY_NAME": "Company name", "WORK_EMAIL": "Work email",
            "WORK_PHONE_NUMBER": "Work phone number"}
CONTACT = ("EMAIL", "PHONE", "WORK_EMAIL", "WORK_PHONE_NUMBER")
LOCALES = ("en_GB", "en_US", "da_DK", "de_DE", "fr_FR", "es_ES", "it_IT", "nl_NL", "sv_SE", "nb_NO", "pl_PL", "pt_PT")
# Instant forms accept a limited set of buttons; others are refused by Meta at the creative check
LEAD_CTAS = ("SIGN_UP", "LEARN_MORE", "APPLY_NOW", "GET_QUOTE", "SUBSCRIBE", "DOWNLOAD", "GET_OFFER", "BOOK_TRAVEL",
             "CONTACT_US", "INQUIRE_NOW", "REQUEST_TIME")
DEFAULT_CTA = "SIGN_UP"
PLACEHOLDER_LINK = "http://fb.me/"  # Meta's documented link for a lead ad creative (the form, not a site, is the target)
LIMITS = {"name": 200, "headline": 60, "text": 700, "button": 30, "label": 80, "option": 80, "title": 60, "body": 400,
          "privacy_text": 70}
MAX_QUESTIONS = 15
MAX_OPTIONS = 15
KEY_RE = re.compile(r"[^a-z0-9]+")
ALLOWED = ("type", "name", "locale", "intro", "questions", "privacy_url", "privacy_text", "thank_you", "higher_intent", "ref",
           "account")


def _key(text, taken):
    k = KEY_RE.sub("_", str(text).lower()).strip("_")[:40] or "q"
    base, n = k, 2
    while k in taken:
        k, n = f"{base}_{n}", n + 1
    taken.add(k)
    return k


def normalise(c):
    c = dict(c)
    for k in ("name", "privacy_url", "privacy_text", "locale"):
        if isinstance(c.get(k), str):
            c[k] = c[k].strip()
    c.setdefault("locale", "en_GB")
    c.setdefault("higher_intent", True)
    qs = []
    for q in c.get("questions") or []:
        if isinstance(q, str):  # "EMAIL" as shorthand
            q = {"type": q}
        if isinstance(q, dict):
            q = dict(q)
            q["type"] = str(q.get("type") or "CUSTOM").strip().upper()
            if isinstance(q.get("label"), str):
                q["label"] = q["label"].strip()
            if q.get("options") is not None:
                q["options"] = [str(o).strip() for o in q["options"] if str(o).strip()]
                if not q["options"]:
                    q.pop("options")
        qs.append(q)
    c["questions"] = qs
    return c


def _url_problem(meta, url, what):
    p = meta._url_problem(url, what)
    return [p] if p else []


def check(c, meta):
    """-> (problems, warnings). Local rules only (Meta has no validate_only for forms)."""
    problems, warnings = [], []
    extra = [k for k in c if k not in ALLOWED]
    if extra:
        problems.append(f"unknown field(s) for a lead form: {', '.join(sorted(extra))}")
    meta._name_problems(c.get("name"), "the lead form's name", problems, warnings)
    if c.get("locale") not in LOCALES:
        problems.append(f"locale must be one of {', '.join(LOCALES)}")
    qs = c.get("questions") or []
    if not qs:
        problems.append("a lead form needs at least one question")
    if len(qs) > MAX_QUESTIONS:
        problems.append(f"at most {MAX_QUESTIONS} questions")
    seen = set()
    for i, q in enumerate(qs, 1):
        if not isinstance(q, dict):
            problems.append(f"question {i}: not a question")
            continue
        t = q["type"]
        if t == "CUSTOM":
            if not q.get("label"):
                problems.append(f"question {i}: a custom question needs a label (the question people see)")
            elif len(q["label"]) > LIMITS["label"]:
                problems.append(f"question {i}: label is longer than {LIMITS['label']} characters")
            opts = q.get("options") or []
            if len(opts) == 1:
                problems.append(f"question {i}: a multiple-choice question needs at least 2 options (or none for a short answer)")
            if len(opts) > MAX_OPTIONS:
                problems.append(f"question {i}: at most {MAX_OPTIONS} options")
            if len(set(o.lower() for o in opts)) != len(opts):
                problems.append(f"question {i}: the same option twice")
            if any(len(o) > LIMITS["option"] for o in opts):
                problems.append(f"question {i}: an option is longer than {LIMITS['option']} characters")
        elif t not in STANDARD:
            problems.append(f"question {i}: type must be CUSTOM or one of {', '.join(STANDARD)}")
        elif t in seen:
            problems.append(f"question {i}: {STANDARD[t]} is asked twice")
        seen.add(t)
    if qs and not any(isinstance(q, dict) and q.get("type") in CONTACT for q in qs):
        warnings.append("the form asks for no email or phone number: you can't contact the people who fill it in")
    if not c.get("privacy_url"):
        problems.append("a lead form needs privacy_url (your privacy policy page; Meta requires it)")
    else:
        problems += _url_problem(meta, c["privacy_url"], "privacy_url")
    if c.get("privacy_text") and len(c["privacy_text"]) > LIMITS["privacy_text"]:
        problems.append(f"privacy_text is longer than {LIMITS['privacy_text']} characters")
    intro = c.get("intro")
    if intro is not None:
        if not isinstance(intro, dict):
            problems.append("intro must be {headline, text, button}")
        else:
            if not intro.get("headline"):
                problems.append("intro needs a headline (or leave intro out)")
            for k in ("headline", "text", "button"):
                if intro.get(k) and len(str(intro[k])) > LIMITS[k]:
                    problems.append(f"intro {k} is longer than {LIMITS[k]} characters")
    ty = c.get("thank_you")
    if not isinstance(ty, dict) or not ty.get("title"):
        problems.append("a lead form needs thank_you with at least a title (the screen after submit)")
    else:
        for k in ("title", "body", "button"):
            if ty.get(k) and len(str(ty[k])) > LIMITS[k]:
                problems.append(f"thank_you {k} is longer than {LIMITS[k]} characters")
        if not ty.get("url"):
            problems.append("thank_you needs url (the website the button opens)")
        else:
            problems += _url_problem(meta, ty["url"], "thank_you url")
    if not meta._page_for_account():
        problems.append("no Facebook Page found for this ad account, so Studio can't make a form")
    return problems, warnings


def summarise(c):
    qs = c.get("questions") or []
    words = [STANDARD.get(q.get("type"), q.get("label") or "custom") if isinstance(q, dict) else str(q) for q in qs]
    intent = "higher intent" if c.get("higher_intent", True) else "more volume"
    return f'Meta new lead form "{c.get("name")}" ({len(qs)} questions: {", ".join(words)}; {intent})'


def params(c):
    """The draft change -> POST /{page}/leadgen_forms params."""
    taken = set()
    qs = []
    for q in c["questions"]:
        if q["type"] == "CUSTOM":
            x = {"type": "CUSTOM", "key": _key(q["label"], taken), "label": q["label"]}
            if q.get("options"):
                x["options"] = [{"value": o, "key": _key(o, set())} for o in q["options"]]
            qs.append(x)
        else:
            qs.append({"type": q["type"]})
    ty = c["thank_you"]
    p = {"name": c["name"], "locale": c.get("locale") or "en_GB", "questions": json.dumps(qs),
         "privacy_policy": json.dumps({"url": c["privacy_url"], "link_text": c.get("privacy_text") or "Privacy policy"}),
         "follow_up_action_url": ty["url"],
         "thank_you_page": json.dumps({k: v for k, v in (("title", ty["title"]), ("body", ty.get("body") or ""),
                                                          ("button_type", "VIEW_WEBSITE"),
                                                          ("button_text", ty.get("button") or "Visit website"),
                                                          ("website_url", ty["url"])) if v}),
         "is_optimized_for_quality": "true" if c.get("higher_intent", True) else "false",
         "block_display_for_non_targeted_viewer": "true"}
    intro = c.get("intro")
    if isinstance(intro, dict) and intro.get("headline"):
        p["context_card"] = json.dumps({"title": intro["headline"], "style": "PARAGRAPH_STYLE",
                                        "content": [intro["text"]] if intro.get("text") else [],
                                        "button_text": intro.get("button") or "Continue"})
    return p


def ops_for(c, meta):
    page = meta._page_for_account()
    if not page:
        raise ValueError("no Facebook Page found for this ad account")
    return [{"kind": "leadform_create", "phase": "leadform", "page": str(page), "params": params(c), "permanent": True,
             "line": f'{summarise(c).replace("Meta new", "new", 1)} on Page {page}, created on Meta at push '
                     "(a lead form can't be deleted: undo archives it)"}]


def check_step(_s):
    """No Meta call: lead forms have no validate_only on Meta (a POST would make a real form)."""
    return ""


def page_token(meta, page):
    tok = meta.get(str(page), fields="access_token").get("access_token")
    if not tok:
        raise ValueError("the token can't act for the Page, so the lead form can't be made")
    return tok


def do(s, meta, ctx):
    if s["kind"] != "leadform_create":
        raise ValueError(s["kind"])
    tok = page_token(meta, s["page"])
    new = meta.meta_api.call("POST", f"{s['page']}/leadgen_forms", s["params"], token=tok)["id"]
    if s.get("item"):
        ctx[s["item"]] = str(new)
    meta._lf_mem.clear()  # the lead forms list is read again
    return {"line": s["line"], "id": str(new), "undo": UNDO, "created": "leadform", "page": s["page"]}


def archive(r, meta):
    """Undo / rollback of a form made in a push: archive it (Meta can't delete a lead form)."""
    tok = page_token(meta, r.get("page") or meta._page_for_account())
    meta.meta_api.call("POST", str(r["id"]), {"status": "ARCHIVED"}, token=tok)
    meta._lf_mem.clear()


def stand_in(meta):
    """An existing ACTIVE form on the Page: Meta checks a new lead ad against it while the draft's own form doesn't exist."""
    try:
        forms = meta.lead_forms()
    except Exception:  # noqa: BLE001 - no stand-in: the creative is then checked at push
        return None
    for f in forms:
        if str(f.get("status", "")).upper() == "ACTIVE":
            return str(f["id"])
    return None


def form_name(meta, fid, items):
    r = meta._ref(fid)
    if r:
        it = items.get(r) or {}
        return f'new lead form "{(it.get("change") or {}).get("name", fid)}"'
    try:
        for f in meta.lead_forms():
            if str(f["id"]) == str(fid):
                return f'lead form "{f.get("name")}"'
    except Exception:  # noqa: BLE001
        pass
    return f"lead form {fid}"


def form_problems(c, meta, items):
    """lead_form_id on a new ad: a real form on the Page or a new form in this draft."""
    fid = c.get("lead_form_id")
    if not fid:
        return []
    r = meta._ref(fid)
    if r:
        it = items.get(r)
        if not it or (it.get("change") or {}).get("type") != TYPE:
            return [f"lead_form_id {fid} is not a new lead form in this draft"]
        return []
    if not re.fullmatch(r"\d+", str(fid)):
        return ["lead_form_id must be a lead form id (list_entities kind leadforms) or d-<draft item id>"]
    try:
        forms = {str(f["id"]): f for f in meta.lead_forms()}
    except Exception:  # noqa: BLE001 - can't read the list now: Meta checks it at push
        return []
    f = forms.get(str(fid))
    if not f:
        return [f"lead form {fid} is not on this ad account's Page"]
    if str(f.get("status", "")).upper() != "ACTIVE":
        return [f'lead form "{f.get("name")}" is {str(f.get("status", "")).lower()}, not active']
    return []


def set_form(oss, fid, cta=None):
    """Point a creative's object_story_spec at a lead form (link_data or video_data)."""
    data = oss.get("link_data") if "link_data" in oss else oss.get("video_data")
    if data is None:
        raise ValueError("this ad's format can't carry a lead form")
    if data.get("child_attachments"):
        raise ValueError("a carousel can't carry a lead form in Studio yet")
    if "link_data" in oss:
        data["link"] = PLACEHOLDER_LINK
    old = data.get("call_to_action") or {}
    data["call_to_action"] = {"type": cta or (old.get("type") if old.get("type") in LEAD_CTAS else DEFAULT_CTA),
                              "value": {"lead_gen_form_id": str(fid), "link": PLACEHOLDER_LINK}}
    return oss


def set_feed_form(feed, fid, cta=None):
    """Point an asset_feed_spec (a new ad with a main and a vertical file, placement asset customisation) at a lead form:
    the form goes in call_to_actions (type + value.lead_gen_form_id), the button in call_to_action_types, and the link
    is Meta's lead ad placeholder, as in set_form."""
    old = (feed.get("call_to_action_types") or [None])[0]
    t = cta or (old if old in LEAD_CTAS else DEFAULT_CTA)
    feed["call_to_action_types"] = [t]
    feed["call_to_actions"] = [{"type": t, "value": {"lead_gen_form_id": str(fid), "link": PLACEHOLDER_LINK}}]
    feed["link_urls"] = [{**((feed.get("link_urls") or [{}])[0]), "website_url": PLACEHOLDER_LINK}]
    return feed
