# Business Suite stories: browser playbook

How a browser agent (Claude with a browser tool) schedules a Studio story set with a link sticker in Meta Business Suite.
Meta's API can't add a link sticker to a story, so Studio never posts stories itself. The user presses **Send to Business
Suite** in Studio; the agent does the rest by hand in the browser and reports back.

Verified by hand on 21 December 2026 in Meta Business Suite desktop, on a test account. If Business Suite looks different,
stop and report `bs_failed` with what you saw rather than guessing.

## The loop

1. `social_story_queue` (MCP): the story sets waiting for Business Suite (status `bs_pending`). Each has `id`, `title`,
   `channels` (instagram and / or facebook), `planned` (ISO with offset), `time_zone` and `planned_local` (the wall time in
   that zone), `frames` (absolute file paths on this Mac, in order; each with its `link` or null) and `story_links`: one
   entry per frame that has a link (`frame` 0-based, `frame_number` 1-based, `url` (the clean link), `final_url`
   (`{instagram: ..., facebook: ...}`: the link with Studio's UTMs for that channel and frame), `text`, `x`, `y` as
   fractions of the frame, and `pixel` = the centre on 1080x1920). A set can have links on several frames, or on none.
   **Always paste `final_url` for the channel you are scheduling, never `url`.** Studio adds the UTMs (utm_source = the
   channel, utm_medium = story, utm_campaign, utm_content = the set's day and frame, e.g. 27dec-f3, utm_source_platform = marketing-studio,
   utm_creative_format = story-link). A tracked link is kept to 200 characters (Instagram's sticker didn't open a 236-character link in a test on 22 Dec 2026; 195 opened): utm_creative_format goes first, then utm_source_platform, then utm_content becomes just the frame; a link still over 200 is a problem to fix. Do not add, change or shorten any yourself.
2. Fill Business Suite's story composer as below, schedule it, verify it.
3. `social_story_mark` (MCP): `{id, channel: "all" (or one channel), status: "bs_scheduled", note, screenshot}` once it is
   verified, or `status: "bs_failed"` with what went wrong in `note`. Only waiting sets can be marked.

Never post a story straight away, never touch other scheduled content, and never use a real account for experiments.

## Composer

- URL: `https://business.facebook.com/latest/story_composer/?business_id=<BID>&asset_id=<PAGE_ID>`
- **Share to** (combobox): choose the Page or the Instagram account. Untick one to post to only the other.
- **A set on both Instagram and Facebook: two separate composer runs**, one with only Instagram ticked (stickers get
  `final_url.instagram`) and one with only Facebook ticked (`final_url.facebook`). The tracked links differ by
  utm_source, and one sticker in the editor would go to both channels. Mark each channel with `social_story_mark`
  (`channel: "instagram"` / `"facebook"`) after its run is verified.

## Upload the frames

- There is no persistent `<input type=file>`. Override `HTMLInputElement.prototype.click` to capture the file input when
  **Add photo/video** is clicked, give it an `aria-label` and attach it to the DOM, then set the files on it with the browser
  tool's file upload. Several files at once work and keep their order: upload the `frames` paths in the order given.
- Alternative that also works: dispatch `dragenter`, `dragover` and `drop` with a `DataTransfer` on the
  "Drag and drop photos or videos here." element.

## The link sticker

- Each frame row has **Edit**, **Add link** and **Remove**.
- **Add link** is Facebook's swipe-up link only (disabled when only Instagram is selected). Do not use it for the Instagram
  link sticker.
- The Instagram link sticker, for **each entry in `story_links`**: open **Edit** on the frame `frame_number` -> **More
  stickers** -> **Link** (the first item). The dialog has **Link** (the URL) and **Custom sticker text** (optional, 25
  characters). Fill them from that entry (Link = `final_url` for this run's channel), then **Apply**, place it (below), and go on to the next frame with a link.
- Each frame takes one link sticker (each frame is its own story). Frames without an entry get no sticker.

## Placement

- The sticker appears in the middle of the editor. Drag it to the target: that entry's `x` across and `y` down the
  frame (`pixel` gives the same point on 1080x1920).
- `x` 0.5 means centred horizontally: keep the sticker exactly in the middle (equal space left and right). A `y` near the
  y is at most 0.82: below that the sticker sits under Instagram's bottom bar (the reply bar for followers, Activity / Highlight / More for the account) and a tap hits the bar, not the link (22 Dec 2026: stickers at 0.88 could not be tapped). Studio's default is 0.75.
- In a 1470x746 viewport the editor image spans x 905 to 1236 and starts at y 135 (about 588 high for 9:16, partly below
  the fold). So the target is roughly x = 905 + x * 331 and y = 135 + y * 588 on screen; scroll if it is below the fold.
- What you see in the editor is what goes live. Don't nudge twice blindly: take a zoomed screenshot and check before you
  move it again.
- After **Apply**, the Instagram preview in the composer matches the editor.

## Schedule

- Turn on **Schedule**. Facebook and Instagram get separate date and time fields, shown in the browser's local time zone
  (not necessarily Studio's posting time zone: convert `planned` to the browser's zone). The default is now + 2 hours.
- Edit the hour with ArrowUp / ArrowDown on the hour segment and type the minutes. Set both channels' fields.
- The allowed window is 20 minutes to 29 days ("A scheduled story needs to be shared between 20 mins and 29 days from when
  you create it."). If the planned time is already too close, report `bs_failed`; don't pick another time yourself.
- Press the blue **Schedule** button. Success shows the toast "Your story has been successfully scheduled for publishing."
- Each frame becomes its own scheduled item.

## Verify, and delete if needed

- **Content** -> **Stories** -> **Scheduled** lists every frame ("Photo · 5 seconds" and the date). Check the count and the
  time before marking `bs_scheduled`. The list only refreshes after a page reload. The Planner calendar shows the same items.
- To delete a wrong one: click the row -> **...** in the Story overview panel -> **Delete story** -> **Delete**. Only delete
  items you created in this run.

## Lessons from the end-to-end test (21 Dec 2026)

- Upload: the browser tool may only read files from the agent's own working folder. Copy the queued frames there
  first (as JPG, which also keeps one upload under 10 MB; 8 PNG frames were 16 MB, as JPG 4.6 MB).
- Moving the link sticker: a normal mouse drag sometimes does nothing (clicking the sticker reopens the link
  dialog). What works every time: dispatch pointerdown/mousedown on `document.elementFromPoint(sticker centre)`,
  then pointermove/mousemove in ~12 steps to the target (on the element under the point and on document), then
  pointerup/mouseup. Target = image left + x * image width, image top + y * image height (in a 1470x802 viewport
  the editor image spans x 905-1236, top 153). Check with a zoom screenshot before Apply.
- Both Facebook and Instagram ticked: one link sticker in the editor goes to both; each frame becomes one scheduled
  item per channel (8 frames = 16 items). That is why sets with links are scheduled in one run per channel (see above).
- Deleting: one "Delete story" per page load. Without a reload the deleted row stays as a ghost ("--" date) and the
  next click can hit it again. Loop: reload, open the first row, "..." in Story overview, Delete story, Delete.
