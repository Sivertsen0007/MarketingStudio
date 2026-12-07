// Marketing Studio - Feedback: report a bug or suggest an idea from anywhere in Studio (header button "Feedback").
// Items stay on this Mac (feedback.py). The builder reads them through the MCP tools feedback_list / feedback_get, builds
// the fix or feature, and sets status + a reply (feedback_update); this dialog shows that back, with a badge for new replies.
(() => {
const STYLE = `
#fbBtn.fbicon{padding:0 10px;gap:0}
#fbBtn.fbicon svg{margin:0}
#fbBtn .n{display:inline-block;min-width:16px;padding:0 4px;margin-left:6px;border-radius:var(--r-pill);background:var(--accent);color:var(--ink-text);font-size:10.5px;font-weight:700;line-height:16px;text-align:center}
.fb-tabs{display:flex;gap:6px;margin:0 0 14px}
.fb-tabs button{height:32px;padding:0 12px;font-size:12.5px;font-weight:600;border-radius:var(--r);background:var(--sunken);color:var(--text2);box-shadow:none}
.fb-tabs button.on{background:var(--accent-bg);color:var(--accent)}
.fb-kind{display:flex;gap:8px;margin:0 0 12px}
.fb-kind label{display:flex;gap:8px;align-items:flex-start;flex:1;padding:10px 12px;border-radius:var(--r);background:var(--sunken);cursor:pointer;font-size:13px;font-weight:600;color:var(--text);margin:0}
.fb-kind label span{display:block;font-weight:500;font-size:12px;color:var(--muted);margin-top:2px}
.fb-kind label:has(input:checked){background:var(--accent-bg);box-shadow:inset 0 0 0 1.5px var(--accent)}
.fb-f{display:flex;flex-direction:column;gap:5px;margin:0 0 12px;font-size:11.5px;font-weight:600;color:var(--muted)}
.fb-f input,.fb-f textarea{width:100%;box-sizing:border-box;font-size:13px}
.fb-f textarea{min-height:120px;resize:vertical;font-family:inherit}
.fb-shots{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.fb-shot{position:relative;width:96px;height:64px;border-radius:var(--r-sm);overflow:hidden;background:var(--sunken)}
.fb-shot img{width:100%;height:100%;object-fit:cover;display:block}
.fb-shot button{position:absolute;top:2px;right:2px;width:20px;height:20px;padding:0;border-radius:50%;font-size:12px;line-height:20px;background:rgba(0,0,0,.6);color:#fff;box-shadow:none}
.fb-ctx{font-size:12px;color:var(--muted);margin:4px 0 0}
.fb-ctx pre{white-space:pre-wrap;font-size:11.5px;background:var(--sunken);border-radius:var(--r-sm);padding:8px 10px;margin:6px 0 0;max-height:160px;overflow:auto}
.fb-item{border-top:1px solid var(--line2);padding:12px 2px}
.fb-item:first-child{border-top:0}
.fb-item .top{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.fb-item .t{font-weight:600;color:var(--text);font-size:13.5px;flex:1;min-width:160px}
.fb-item .meta{font-size:11.5px;color:var(--muted);margin-top:3px}
.fb-item .txt{font-size:12.5px;color:var(--text2);margin-top:6px;white-space:pre-wrap}
.fb-item .reply{font-size:12.5px;margin-top:8px;padding:8px 10px;border-radius:var(--r-sm);background:var(--accent-bg);color:var(--text)}
.fb-item .reply b{color:var(--accent)}
.fb-item .acts{display:flex;gap:10px;margin-top:6px}
.fb-item .acts button{font-size:12px}
.fb-item.unread{box-shadow:inset 3px 0 0 var(--accent);padding-left:10px}
.fb-chip{display:inline-flex;align-items:center;height:20px;font-size:11px;font-weight:600;padding:0 7px;border-radius:var(--r-sm);background:var(--sunken);color:var(--text2);white-space:nowrap}
.fb-chip.bug{background:var(--bad-bg);color:var(--bad-text)}
.fb-chip.idea{background:var(--accent-bg);color:var(--accent)}
.fb-chip.planned,.fb-chip.in_progress{background:var(--warn-bg);color:var(--warn)}
.fb-chip.done{background:var(--ok-bg);color:var(--ok-text)}
.fb-empty{padding:24px 8px;text-align:center;color:var(--muted);font-size:13px}
.fb-filter{display:flex;gap:6px;flex-wrap:wrap;margin:0 0 8px}
.fb-filter button{height:26px;padding:0 10px;font-size:11.5px;font-weight:600;border-radius:var(--r-pill);background:var(--sunken);color:var(--text2);box-shadow:none}
.fb-filter button.on{background:var(--text);color:var(--panel)}
`;
if (!document.getElementById("fb-css")){ const st = document.createElement("style"); st.id = "fb-css"; st.textContent = STYLE; document.head.appendChild(st) }

const h = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const when = v => window.studioFmt && v ? studioFmt.dateTime(String(v).slice(0, 16)) : String(v || "").replace("T", " ").slice(0, 16);
const STATUS = {new: "New", planned: "Planned", in_progress: "In progress", done: "Done", wont_do: "Won't do"};
const F = {tab: "new", kind: "bug", shots: [], filter: "open", v: null, draft: {title: "", text: ""}};

// ---- recent problems in the app, sent along with a bug report so the builder can see what went wrong ----
const ERR = [];
const note = (kind, msg) => { ERR.push(`${new Date().toISOString().slice(11, 19)} ${kind}: ${String(msg).slice(0, 300)}`); if (ERR.length > 15) ERR.shift() };
window.addEventListener("error", e => note("error", (e.message || "") + (e.filename ? ` (${e.filename.split("/").pop()}:${e.lineno})` : "")));
window.addEventListener("unhandledrejection", e => note("unhandled", e.reason && e.reason.message || e.reason));
if (typeof window.api === "function" && !window.api._fb){
  const orig = window.api;
  window.api = async function(path, body){
    try { return await orig(path, body) }
    catch(e){ if (!String(path).startsWith("/api/feedback")) note("api " + String(path).split("?")[0], e && e.message || e); throw e }
  };
  window.api._fb = true;
}

function where(){
  const ov = document.body.classList.contains("ov");
  const area = ov ? "overview" : (window.S && S.area) || "ads";
  const acct = window.S && S.acct ? (typeof acctName === "function" ? acctName(S.acct) : S.acct) : "";
  const tab = area === "ads" && window.S ? S.kind : ((document.querySelector("#areaPage .on[data-tab], #areaPage button.on") || {}).textContent || "").trim().slice(0, 40);
  return {area, acct, tab};
}
function context(){
  const w = where();
  return {area: w.area, tab: w.tab, account: w.acct, window: `${innerWidth}x${innerHeight}`, recent_errors: ERR.slice(-10)};
}

// ---- badge: replies from the builder the user has not seen yet ----
const seenKey = "adsstudio.fbSeen";
const seen = () => { try { return JSON.parse(localStorage.getItem(seenKey) || "{}") } catch(e) { return {} } };
const builderUpdate = it => { const l = (it.log || []).filter(x => x.by !== "you"); return l.length ? l[l.length - 1].at : "" };
const isUnread = (it, s) => { const u = builderUpdate(it); return !!u && u !== s[it.id] };
function markSeen(items){ const s = seen(); for (const it of items){ const u = builderUpdate(it); if (u) s[it.id] = u } try { localStorage.setItem(seenKey, JSON.stringify(s)) } catch(e) {} }
function badge(){
  const b = document.querySelector("#fbBtn .n"); if (!b || !F.v) return;
  const s = seen(), n = F.v.items.filter(it => isUnread(it, s)).length;
  b.textContent = n; b.style.display = n ? "" : "none";
  document.getElementById("fbBtn").title = n ? `Feedback: ${n} item${n > 1 ? "s have" : " has"} a new reply from Claude` : "Feedback: report a bug or suggest an idea";
}
async function load(){ try { F.v = await api("/api/feedback") } catch(e) { F.v = F.v || {items: [], counts: {}} } badge(); return F.v }

// ---- the dialog ----
function tabs(){
  const open = F.v ? F.v.items.filter(x => ["new", "planned", "in_progress"].includes(x.status)).length : 0;
  return `<div class="fb-tabs"><button data-fbtab="new" class="${F.tab === "new" ? "on" : ""}">New</button>
    <button data-fbtab="list" class="${F.tab === "list" ? "on" : ""}">Your feedback${F.v && F.v.items.length ? ` (${open} open)` : ""}</button></div>`;
}
function formHTML(){
  const w = where();
  return `${tabs()}
  <div class="fb-kind">
    <label><input type="radio" name="fbk" value="bug" ${F.kind === "bug" ? "checked" : ""}><div>Bug<span>Something is broken or wrong</span></div></label>
    <label><input type="radio" name="fbk" value="idea" ${F.kind === "idea" ? "checked" : ""}><div>Idea<span>Something Studio should do, or do better</span></div></label>
  </div>
  <label class="fb-f">Title<input id="fbTitle" maxlength="160" placeholder="${F.kind === "bug" ? "e.g. Push live hangs on Meta carousels" : "e.g. Show ROAS per destination in Overview"}" value="${h(F.draft.title)}"></label>
  <label class="fb-f">${F.kind === "bug" ? "What happened, and what did you expect?" : "What should it do, and why?"}<textarea id="fbText" maxlength="8000" placeholder="${F.kind === "bug" ? "Steps: I opened ..., pressed ..., then ...&#10;Expected: ...&#10;Got: ..." : "The problem today, and what would make it better"}">${h(F.draft.text)}</textarea></label>
  <div class="fb-f">Screenshots (paste with Cmd-V, or add a file)
    <div class="fb-shots" id="fbShots">${F.shots.map((s, i) => `<div class="fb-shot"><img src="${s}" alt=""><button data-fbrm="${i}" title="Remove">x</button></div>`).join("")}
      ${F.shots.length < 4 ? `<button class="link" id="fbAdd" type="button">Add screenshot</button><input type="file" id="fbFile" accept="image/png,image/jpeg" multiple hidden>` : ""}</div></div>
  <details class="fb-ctx"><summary>Sent with it: Studio version, where you are (${h(w.area)}${w.tab ? " / " + h(w.tab) : ""}${w.acct ? ", " + h(w.acct) : ""}) and recent errors in the app (${ERR.length})</summary>
    <pre>${h(JSON.stringify(context(), null, 1))}</pre></details>
  <p class="hint" style="margin:10px 0 0">It stays on this Mac. Claude reads it when you ask it to work on Studio feedback, and answers here.</p>`;
}
function listHTML(){
  const s = seen(), all = F.v ? F.v.items : [];
  const items = all.filter(x => F.filter === "all" || (F.filter === "open" ? ["new", "planned", "in_progress"].includes(x.status) : x.status === F.filter || (F.filter === "closed" && ["done", "wont_do"].includes(x.status))));
  const flt = [["open", "Open"], ["done", "Done"], ["closed", "Closed"], ["all", "All"]];
  return `${tabs()}<div class="fb-filter">${flt.map(([k, l]) => `<button data-fbf="${k}" class="${F.filter === k ? "on" : ""}">${l}</button>`).join("")}</div>
  ${items.length ? items.map(it => `<div class="fb-item ${isUnread(it, s) ? "unread" : ""}">
    <div class="top"><span class="fb-chip ${h(it.kind)}">${it.kind === "bug" ? "Bug" : "Idea"}</span><span class="t">${h(it.title)}</span>
      <span class="fb-chip ${h(it.status)}">${h(STATUS[it.status] || it.status)}${it.status === "done" && it.done_in ? " in v" + h(it.done_in) : ""}</span></div>
    <div class="meta">${h(when(it.created))} · v${h(it.version || "?")}${it.area ? " · " + h(it.area) : ""}${(it.files || []).length ? ` · ${it.files.length} screenshot${it.files.length > 1 ? "s" : ""}` : ""}</div>
    ${it.text ? `<div class="txt">${h(it.text)}</div>` : ""}
    ${(it.files || []).length ? `<div class="fb-shots" style="margin-top:8px">${it.files.map(f => `<a class="fb-shot" href="/api/feedback/file?name=${encodeURIComponent(f)}" target="_blank"><img src="/api/feedback/file?name=${encodeURIComponent(f)}" alt=""></a>`).join("")}</div>` : ""}
    ${it.reply ? `<div class="reply"><b>Claude:</b> ${h(it.reply)}</div>` : ""}
    <div class="acts">${["done", "wont_do"].includes(it.status) ? `<button class="link" data-fbre="${h(it.id)}">Reopen</button>` : `<button class="link" data-fbwd="${h(it.id)}">Withdraw</button>`}
      <button class="link danger" data-fbdel="${h(it.id)}">Delete</button></div>
  </div>`).join("") : `<div class="fb-empty">${all.length ? "Nothing here with this filter." : "No feedback yet. Report a bug or suggest an idea under New."}</div>`}`;
}
function render(){
  const b = document.getElementById("dlgB");
  b.innerHTML = F.tab === "new" ? formHTML() : listHTML();
  const foot = document.getElementById("dlgF"); foot.innerHTML = "";
  if (F.tab === "new"){ const s = document.createElement("button"); s.className = "primary"; s.textContent = F.kind === "bug" ? "Send bug report" : "Send idea"; s.onclick = submit; foot.appendChild(s) }
  else markSeen(F.v ? F.v.items : []), badge();
  wire(b);
}
function keepDraft(){ const t = document.getElementById("fbTitle"), x = document.getElementById("fbText"); if (t) F.draft.title = t.value; if (x) F.draft.text = x.value }
function addFiles(files){
  for (const f of files){
    if (F.shots.length >= 4) break;
    if (!/^image\/(png|jpeg)$/.test(f.type)){ toast("Screenshots must be PNG or JPEG"); continue }
    if (f.size > 6 * 1024 * 1024){ toast("A screenshot can be at most 6 MB"); continue }
    const r = new FileReader(); r.onload = () => { keepDraft(); F.shots.push(r.result); render() }; r.readAsDataURL(f);
  }
}
function wire(b){
  b.querySelectorAll("[data-fbtab]").forEach(x => x.onclick = () => { keepDraft(); F.tab = x.dataset.fbtab; render() });
  b.querySelectorAll("input[name=fbk]").forEach(x => x.onchange = () => { keepDraft(); F.kind = x.value; render() });
  b.querySelectorAll("[data-fbrm]").forEach(x => x.onclick = () => { keepDraft(); F.shots.splice(+x.dataset.fbrm, 1); render() });
  b.querySelectorAll("[data-fbf]").forEach(x => x.onclick = () => { F.filter = x.dataset.fbf; render() });
  const add = document.getElementById("fbAdd"), file = document.getElementById("fbFile");
  if (add && file){ add.onclick = () => file.click(); file.onchange = () => addFiles([...file.files]) }
  const act = async (path, body, msg) => { try { await api(path, body); await load(); toast(msg); render() } catch(e) { toast(e.message) } };
  b.querySelectorAll("[data-fbwd]").forEach(x => x.onclick = () => act("/api/feedback/edit", {id: x.dataset.fbwd, status: "wont_do"}, "Withdrawn"));
  b.querySelectorAll("[data-fbre]").forEach(x => x.onclick = () => act("/api/feedback/edit", {id: x.dataset.fbre, status: "new"}, "Reopened"));
  b.querySelectorAll("[data-fbdel]").forEach(x => x.onclick = () => {
    if (x.dataset.sure){ act("/api/feedback/delete", {id: x.dataset.fbdel}, "Deleted") } else { x.dataset.sure = "1"; x.textContent = "Delete for good?" }
  });
}
async function submit(){
  keepDraft();
  if (!F.draft.title.trim()){ toast("Write a short title"); document.getElementById("fbTitle").focus(); return }
  const w = where(), btn = document.querySelector("#dlgF button"); btn.disabled = true; btn.textContent = "Sending ...";
  try {
    await api("/api/feedback/add", {kind: F.kind, title: F.draft.title, text: F.draft.text, screenshots: F.shots, area: w.area, account: w.acct, context: context()});
    F.draft = {title: "", text: ""}; F.shots = []; F.tab = "list"; F.filter = "open";
    await load(); render(); toast(F.kind === "bug" ? "Bug report saved. Thank you" : "Idea saved. Thank you");
  } catch(e) { btn.disabled = false; btn.textContent = "Try again"; toast(e.message) }
}
async function open(tab){
  await load();
  F.tab = tab || (F.v.items.some(it => isUnread(it, seen())) ? "list" : "new");
  showDialog("Feedback", "", []); render();
}
window.openFeedback = open;

// paste a screenshot straight into the form
document.addEventListener("paste", e => {
  const d = document.getElementById("dlg");
  if (!d || !d.open || !document.getElementById("fbShots")) return;
  const imgs = [...(e.clipboardData || {}).items || []].filter(i => i.kind === "file" && /^image\/(png|jpeg)$/.test(i.type)).map(i => i.getAsFile());
  if (imgs.length){ e.preventDefault(); addFiles(imgs) }
});

// header button, next to Setup
function mount(){
  if (document.getElementById("fbBtn")) return;
  const ref = document.getElementById("setupBtn"); if (!ref) return;
  ref.insertAdjacentHTML("beforebegin", `<button id="fbBtn" class="tb fbicon" title="Feedback: report a bug or suggest an idea" aria-label="Feedback"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 2H4a2 2 0 0 0-2 2v18l4-4h14a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2zm-7 12h-2v-2h2v2zm0-4h-2V6h2v4z"/></svg><span class="n" style="display:none"></span></button>`);
  document.getElementById("fbBtn").onclick = () => open();
  load();
  setInterval(() => { if (!document.hidden) load() }, 60000);  // local file only: picks up Claude's replies
}
mount();
})();
