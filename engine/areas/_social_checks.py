"""SoMe checks: copy rules (team_settings, key copy_rules, area "social"), caption limits, links, media rules per channel. Pure functions (link and media
lookups are passed in), so they are unit tested without the network.

Limits (checked 10 November 2026 in Meta's and LinkedIn's docs):
- Instagram (IG User Media reference, Graph v27): caption max 2200 characters, 30 hashtags, 20 @ tags; images JPEG only,
  8 MB max, aspect ratio 4:5 to 1.91:1, width 320-1440 (scaled by Instagram); Reels MOV/MP4, 3 s to 15 min, 300 MB max,
  9:16 recommended; carousel up to 20 items (Studio keeps to 2-10); alt text up to 1000 characters, images only;
  location not on carousel items; Instagram needs an image or video (no text-only posts); links in captions don't click.
- Facebook Page posts: scheduling 10 minutes to 30 days ahead (Pages API "Posts" guide). Multi-photo posts are images only.
  Studio's house limit for captions is 3000 characters.
- LinkedIn Posts API (li-lms-2026-10): organic multi-image posts of 2 to 20 images (no organic carousel); videos 3 s to
  30 min and up to 5 GB; house limit 3000 characters.
- Facebook Page videos: up to 240 minutes. Multi-photo posts: Studio keeps to 2-10 images.
- Stories (Meta Business Suite story composer, checked by hand 21 December 2026): a story set is 1 to 10 frames, images
  (JPG / PNG) or videos (MP4 / MOV); Studio keeps videos to 3-60 s and 100 MB. Frames are 9:16 (1080x1920). The Instagram
  link sticker (Edit > More stickers > Link) takes a URL and optional sticker text of up to 25 characters, one per frame.
  A scheduled story must be 20 minutes to 29 days ahead. Meta's API can't add a link sticker, so stories only ever go
  through Business Suite (a browser agent, docs/business-suite-stories.md), never through the API.
Caption lengths are counted in characters (Unicode code points), the same way as the editor's counter (static/social.js).
Instagram's 30 hashtags count the caption and the first comment together.

Media facts are read from the file head only (images: the first 256 KB; MP4/MOV: the top-level boxes and the moov box),
never the whole file, so a 300 MB Reel costs a few reads. social.py caches them per file.
"""
import re
import struct

LIMITS = {"facebook": 3000, "instagram": 2200, "linkedin": 3000}
IG_HASHTAGS, IG_MENTIONS, ALT_MAX = 30, 20, 1000
IG_RATIO = (0.8, 1.91)
IG_IMAGE_MAX = 8 * 1024 * 1024
FB_IMAGE_MAX = 10 * 1024 * 1024
LI_IMAGE_MAX = 10 * 1024 * 1024
REEL_MAX, REEL_SECONDS = 300 * 1024 * 1024, (3, 15 * 60)
LI_VIDEO_MAX, LI_VIDEO_SECONDS = 5 * 1024 ** 3, (3, 30 * 60)
FB_VIDEO_SECONDS = 240 * 60
CAROUSEL = {"facebook": (2, 10), "instagram": (2, 10), "linkedin": (2, 20)}
REEL_RATIO_MAX = 0.65  # 9:16 is 0.5625; wider than about 2:3 is not a vertical Reel
LABEL = {"facebook": "Facebook", "instagram": "Instagram", "linkedin": "LinkedIn"}
FB_SCHEDULE_MIN, FB_SCHEDULE_MAX = 10 * 60, 30 * 24 * 3600
STORY_FRAMES = (1, 10)
STORY_W, STORY_H = 1080, 1920
STORY_RATIO = STORY_W / STORY_H  # 0.5625
STORY_VIDEO_SECONDS, STORY_VIDEO_MAX = (3, 60), 100 * 1024 * 1024
STORY_LINK_TEXT = 25
# The sticker's centre: off the frame, under the progress bar / account row (top 8%) or low enough to sit under Instagram's
# bottom bar (below 82%: the reply bar for followers, Activity / Highlight / More for the account itself, and a tap there
# hits the bar, not the link; seen on 22 Dec 2026 with stickers at 88%) is a problem; between those limits and the
# comfortable zone it is only a warning.
STORY_SAFE = {"x": (0.04, 0.96), "y": (0.08, 0.82)}
STORY_COMFORT = {"x": (0.06, 0.94), "y": (0.14, 0.78)}
STORY_LINK_DEFAULT_Y = 0.75
STORY_SCHEDULE_MIN, STORY_SCHEDULE_MAX = 20 * 60, 29 * 24 * 3600
STORY_AGENT_MIN = 60 * 60  # under this, the browser agent may not get to it before Business Suite's 20 minute limit

URL = re.compile(r"https?://[^\s<>\"')]+")
HASHTAG = re.compile(r"(?<!\w)#\w+")
MENTION = re.compile(r"(?<!\w)@[\w.]+")


def _rules():
    """The SoMe copy rules [(level, compiled, message)]; none where team_settings is not there (the VPS job)."""
    try:
        import team_settings  # noqa: PLC0415
        return team_settings.copy_rules("social")
    except Exception:  # noqa: BLE001
        return []


def copy_problems(label, text):
    """-> (problems, warnings) for one piece of copy: "block" rules are problems, "warn" rules warnings."""
    problems, warnings = [], []
    for level, pat, msg in _rules():
        if pat.search(text or ""):
            (problems if level == "block" else warnings).append(f"{label}: {msg}")
    return problems, warnings


# ---------- media facts (no PIL needed) ----------

def image_size(data):
    """(width, height) of a JPEG or PNG, or None."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            seg = struct.unpack(">H", data[i + 2:i + 4])[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return w, h
            i += 2 + seg
    return None


def video_seconds(data):
    """Duration of an MP4/MOV from its mvhd box, or None."""
    i = data.find(b"mvhd")
    if i < 0 or i + 24 > len(data):
        return None
    ver = data[i + 4]
    if ver == 1:
        if i + 36 > len(data):
            return None
        scale, dur = struct.unpack(">IQ", data[i + 24:i + 36])
    else:
        scale, dur = struct.unpack(">II", data[i + 16:i + 24])
    return round(dur / scale, 1) if scale else None


def video_size(data):
    """(width, height) as shown (rotation applied) from the first video track's tkhd box, or None."""
    i = 0
    while True:
        i = data.find(b"tkhd", i)
        if i < 0:
            return None
        ver = data[i + 4] if i + 4 < len(data) else 0
        base = i + 8 + (32 if ver == 1 else 20) + 8 + 8  # times, track id, duration; reserved; layer .. volume
        if base + 44 > len(data):
            return None
        a, b = struct.unpack(">ii", data[base:base + 8])
        w, h = struct.unpack(">II", data[base + 36:base + 44])
        w, h = w >> 16, h >> 16
        if w and h:  # audio tracks have 0 x 0
            return (h, w) if a == 0 and b != 0 else (w, h)  # a 90 or 270 degree matrix: shown on its side
        i += 4


def _mp4_head(f, size):
    """The bytes that hold an MP4/MOV's facts: the moov box (found by walking the top-level boxes with seeks), else
    the first 1 MB and the last 4 MB (a file that does not walk cleanly)."""
    pos = 0
    while pos + 8 <= size:
        f.seek(pos)
        hd = f.read(16)
        n, typ = struct.unpack(">I4s", hd[:8])
        head = 8
        if n == 1 and len(hd) >= 16:
            n, head = struct.unpack(">Q", hd[8:16])[0], 16
        elif n == 0:
            n = size - pos
        if n < head or not all(32 < c < 127 for c in typ):  # not a box header: the file does not walk cleanly
            break
        if typ == b"moov":
            f.seek(pos)
            return f.read(min(n, 64 * 1024 * 1024))
        pos += n
    f.seek(0)
    data = f.read(1024 * 1024)
    if size > 1024 * 1024:
        f.seek(max(1024 * 1024, size - 4 * 1024 * 1024))
        data += f.read()
    return data


def media_facts(path, kind, ext):
    """-> {kind, ext, size, width, height, seconds} read from the file head only (see the module notes)."""
    size = path.stat().st_size
    f = {"kind": kind, "ext": ext, "size": size}
    with open(path, "rb") as fh:
        if kind == "image":
            wh = image_size(fh.read(256 * 1024))
            if not wh and size > 256 * 1024:  # a JPEG with a large preview in front of its size marker
                fh.seek(0)
                wh = image_size(fh.read(4 * 1024 * 1024))
            if wh:
                f["width"], f["height"] = wh
        else:
            data = _mp4_head(fh, size)
            f["seconds"] = video_seconds(data)
            wh = video_size(data)
            if wh:
                f["width"], f["height"] = wh
    return f


def _ratio(f):
    return f["width"] / f["height"] if f.get("width") and f.get("height") else None


def media_problems(channel, fmt, facts):
    """facts: list of media_facts dicts in post order. -> (problems, warnings) for one channel."""
    p, w = [], []
    lab = LABEL[channel]
    n = len(facts)
    kinds = {f["kind"] for f in facts}
    if channel == "instagram" and not n:
        p.append("Instagram: add an image or a video (Instagram has no text-only posts)")
    if n > 1:
        lo, hi = CAROUSEL[channel]
        if not lo <= n <= hi:
            p.append(f"{lab}: a post with several items takes {lo} to {hi} of them (now {n})")
        if channel in ("facebook", "linkedin") and "video" in kinds:
            p.append(f"{lab}: several items must all be images (one video goes in a post on its own)")
    for i, f in enumerate(facts, 1):
        tag = f"{lab} item {i}" if n > 1 else lab
        mb = f["size"] / 1048576
        if f["kind"] == "image":
            r = _ratio(f)
            if channel == "instagram":
                if f["ext"] != "jpg":
                    p.append(f"{tag}: Instagram takes JPEG images only: save it as .jpg")
                if f["size"] > IG_IMAGE_MAX:
                    p.append(f"{tag}: image is {mb:.1f} MB, Instagram allows 8 MB")
                if r and not IG_RATIO[0] - 0.005 <= r <= IG_RATIO[1] + 0.005:
                    p.append(f"{tag}: ratio {f['width']}x{f['height']} is outside 4:5 to 1.91:1 (Instagram)")
                if f.get("width") and not 320 <= f["width"] <= 1440:
                    w.append(f"{tag}: width {f['width']} px, Instagram scales it to 320-1440 px")
            elif channel == "facebook" and f["size"] > FB_IMAGE_MAX:
                p.append(f"{tag}: image is {mb:.1f} MB, keep Facebook images under 10 MB")
            elif channel == "linkedin" and f["size"] > LI_IMAGE_MAX:
                p.append(f"{tag}: image is {mb:.1f} MB, keep LinkedIn images under 10 MB")
            if r is None:
                w.append(f"{tag}: could not read the image size")
            elif channel in ("facebook", "linkedin") and not 0.5 <= r <= 2.0:
                w.append(f"{tag}: unusual ratio {f['width']}x{f['height']}, it will be cropped in the feed")
        else:
            s = f.get("seconds")
            if channel == "instagram":
                if f["size"] > REEL_MAX:
                    p.append(f"{tag}: video is {mb:.0f} MB, Instagram allows 300 MB")
                if s is not None and not REEL_SECONDS[0] <= s <= REEL_SECONDS[1]:
                    p.append(f"{tag}: video is {s:.0f} s, Instagram Reels are 3 s to 15 min")
                r = _ratio(f)
                if r and r > REEL_RATIO_MAX:
                    w.append(f"{tag}: the video is {f['width']}x{f['height']}, not vertical. Reels are 9:16: it is shown "
                             "with bars or cropped")
            elif channel == "linkedin":
                if f["size"] > LI_VIDEO_MAX:
                    p.append(f"{tag}: video is {f['size'] / 1024 ** 3:.1f} GB, LinkedIn allows 5 GB")
                if s is not None and not LI_VIDEO_SECONDS[0] <= s <= LI_VIDEO_SECONDS[1]:
                    p.append(f"{tag}: video is {_dur(s)}, LinkedIn videos are 3 s to 30 min")
            elif channel == "facebook" and s is not None and s > FB_VIDEO_SECONDS:
                p.append(f"{tag}: video is {_dur(s)}, Facebook videos are up to 240 min")
            if s is None:
                w.append(f"{tag}: could not read the video length")
    return p, w


def _dur(s):
    return f"{s:.0f} s" if s < 120 else f"{s / 60:.0f} min"


def hashtags(text):
    return HASHTAG.findall(text or "")


# ---------- the whole post ----------

# ---------- story sets (Meta Business Suite) ----------

def story_frame_problems(facts):
    """facts: media facts per frame, in order. -> (problems, warnings)."""
    p, w = [], []
    n = len(facts)
    lo, hi = STORY_FRAMES
    if not lo <= n <= hi:
        p.append(f"Story: a story set takes {lo} to {hi} frames (now {n})")
    for i, f in enumerate(facts, 1):
        tag = f"Story frame {i}"
        if f.get("missing"):
            continue  # social.check reports missing files once
        ext = f.get("ext") or ""
        if f["kind"] == "image" and ext and ext not in ("jpg", "png"):
            p.append(f"{tag}: images must be JPG or PNG")
        if f["kind"] == "video":
            s = f.get("seconds")
            if ext and ext not in ("mp4", "mov"):
                p.append(f"{tag}: videos must be MP4 or MOV")
            if f.get("size", 0) > STORY_VIDEO_MAX:
                p.append(f"{tag}: video is {f['size'] / 1048576:.0f} MB, story videos are up to 100 MB")
            if s is None:
                w.append(f"{tag}: could not read the video length")
            elif not STORY_VIDEO_SECONDS[0] <= s <= STORY_VIDEO_SECONDS[1]:
                p.append(f"{tag}: video is {s:.0f} s, story videos are 3 to 60 s")
        r = _ratio(f)
        if r is None:
            if f.get("size"):
                w.append(f"{tag}: could not read the size: stories are vertical, 1080x1920")
        elif r > REEL_RATIO_MAX:
            p.append(f"{tag}: {f['width']}x{f['height']} is not vertical. Stories are 9:16 (1080x1920)")
        elif abs(r - STORY_RATIO) > 0.01:
            w.append(f"{tag}: {f['width']}x{f['height']} is not 9:16, so it is cropped or shown with bars (best: 1080x1920)")
    return p, w


def story_link_problems(link, n_frames, link_check=None):
    """One link sticker {frame, url, text, x, y}. -> (problems, warnings), each starting "Story link (frame N)"."""
    p, w = [], []
    fr = link.get("frame")
    lab = f"Story link (frame {fr + 1})" if fr is not None else "Story link (last frame)"
    url = (link.get("url") or "").strip()
    if not url:
        p.append(f"{lab}: add the URL, or remove the link")
    elif not url.startswith("https://") or not URL.fullmatch(url):
        p.append(f"{lab}: {url} must be a full https:// address")
    elif link_check:
        err = link_check(url)
        if err:
            p.append(f"{lab}: {err}")
    text = link.get("text") or ""
    if len(text) > STORY_LINK_TEXT:
        p.append(f"{lab}: sticker text is {len(text)} characters, the limit is {STORY_LINK_TEXT}")
    if text:
        a, b = copy_problems(f"{lab} sticker text", text)
        p += a
        w += b
    if fr is not None and n_frames and not 0 <= fr < n_frames:
        p.append(f"{lab}: frame {fr + 1} does not exist (the set has {n_frames} frames)")
    x, y = link.get("x", 0.5), link.get("y", 0.5)
    (x0, x1), (y0, y1) = STORY_SAFE["x"], STORY_SAFE["y"]
    (cx0, cx1), (cy0, cy1) = STORY_COMFORT["x"], STORY_COMFORT["y"]
    if not (x0 <= x <= x1 and y0 <= y <= y1):
        where = ("under the progress bar and account row" if y < y0 else "under Instagram's bottom bar, where a tap hits the bar, not the link" if y > y1
                 else "off the side of the frame")
        p.append(f"{lab}: the sticker is {where} (its centre must be {x0:.0%}-{x1:.0%} across and {y0:.0%}-{y1:.0%} "
                 f"down; now {x:.0%} across, {y:.0%} down): drag it further in")
    elif y > cy1:
        w.append(f"{lab}: close to Instagram's bottom bar: check it on a phone")
    elif y < cy0:
        w.append(f"{lab}: close to the progress bar and account row: check it on a phone")
    elif not cx0 <= x <= cx1:
        w.append(f"{lab}: close to the edge of the frame: check it on a phone")
    return p, w


def _when(v):
    """ISO text -> aware datetime or None (as _social_store.parse_when; kept here so this module needs no imports)."""
    import datetime as _dt  # noqa: PLC0415
    if not v:
        return None
    try:
        t = _dt.datetime.fromisoformat(re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", str(v).strip().replace("Z", "+00:00")))
    except ValueError:
        return None
    return t if t.tzinfo else t.astimezone()


def story_schedule_route(when, now):
    """A story set goes only through Meta Business Suite, 20 minutes to 29 days ahead. -> (route, problems)."""
    if not when:
        return None, ["Story: pick a planned date and time"]
    ahead = (when - now).total_seconds()
    if ahead < STORY_SCHEDULE_MIN:
        return None, ["Story: Business Suite needs the time to be at least 20 minutes ahead: pick a later time"]
    if ahead > STORY_SCHEDULE_MAX:
        return None, ["Story: Business Suite schedules stories up to 29 days ahead: pick an earlier date"]
    return "business_suite", []


def check_story(post, facts=None, link_check=None, when_check=True, now=None):
    """The checks for a story set (format "story"). Same shape as check_post. when_check: also check the planned time
    against Business Suite's window (off once every channel is already with Business Suite)."""
    import datetime as _dt  # noqa: PLC0415
    problems, warnings, per = [], [], {}
    chans = post.get("channels") or []
    if not chans:
        problems.append("tick Instagram and / or Facebook")
    if "linkedin" in chans:
        problems.append("LinkedIn has no stories: untick LinkedIn")
    n = len(post.get("media") or [])
    if facts is not None:
        a, b = story_frame_problems(facts)
        problems += a
        warnings += b
    elif not STORY_FRAMES[0] <= n <= STORY_FRAMES[1]:
        problems.append(f"Story: a story set takes {STORY_FRAMES[0]} to {STORY_FRAMES[1]} frames (now {n})")
    links = post.get("story_links")
    if links is None and post.get("story_link"):  # an old single link not read through the store yet
        links = [post["story_link"]]
    links = [lk for lk in links or [] if lk]
    if not any(lk.get("url") or lk.get("text") for lk in links):
        warnings.append("Story: no link sticker on any frame. Add a link if the story should link somewhere")
    for lk in links:
        if not (lk.get("url") or lk.get("text")) and lk.get("x") is None:
            continue
        a, b = story_link_problems(lk, n, link_check)
        problems += a
        warnings += b
    if when_check:
        when = _when(post.get("when"))
        now = now or _dt.datetime.now(_dt.timezone.utc).astimezone()
        r, pr = story_schedule_route(when, now)
        problems += pr
        if r and (when - now).total_seconds() < STORY_AGENT_MIN:
            warnings.append("Story: less than an hour ahead. The browser agent must finish in Business Suite at least "
                            "20 minutes before the time")
    if post.get("guest_photos") and not post.get("consent_confirmed"):
        problems.append("guest photos: confirm image consent (every person shown has agreed to the use of their image)")
    for ch in chans:
        per[ch] = {"problems": [], "warnings": [], "length": 0, "limit": 0}
    return {"ok": not problems, "problems": sorted(set(problems), key=problems.index),
            "warnings": sorted(set(warnings), key=warnings.index), "channels": per}


def check_post(post, caption_for, facts=None, link_check=None, when_check=True, now=None, linkedin_connected=None):
    """-> {"ok", "problems", "warnings", "channels": {channel: {"problems", "warnings", "length", "limit"}}}.
    caption_for(post, channel) -> text. facts: media facts list (None = media not looked at). link_check(url) -> error or "".
    linkedin_connected: False adds a problem when LinkedIn is ticked (None = not known, not checked).
    A story set (format "story") gets check_story instead."""
    if post.get("format") == "story":
        return check_story(post, facts, link_check, when_check, now)
    problems, warnings, per = [], [], {}
    chans = post.get("channels") or []
    if not chans:
        problems.append("tick at least one channel")
    links = set()
    if post.get("link"):
        links.add(post["link"].strip())
    for ch in chans:
        cp, cw = [], []
        text = caption_for(post, ch)
        lab = LABEL[ch]
        if ch == "linkedin" and linkedin_connected is False:
            cp.append("LinkedIn is not connected: untick LinkedIn, or connect it first (SoMe settings)")
        if not text.strip() and not post.get("media"):
            cp.append(f"{lab}: write a caption")
        if len(text) > LIMITS[ch]:
            cp.append(f"{lab}: caption is {len(text)} characters, the limit is {LIMITS[ch]}")
        a, b = copy_problems(f"{lab} caption", text)
        cp += a
        cw += b
        links.update(u.rstrip(".,;:!") for u in URL.findall(text))
        if ch == "instagram":
            tags, ats = hashtags(text), MENTION.findall(text)
            first = hashtags(post.get("first_comment"))
            if len(tags) + len(first) > IG_HASHTAGS:
                both = " (caption and first comment together)" if first else ""
                cp.append(f"Instagram: {len(tags) + len(first)} hashtags{both}, the limit is {IG_HASHTAGS}")
            if len(ats) > IG_MENTIONS:
                cp.append(f"Instagram: {len(ats)} @ tags, the limit is {IG_MENTIONS}")
            if URL.search(text):
                cw.append("Instagram: links in captions can't be clicked: say 'link in bio' instead")
            if post.get("link"):
                cw.append("Instagram: the link field is used on Facebook and LinkedIn only")
            if post.get("first_comment"):
                a, b = copy_problems("Instagram first comment", post["first_comment"])
                cp += a
                cw += b
            if post.get("location") and len(post.get("media") or []) > 1:
                cw.append("Instagram: location can't be set on a carousel, it will be left out")
            if post.get("format") == "reel" or any(m.get("kind") == "video" for m in post.get("media") or []):
                if post.get("alt_text"):
                    cw.append("Instagram: alt text is for images only (not Reels)")
        if facts is not None:
            a, b = media_problems(ch, post.get("format"), facts)
            cp += a
            cw += b
        per[ch] = {"problems": cp, "warnings": cw, "length": len(text), "limit": LIMITS[ch]}
        problems += cp
        warnings += cw
    if post.get("alt_text") and len(post["alt_text"]) > ALT_MAX:
        problems.append(f"alt text is {len(post['alt_text'])} characters, the limit is {ALT_MAX}")
    if post.get("alt_text"):
        a, b = copy_problems("alt text", post["alt_text"])
        problems += a
        warnings += b
    if post.get("media") and post.get("media")[0].get("kind") == "image" and not post.get("alt_text"):
        warnings.append("add alt text so people using screen readers know what the image shows")
    if post.get("guest_photos") and not post.get("consent_confirmed"):
        problems.append("guest photos: confirm image consent (every person shown has agreed to the use of their image)")
    for u in sorted(links):
        err = link_check(u) if link_check else ""
        if err:
            problems.append(err)
    return {"ok": not problems, "problems": sorted(set(problems), key=problems.index),
            "warnings": sorted(set(warnings), key=warnings.index), "channels": per}


def schedule_route(channel, when, now, queue_ok):
    """How a channel would be scheduled at `when`. -> (route, problems). route: "meta" (Facebook's own scheduling),
    "queue" (Studio's queue, published by Studio's scheduler on this Mac or the VPS publisher job) or None.
    queue_ok: one of those two is on. Facebook uses Meta's scheduling whenever the time is 10 min to 30 days ahead.
    The Schedule dialog shows exactly these answers (social.schedule_preview), so the two never disagree."""
    if not when:
        return None, ["pick a date and time first"]
    ahead = (when - now).total_seconds()
    if ahead < 60:
        return None, ["the time is in the past: pick a later time or use Post now"]
    if channel == "facebook":
        if FB_SCHEDULE_MIN <= ahead <= FB_SCHEDULE_MAX:
            return "meta", []
        if ahead < FB_SCHEDULE_MIN:
            return None, ["Facebook needs the time to be at least 10 minutes ahead: pick a later time, or use Post now"]
        if queue_ok:
            return "queue", []
        return None, ["Facebook's own scheduling reaches 30 days ahead at most: pick a date within 30 days, or turn on "
                      "Studio's scheduler in SoMe settings to queue it on this Mac"]
    if not queue_ok:
        name = LABEL[channel]
        return None, [f"{name} has no scheduling of its own through the API: turn on Studio's scheduler in SoMe settings "
                      "(Studio must be open on this Mac at that time), or use Post now at the time"]
    return "queue", []
