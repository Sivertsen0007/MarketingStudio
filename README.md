<div align="center">

# Marketing Studio

**Google Ads, Meta, Email, SEO and social in one Mac app. Every change goes into a draft first, and nothing goes live until you press Push live.**

![platform](https://img.shields.io/badge/platform-macOS%2013%2B-111827)
![engine](https://img.shields.io/badge/engine-Python%203%20(stdlib)-3776AB)
![app](https://img.shields.io/badge/app-Swift%20%2F%20WKWebView-F05138)
![network](https://img.shields.io/badge/binds-127.0.0.1%20only-16a34a)
![release](https://img.shields.io/github/v/release/Sivertsen0007/MarketingStudio?color=111827)
![license](https://img.shields.io/badge/license-MIT-16a34a)

![Marketing Studio: Google Ads campaigns](docs/screenshots/ads-google-campaigns.png)

<sub>All screenshots show v0.2.2 with anonymised demo data: names, numbers, images and IDs are replaced.</sub>

</div>

---

## Contents

| | |
|---|---|
| **Start** | [What it is](#what-it-is) · [Install](#install) · [First run: Setup](#first-run-setup) · [Updates](#updates) |
| **Using it** | [The window](#the-window) · [Ads](#ads-google-ads-and-meta) · [Draft and Push](#the-draft-and-push-live) · [Alerts](#alerts) · [Meta tests](#meta-tests) · [Audiences](#audiences) · [Video ads](#video-ads-demand-gen-and-youtube) · [Overview](#overview) · [Email](#email) · [SEO](#seo) · [SoMe](#some) · [Activity](#activity) · [Calendar](#calendar) · [Teams](#teams) · [Keyboard](#keyboard) |
| **Connections** | [Meta](#meta) · [Google Ads](#google-ads) · [Google sign-in](#google-sign-in) · [Email platform](#email-platform) · [WordPress](#wordpress) · [LinkedIn](#linkedin) · [.env import](#import-keys-from-a-env-file) |
| **Claude** | [Use with Claude Code (MCP)](#use-with-claude-code-mcp) · [MCP tools](#mcp-tools) |
| **Under the hood** | [How it works](#how-it-works) · [Where your data lives](#where-your-data-lives) · [Data refresh policy](#data-refresh-policy) · [Safety rails](#safety-rails) · [Privacy](#privacy) |
| **Developers** | [Run from source](#run-from-source) · [Tests](#tests) · [Build the app](#build-the-app) · [Release](#release) · [Repository layout](#repository-layout) · [Troubleshooting](#troubleshooting) · [License](#license) |

---

## What it is

Marketing Studio works the way Google Ads Editor does, for **Google Ads and Meta (Facebook + Instagram) together**,
and it also has areas for **Email, SEO and organic social**.

- **Everything in one grid.** Campaigns, ad groups or ad sets, ads, keywords, audiences, assets, with stats for any period.
- **Edit, and it goes into the draft.** There is no Save button: each change is saved to the draft about a second after you stop typing.
- **Push when you are ready.** Push shows a short summary ("Ad sets edited 3, Ads added 1"), the platform checks every change, then **Push live** sends it, with a progress bar per change.
- **Undo.** Every push is logged with the values from before the push, so you can reverse it from **Push history**.
- **Claude can help.** Studio ships an MCP server: Claude Code can read your accounts and add changes to the same draft. Only you can push.

It is a small native Mac app around a local engine that only listens on `127.0.0.1`. Your keys stay on your Mac, in the macOS Keychain.

---

## Install

1. Download **`MarketingStudio-macOS-arm64.zip`** from the [latest release](https://github.com/Sivertsen0007/MarketingStudio/releases/latest).
2. Unzip it and drag **Marketing Studio.app** into **Applications** (`/Applications`, or your own `~/Applications` if you
   can't write to the shared one; `./build.sh --install` uses `~/Applications`).
3. The first time: **right-click the app > Open**, then **Open** again. The app is signed with our own certificate,
   not an Apple Developer ID, so macOS asks once. (Or: System Settings > Privacy & Security > **Open Anyway**.)

**Requirements**

| | |
|---|---|
| macOS | 13 Ventura or newer, Apple Silicon |
| Python 3 | Comes with the Xcode Command Line Tools: `xcode-select --install` (Studio uses only the standard library) |
| Google Ads Editor | Optional. Only for *Send to Editor* and for reading Editor's local copy of an account |

---

## First run: Setup

Setup opens by itself the first time. Later you open it with the **Setup** button at the top.

![Setup](docs/screenshots/setup.png)

Fill in only what you use. Each block shows a green dot once it has keys.

| Block | What it is for |
|---|---|
| **Import from a .env file** | Load all your keys at once from a `KEY=value` file ([details](#import-keys-from-a-env-file)) |
| **Use with Claude Code** | The one line that connects Claude Code to Studio, with a Copy button ([details](#use-with-claude-code-mcp)) |
| **Google** | Sign in with Google for Google Ads, Search Console and GA4 |
| **Meta** | Access token, ad account id, Page id |
| **Google Ads** | Developer token, manager account (MCC) id, default account id |
| **Google sign-in** | The OAuth client id and secret used by *Sign in with Google* |
| **Email** | Your email platform: Email API URL + token and/or MCP URL + token, sender, test address, timezone |
| **WordPress (SEO)** | User and application password, for publishing SEO edits |
| **LinkedIn** | Access token and organisation URN (optional) |
| **Advanced** | Folder for *Save HTML to folder*, and an optional R2 image library for uploading SoMe media |

![Setup: more keys](docs/screenshots/setup-keys.png)

Secret fields never show their value again. They say *Saved - type to replace*, and **Remove** deletes the key from the Keychain.

---

## Updates

Marketing Studio updates itself from this repository's GitHub Releases.

- It checks when it starts and then once a day. When a newer version exists, a banner says **Update available: vX.Y.Z - Update now**.
- **Update now** downloads the release and checks two things: that it is exactly the file GitHub published (SHA-256), and that it is
  signed with **the same certificate** as the app you have. Then it swaps the app and restarts. If anything fails, your old version stays.
- Your drafts, history and keys are not touched by an update: they live outside the app (see [Where your data lives](#where-your-data-lives)).

The version you run is shown bottom left (*Marketing Studio v0.2.2*).

**Which copies get updates**

| How you got it | Updates |
|---|---|
| Downloaded the zip from [Releases](https://github.com/Sivertsen0007/MarketingStudio/releases/latest) | Yes, in the app (banner + Update now) |
| Built it yourself from the source (`./build.sh`), or from a fork | No. Your build is signed with a different certificate, so the app refuses our releases and says to update by hand: `git pull` and build again, or switch to the release download |
| Running the engine from source (`python3 server.py`) | No updater: `git pull` gets the latest code |

The certificate check is on purpose: an update is only installed when it is signed by the same certificate as the app you already
have, so nobody else can push code into your copy.

---

## The window

The look is light and calm: white cards on a pale grey canvas, soft shadows, one strong blue and Manrope type. The open tab and the
selected row or menu item are tinted blue, so you always see where you are. Every colour, size and component is described in
[docs/design-system.md](docs/design-system.md).

| Part | What it does |
|---|---|
| **Overview · Ads · Alerts · Email · SEO · SoMe · Activity · Calendar** | The tabs along the top. Overview is the dashboard; the Alerts tab carries a red counter for alerts you have not looked at |
| **Account picker** | First in the bar under the top bar, next to when the data was fetched: switch between your Google Ads accounts and Meta ad accounts. Meta accounts can be added in Settings |
| **Refresh data ▾** | Fetch again per source: one Google account, one Meta account, Email, SEO, SoMe, Activity, rates, or all |
| **Push live** | Turns blue with a count when the draft has changes. Opens the push summary |
| **Connections** | Read-only health check of every connection (tokens, API versions, access, rate limits) |
| **Setup** | Keys and sign-in |
| **Settings** | Saved views, Meta ad accounts, display currency, data refresh (manual or automatic) and background jobs |
| **Legend** | *Live*, *In draft*, *Problem*, *Warning*: the colours you see in the grid |

The app opens full-size and remembers its window. The standard Edit menu works (copy, paste, undo, find), **Cmd+R** reloads,
and links open in your normal browser.

---

## Ads: Google Ads and Meta

![Google Ads keywords](docs/screenshots/ads-google-keywords.png)

**Left: the tree.** Campaigns; open one and its ad groups (Google) or ad sets (Meta) sit indented under it. **Active** (the default)
shows only running campaigns and anything in the draft; **All** shows the paused ones too. Search filters it and always looks through all. Under **MANAGE** you
pick what the grid shows:

| Google Ads | Meta |
|---|---|
| Campaigns, Ad groups, Keywords, Negative keywords, Ads (RSA + DSA), Asset groups (PMax), Sitelinks, Callouts, Snippets, Prices, Promotions, Locations, Audiences, Audience lists, Shared lists, Recommendations, Videos | Campaigns, Ad sets, Ads, Audiences, Lead forms (read-only), Tests |

**Middle: the grid.**

- **Status pills** (All / Enabled / Paused / In draft / Removed or Live now) filter the rows.
- **Search this view**, **date range** (7, 14, 30, 90 days or custom) for the stats columns.
- **Views**: built-in *Data* and *Edit* views per grid, plus your own (Settings). **Columns** picks and orders columns; columns can also be dragged.
- **Status and amounts** (budget, max CPC) are edited right in the cell. Select rows for **Enable / Pause / Remove** in bulk.
- **New** (the dark button above the grid, e.g. *New campaign*, *New ad set*): new campaign, ad group, keywords, negatives, callouts, sitelinks, excluded locations, PMax assets, audiences, shared lists,
  responsive search ads; on Meta new campaigns, ad sets, ads (image or video), carousel and multi-text copy.
- Rows in the draft are tinted: the old value struck through, the new one next to it.

![Columns](docs/screenshots/columns.png)

**Right: Edit panel.** Click a row and it opens on the right.

![Meta ad with live preview](docs/screenshots/ads-meta-edit-preview.png)

- **Meta ads:** status, name, primary text, headline, description, link, call to action. Ads with several text options
  (Advantage+ creative) show every option. Carousels show every card.
- **Preview:** Meta's own rendering of the ad (Facebook feed, Instagram feed, Stories, Reels, desktop). It loads by itself, shows
  *With your changes* when you have edited the copy, and the next few ads are fetched ahead so arrowing down is instant.
- **Meta ad sets:** status, name, daily budget, countries, age, end date, placements (Advantage+ or pick platforms and positions).
  **Choose countries** opens a pop-up list with search and quick groups (EU, EEA, Europe, worldwide and more). It follows Meta's
  rules, so an ad set is not rejected: countries Meta does not allow can't be picked, and regions or cities already on the ad set stay.
- **Meta campaigns:** status, name, campaign budget.
- Thumbnails get bigger when you hover them.

![Edit panel saving to the draft](docs/screenshots/ads-edit-autosave.png)

There is no Save button. About a second after you stop typing, the change is in the draft (*Saving ... → Saved to draft*).
**Revert to live** removes that row's changes from the draft.

---

## The draft and Push live

**The Draft tab** lists every change: who made it (*You* or *Claude*), when, what, and any problems or warnings. **Undo** removes
one change. **Check draft** re-runs every check. **Clear draft** empties the draft.

![The draft](docs/screenshots/ads-draft-panel.png)

**Push live** (top bar) opens a short summary of the whole draft, the way Google Ads Editor does:

![Push summary](docs/screenshots/push-dialog.png)

- The platform has already checked every change (Google *validateOnly*, Meta *validate_only*). Nothing has changed yet.
- Changes that can **raise spend** (enabling, a bigger budget, wider targeting) and **permanent** ones (removals in Google Ads) need a tick first.
- **Details** shows each change with before → after, if you want it.
- Google: **Send to Editor instead** writes the draft into Google Ads Editor as pending changes, so you post it from there.
- **Push live** runs in the background with progress per change (close the window; the pill in the top bar opens it again) and ends with an honest summary: on Meta each ad shows its live status (Active, Paused, In review, Disapproved) with a link to Ads Manager.

| | Google Ads | Meta |
|---|---|---|
| How it is sent | One request: all of it goes live or none of it | One change at a time; if Meta refuses one, the ones already done are reversed |
| New objects | Campaigns always **paused**; ad groups, keywords and ads paused unless you tick *create as enabled* | Campaigns and ad sets always **paused**; ads paused unless you tick *Create new ads as Active* (they deliver once Meta approves them) |
| Copy changes | RSA headlines and descriptions are replaced | A new creative with the same image or video; the ad goes back to Meta review |
| Deleting | Removals are permanent in Google Ads (flagged) | Studio never deletes or archives anything that existed before |

**Push history** (link in the Push live window) lists earlier pushes with what changed. **Undo** puts the values from before the push back.

![Push history](docs/screenshots/push-history.png)

Not everything can be undone automatically: removed keywords, ads or ad groups in Google Ads, and bid strategy switches. The history says so.

---

## Alerts

**Alerts** (the tab next to Ads, with a red counter for the alerts still to look at) watches Google Ads
and Meta for you. Nothing is ever changed: alerts only read.

- **Rules** per account (or every account), per campaign, per Meta ad set, or account-wide: a metric (spend, clicks,
  impressions, conversions, CPC, CTR, CPA, ROAS, spend vs the daily budget), a comparison (above / below a number, or up /
  down by a % on the previous comparable period), a window (today, yesterday, last 7 days), a minimum volume so small
  numbers don't fire, and a quiet period so the same alert doesn't repeat. Three checks need no number: no impressions on
  an active campaign for 24 hours, disapproved ads, and Meta ad sets stuck in *learning limited*. Five starter rules are
  there for you, switched off.
- **When**: hourly for spend, clicks, impressions, CPC, CTR, budget and delivery; daily at 09:00 for conversions, CPA and
  ROAS (Google conversions can take up to 15 hours to arrive). Both run only while Refresh data is automatic; with manual
  data press **Check now**, and Studio also checks after you refresh Google, Meta or All.
- **Where**: the Alerts tab (acknowledge, snooze for hours to a week), a macOS notification, and in a team your own team
  notifications (bell, email or webhook as you set them in Team > Notifications; rule *My own Ads alerts*). Alerts never
  go to anyone else.
- Meta: one call per account and check, and checks pause when Meta's usage headers say Studio is close to its limit.

---

## Meta tests

**Tests** (a tab in a Meta ad account) lists the A/B and creative tests on the business that owns the account, with results
per cell (spend, CTR, results, cost per result) and a plain verdict; creative tests show Meta's high performers and how
sure Meta is about them.

- **New test**: an A/B test between existing ad sets or campaigns, or a creative test of 2 to 7 existing ads. **End test**
  ends one early. Both go into the draft like any other change, and only Push live sends them.
- A test can't be removed once made, only ended, and ending is final, so Push live asks you to accept that first. Meta can't
  try a test out before it exists, so Push live checks its objects and dates with reads.
- Studio never switches anything on for a test; paused objects in a cell get a warning. Dates are in the ad account's time zone.
- Read once and kept until you press **Refresh** in the tab. The token needs access to the business (see [Meta](#meta)).

---

## Audiences

**Audience lists** (a Google Ads account) and **Audiences** (a Meta ad account) list every audience with its type, size,
membership days and where it is used. Every change goes into the draft, and only Push live sends it.

- **Google Ads**:
  - **Make** website-visitor lists (URL rules, any or all of them, optional exclusions, 1 to 540 days, optionally
    filled from recent visitors) and combined lists (all of / any of / none of other lists).
  - **Edit** a list's name, description and membership days. Rules and members are set when a list is made; to change
    them, make a new list.
  - **Remove** a list only when nothing uses it; otherwise Studio names the campaigns, ad groups or combined lists that do.
  - **Attach** lists to a campaign, detach them, or switch the campaign between observation and targeting (*Audiences* under MANAGE).
- **Meta**:
  - **Make** website audiences (URL or pixel event rules, up to 180 days), engagement audiences (Facebook Page and
    Instagram profile, up to 730 days; lead forms, up to 90 days) and lookalikes (seeded on a website, engagement,
    Instagram or app audience of at least 100 people).
  - **Edit** an audience's name and description.
  - **Remove** an audience only when no ad set uses it.
  - **Add or exclude** audiences on an ad set.
- **Customer lists are read-only** on both platforms. Studio never uploads, reads or changes customer data, never puts a
  customer list inside a combined list, and never uses one as a lookalike seed.
- **Spend tick**: changes that can widen who sees your ads, and undoing them, need the spend tick first. That covers ad set
  audiences and targeting on Meta, and membership days on Google.
- Video-viewer audiences on Meta aren't offered yet, and Google doesn't let tools make YouTube-viewer lists; target the ones
  you already have.

---

## Video ads: Demand Gen and YouTube

**Videos** (the last tab of a Google Ads account, or under MANAGE) holds YouTube video ads. Google doesn't let tools create
or change Video campaigns, so Studio makes video ads on YouTube as **Demand Gen** video ads; pick **YouTube only** channels
(in-stream, in-feed and Shorts) to keep them on YouTube.

- **New Demand Gen campaign**: daily budget (not shared; Demand Gen has a minimum of about 5 USD or 4 GBP a day, checked in
  the draft and again with Google's own figure at push), bidding (Maximise conversions with an optional target CPA, Target
  CPA, or Maximise clicks), optional start and end dates, and its first ad group with locations, languages and channels.
  Always created **Paused**.
- **Ad groups**: new ones with their own locations, languages and channels (when a campaign sets locations and languages for
  the whole campaign, its ad groups use those), and channel or status changes to existing ones.
- **Video ads**: 1 to 5 YouTube videos (links or ids), 1 to 5 headlines (40 characters), long headlines (90) and descriptions
  (90), with 3 or more recommended, a business name (25), a square logo (an image already in the account, or a PNG, JPG or
  GIF of at least 128x128 on this Mac), the final URL and a call to action. Edit any of those on an existing video ad, and
  pause or enable any Demand Gen ad. Videos not in the account yet are added as video assets on the way.
- **Videos by URL** adds YouTube videos to the asset library; **Check** says what Google Ads knows about a video (title and
  length when it has seen it). Only Google Ads is asked, never YouTube.
- Everything goes into the draft: Check, the live preview (Google validates without applying), team approval, Push live and
  Undo work as for every other change. Experiment trial campaigns are refused. New assets stay in the account's library on undo.
- **Upload from Mac** sends a video file to YouTube through Google Ads, to the account's **Google-managed channel**, as an
  **unlisted** video (the only option there). It becomes a draft item first and uploads only when you press **Upload** on it
  in the Videos tab, gated like a push (your team's approval when your team requires it, and the why note). It is never part
  of Push live, and Claude can't start it. Large files resume after a dropped connection. Google then processes the video;
  *Check status* shows its YouTube id, ready for a video ad. A file picked in the page is copied into Studio's data folder and
  deleted after the upload, when you remove the upload from the draft, or when Google refuses the file. Copies left behind
  are cleared a week later when Studio starts. Files over 10 GB are given by their full path instead. Studio never follows a
  redirect during an upload, so your sign-in only ever goes to Google Ads.
- **Your own brand channel** is not an upload target in Studio: Google only uploads there with the sign-in of a Google user who
  manages that channel (never a service account), and Studio has no YouTube channel sign-in. Upload to the brand channel in
  YouTube or Google Ads and add the video here by its link. Linking a channel to the Ads account is done in Google Ads.
  Removing an upload deletes the video from YouTube too, so that is done in Google Ads.
- Read once and kept until you press **Refresh** in the tab.

---

## Overview

The **Overview** button gives a dashboard for the chosen period: spend, clicks, results, key events and cost per key event for each
ad platform; email campaigns, opens and clicks; organic clicks, impressions, position and top mover from Search Console; posts,
reach and engagement from social. Below: spend by destination and every campaign with spend.

![Overview](docs/screenshots/overview.png)

Currencies are never added together. Set a **display currency** in Settings to see converted figures next to the original ones
(ECB rates). Drafts and pushes always use each account's own currency.

---

## Email

The Email area works with **your email platform**, through the [Email API](#email-api-contract) or the platform's
[MCP server](#mcp-contract). Without a connection it shows demo data and sends nothing.

![Email campaigns](docs/screenshots/email-campaigns.png)

- The list: name, status, list or segment, audience, schedule, sent, opens, clicks, bounces, unsubscribes, rates.
- Open a draft to edit name, subject, preview text, from name, audience and the HTML. The preview updates as you type
  (desktop and mobile), and your edits are kept as a Studio draft on their own.
- **Check** runs every check: subject length, links (each one is fetched), merge tags, images, the sender, and your own copy rules.
- Then your own buttons: **Save to platform**, **Send test** (to your test address), **Schedule**, **Send now**, **Cancel schedule**.
- **Save HTML to folder** writes the HTML to the folder set in Setup > Advanced.
- **Right-click** a campaign to open it or delete a draft (with a confirm step). Sent and scheduled campaigns can't be deleted.

![Email editor](docs/screenshots/email-editor.png)

| Connected through | What you can do |
|---|---|
| **Email API** | Everything: read, edit, save, test, schedule, send, cancel |
| **MCP** | Read campaigns, stats and audiences, and create new drafts |
| Nothing | Demo data, nothing is sent |

When both are set up, Studio uses the Email API and falls back to the MCP if the API does not answer.

**Your own copy rules.** Put a file `email_copy_rules.json` in Studio's data folder
(`~/Library/Application Support/MarketingStudio/data/`) and Check flags them in subjects, preview texts and the visible text:

```json
[
  {"level": "error", "pattern": "\\bguaranteed?\\b", "message": "No promises (\"guaranteed\")."},
  {"level": "warn",  "pattern": "\\bcheap\\b",       "message": "Say \"great value\", not \"cheap\"."}
]
```

Studio only reads counts and list or segment names, never subscriber rows or addresses. Any address that is not on your own
domains is removed before it is shown or cached.

## SEO

The SEO area combines the WordPress blog with **Search Console** and **GA4**.

![SEO](docs/screenshots/seo.png)

- **Posts:** every post with words, clicks, impressions, CTR, average position, change against the previous period, organic sessions,
  key events and internal links in and out. Filter by losing clicks, not indexed, in draft.
- **Opportunities:** posts losing clicks, low CTR, queries in striking distance, pages not indexed.
- **Edit view:** SEO title, meta description, focus keyphrase (Yoast) and content, with checks on length and links.
- **Draft → Publish:** edits are drafted first. **Publish** writes them to WordPress (with a dry run until a WordPress application
  password is set). Every publish can be undone.

### Topical map

The **Topical map** tab plans the site the Koray way and joins every page with Search Console and GA4, so you see what is
missing and what needs work in one place.

- **Site anchor:** the *central entity* (what the whole site is about), the *source context* (who you are and why you publish,
  which decides what belongs) and the *central search intent* (the user's underlying purpose).
- **Nodes:** each planned page sits in a tree (root, hubs, attribute pages, commercial pages), in the **core** section (what the
  source context sells) or the **outer** section (the attributes that build authority). A node holds its entity and attribute,
  macro context, target queries, intent, priority, URL and the pages it must link to.
- **Numbers and issues per node:** clicks, impressions, CTR, position, change against the previous period, sessions and key
  events, and what to do: *gap* (no page yet, or no page behind the URL), *update* (losing clicks, positions 8-20, low CTR,
  not indexed, a target query landing on another page, missing internal links the map asks for).
- **Coverage** per section and **Unmapped demand**: Search Console queries whose pages have no node yet.
- **Import CSV** brings in an existing topical-map sheet (columns are matched loosely: title, parent, URL, keywords, type,
  priority ...). **+ Node** and the side panel edit the map by hand.
- **Claude builds it with you:** over MCP, Claude reads the map and the gaps and *proposes* changes. A proposal shows at the top
  of the tab; nothing changes until you **Accept**.
- **Pages, straight from the map:** every node is connected to its WordPress post. Open a node and press **Edit text** to edit
  the post (title, SEO title, meta description, body with live preview). A node with no page gets **Write page**: write it
  yourself, or ask Claude to (MCP `seo_write_page`). New pages save to the SEO draft as you type, the **In draft** filter shows
  what is waiting, and your **Publish** button creates them in WordPress (live or as a WordPress draft, your choice per page) and
  points the node at the new URL. **Undo** moves a new page to the WordPress bin. Studio edits blog posts; WordPress pages and
  custom post types are opened in wp-admin.

---

## SoMe

Organic posts for **Facebook, Instagram and LinkedIn**.

![SoMe calendar](docs/screenshots/some-calendar.png)

- **Calendar** (month, week, day): Studio posts and what is already live on the Page and Instagram. Click an empty slot to plan a post,
  drag a post to move it (the move waits for your OK).
- **List, Feed, Published, Analytics, Library:** all posts, a feed preview, published posts with insights, and saved templates and hashtag sets.
- **Post editor:** one caption for all channels or one per channel, hashtags, link (with UTM), first comment, media (images, video,
  carousel, reels), alt text, approval, and a phone preview per channel. Checks cover length limits, links and media rules per channel.
- **Post now / Schedule / Cancel / Delete** are your buttons only. Facebook uses Meta's own scheduling. Instagram and LinkedIn can be
  published by Studio's scheduler while the app is open (turn it on in SoMe settings).

### Story sets with links

Meta's API can't put a link sticker on an Instagram story, but Meta Business Suite's story composer can. So stories with a
link go through Business Suite, never through the API.

1. **New post**, post type **Story**. Add 1 to 10 frames in order (vertical JPG / PNG, ideally 1080x1920, or MP4 / MOV of
   3 to 60 seconds and up to 100 MB). Tick Instagram and / or Facebook (stories have no LinkedIn and no caption).
2. Add **links**: each frame can carry one link sticker (each frame is its own story on Instagram). Step to a frame on the
   story preview and use **+ Add link**: the URL (https; type it, pick one already used in the set, or **Link to a trip**)
   and optional sticker text (up to 25 characters). **Link to a trip** lists the trips from a catalog feed (Setup >
   Advanced > Trip feed for story links), searchable by destination, title, vessel or date, with price and date; Studio
   reads the feed once and keeps it until you press Refresh in the picker. Moving or removing a frame takes its link with
   it. Every story link is tracked automatically: when it goes out, Studio adds utm_source (instagram or facebook),
   utm_medium=story, utm_campaign (the set's own campaign, else SoMe settings' utm_campaign, else the set's name),
   utm_content (the set's day and the frame, e.g. 27dec-f3), utm_source_platform=marketing-studio and
   utm_creative_format=story-link. A tracked link is kept to 200 characters (Instagram's sticker didn't open a 236-character link in a test on 22 Dec 2026; 195 opened): utm_creative_format goes first, then utm_source_platform, then utm_content becomes just the frame; a link still over 200 is a problem to fix. The link you type or pick stays clean; a UTM already on it is kept. The
   Selected post panel shows the tracked link with a Copy button; SoMe settings > Trackable links turns it off. Drag the sticker on the story preview to where it should sit (Centre horizontally puts it exactly in the
   middle; dragging snaps to the centre lines). Its centre must stay off the top 8% (progress bar and account row), the
   bottom 18% (Instagram's bottom bar: the reply bar for followers, Activity / Highlight / More for the account; a tap
   there hits the bar, not the link) and the outer 4% at the sides; new links start 75% down. Closer than that to the bars
   is fine, with a warning to check it on a phone.
   The **Stories** view shows every story set as a phone preview, grouped by day: step through the frames, fix the sticker,
   its text and link right there, **Approve**, then **Send approved to Business Suite**.
3. Pick the planned time: **20 minutes to 29 days ahead** (Business Suite's limit). The checks say what is wrong.
4. **Send to Business Suite** (your button). Studio checks the set and marks it *Waiting for Business Suite*. Nothing is
   sent to Meta. **Cancel** puts it back to draft.
5. A browser agent (Claude with a browser) reads the waiting sets with the MCP tool `social_story_queue`, fills the story
   composer in Business Suite following [docs/business-suite-stories.md](docs/business-suite-stories.md), schedules it, checks
   it under Content > Stories > Scheduled and reports back with `social_story_mark`: the set then shows *Scheduled in
   Business Suite* (or *Business Suite failed* with the reason, and you can send it again).

To change or delete a story set that is already scheduled in Business Suite, do it in Business Suite.

---

## Activity

Everything that happened in a period, across channels. Read-only.

![Activity](docs/screenshots/activity.png)

- **Sources:** Google Ads change history, Meta's activity log, emails sent, blog posts published and edited, social posts published,
  and Studio's own pushes and undos.
- Compare with the previous period, a chart per day, and a table you can filter by channel, account, kind of change and who made it,
  group, search and **Export CSV**.
- Google only keeps 30 days of change history, so Studio keeps its own archive. The longer you use it, the further back it goes.
- *Who made it* (staff names) is hidden unless you tick it.

## Calendar

One calendar for every channel, plus the shared library and the copy rules. Works solo; in a team it is shared.

- **Calendar** (week or month): SoMe posts with a time, email campaigns scheduled or sent, and SEO pages with a publish
  time, each in its owner's team colour. Dashed = in review, faded = already out.
- **Clash warnings** when you press Schedule (SoMe, Email): too many posts on a channel in a day, two posts too close
  together, the same link, image or topic within a few days, or an email to the same list or segment within a few days.
  Each warning says who scheduled the other item. Warnings only: you can always go ahead.
- **Library**: approved headlines, calls to action, image URLs, UTM presets and email blocks. In the Ads, Email, SEO and
  SoMe editors, click **Library** next to a text field to insert one. In a team the library syncs like drafts.
- **Team settings**: copy rules (a regular expression, *block* or *warn*, per area), SEO sites, test email addresses, SoMe
  slots / UTM / late posting and the calendar limits. Solo, these are this Mac's own. In a team, an owner or admin can
  share a value with everyone: it then shows as *Set by your team* and is read-only for the others.
- A new install starts with **no copy rules**: add your own. An install that was set up before this version (it has a `config.json`) keeps exactly the rules it had.


## Teams

Studio works on its own. To work as a team, run a small **team server** (one per team, on a server you control) and
everyone joins it from **Setup > Team** with an invite link. A team gets:

- **Shared drafts.** Ads, Email, SEO and SoMe drafts sync between everyone's Macs, change by change, with a clear
  choice when two people edit the same field.
- **Activity.** One feed of who edited, pushed, published and commented, and who is in Studio right now.
- **Comments and @mentions** on any item.
- **Approvals.** Per area, an owner or admin can require that nothing goes live before someone else has approved exactly what
  will be sent.
- **Calendar.** One shared calendar, library and copy rules, in each person's team colour.
- **Notifications** on the bell, by email or webhook, instantly or as a digest, with Focus and Away.

Roles: owner, admin, editor and viewer. Setting up a server takes a few commands with Docker:
**[Run a team server](teamserver/README.md)**.

---

## Keyboard

| Key | In the grid |
|---|---|
| **↓ / ↑** | Next / previous row, the Edit panel follows |
| **Page Down / Page Up** | 10 rows down / up |
| **Home / End** | First / last row |
| **Enter / Esc** | Save / cancel an in-cell edit |
| **Cmd+R** | Reload |

Arrow keys move the text cursor while you are typing in a field. Click a row to go back to moving through rows.

---

## Connections

The **Connections** button checks every connection without changing anything: tokens, access, API versions and when they expire,
rate-limit usage. Each line says how to fix it.

![Connections](docs/screenshots/connections.png)

### Meta

| Key | What |
|---|---|
| `META_ACCESS_TOKEN` | A token with `ads_management` (+ `ads_read`). Best: a **system user** token from Business Settings > Users > System users, which does not expire. For posting organic content also `pages_manage_posts`, `pages_read_engagement`, `instagram_content_publish`. |
| `META_AD_ACCOUNT_ID` | `act_` followed by the number. More ad accounts can be added in Settings. |
| `META_PAGE_ID` | The Facebook Page the ads and posts run as (optional) |

Meta apps start with *development access* (low rate limits). Apply for **Full access** to the Marketing API in App Review when you use Studio daily.

**Tests** ([Meta tests](#meta-tests)) need the token to have access to the business that owns the ad account
(`business_management`), or set `META_BUSINESS_ID` in the environment.

### Google Ads

| Key | What |
|---|---|
| `GADS_DEVELOPER_TOKEN` | From the manager account: Tools > API Center |
| `GADS_LOGIN_CUSTOMER_ID` | The manager account (MCC) id, digits only |
| `GADS_OPERATING_CUSTOMER_ID` | The account Studio opens first, digits only |

Studio then lists every account under the manager that your Google user can see.

### Google sign-in

Studio signs in with your own Google user (OAuth, loopback to `127.0.0.1`), so it can do what you can do in Google Ads, and read
Search Console and GA4.

1. In Google Cloud: **APIs & Services > Credentials > Create credentials > OAuth client ID**, type **Desktop app**.
   Enable the *Google Ads API*, *Search Console API* and *Google Analytics Data API* for the project.
2. Put the client id and secret in Setup > **Google sign-in**, save.
3. Press **Sign in with Google**, accept in your browser, go back to the app.

Your team can share one OAuth client; each person signs in with their own Google user. A **service-account key**
(`GOOGLE_SERVICE_ACCOUNT_FILE` in a .env import) also works for Google Ads. When both exist, Ads uses the service account and
Search Console / GA4 use the sign-in.

### Email platform

| Key | What |
|---|---|
| `EMAIL_PLATFORM_NAME` | Your platform's name, shown in buttons (*Save to ...*). Optional |
| `EMAIL_API_URL`, `EMAIL_API_TOKEN` | The platform's [Email API](#email-api-contract) and its bearer token: full access |
| `EMAIL_MCP_URL`, `EMAIL_MCP_TOKEN` | The platform's [MCP server](#mcp-contract) over HTTP and its bearer token: read access + new drafts |
| `EMAIL_FROM_ADDRESS` | Optional: every campaign must use this From and Reply-to (a check). Empty = the platform decides |
| `EMAIL_OWN_DOMAINS` | Optional, comma separated: domains whose addresses may be shown (the From domain is always one) |
| `STUDIO_TEST_EMAIL` | One or more test addresses, comma separated. With one, *Send test* goes there; with several you pick one in a dropdown |
| `EMAIL_TIMEZONE` | Send timezone, IANA name (default `Europe/London`) |
| `EMAIL_IMAGE_HOST` | Optional: warn when an image is not on this host |

Connect in Setup > Email or in the Email area > **Connect** (with *Test connection*).

#### Email API contract

Any email platform can work with Studio by offering this small REST API. All of it lives under `EMAIL_API_URL`, answers JSON,
and takes `Authorization: Bearer <EMAIL_API_TOKEN>`. Actions that send or schedule also carry `X-Studio-Confirm: user-pressed`,
which Studio only sets when you pressed the button.

| Method and path | Body | Answer |
|---|---|---|
| `GET /campaigns?status=&limit=` | | `{"campaigns": [Campaign]}` |
| `GET /campaigns/{id}` | | `{"campaign": Campaign}` (with `html`) |
| `GET /audiences` | | `{"lists": [{id, name, count}], "segments": [{id, name, count}]}` |
| `POST /campaigns` | `{name, subject, html, list_id or segment_id, ...}` | `{"campaign": Campaign}`, always a draft |
| `PATCH /campaigns/{id}` | any of `name, subject, preview_text, html, text, from_name, list_id, segment_id` | `{"campaign": Campaign}` |
| `POST /campaigns/{id}/preview` | | `{"html": "..."}` with merge tags filled with sample data |
| `POST /campaigns/{id}/checks` | | `{"problems": [{level: "error"or"warn", message}]}` |
| `POST /campaigns/{id}/test-send` | `{"to"?: address}` (one of your test addresses; the platform may limit it to internal ones) | `{"ok": true, "to": "..."}` |
| `POST /campaigns/{id}/schedule` | `{"scheduled_for": ISO 8601}` | `{"campaign": Campaign}` (now or later) |
| `POST /campaigns/{id}/cancel` | | `{"campaign": Campaign}` |
| `GET /campaigns/{id}/progress` | | `{"status", "sent", "total"}` while sending |
| `DELETE /campaigns/{id}` | | `{"ok": true, "id"}`. Drafts only; anything else answers 409 |

`Campaign` = `{id, name, subject, preview_text, status (draft, scheduled, sending, sent, cancelled, failed), list_id, list_name,
segment_id, segment_name, scheduled_for, sent_at, from_name, from_address, reply_to, updated_at, stats: {sent, delivered, opens,
clicks, bounces, unsubscribes}}`. Errors: a non-2xx status with `{"error": "message"}`.

#### MCP contract

Studio talks to the platform's MCP server over streamable HTTP (JSON-RPC 2.0, JSON or SSE replies) at `EMAIL_MCP_URL`, with
`Authorization: Bearer <EMAIL_MCP_TOKEN>`, and calls these tools:

| Tool | Used for |
|---|---|
| `email_overview` | Connection check |
| `email_list_campaigns`, `email_get_campaign`, `email_campaign_stats` | The list, the editor, the numbers |
| `email_list_lists`, `email_list_segments`, `email_segment_count` | Audiences |
| `email_create_draft_campaign` | *New campaign* and *Create draft on platform* |

Studio keeps only the fields it needs from each answer and drops any personal data.

#### More platforms

Each connection is a small *provider* class in `engine/areas/email.py` (`EmailApiAdapter`, `McpAdapter`, plus `FakeAdapter`
for demo data). A direct integration for another platform is one more class with the same methods, registered in `PROVIDERS`.

### WordPress

`WP_STUDIO_USER` and `WP_STUDIO_APP_PASSWORD` (Users > Profile > Application passwords). Without them SEO publishing is a dry run.
For the Yoast fields to be writable over the REST API, install `engine/wp-snippets/yoast-rest-fields.php` (staging first).

### LinkedIn

`LINKEDIN_ACCESS_TOKEN` and `LINKEDIN_ORG_URN` (`urn:li:organization:<id>`). Needs a LinkedIn developer app with the Community Management API.

### Import keys from a .env file

Setup > **Import from a .env file**, or the MCP tool `setup_import_env_file`. Studio reads every line it knows, saves secrets to the
Keychain and the rest to `config.json`, and tells you which keys it saved and how many lines it did not use. The file itself is not
kept, and values are never shown.

```sh
# marketing-studio.env
META_ACCESS_TOKEN=EAAG...
META_AD_ACCOUNT_ID=act_1234567890
META_PAGE_ID=1234567890
GADS_DEVELOPER_TOKEN=...
GADS_LOGIN_CUSTOMER_ID=1234567890
GADS_OPERATING_CUSTOMER_ID=1234567890
GOOGLE_CLIENT_ID=....apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=...
GOOGLE_REFRESH_TOKEN=1//...                         # optional: skips Sign in with Google
GOOGLE_SERVICE_ACCOUNT_FILE=~/keys/ads-sa.json      # optional: a service account for Google Ads
EMAIL_PLATFORM_NAME=Acme Mail
EMAIL_API_URL=https://mail.example.com/api/studio/email
EMAIL_API_TOKEN=...
EMAIL_MCP_URL=https://mail.example.com/api/mcp
EMAIL_MCP_TOKEN=...
EMAIL_FROM_ADDRESS=hello@example.com
STUDIO_TEST_EMAIL=you@example.com
WP_STUDIO_USER=...
WP_STUDIO_APP_PASSWORD=...
LINKEDIN_ACCESS_TOKEN=...
LINKEDIN_ORG_URN=urn:li:organization:123
STUDIO_EMAIL_FOLDER=~/Documents/Marketing/email
```

Common other spellings are understood too: `FB_ACCESS_TOKEN`, `GOOGLE_ADS_DEVELOPER_TOKEN`, `GOOGLE_ADS_LOGIN_CUSTOMER_ID`,
`GOOGLE_ADS_CUSTOMER_ID`, `GOOGLE_ADS_CLIENT_ID`, `GOOGLE_ADS_CLIENT_SECRET`, `GOOGLE_ADS_REFRESH_TOKEN`, `GOOGLE_APPLICATION_CREDENTIALS`.

---

## Use with Claude Code (MCP)

Studio ships an MCP server, so Claude Code in your terminal works on **the same accounts and the same draft** as the app. Changes
Claude adds show up in the app straight away, marked *Claude*. Connect it once (Setup shows the exact line, with a Copy button):

```sh
claude mcp add marketing-studio -s user -- python3 "/Applications/Marketing Studio.app/Contents/Resources/engine/mcp_server.py"
```

That is the path for `/Applications`. If the app is in your own `~/Applications` (for example after `./build.sh --install`), use:

```sh
claude mcp add marketing-studio -s user -- python3 "$HOME/Applications/Marketing Studio.app/Contents/Resources/engine/mcp_server.py"
```

Setup's Copy button always gives the path of the copy you are running. Then, in any Claude Code session:

> *"Which Meta ad sets spent the most last week without results? Pause the worst three in the draft."*
>
> *"Add these 20 negatives to the Brand campaign in the draft and check it."*
>
> *"Set Marketing Studio up from ~/keys/marketing-studio.env."*

Claude works on **drafts and team comments only**. It **cannot push live, send, publish, schedule or undo**: those stay your
buttons in the app. What it can do besides reading: add to drafts, and when you ask, comment for your team, ask for a review,
sync drafts with the team, add an alert rule to Studio's local config, or load keys from a .env file into the Keychain.

How it reads:

- **Google Ads comes from the Google Ads API.** Google Ads Editor is optional. Without Editor the MCP server keeps running;
  only `check_draft` (Google) and `send_draft_to_editor` need Editor, and they say so (use `preview_live_push` to have
  Google check the draft instead).
- **Read tools use Studio's cache.** They never fetch on their own: when nothing is cached for an account the tool says so,
  and `refresh_data` (or `refresh=true` on `meta_tests_list`, `meta_test_results` and `video_assets_list`) fetches it,
  read-only. The one exception: `list_entities` fetches stats once for a period nobody has viewed yet.
- **Account keys come from `list_accounts`** (Google and Meta). Pass them as `account` everywhere.
- **`add_to_draft` refuses changes it can't read** (unknown type, a required field missing) and adds nothing from that call.
  A change that reads fine but breaks a rule is added with its problems listed, so you see what to fix.

### MCP tools

| Area | Tools |
|---|---|
| Setup | `setup_status` (which keys are set, never values; Keychain problems), `setup_import_env_file` (writes keys to the Keychain) |
| Accounts and data | `list_accounts`, `list_entities` (any grid, with stats for a period), `find_location`, `data_status`, `refresh_data` (read-only fetch) |
| Ads draft | `get_draft`, `add_to_draft`, `remove_from_draft`, `check_draft`, `preview_live_push` (Google / Meta validate only), `live_push_history`, `send_draft_to_editor` (optional Editor route, only after you say so) |
| Meta tests | `meta_tests_list`, `meta_test_results` (read), `meta_test_add_to_draft` (A/B test, creative test, end a test; draft only) |
| Email | `email_list_campaigns`, `email_get_campaign`, `email_list_drafts`, `email_add_draft` |
| SEO | `seo_list_posts`, `seo_get_post`, `seo_opportunities`, `seo_list_drafts`, `seo_add_draft` |
| Topical map | `seo_map_get` (nodes, numbers, issues, coverage; filter by state), `seo_map_unmapped`, `seo_map_propose` (changes you accept in Studio), `seo_write_page` (a new page for a node, into the draft) |
| SoMe | `social_calendar`, `social_list_drafts`, `social_add_draft` (posts and story sets) |
| SoMe stories (Business Suite) | `social_story_queue` (story sets waiting for Business Suite: frames as file paths, link sticker, planned time; read), `social_story_mark` (waiting -> scheduled in Business Suite or failed; posts nothing) |
| Activity | `activity_summary`, `activity_rows` (who made each change is always left out) |
| Alerts | `alerts_list` (rules and recent alerts), `alert_rule_add` (a rule in Studio's local config) |
| Audiences | `audiences_list` (Google audience lists or Meta custom audiences, with size and where used; read), `audience_add_to_draft` (make, edit or remove audiences and attach them; draft only; no customer lists) |
| Video ads | `video_assets_list` (videos, uploads, Demand Gen campaigns, ad groups and ads, logos; read), `demandgen_add_to_draft` (Demand Gen campaigns, ad groups, video ads, pauses and video assets; draft only; no upload tool) |
| Calendar | `calendar_list`, `library_list`, `team_settings_get` (read only) |
| Team | `team_status`, `team_sync` (sends and receives draft changes, draft level only), `reviews_list`, `review_request` (asks named reviewers; you can't approve from Claude) |
| Team comments | `team_activity`, `comments_list`, `comment_add` (posts to the team, marked as written by Claude), `mentions_list` |
| Notifications | `notifications_list` (your bell, read only) |

---

## How it works

```
Marketing Studio.app
├── Contents/MacOS/MarketingStudio     Swift: window (WKWebView), menus, starts and stops the engine, one copy at a time
└── Contents/Resources/engine/         Python 3, standard library only
    ├── server.py          HTTP API + the page, on 127.0.0.1:4830
    ├── index.html, static/  the UI (plain JavaScript, no build step)
    ├── appconfig.py       where data and keys live; Keychain; Sign in with Google; .env import
    ├── setup_routes.py    the Setup screen's API
    ├── core.py, gae.py    the Google draft; reading Google Ads Editor's local database
    ├── gapi.py, live.py   Google Ads API: read with stats, preview (validateOnly), push, undo
    ├── meta_ads.py        Meta Marketing API: read, previews, push one change at a time, undo
    ├── overview.py, fx.py the dashboard; display-currency rates (ECB)
    ├── datapolicy.py, datasources.py   when data may be fetched again
    ├── alerts.py          Ads alerts: rules, read-only checks, history, delivery
    ├── audiences.py, meta_audiences.py   audience lists (Google) and custom audiences (Meta)
    ├── demandgen.py, youtube_upload.py   Demand Gen video ads; video upload through Google Ads
    ├── meta_tests.py      Meta A/B and creative tests
    ├── experiments.py     keeps Google Ads experiment trial campaigns out of reach
    ├── scheduler.py       background jobs (only while Refresh data is automatic)
    ├── areas/             Alerts, Email, SEO, SoMe, Activity
    ├── mcp_server.py      the MCP server for Claude (stdio)
    ├── updater.py         in-app updates from GitHub Releases
    └── vendor_hub/        small API clients (Meta Graph, Google Ads REST)
```

When the app starts it runs the engine and waits for it to answer, then shows it. If something already answers on port 4830 as
Marketing Studio (for example the engine run from source), the app uses that instead. Quitting the app stops the engine it started.
The engine log is in `~/Library/Logs/MarketingStudio/engine.log`.

## Where your data lives

| What | Where |
|---|---|
| Secrets (tokens, passwords, Google sign-in) | macOS Keychain, service **Marketing Studio** |
| Other settings (account ids, URLs, folders) | `~/Library/Application Support/MarketingStudio/config.json` |
| Drafts, push history (with undo data), caches, saved views, Meta accounts, SEO and SoMe drafts, activity archive | `~/Library/Application Support/MarketingStudio/data/` |
| Downloaded updates | `~/Library/Application Support/MarketingStudio/updates/` |

The app bundle holds no personal data, and the build refuses to package anything that looks like a key, a setting or a cache.

## Data refresh policy

Studio fetches each source **once** and keeps it until you ask for fresh data: **Refresh data ▾**
for one account, one source or all of them. Nothing is fetched in the background on a timer, on page load or when you switch tabs. The exceptions:
a period you have never fetched is fetched once, and after **Push live** or **Undo** that account is read again so you see the live values.
The bar under the top bar shows when the data you are looking at was fetched, next to the account picker.

That is the default, **Manual**. In **Settings > Background jobs**, *Data refresh* can be set to **Automatic**: cached data
then expires on its own, and the background jobs that fetch data (the alert checks) run on their
schedule. Switch it back to Manual at any time; nothing is fetched automatically unless you turn this on.

## Safety rails

- Nothing goes live without **your Push live**. Claude, the MCP server and the draft can never push.
- New campaigns, ad sets and ads are created **paused**.
- Spend increases, wider targeting and permanent removals need an **extra tick** before Push live is enabled. An undo that
  can raise spend asks for the same tick.
- Push live checks every change again, including changes that came from a teammate's draft. One problem stops the whole push.
- Every push stores the values from before it, so **Undo** can put them back.
- Google Ads experiment trial campaigns can't be changed or undone from Studio, so a running experiment stays as it is.
- Customer lists are never uploaded, changed or used as seeds.
- Meta: nothing that existed before a push is ever deleted or archived.
- Story sets never go through Meta's API. Send to Business Suite only marks them as waiting; a browser agent schedules them
  in Meta Business Suite and reports back, and the MCP tools for that can only move a waiting set to scheduled or failed.
- Checks before a push: dead links (blocks), prices and percentages that are not on the linked page, link placement, price formatting.
- The engine answers only on `127.0.0.1`, refuses other hosts and origins, and every change request needs a per-launch secret that only the page gets.

## Privacy

- Studio talks only to Google, Meta, your email platform, WordPress, LinkedIn, the ECB rates API and GitHub (for updates). There is no telemetry.
- It never downloads lead form leads or subscriber lists, and never uploads customer lists. Activity hides staff names unless you ask for them.
- Keys never leave your Mac, are never logged, and are never shown again after you save them.

---

## Run from source

```sh
git clone https://github.com/Sivertsen0007/MarketingStudio.git
cd MarketingStudio/engine
python3 server.py                  # http://localhost:4830, opens your browser (--no-open to skip, --port N)
```

From source the engine uses the same Keychain and data folder as the app. Point it somewhere else with `MSTUDIO_HOME=/tmp/studio`,
and keep secrets in a file instead of the Keychain with `MSTUDIO_KEYCHAIN=0` (tests only). Without it secrets only ever go to
the Keychain: if the Keychain does not answer, saving a key fails with a message and Setup shows the problem; Studio never
falls back to a plain-text file on its own.

## Tests

Plain `python3`, no pytest. Each file runs on its own and never touches the real Keychain or data folder:

```sh
cd engine
for t in tests/test_*.py; do python3 "$t"; done
cd ../teamserver
for t in tests/test_*.py; do python3 "$t"; done
```

The tests use fakes for Google and Meta: they never call a live API.

## Build the app

```sh
cd macapp
./make-signing-cert.sh      # once: a local code-signing certificate, so macOS keeps permissions between builds
./build.sh                  # -> macapp/build/Marketing Studio.app
./build.sh --install        # also put it in ~/Applications (quits a running copy first)
```

`MSTUDIO_SIGN_ID` picks another signing identity. `MSTUDIO_PORT` runs the app on another port, `MSTUDIO_ENGINE_DIR` runs it with an engine from another folder.

## Release

```sh
./release.sh patch --notes notes.md     # or minor / major / X.Y.Z; --dry-run builds without publishing
```

It bumps `VERSION`, builds and signs the app, zips it, tags, pushes and publishes a GitHub release. Every installed copy then offers
the update. Releases must be signed on the Mac that holds the signing certificate: installed copies only accept an update signed
with the same certificate as themselves.

`--teamserver-image` (optional, off by default) also builds the team server image for linux/amd64 and linux/arm64 with
`docker buildx` and pushes it to `ghcr.io/sivertsen0007/marketingstudio-teamserver:<version>` and `:latest`, after the app
release is out. It needs docker with buildx and a `docker login ghcr.io`, and refuses before anything changes when docker is missing.
Until a release has been made with it, no published image exists and team servers build their own (`docker compose up -d --build`).

## Repository layout

```
engine/        the Python engine and the UI (see How it works)
engine/tests/  tests
macapp/        the Swift app, its build script and icon
docs/          screenshots
teamserver/    the team server (see Teams)
release.sh     cut a release
VERSION        the version, stamped into the app at build time
```

## Troubleshooting

| Problem | Fix |
|---|---|
| "can't be opened because Apple cannot check it" | Right-click > Open, or System Settings > Privacy & Security > Open Anyway |
| "Port 4830 is already used by another program" | Quit what uses it (`lsof -iTCP:4830 -sTCP:LISTEN`), or start the app with `MSTUDIO_PORT=4831` |
| Blank grid, "... is not set. Open Setup" | Fill in that block in Setup, then **Refresh data** |
| Google: "Not signed in to Google" | Setup > Sign in with Google (needs the OAuth client id and secret first) |
| Google sign-in gives no refresh token | Remove Marketing Studio at myaccount.google.com/permissions and sign in again |
| Meta: rate-limit errors (#4, #17, #613) | Wait a minute; Studio already retries. Apply for Full access in Meta App Review |
| Numbers look old | Studio keeps data until you refresh: **Refresh data ▾** |
| Update says it can't install | Your copy was built and signed elsewhere: download the latest release and replace the app once |
| Something else | Look in `~/Library/Logs/MarketingStudio/engine.log`, and **Connections** for a health check |

## License

[MIT](LICENSE). Use it, copy it, change it, build on it, share it, also commercially. Keep the copyright notice in copies.
