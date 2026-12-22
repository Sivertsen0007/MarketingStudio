// SoMe area of Marketing Studio: calendar, post editor with checks and phone previews, published posts with insights.
// Post now / Schedule / Cancel / Delete run only from these buttons (they send pressed:"user"); Claude has no tool for them.
// Story sets (post type Story) never go through the API: Send to Business Suite (also pressed:"user") marks them waiting for
// a browser agent that schedules them in Meta Business Suite (docs/business-suite-stories.md).
(() => {
const A = "/api/area/social/";
const PROG = "/api/progress?key=social";
const CH = {facebook: "Facebook", instagram: "Instagram", linkedin: "LinkedIn"};
const CHS = Object.keys(CH);
const SO = {view: localGet("so.view") || "calendar", mode: localGet("so.mode") || "month", anchor: new Date(), post: null, state: null,
            cal: null, pub: null, cols: localGet("so.cols") || "data", tab: "all", pubDays: "30", pubCh: "", fch: "", fst: "",
            anaDays: "30", heatCh: "instagram", lib: null, tags: null, csv: null};

const CSS = `
.so-root{display:flex;flex-direction:column;height:100%;min-height:0;background:var(--bg)}
.so-root{--so-fb:var(--ch-fb);--so-ig:var(--ch-ig);--so-li:var(--ch-li)}
.so-root button.danger{color:var(--bad-text)}
.so-head{display:flex;align-items:flex-end;gap:12px;padding:22px 28px 14px;flex-wrap:wrap}
.so-head .ttl{flex:1;min-width:240px}
.so-head h1{margin:0;font-size:24px;font-weight:600;letter-spacing:-.3px;line-height:1.2;color:var(--text)}
.so-head p{margin:4px 0 0;font-size:13.5px;font-weight:500;color:var(--muted)}
.so-head .acts{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.so-head .chip.ok{display:inline-flex;align-items:center;gap:6px;height:28px;padding:0 10px;border-radius:var(--r-pill);background:var(--ok-bg);color:var(--ok-text);font-size:12px;font-weight:600}
.so-head .chip.ok::before{content:"";width:6px;height:6px;border-radius:50%;background:var(--ok)}
.so-root .toolbar.so-bar{background:transparent;border:0;box-shadow:none;padding:0 28px 14px;gap:10px}
.so-body{display:flex;flex:1;min-height:0;gap:12px;padding:0 28px 20px}
.so-main{flex:1;min-width:0;overflow:auto;display:flex;flex-direction:column;background:var(--panel);border-radius:var(--r-lg);box-shadow:var(--sh-card)}
.so-side{width:440px;max-width:48vw;overflow:auto;background:var(--panel);border-radius:var(--r-lg);box-shadow:var(--sh-card);display:none}
.so-side.on{display:block}
.so-seg{display:inline-flex;gap:2px;padding:3px;border-radius:var(--r-md);background:var(--sunken)}
.so-seg button{height:32px;padding:0 13px;border:0;border-radius:var(--r-sm);background:transparent;box-shadow:none;color:var(--muted);font-size:13px;font-weight:600}
.so-seg button:hover{background:transparent;color:var(--text)}
.so-seg button.on{background:var(--panel);color:var(--text);box-shadow:var(--sh-1)}
.so-nav{width:34px;height:34px;padding:0;font-size:16px;line-height:1}
.so-title{font-weight:600;font-size:15px;color:var(--text);min-width:150px;text-align:center}
.so-test{display:inline-flex;align-items:center;height:28px;background:var(--warn-bg);color:var(--warn);border-radius:var(--r-pill);padding:0 10px;font-size:12px;font-weight:600}
.so-month{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));grid-template-rows:38px;grid-auto-rows:minmax(118px,auto);align-content:start;flex:1 0 auto}
.so-dow{display:flex;align-items:center;padding:0 12px;font-size:11.5px;font-weight:600;color:var(--muted);background:var(--head);border-bottom:1px solid var(--line2)}
.so-dow.today{color:var(--accent)}
.so-day{border-right:1px solid var(--line2);border-bottom:1px solid var(--line2);padding:6px 6px 4px;min-height:104px;overflow:hidden;transition:background var(--t) var(--ease)}
.so-day:nth-child(7n){border-right:0}
.so-day:hover,.so-slot:hover{background:var(--hover)}
.so-day.out{background:var(--head)}
.so-day.out .so-dn{color:var(--muted)}
.so-day.today .so-dn{background:var(--accent);color:var(--ink-text);border-radius:var(--r-pill);padding:0 7px;min-width:22px}
.so-day.over,.so-slot.over{outline:2px dashed var(--accent);outline-offset:-3px;background:var(--accent-bg)}
.so-dn{font-size:12px;font-weight:600;color:var(--text2);display:inline-flex;align-items:center;justify-content:center;height:22px;margin:0 0 4px 2px;font-variant-numeric:tabular-nums}
.so-ev{--c:var(--so-fb);display:block;width:100%;height:32px;text-align:left;font-size:11.5px;font-weight:600;line-height:32px;padding:0 7px 0 18px;margin:0 0 3px;border:0;border-radius:var(--r-sm);position:relative;
  background:color-mix(in srgb,var(--c) 9%,var(--panel));box-shadow:none;color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;transition:background var(--t) var(--ease)}
.so-ev::before{content:"";position:absolute;left:7px;top:calc(50% - 3px);width:6px;height:6px;border-radius:50%;background:var(--c)}
.so-ev:hover{background:color-mix(in srgb,var(--c) 18%,var(--panel))}
.so-ev.facebook{--c:var(--so-fb)}.so-ev.instagram{--c:var(--so-ig)}.so-ev.linkedin{--c:var(--so-li)}
.so-ev.moved{background:var(--draft-bg);box-shadow:inset 0 0 0 1px var(--draft)}
.so-ev[draggable=true]{cursor:grab}
.so-ev .t{color:var(--muted);font-weight:500;margin-right:5px;font-variant-numeric:tabular-nums}
.so-ev .so-st{height:16px;font-size:10px;vertical-align:1px}
:is(.so-day,.so-slot) .so-ev .so-st{position:absolute;right:7px;top:calc(50% - 3.5px);width:7px;height:7px;padding:0;margin:0;border-radius:50%;font-size:0;background:var(--faint)}
:is(.so-day,.so-slot) .so-ev{padding-right:20px}
:is(.so-day,.so-slot) .so-ev .so-st.scheduled{background:var(--accent)}:is(.so-day,.so-slot) .so-ev .so-st.published{background:var(--ok)}:is(.so-day,.so-slot) .so-ev .so-st.failed{background:var(--bad)}:is(.so-day,.so-slot) .so-ev .so-st.draft{background:var(--draft)}
:is(.so-day,.so-slot) .so-ev .so-st.needs_checking,:is(.so-day,.so-slot) .so-ev .so-st.missed,:is(.so-day,.so-slot) .so-ev .so-st.not_scheduled,:is(.so-day,.so-slot) .so-ev .so-st.publishing{background:var(--c4)}
.so-st{display:inline-flex;align-items:center;height:18px;font-size:10.5px;font-weight:600;padding:0 6px;border-radius:var(--r-xs);margin-left:4px;background:var(--sunken);color:var(--text2);white-space:nowrap}
.so-st.scheduled{background:var(--accent-bg);color:var(--accent)}.so-st.published{background:var(--ok-bg);color:var(--ok-text)}.so-st.failed{background:var(--bad-bg);color:var(--bad-text)}.so-st.draft{background:var(--draft-bg);color:var(--draft-text)}
.so-st.needs_checking,.so-st.missed,.so-st.not_scheduled,.so-st.publishing{background:var(--warn-bg);color:var(--warn)}
.so-week{display:grid;grid-template-columns:56px repeat(7,minmax(0,1fr));flex:1 0 auto}
.so-week>.so-dow{position:sticky;top:0;z-index:1;height:38px}
.so-hr{font-size:10.5px;font-weight:500;color:var(--faint);text-align:right;padding:4px 8px;border-right:1px solid var(--line2);font-variant-numeric:tabular-nums}
.so-slot{border-right:1px solid var(--line2);border-bottom:1px dashed var(--line2);min-height:38px;padding:3px;transition:background var(--t) var(--ease)}
.so-legend{display:flex;gap:14px;align-items:center;font-size:12px;font-weight:500;color:var(--muted);padding:12px 18px;border-bottom:1px solid var(--line2);flex-wrap:wrap}
.so-legend>span{display:inline-flex;align-items:center;gap:4px}
.so-dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:4px}
.so-pending{background:var(--draft-bg);color:var(--text);padding:10px 18px;display:flex;gap:10px;align-items:center;flex-wrap:wrap;font-size:13px}
.so-pending b{color:var(--draft-text);font-weight:600}
.so-pending button{height:30px;padding:0 12px;font-size:12.5px}
.so-unpl{display:flex;gap:6px;align-items:center;flex-wrap:wrap;padding:12px 18px;border-top:1px solid var(--line2);font-size:13px}
.so-unpl b{font-weight:600;color:var(--text2)}
.so-unpl .so-ev{display:inline-block;width:auto;max-width:260px;margin:0}
.so-more{display:block;width:100%;height:32px;padding:0 7px;margin:0;border:0;border-radius:var(--r-sm);background:transparent;box-shadow:none;text-align:left;font-size:11.5px;font-weight:600;color:var(--accent)}
.so-more:hover{background:var(--accent-bg)}
.so-main>.empty button{margin-top:10px}
.so-ed{padding:18px 20px 90px}
.so-edh{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px}
.so-ed h3{margin:0;font-weight:600;font-size:18px;color:var(--text);display:flex;align-items:center;gap:8px}
.so-row{margin-bottom:14px}.so-row>label{display:block;font-size:12px;font-weight:600;color:var(--muted);margin-bottom:6px}
.so-row>label.inl{display:flex;gap:8px;align-items:center;color:var(--text);font-size:13px;font-weight:500}
.so-row input[type=text],.so-row input[type=datetime-local],.so-row select{width:100%}
.so-ticks{display:flex;gap:14px;flex-wrap:wrap}.so-ticks label{display:flex;gap:6px;align-items:center;font-weight:500}
.so-cnt{font-size:11.5px;font-weight:500;color:var(--muted);text-align:right;margin-top:4px}.so-cnt.over{color:var(--bad-text)}
.so-tabs{display:inline-flex;gap:2px;margin-bottom:6px;padding:3px;border-radius:var(--r-md);background:var(--sunken)}
.so-tabs button{height:32px;padding:0 12px;font-size:12px;border-radius:var(--r-sm);background:transparent;box-shadow:none;color:var(--muted)}
.so-tabs button:hover{background:transparent;color:var(--text)}
.so-tabs button.on{background:var(--panel);color:var(--text);box-shadow:var(--sh-1)}
.so-media{display:flex;gap:8px;flex-wrap:wrap}.so-mi{position:relative;width:80px;height:80px;border-radius:var(--r-md);overflow:hidden;background:var(--sunken);font-size:11px;color:var(--muted);display:flex;align-items:center;justify-content:center;text-align:center;box-shadow:var(--sh-1)}
.so-mi img{width:100%;height:100%;object-fit:cover}.so-mi .x{position:absolute;top:3px;right:3px;padding:0 6px;font-size:11px;line-height:18px;height:18px}
.so-mi .l{position:absolute;bottom:3px;left:3px;padding:0 6px;font-size:11px;line-height:18px;height:18px}
.so-prob,.so-warn,.so-okk{font-size:12.5px;font-weight:500;border-radius:var(--r-sm);padding:7px 10px;margin:4px 0;color:var(--text2)}
.so-prob{background:var(--bad-bg)} .so-prob b{color:var(--bad-text)}
.so-warn{background:var(--warn-bg)} .so-warn b{color:var(--warn)}
.so-okk{background:var(--ok-bg)} .so-okk b{color:var(--ok-text)}
.so-main>.so-prob,.so-main>.so-warn{margin:12px 18px}
.so-consent{background:var(--warn-bg);color:var(--text2);border-radius:var(--r);padding:8px 10px;font-size:12.5px;margin-top:6px}
.so-acts{position:sticky;bottom:0;background:var(--panel);border-top:1px solid var(--line2);padding:12px 20px;display:flex;gap:8px;flex-wrap:wrap;box-shadow:var(--sh-up)}
.so-acts .hint{margin:0;font-size:12px}
.so-phones{display:flex;gap:14px;overflow-x:auto;padding:4px 2px 10px}
.so-phone{flex:none;width:236px;border:7px solid var(--ink);border-radius:26px;background:var(--panel);color:var(--text);font-size:12px;overflow:hidden;box-shadow:var(--sh-pop)}
.so-phone .bar{height:14px;background:var(--ink)}
.so-phone .hd{display:flex;align-items:center;gap:7px;padding:8px 10px;font-weight:600}.so-phone .av{width:24px;height:24px;border-radius:50%;background:linear-gradient(135deg,var(--accent),var(--violet))}
.so-phone .md{background:var(--sunken);aspect-ratio:1/1;display:flex;align-items:center;justify-content:center;color:var(--muted);overflow:hidden;position:relative}
.so-phone .md img{width:100%;height:100%;object-fit:cover}.so-phone.instagram .md{aspect-ratio:4/5}
.so-phone .md .n{position:absolute;top:6px;right:6px;background:var(--overlay);color:var(--ink-text);border-radius:var(--r-pill);padding:0 7px;font-size:10px}
.so-phone .cp{padding:8px 10px;white-space:pre-wrap;word-break:break-word;max-height:150px;overflow:hidden;color:var(--text2)}
.so-phone .cp.sub{color:var(--muted)}
.so-phone .lk{margin:0 10px 10px;border:1px solid var(--line);border-radius:var(--r-sm);padding:6px 8px;color:var(--muted);font-size:11px;word-break:break-all}
.so-phone .ch{padding:4px 10px;background:var(--head);color:var(--muted);font-size:10.5px;font-weight:600}
.so-res a{color:var(--accent);font-weight:600}
.so-grid{width:100%}
.so-grid th{height:40px;background:var(--head);color:var(--muted);font-size:11.5px;font-weight:600;border-right:0;border-bottom:1px solid var(--line2);cursor:default}
.so-grid td{height:46px;border-right:0;color:var(--text2)}
.so-grid th:first-child,.so-grid td:first-child{padding-left:18px}
.so-grid tbody tr:first-child td{background:var(--head)}
.so-grid td.txt{max-width:340px;color:var(--text)}
.so-grid td button{height:28px;padding:0 10px;font-size:12px}
.so-grid img{width:34px;height:34px;object-fit:cover;border-radius:var(--r-sm);vertical-align:middle}
.so-chan{font-weight:600}.so-chan.facebook{color:var(--so-fb)}.so-chan.instagram{color:var(--ch-ig-text)}.so-chan.linkedin{color:var(--ch-li-text)}
.so-quick{display:flex;gap:4px;flex-wrap:wrap;margin-top:6px}.so-quick button{height:26px;font-size:12px;padding:0 9px;border-radius:var(--r-pill)}
.so-libbar{display:flex;gap:6px;flex-wrap:wrap}.so-libbar select{flex:1;min-width:120px}
.so-tagsug{margin-top:6px;display:flex;gap:4px;flex-wrap:wrap;align-items:center}
.so-tagsug .chip{border:0;cursor:pointer;font-weight:600;font-size:11.5px;height:24px;padding:0 9px;border-radius:var(--r-pill);background:var(--accent-bg);color:var(--accent)}
.so-day,.so-slot{cursor:cell}
.so-dayv{grid-template-columns:56px minmax(0,1fr)}
.so-list{padding:8px 18px 14px}.so-lday{margin-bottom:12px}
.so-ldh{font-weight:600;font-size:13.5px;color:var(--text);padding:10px 0 8px;border-bottom:1px solid var(--line2);margin-bottom:6px;display:flex;gap:10px;align-items:center}
.so-lrow{display:flex;gap:10px;align-items:center;padding:3px 0}.so-lrow .so-ev{width:auto;max-width:640px;margin:0}
.so-feed{display:grid;grid-template-columns:repeat(3,minmax(0,170px));gap:4px;padding:16px 18px;justify-content:start}
.so-ft{aspect-ratio:3/4;background:linear-gradient(160deg,var(--accent-bg),var(--violet-bg));position:relative;overflow:hidden;cursor:pointer;display:flex;align-items:center;justify-content:center;font-size:12px;font-weight:600;color:var(--muted);border-radius:var(--r-xs);transition:filter var(--t) var(--ease)}
.so-ft:hover{filter:brightness(.96)}
.so-ft img{width:100%;height:100%;object-fit:cover}.so-ft.plan{outline:2px dashed var(--accent);outline-offset:-2px}
.so-fl{position:absolute;left:4px;bottom:4px;right:4px;background:var(--overlay);color:var(--ink-text);font-size:10.5px;padding:3px 6px;border-radius:var(--r-sm);display:flex;align-items:center;gap:4px;flex-wrap:wrap}
.so-ana{padding:18px 20px}
.so-main:has(> .so-ana:not(.so-lib)){background:transparent;box-shadow:none;border-radius:0}
.so-main>.so-ana:not(.so-lib){padding:0 0 8px}
.so-ana .tile .hint{font-size:12px;color:var(--muted)}
.so-anabar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:14px}
.so-anabar .hint,.so-ana .hint{margin:0 0 8px;font-size:12px;font-weight:500}
.so-anabar .hint{margin:0}
.so-ana .tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-bottom:8px}
.so-ana .tile{border:0;border-radius:var(--r-lg);padding:16px 18px;background:var(--panel);box-shadow:var(--sh-card)}
.so-ana .tile .k{font-size:13px;font-weight:500;color:var(--text2)} .so-ana .tile .v{font-size:28px;font-weight:600;letter-spacing:-.5px;margin:6px 0 4px;color:var(--text)}
.so-h{font-weight:600;font-size:16px;color:var(--text);margin:22px 0 8px;display:flex;gap:10px;align-items:center}
.so-h select{font-size:13px;font-weight:600}
.so-tw{overflow:auto;border-radius:var(--r-lg);box-shadow:var(--sh-card);background:var(--panel)}
.so-tw table{width:100%}
.so-tw th{height:38px;background:var(--head);color:var(--muted);font-size:11.5px;font-weight:600;border-right:0;border-bottom:1px solid var(--line2);cursor:default}
.so-tw td{height:40px;border-right:0;color:var(--text2)}
.so-tw th:first-child,.so-tw td:first-child{padding-left:16px}
.so-tw tbody tr:last-child td{border-bottom:0}
.so-heat{display:grid;grid-template-columns:40px repeat(24,minmax(14px,1fr));gap:3px;max-width:920px;padding:14px 16px;border-radius:var(--r-lg);background:var(--panel);box-shadow:var(--sh-card)}
.so-heat .hh,.so-heat .hd{font-size:10.5px;font-weight:500;color:var(--faint);align-self:center}
.so-heat .hc{height:20px;border-radius:var(--r-xs);background:color-mix(in srgb,var(--accent) calc(var(--a) * 100%),var(--sunken));transition:transform var(--t) var(--ease)}
.so-heat .hc:hover{transform:scale(1.15)}
.so-heat .hc.top{box-shadow:0 0 0 2px var(--panel),0 0 0 3.5px var(--ink)}
.so-lib .so-lrow{padding:8px 0;border-bottom:1px solid var(--line2)}
.so-lib textarea{margin:8px 0 0}
.so-lib details summary{cursor:pointer;color:var(--accent);font-weight:600}
.so-alposts{max-height:200px;overflow:auto;border:1px solid var(--line);border-radius:var(--r);padding:6px 10px;margin:8px 0}
.so-st.bs_pending,.so-st.bs_failed{background:var(--warn-bg);color:var(--warn)}.so-st.bs_failed{background:var(--bad-bg);color:var(--bad-text)}.so-st.bs_scheduled{background:var(--accent-bg);color:var(--accent)}
:is(.so-day,.so-slot) .so-ev .so-st.bs_pending{background:var(--c4)}:is(.so-day,.so-slot) .so-ev .so-st.bs_scheduled{background:var(--accent)}:is(.so-day,.so-slot) .so-ev .so-st.bs_failed{background:var(--bad)}
.so-ev .so-sty{font-size:10px;font-weight:700;color:var(--muted);margin-right:4px;letter-spacing:.3px}
.so-mi .n{position:absolute;top:3px;left:3px;background:var(--overlay);color:var(--ink-text);border-radius:var(--r-pill);padding:0 6px;font-size:10.5px;line-height:18px}
.so-mi .r{position:absolute;bottom:3px;right:3px;padding:0 6px;font-size:11px;line-height:18px;height:18px}
.so-mi.lk{box-shadow:0 0 0 2px var(--accent)}
.so-mi video{width:100%;height:100%;object-fit:cover}
.so-story{display:flex;gap:16px;align-items:flex-start;flex-wrap:wrap}
.so-sfi{flex:1;min-width:160px;font-size:12.5px;color:var(--text2)}
.so-sfi p{margin:0 0 6px}
.so-ph{--w:270px;flex:none;width:var(--w);outline:none}
.so-ph.big{--w:300px}
.so-ph:focus-visible .so-phs{box-shadow:0 0 0 3px var(--accent-soft),var(--sh-pop)}
.so-phs{position:relative;width:100%;aspect-ratio:9/16;border-radius:var(--r-xl);overflow:hidden;background:var(--ink);box-shadow:var(--sh-pop);touch-action:none;user-select:none;cursor:pointer}
.so-phs>img,.so-phs>video{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;pointer-events:none}
.so-phs .none{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;text-align:center;padding:20px;color:var(--on-accent);font-size:12.5px;font-weight:600}
.so-phs::before{content:"";position:absolute;left:0;right:0;top:0;height:22%;background:linear-gradient(var(--overlay),transparent);pointer-events:none;z-index:1}
.so-phs .bars{position:absolute;left:8px;right:8px;top:8px;display:flex;gap:3px;z-index:2}
.so-phs .bars span{flex:1;height:2.5px;border-radius:var(--r-pill);background:var(--glass);overflow:hidden}
.so-phs .bars i{display:block;height:100%;width:0;background:var(--on-accent)}
.so-phs .bars .done i,.so-phs .bars .cur i{width:100%}
.so-phs .bars .cur.run i{width:0;animation:soFill var(--dur,5s) linear forwards}
@keyframes soFill{to{width:100%}}
.so-phs .acct{position:absolute;left:9px;right:9px;top:17px;display:flex;align-items:center;gap:5px;color:var(--on-accent);font-size:10.5px;font-weight:600;z-index:2;pointer-events:none;opacity:.92;text-shadow:0 1px 2px var(--overlay)}
.so-phs .acct .av{width:18px;height:18px;border-radius:50%;background:linear-gradient(135deg,var(--ch-ig),var(--violet))}
.so-phs .acct .tm{font-weight:500;opacity:.8}
.so-ph.mini .acct{top:14px;font-size:9.5px}.so-ph.mini .acct .av{width:14px;height:14px}.so-ph.mini .acct .tm{display:none}
.so-ph.mini .bars{top:6px;left:6px;right:6px}.so-ph.mini .ldots{top:10px;left:6px;right:6px}
.so-phs .band{position:absolute;left:0;right:0;display:flex;align-items:center;justify-content:center;background:color-mix(in srgb,var(--bad) 30%,transparent);color:var(--on-accent);font-size:10px;font-weight:700;letter-spacing:.3px;pointer-events:none;opacity:0;transition:opacity var(--t) var(--ease);z-index:2}
.so-phs .band.top{top:0;height:8%}.so-phs .band.bot{bottom:0;height:18%}
.so-ph.dragging .band{opacity:1}
.so-phs .guide{position:absolute;background:var(--on-accent);opacity:0;pointer-events:none;z-index:2;box-shadow:0 0 0 .5px var(--accent)}
.so-phs .guide.v{left:50%;top:0;bottom:0;width:1px}.so-phs .guide.h{top:50%;left:0;right:0;height:1px}
.so-phs .guide.on{opacity:.9}
.so-phf{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:6px;font-size:12px;font-weight:500;color:var(--muted)}
.so-phf button{height:26px;padding:0 9px;font-size:12px}
.so-phs .stk{position:absolute;transform:translate(-50%,-50%);display:inline-flex;align-items:center;gap:6px;max-width:86%;height:34px;padding:0 13px 0 10px;border-radius:var(--r-md);background:var(--on-accent);color:var(--ink);font-size:13px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;box-shadow:var(--sh-pop);z-index:3;cursor:default}
.so-phs .stk svg{flex:none;width:15px;height:15px;fill:none;stroke:var(--accent);stroke-width:2.4;stroke-linecap:round}
.so-phs .stk span{overflow:hidden;text-overflow:ellipsis}
.so-phs .stk.edit{cursor:grab}.so-ph.dragging .stk{cursor:grabbing}
.so-phs .stk.out{outline:3px solid var(--bad);outline-offset:2px}
.so-phs .nav{position:absolute;top:calc(50% - 16px);width:28px;height:32px;padding:0;border:0;border-radius:var(--r-pill);background:var(--overlay);color:var(--on-accent);box-shadow:none;font-size:17px;line-height:1;z-index:4;opacity:.75}
.so-phs .nav:hover{opacity:1;background:var(--overlay)}.so-phs .nav.prev{left:6px}.so-phs .nav.next{right:6px}.so-phs .nav[disabled]{display:none}
.so-phs .play{position:absolute;right:8px;bottom:8px;height:26px;padding:0 10px;border:0;border-radius:var(--r-pill);background:var(--overlay);color:var(--on-accent);box-shadow:none;font-size:11.5px;font-weight:700;z-index:4}
.so-phs .play:hover{background:var(--overlay)}
.so-phs .fno{position:absolute;left:8px;bottom:8px;height:22px;line-height:22px;padding:0 8px;border-radius:var(--r-pill);background:var(--overlay);color:var(--on-accent);font-size:10.5px;font-weight:600;z-index:4;pointer-events:none}
.so-phs .ldots{position:absolute;left:8px;right:8px;top:13px;display:flex;gap:3px;z-index:2;pointer-events:none}
.so-phs .ldots span{flex:1;display:flex;justify-content:center}
.so-phs .ldots span.on::before{content:"";width:5px;height:5px;border-radius:50%;background:var(--on-accent);box-shadow:0 0 0 1.5px var(--accent)}
.so-lp{margin-top:8px;padding:10px 12px;border-radius:var(--r-md);background:var(--head);display:flex;flex-direction:column;gap:8px;font-size:12.5px;color:var(--text2)}
.so-lp .hd{display:flex;align-items:center;justify-content:space-between;gap:8px}
.so-lp .hd button{height:28px;padding:0 10px;font-size:12px;white-space:nowrap;flex:none}
.so-lp label{display:block;font-size:11.5px;font-weight:600;color:var(--muted)}
.so-lp .row{display:flex;gap:6px;margin-top:3px}.so-lp .row input{flex:1;min-width:0}.so-lp .row button{height:32px;padding:0 10px;font-size:12px;white-space:nowrap}
.so-lp label>input{width:100%;margin-top:3px}
.so-lp .qp{display:flex;gap:4px;flex-wrap:wrap;align-items:center;font-size:11.5px;color:var(--muted)}
.so-lp .qp .chip{border:0;cursor:pointer;font-weight:600;font-size:11px;height:22px;padding:0 8px;border-radius:var(--r-pill);background:var(--accent-bg);color:var(--accent);max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.so-lp .so-cnt{margin-top:-4px}
.so-lp .trk{display:flex;flex-direction:column;gap:4px;font-size:11.5px;color:var(--muted)}.so-lp .trk:empty{display:none}
.so-lp .trk .row1{display:flex;align-items:center;gap:6px;min-width:0}.so-lp .trk .lab{flex:none;font-weight:600}
.so-lp .trk code{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:11px;background:var(--sunken);border-radius:var(--r-xs);padding:2px 6px;color:var(--text2)}
.so-lp .trk button{flex:none;height:24px;padding:0 8px;font-size:11.5px}
.so-lp .trk .note{color:var(--ok-text);font-weight:600}.so-lp .trk .off{color:var(--warn);font-weight:600}
.so-tpbar{display:flex;gap:8px;flex-wrap:wrap}.so-tpbar input[type=search]{flex:1;min-width:180px}
.so-tplist{max-height:min(60vh,520px);overflow:auto;display:flex;flex-direction:column;gap:2px;min-width:min(620px,80vw)}
.so-tp{display:flex;align-items:center;gap:10px;width:100%;height:auto;min-height:56px;padding:6px 8px;border:0;border-radius:var(--r-md);background:transparent;box-shadow:none;text-align:left;font-weight:500}
.so-tp:hover,.so-tp:focus-visible{background:var(--hover)}
.so-tp img,.so-tp .noimg{flex:none;width:44px;height:44px;border-radius:var(--r-sm);object-fit:cover;background:var(--sunken)}
.so-tp .tt{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}.so-tp .tt b{font-size:13px;color:var(--text);font-weight:600}.so-tp .tt span{font-size:12px;color:var(--muted)}
.so-tp .pr{flex:none;font-size:12.5px;color:var(--text2);text-align:right}.so-tp .pr b{color:var(--ok-text)}.so-tp .pr s{color:var(--muted)}
.so-phw{font-size:12px;font-weight:600;color:var(--bad-text);min-height:0;margin-top:6px}.so-phw.soft{color:var(--warn)}
.so-stw{display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:16px;padding:0 16px 16px;align-items:start}
.so-stl{min-width:0;display:flex;flex-direction:column;gap:16px}
.so-dsec{display:flex;flex-direction:column;gap:16px}
.so-dsech{position:sticky;top:var(--sth,0);z-index:4;background:var(--panel);display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:12px 0;border-bottom:1px solid var(--line2)}
.so-dsech .so-sday{font-weight:600;font-size:14px;color:var(--text);padding:0}.so-dsech .tz{font-weight:500;color:var(--muted);font-size:12.5px}
.so-dsech .cnt{font-size:12.5px;color:var(--muted);font-weight:500}
.so-dsech button{height:30px;padding:0 10px;font-size:12.5px;margin-left:auto}
.so-set{display:flex;flex-direction:column;gap:12px}
.so-seth{display:flex;align-items:center;gap:8px 16px;flex-wrap:wrap}
.so-seth .l{display:flex;align-items:center;gap:10px;flex-wrap:nowrap;min-width:min(560px,100%);flex:1}
.so-seth .l>*{flex:none}.so-seth .l>.t{flex:0 1 auto;min-width:120px}
.so-seth .t{font-size:13.5px;font-weight:600;color:var(--text);max-width:300px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.so-seth .w{font-size:12.5px;font-weight:500;color:var(--text2)}.so-seth .w .mac{color:var(--muted)}
.so-seth .cl{display:inline-flex;gap:4px}.so-seth .n{font-size:12.5px;color:var(--muted);font-weight:500}
.so-seth .r{display:flex;gap:4px;align-items:center;flex-wrap:wrap}
.so-seth .r button{height:30px;padding:0 10px;font-size:12.5px}
.so-seth button.icon{width:30px;padding:0;display:inline-flex;align-items:center;justify-content:center}
.so-seth button.icon svg{width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.so-seth button.appr.on{background:var(--ok-bg);color:var(--ok-text);box-shadow:none}
.so-seth .pr{flex-basis:100%;font-size:12px;font-weight:500;color:var(--bad-text);background:var(--bad-bg);border-radius:var(--r-sm);padding:6px 8px}
.so-fgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(148px,1fr));gap:16px}
.so-fgrid .so-fc{width:auto;min-width:0;display:flex;flex-direction:column;gap:6px;border-radius:var(--r-xl)}
.so-fc .so-ph.mini{--w:100%}
.so-fc.sel .so-phs{box-shadow:0 0 0 3px var(--accent),var(--sh-pop)}
.so-fcl{display:flex;align-items:center;gap:6px;min-height:24px;font-size:12px;color:var(--muted);font-weight:500}
.so-fcl .dot{flex:none;width:8px;height:8px;border-radius:50%}.so-fcl .dot.bad{background:var(--bad)}.so-fcl .dot.warn{background:var(--warn-dot)}
.so-fcl .chip{border:0;cursor:pointer;height:24px;padding:0 9px;border-radius:var(--r-pill);background:var(--accent-bg);color:var(--accent);font-size:11.5px;font-weight:600;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;box-shadow:none}
.so-fcl .add{height:24px;padding:0 8px;font-size:11.5px;margin-left:auto}
.so-stp{position:sticky;top:calc(var(--sth,0px) + 16px);max-height:calc(100vh - var(--sth,0px) - 230px);min-height:260px;overflow:auto;background:var(--head);border-radius:var(--r-lg);margin-top:16px}
.so-stpi{padding:16px;display:flex;flex-direction:column;gap:12px}
.so-stpi h3{margin:0;font-size:14px;font-weight:600;color:var(--text)}
.so-stpi .hd{display:flex;align-items:flex-start;justify-content:space-between;gap:8px}.so-stpi .hd>div{display:flex;flex-direction:column;gap:2px;min-width:0}
.so-stpi .hd b{font-size:13.5px;color:var(--text);font-weight:600}
.so-stpi .hd .close,.so-stpi .nav button{height:28px;padding:0 9px;font-size:12px}
.so-stpi .nav{display:flex;justify-content:space-between}
.so-stpi .days{display:flex;gap:6px;flex-wrap:wrap}.so-stpi .days button{height:28px;padding:0 10px;font-size:12px;background:var(--panel);box-shadow:var(--sh-1)}
.so-stpi .so-lp{margin-top:0;background:var(--panel)}
.so-stpi .camp{display:block;font-size:11.5px;font-weight:600;color:var(--muted)}.so-stpi .camp input{width:100%;margin-top:3px}
.so-ph.selv{--w:210px;margin:0 auto}
@media (max-width:1100px){.so-stw{grid-template-columns:minmax(0,1fr)}.so-stp{position:static;max-height:none}}
.so-frames{display:flex;gap:12px;align-items:flex-start}
.so-ph.sm{--w:200px}.so-ph.sm .acct{font-size:11px}.so-ph.sm .stk{height:30px;font-size:12px;padding:0 10px 0 8px}
.so-play{display:flex;justify-content:center}
.so-slpos{border:0;padding:0;margin:0;display:flex;flex-direction:column;gap:6px}.so-slpos legend{font-size:11.5px;font-weight:600;color:var(--muted);padding:0;margin-bottom:4px}
.so-slpos label{display:flex;gap:6px;align-items:center;font-size:12.5px;font-weight:500;color:var(--text)}
.so-stbar{position:sticky;top:0;z-index:5;display:flex;gap:10px;align-items:center;flex-wrap:wrap;padding:12px 18px;margin:0 0 4px;background:var(--panel);border-bottom:1px solid var(--line2)}
.so-stbar .cnt{font-size:13px;font-weight:600;color:var(--text);margin-right:auto}
.so-stbar input[type=search]{width:200px}
.so-ci{display:inline-flex;align-items:center;justify-content:center;width:24px;height:20px;border-radius:var(--r-xs);font-size:10.5px;font-weight:700;color:var(--on-accent)}
.so-ci.instagram{background:var(--ch-ig)}.so-ci.facebook{background:var(--ch-fb)}.so-ci.linkedin{background:var(--ch-li)}
.so-st.approved{background:var(--ok-bg);color:var(--ok-text)}
`;

const pad = n => String(n).padStart(2, "0");
const ymd = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const localISO = d => `${ymd(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
const MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"];
const DOW = ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];
const fmtDate = s => s ? window.studioFmt.dateTime(s) : "";  // 25 Nov 2026, 14:05
const num = v => v == null || v === "" ? "" : Number(v).toLocaleString("en-GB");
const mondayOf = d => { const x = new Date(d); x.setHours(0,0,0,0); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return x };
// U22: statuses are shown capitalised ("Scheduled", "Needs checking"), like Email and Ads; the class keeps the raw value
const BSW = {bs_pending: "Waiting for Business Suite", bs_scheduled: "Scheduled in Business Suite", bs_failed: "Business Suite failed"};
const stWord = s => { if (BSW[s]) return BSW[s]; const t = String(s ?? "").replace(/_/g, " "); return t.charAt(0).toUpperCase() + t.slice(1) };
const isStory = p => p && p.format === "story";
// as _social_checks: the sticker's centre outside STORY_SAFE is a problem, outside STORY_COMFORT only a warning
const STORY_SAFE = {x: [0.04, 0.96], y: [0.08, 0.82]}, STORY_COMFORT = {x: [0.06, 0.94], y: [0.14, 0.78]}, LINK_Y = 0.75;
const stChip = s => `<span class="so-st ${esc(String(s).replace(/ .*/, ""))}">${esc(stWord(s))}</span>`;
const mediaUrl = id => "/api/social/media?" + qs({id});  // stored SoMe files: shown without a Meta ad account
const sapi = (k, body) => api(A + k, body);
// ---- the posting time zone (SoMe settings, shared with Email; default Europe/London): the editor's time field, quick
// picks, queue slots and the best time are wall-clock times there, whatever zone this Mac is in ----
const MAC_TZ = (Intl.DateTimeFormat().resolvedOptions().timeZone) || "";
const ptz = () => (SO.state && SO.state.posting_tz) || "Europe/London";
function zoneParts(d, tz){
  const o = {}; for (const x of new Intl.DateTimeFormat("en-GB", {timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23"}).formatToParts(d)) o[x.type] = x.value;
  return o;
}
const zoneISO = (d, tz) => { const o = zoneParts(d, tz); return `${o.year}-${o.month}-${o.day}T${o.hour}:${o.minute}` };  // for datetime-local
function fromZone(wall, tz){  // "YYYY-MM-DDTHH:MM" as a wall-clock time in tz -> Date
  const m = /^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)/.exec(wall || ""); if (!m) return null;
  const want = Date.UTC(+m[1], m[2] - 1, +m[3], +m[4], +m[5]); let t = want;
  for (let i = 0; i < 3; i++){ const o = zoneParts(new Date(t), tz); const shown = Date.UTC(+o.year, o.month - 1, +o.day, +o.hour, +o.minute); if (shown === want) break; t += want - shown }
  return new Date(t);
}
const zoneTime = (v, tz) => { const d = new Date(v); return isNaN(d) ? "" : d.toLocaleString("en-GB", {timeZone: tz, weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"}) };
const macNote = v => v && MAC_TZ && MAC_TZ !== ptz() ? `This Mac (${MAC_TZ}): ${zoneTime(v, MAC_TZ)}` : "";
// "Sat 2 Jan, 18:00 London (01:00 your time)": the posting time zone first, this Mac's time only when it differs
const tzCity = tz => String(tz || "").split("/").pop().replace(/_/g, " ");
function bothTimes(v, html){
  const d = new Date(v); if (!v || isNaN(d)) return "No time yet";
  const day = tz => d.toLocaleString("en-GB", {timeZone: tz, weekday: "short", day: "numeric", month: "short"});
  const hm = tz => d.toLocaleString("en-GB", {timeZone: tz, hour: "2-digit", minute: "2-digit", hourCycle: "h23"});
  const tz = ptz(), main = `${day(tz)}, ${hm(tz)} ${tzCity(tz)}`;
  if (!MAC_TZ || (day(MAC_TZ) === day(tz) && hm(MAC_TZ) === hm(tz))) return html ? esc(main) : main;
  const mac = `${day(MAC_TZ) === day(tz) ? "" : day(MAC_TZ) + ", "}${hm(MAC_TZ)} your time`;
  return html ? `${esc(main)} <span class="mac">(${esc(mac)})</span>` : `${main} (${mac})`;
}
const hmIn = (v, tz) => { const d = new Date(v); return isNaN(d) ? "" : d.toLocaleString("en-GB", {timeZone: tz, hour: "2-digit", minute: "2-digit", hourCycle: "h23"}) };
// characters as the server counts them (code points), and Instagram's hashtags (caption + first comment), as _social_checks.py
const nChars = t => [...String(t || "")].length;
const nTags = t => (String(t || "").match(/(^|[^\p{L}\p{N}_])#[\p{L}\p{N}_]+/gu) || []).length;
// After an await the user may have switched to another area: write into a detached stand-in instead of throwing on null.
const byId = id => document.getElementById(id) || document.createElement("div");
const MAXDAY = 3;  // month view: at most this many posts per day, then "+N more" (opens the day view)

function render(el){
  if (!document.getElementById("so-css")){ const st = document.createElement("style"); st.id = "so-css"; st.textContent = CSS; document.head.appendChild(st) }
  el.innerHTML = `<div class="so-root">
    <div class="so-head"><div class="ttl"><h1>SoMe</h1><p>Organic Facebook, Instagram and LinkedIn posts. Post now, Schedule and Cancel are your own buttons.</p></div>
      <div class="acts"><span id="soTest"></span>
      <button id="soRefresh" title="Read posts and insights from Meta again">Refresh SoMe</button>
      <button id="soSet">SoMe settings</button>
      <button class="primary" id="soNew">New post</button></div></div>
    <div class="toolbar so-bar">
      <div class="so-seg" id="soView"><button data-v="calendar">Calendar</button><button data-v="stories">Stories</button><button data-v="list">List</button><button data-v="feed">Feed</button><button data-v="published">Published</button><button data-v="analytics">Analytics</button><button data-v="library">Library</button></div>
      <span id="soCalCtl" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
        <div class="so-seg" id="soMode"><button data-m="month">Month</button><button data-m="week">Week</button><button data-m="day">Day</button></div>
        <button id="soPrev" class="so-nav" title="Previous" aria-label="Previous">‹</button><button id="soToday">Today</button><button id="soNext" class="so-nav" title="Next" aria-label="Next">›</button>
        <span class="so-title" id="soTitle"></span>
        <select id="soFCh" title="Channel"><option value="">All channels</option>${CHS.map(c => `<option value="${c}">${CH[c]}</option>`).join("")}</select>
        <select id="soFSt" title="Status"><option value="">All statuses</option><option value="open" ${SO.fst === "open" ? "selected" : ""}>Hide scheduled and published</option>${["draft","scheduled","published","failed","missed","needs_checking","not_scheduled","bs_pending","bs_scheduled","bs_failed"].map(s => `<option value="${s}" ${SO.fst === s ? "selected" : ""}>${esc(stWord(s))}</option>`).join("")}</select></span>
      <span id="soPubCtl" style="display:none;gap:8px;align-items:center">
        <select id="soPubDays"><option value="7">Last 7 days</option><option value="14">Last 14 days</option><option value="30" selected>Last 30 days</option><option value="90">Last 90 days</option></select>
        <select id="soPubCh"><option value="">Facebook + Instagram</option><option value="facebook">Facebook</option><option value="instagram">Instagram</option></select>
        <div class="so-seg" id="soCols"><button data-c="data">Data</button><button data-c="edit">Edit</button></div></span>
    </div>
    <div class="so-body"><div class="so-main" id="soMain"><div class="empty">Loading ...</div></div><div class="so-side" id="soSide"></div></div></div>`;
  const $$ = s => el.querySelector(s);
  $$("#soView").onclick = e => { const v = e.target.dataset.v; if (v){ SO.view = v; localSet("so.view", v); draw() } };
  $$("#soMode").onclick = e => { const m = e.target.dataset.m; if (m){ SO.mode = m; localSet("so.mode", m); draw() } };
  $$("#soCols").onclick = e => { const c = e.target.dataset.c; if (c){ SO.cols = c; localSet("so.cols", c); drawPublished() } };
  $$("#soPrev").onclick = () => shift(-1); $$("#soNext").onclick = () => shift(1);
  $$("#soToday").onclick = () => { SO.anchor = new Date(); draw() };
  $$("#soFCh").onchange = e => { SO.fch = e.target.value; drawCal() };
  $$("#soFSt").onchange = e => { SO.fst = e.target.value; drawCal() };
  $$("#soPubDays").onchange = e => { SO.pubDays = e.target.value; loadPublished() };
  $$("#soPubCh").onchange = e => { SO.pubCh = e.target.value; loadPublished() };
  $$("#soNew").onclick = () => openPost(null);
  $$("#soSet").onclick = settingsDialog;
  $$("#soRefresh").onclick = async () => { const b = $$("#soRefresh"); b.disabled = true; b.textContent = "Reading ...";
    // Studio's data policy: data is kept until this Refresh. dataRefresh (index.html) runs it through /api/data/refresh.
    try { if (typeof dataRefresh === "function") await dataRefresh("social", null, {reload: false});
      else { const r = await sapi("refresh", {}); toast(r.errors && r.errors.length ? r.errors.join("; ") : "Read from Meta") } } catch(e) { toast(e.message) }
    SO.tags = null; SO.quick = null; SO.lib = null;
    b.disabled = false; b.textContent = "Refresh SoMe"; await loadState(); draw() };
  loadState().then(draw);
}

async function loadState(){
  try { SO.state = await sapi("state") } catch(e) { SO.state = {posts: [], meta: {}, meta_error: e.message, settings: {slots: {}, utm: {}}} }
  const t = document.getElementById("soTest");
  if (t) t.innerHTML = (SO.state.test_mode ? `<span class="so-test">Test mode: nothing is posted</span> ` : "")
    + (SO.state.settings && SO.state.settings.local_scheduler ? `<span class="chip ok" title="Studio publishes scheduled Instagram and LinkedIn posts while it is open">Scheduler on</span>` : "");
}

function shift(n){
  const a = new Date(SO.anchor);
  if (SO.view === "list") a.setDate(a.getDate() + 14 * n);
  else if (SO.mode === "month"){ a.setDate(1); a.setMonth(a.getMonth() + n) }
  else a.setDate(a.getDate() + (SO.mode === "week" ? 7 : 1) * n);
  SO.anchor = a; draw();
}

function draw(){
  const root = document.querySelector(".so-root"); if (!root) return;
  root.querySelectorAll("#soView button").forEach(b => b.classList.toggle("on", b.dataset.v === SO.view));
  root.querySelectorAll("#soMode button").forEach(b => b.classList.toggle("on", b.dataset.m === SO.mode));
  root.querySelectorAll("#soCols button").forEach(b => b.classList.toggle("on", b.dataset.c === SO.cols));
  const cal = SO.view === "calendar" || SO.view === "list";
  document.getElementById("soCalCtl").style.display = cal ? "flex" : "none";
  document.getElementById("soMode").style.display = SO.view === "calendar" ? "" : "none";
  document.getElementById("soPubCtl").style.display = SO.view === "published" ? "flex" : "none";
  if (cal) loadCalendar(); else if (SO.view === "published") loadPublished(); else if (SO.view === "feed") loadFeed();
  else if (SO.view === "analytics") loadAnalytics(); else if (SO.view === "stories") loadStories(); else loadLibrary();
}

// ---------- calendar (month / week / day) and list ----------
function range(){
  if (SO.view === "list"){ const s = new Date(SO.anchor); s.setHours(0,0,0,0); const e = new Date(s); e.setDate(e.getDate() + 28); return [s, e] }
  if (SO.mode === "day"){ const s = new Date(SO.anchor); s.setHours(0,0,0,0); const e = new Date(s); e.setDate(e.getDate() + 1); return [s, e] }
  if (SO.mode === "week"){ const s = mondayOf(SO.anchor); const e = new Date(s); e.setDate(e.getDate() + 7); return [s, e] }
  const first = new Date(SO.anchor.getFullYear(), SO.anchor.getMonth(), 1); const s = mondayOf(first); const e = new Date(s); e.setDate(e.getDate() + 42); return [s, e];
}
const shortD = d => `${d.getDate()} ${MONTHS[d.getMonth()].slice(0,3)}`;
async function loadCalendar(){
  const [s, e] = range(), last = new Date(e - 864e5);
  byId("soTitle").textContent = SO.view === "list" ? `${shortD(s)} - ${shortD(last)} ${last.getFullYear()}`
    : SO.mode === "month" ? `${MONTHS[SO.anchor.getMonth()]} ${SO.anchor.getFullYear()}`
    : SO.mode === "day" ? `${DOW[(s.getDay() + 6) % 7]} ${s.getDate()} ${MONTHS[s.getMonth()]} ${s.getFullYear()}`
    : `${shortD(s)} - ${shortD(last)} ${s.getFullYear()}`;
  try { SO.cal = await sapi("calendar?" + qs({start: localISO(s), end: localISO(e)})) } catch(err) { byId("soMain").innerHTML = `<div class="so-prob">${esc(err.message)}</div>`; return }
  drawCal();
}
function drawCal(){ if (!SO.cal || !["calendar", "list"].includes(SO.view)) return; /* a late answer after a view switch */ if (SO.view === "list") drawList(); else drawCalendar() }
const DONE_ST = ["scheduled", "published", "publishing", "bs_pending", "bs_scheduled"];
const shown = ev => { const st = ev.moved ? "draft" : ev.status;
  return (!SO.fch || ev.channel === SO.fch) && (!SO.fst || (SO.fst === "open" ? !DONE_ST.includes(st) : st === SO.fst)) };
function evHTML(ev){
  // C30: a post with any channel already published can't move (the move would shift its other channels' time only)
  const partly = ev.post && ((SO.cal && SO.cal.events) || []).some(z => z.post === ev.post && z.status === "published");
  const t = new Date(ev.when), drag = ev.source === "studio" && !["published", "bs_pending", "bs_scheduled"].includes(ev.status) && !partly;
  return `<button class="so-ev ${esc(ev.channel)} ${ev.moved ? "moved" : ""}" data-ev="${esc(ev.key)}" ${drag ? `draggable="true"` : ""}
    title="${esc(CH[ev.channel] + " · " + stWord(ev.status) + " · " + (ev.format === "story" ? bothTimes(ev.when) : fmtDate(ev.when)) + (ev.moved ? " (moved, not confirmed)" : "") + "\n" + ev.title)}"><span class="t">${ev.format === "story" ? hmIn(ev.when, ptz()) : `${pad(t.getHours())}:${pad(t.getMinutes())}`}</span>${ev.format === "story" ? `<span class="so-sty">STORY</span>` : ""}${esc(ev.title || "(no text)")}${stChip(ev.moved ? "moved" : ev.status)}</button>`;
}
function calHead(c){
  const moved = [...new Set(c.events.filter(e => e.moved).map(e => e.post))];
  let h = `<div class="so-legend">${CHS.map(k => `<span><span class="so-dot" style="background:var(--so-${k === "facebook" ? "fb" : k === "instagram" ? "ig" : "li"})"></span>${CH[k]}</span>`).join("")}
    <span>Status: ${["draft","scheduled","published","failed","missed"].map(stChip).join(" ")}</span><span>Stories: ${["bs_pending","bs_scheduled"].map(stChip).join(" ")}</span><span>Click an empty day or hour to plan a post there. Drag a post to move it; the move waits for your OK.</span></div>`;
  if (c.errors && c.errors.length) h += `<div class="so-warn" style="margin:6px 14px">Meta: ${esc(c.errors.join("; "))}</div>`;
  if (moved.length) h += `<div class="so-pending"><b>${moved.length} moved post(s) not confirmed yet.</b>${moved.map(id => { const ev = c.events.find(e => e.post === id && e.moved);
      return `<span>${esc((ev.title || "").slice(0, 40))} → ${esc(fmtDate(ev.when))} <button class="primary" data-cm="${esc(id)}">Confirm</button> <button data-dm="${esc(id)}">Undo move</button></span>` }).join("")}</div>`;
  return h;
}
function drawCalendar(){
  const c = SO.cal, [s] = range(), today = ymd(new Date());
  const byDay = {}; for (const ev of c.events.filter(shown)){ const k = ymd(new Date(ev.when)); (byDay[k] = byDay[k] || []).push(ev) }
  let h = calHead(c);
  const hours = (days, cls) => { let x = ""; for (let hr = 0; hr < 24; hr++){
      x += `<div class="so-hr">${pad(hr)}:00</div>` + days.map(d => { const k = ymd(d); const evs = (byDay[k] || []).filter(e => new Date(e.when).getHours() === hr);
        return `<div class="so-slot" data-day="${k}" data-hour="${hr}" title="Plan a post at ${pad(hr)}:00">${evs.map(evHTML).join("")}</div>` }).join("") } return x };
  if (SO.mode === "month"){
    h += `<div class="so-month">${DOW.map(d => `<div class="so-dow">${d}</div>`).join("")}`;
    for (let i = 0; i < 42; i++){ const d = new Date(s); d.setDate(d.getDate() + i); const k = ymd(d);
      const evs = byDay[k] || [], cut = evs.length > MAXDAY ? MAXDAY - 1 : MAXDAY;  // keep the cell at 3 rows: 2 posts + "+N more"
      h += `<div class="so-day ${d.getMonth() !== SO.anchor.getMonth() ? "out" : ""} ${k === today ? "today" : ""}" data-day="${k}" title="Plan a post on this day"><span class="so-dn">${d.getDate()}</span>${evs.slice(0, cut).map(evHTML).join("")}`
        + (evs.length > cut ? `<button class="so-more" data-more="${k}" title="Show all ${evs.length} posts on this day">+${evs.length - cut} more</button>` : "") + `</div>` }
    h += `</div>`;
  } else if (SO.mode === "week"){
    const days = [...Array(7)].map((_, i) => { const d = new Date(s); d.setDate(d.getDate() + i); return d });
    h += `<div class="so-week"><div class="so-dow"></div>` + days.map(d => `<div class="so-dow ${ymd(d) === today ? "today" : ""}">${DOW[(d.getDay() + 6) % 7]} ${shortD(d)}</div>`).join("") + hours(days) + `</div>`;
  } else {
    h += `<div class="so-week so-dayv"><div class="so-dow"></div><div class="so-dow">${DOW[(s.getDay() + 6) % 7]} ${shortD(s)}</div>` + hours([s]) + `</div>`;
  }
  if (c.unplanned.length) h += `<div class="so-unpl"><b>No time yet:</b> ${c.unplanned.map(u => `<button class="so-ev ${esc((u.channels || [])[0] || "")}" data-open="${esc(u.id)}">${esc(u.title || "(untitled)")}${stChip(u.status)}</button>`).join("")}</div>`;
  const main = byId("soMain"); main.innerHTML = h;
  if (SO.mode !== "month"){ const slot = main.querySelector('[data-hour="7"]'); if (slot) main.scrollTop = slot.offsetTop - 40 }
  wireCal(main);
}
function drawList(){
  const c = SO.cal, evs = c.events.filter(shown);
  const byDay = {}; for (const ev of evs){ const k = ymd(new Date(ev.when)); (byDay[k] = byDay[k] || []).push(ev) }
  let h = calHead(c) + `<div class="so-list">`;
  const keys = Object.keys(byDay).sort();
  if (!keys.length) h += `<div class="empty">Nothing planned or published in these four weeks${SO.fch || SO.fst ? " with these filters" : ""}.<br><button class="primary" data-newpost>New post</button></div>`;
  for (const k of keys){ const d = new Date(k + "T00:00");
    h += `<div class="so-lday"><div class="so-ldh">${DOW[(d.getDay() + 6) % 7]} ${d.getDate()} ${MONTHS[d.getMonth()]} <button class="link" data-newday="${k}">+ Add post</button></div>`
      + byDay[k].map(ev => `<div class="so-lrow">${evHTML(ev)}<span class="so-chan ${esc(ev.channel)}">${esc(CH[ev.channel])}</span></div>`).join("") + `</div>` }
  h += `</div>`;
  const main = byId("soMain"); main.innerHTML = h; wireCal(main);
}
function wireCal(main){
  main.onclick = async e => {
    const cm = e.target.closest("[data-cm]"), dm = e.target.closest("[data-dm]"), op = e.target.closest("[data-open]"), ev = e.target.closest("[data-ev]"), nd = e.target.closest("[data-newday]");
    const more = e.target.closest("[data-more]");
    if (more){ const [y, m, d] = more.dataset.more.split("-").map(Number); SO.anchor = new Date(y, m - 1, d); SO.mode = "day"; localSet("so.mode", "day"); return draw() }
    if (e.target.closest("[data-newpost]")) return openPost(null);
    if (cm) return confirmMove(cm.dataset.cm);
    if (dm){ try { await sapi("discard_move", {id: dm.dataset.dm}); loadCalendar() } catch(err) { toast(err.message) } return }
    if (op) return openPost(op.dataset.open);
    if (nd) return newAt(nd.dataset.newday);
    if (ev){ const x = SO.cal.events.find(z => z.key === ev.dataset.ev); if (!x) return;
      if (x.post) return openPost(x.post);
      if (x.url) window.open(x.url, "_blank", "noopener"); return }
    const cell = e.target.closest("[data-day]");
    if (cell && !e.target.closest("button")) return newAt(cell.dataset.day, cell.dataset.hour);
  };
  main.ondragstart = e => { const ev = e.target.closest("[data-ev]"); if (ev) e.dataTransfer.setData("text/plain", ev.dataset.ev) };
  main.ondragover = e => { const t = e.target.closest("[data-day]"); if (t){ e.preventDefault(); main.querySelectorAll(".over").forEach(x => x.classList.remove("over")); t.classList.add("over") } };
  main.ondragleave = e => { const t = e.target.closest("[data-day]"); if (t) t.classList.remove("over") };
  main.ondrop = async e => {
    const t = e.target.closest("[data-day]"); if (!t) return; e.preventDefault(); t.classList.remove("over");
    const x = SO.cal.events.find(z => z.key === e.dataTransfer.getData("text/plain")); if (!x || !x.post) return;
    if (SO.cal.events.some(z => z.post === x.post && z.status === "published")) return toast("Part of this post is already published, so it can't be moved. Open it to change the other channels.");
    if (SO.cal.events.some(z => z.post === x.post && ["bs_pending", "bs_scheduled"].includes(z.status))) return toast("This story set is with Business Suite, so it can't be moved here.");
    const old = new Date(x.when), [y, m, d] = t.dataset.day.split("-").map(Number);
    const nw = new Date(y, m - 1, d, t.dataset.hour !== undefined ? +t.dataset.hour : old.getHours(), old.getMinutes());
    if (+nw === +old) return;
    try { await sapi("move", {id: x.post, when: localISO(nw)}); toast("Moved. Confirm it in the bar above the calendar."); loadCalendar() } catch(err) { toast(err.message) }
  };
}
async function newAt(day, hour){
  // fallbacks are wall-clock times in the posting zone, like the engine's slot answer, never this Mac's own zone
  const tz = ptz(), at = (fromZone(`${day}T${String(hour ?? 9).padStart(2, "0")}:00`, tz) || new Date(`${day}T09:00`));
  let when = at.toISOString();
  try { const r = await sapi("slot?" + qs({day, hour: hour ?? "", channels: "facebook,instagram"})); when = r.when } catch(e) {}
  if (new Date(when) < new Date()){
    const w = zoneISO(new Date(Date.now() + 3600000), tz);  // the next full hour, in the posting zone
    const n = fromZone(w.slice(0, 14) + "00", tz);
    if (n && w.slice(0, 10) === day) when = n.toISOString();
  }
  openPost(null, {when});
}
async function confirmMove(id){
  let p; try { p = await sapi("post?" + qs({id})) } catch(e) { return toast(e.message) }
  const sched = Object.entries(p.results || {}).filter(([, r]) => r.status === "scheduled").map(([c]) => CH[c]);
  const go = async () => { dlg.close(); try {
      const r = sched.length ? await withProgress("Moving the scheduled post", A + "confirm_move", {id, pressed: "user"}, PROG) : await sapi("confirm_move", {id, pressed: "user"});
      if (!r.ok) showDialog("Not moved", `${(r.problems || []).map(x => `<div class="so-prob">${esc(x)}</div>`).join("")}<p>${esc(r.message || "")}</p>`, []);
      else { if (sched.length) dlg.close(); toast(r.message) }
    } catch(e) { toast(e.message) } loadCalendar(); if (SO.post && SO.post.id === id) openPost(id) };
  if (!sched.length) return go();
  showDialog("Move the scheduled post?", `<p>It is scheduled on ${esc(sched.join(", "))}. Confirming moves it there to ${esc(fmtDate(p.move.when))}.</p>`, [["Keep the old time", () => dlg.close()], ["Move it", go, "primary"]]);
}

// ---------- published grid ----------
async function loadPublished(){
  const main = byId("soMain"); main.innerHTML = `<div class="empty">Reading posts from Meta ...</div>`;
  try { SO.pub = await sapi("published?" + qs({days: SO.pubDays, channel: SO.pubCh})) } catch(e) { main.innerHTML = `<div class="so-prob">${esc(e.message)}</div>`; return }
  drawPublished();
}
function drawPublished(){
  const main = byId("soMain"); if (!SO.pub || SO.view !== "published") return;
  document.querySelectorAll("#soCols button").forEach(b => b.classList.toggle("on", b.dataset.c === SO.cols));
  const rows = SO.pub.rows;
  const data = [["reach","Reach"],["views","Views"],["likes","Likes / reactions"],["comments","Comments"],["shares","Shares"],["saves","Saves"],["link_clicks","Link clicks"],["clicks","All clicks"],["video_views","Video views"],["engagement","Engagement"]];
  const tot = k => rows.reduce((a, r) => a + (Number(r[k]) || 0), 0);
  let h = `<div class="so-legend">${rows.length} posts · read ${esc(fmtDate(SO.pub.fetched_at))} · numbers are lifetime totals per post from Meta (comments are counted, not read).</div>`;
  if (SO.pub.errors && SO.pub.errors.length) h += `<div class="so-warn" style="margin:6px 14px">${esc(SO.pub.errors.join("; "))}</div>`;
  h += `<div class="grid-wrap"><table class="so-grid"><thead><tr><th></th><th>Published</th><th>Channel</th><th>Format</th><th>Text</th>`;
  h += SO.cols === "data" ? data.map(([, l]) => `<th class="num">${l}</th>`).join("") : `<th>Link</th><th>In Studio</th>`;
  h += `<th></th></tr></thead><tbody>`;
  if (SO.cols === "data") h += `<tr><td></td><td><b>Total</b></td><td></td><td></td><td></td>${data.map(([k]) => `<td class="num"><b>${num(tot(k))}</b></td>`).join("")}<td></td></tr>`;
  for (const r of rows){
    h += `<tr><td>${r.image ? `<img src="${esc(r.image)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ""}</td><td>${esc(fmtDate(r.when))}</td><td class="so-chan ${esc(r.channel)}">${esc(CH[r.channel])}</td><td>${esc(r.format)}</td><td class="txt" title="${esc(r.text)}">${esc(r.text)}</td>`;
    h += SO.cols === "data" ? data.map(([k]) => `<td class="num">${num(r[k])}</td>`).join("")
      : `<td><a href="${esc(r.url)}" target="_blank" rel="noopener">Open</a></td><td>${r.studio_post ? `<button class="link" data-open="${esc(r.studio_post)}">Open post</button>` : ""}</td>`;
    h += `<td><button data-boost="${esc(r.id)}" data-ch="${esc(r.channel)}">Boost</button></td></tr>`;
  }
  h += `</tbody></table></div>`;
  main.innerHTML = rows.length ? h : `<div class="empty">No published posts in this period.</div>`;
  main.onclick = e => { const b = e.target.closest("[data-boost]"), o = e.target.closest("[data-open]");
    if (b) boostDialog(b.dataset.boost, b.dataset.ch, rows.find(r => r.id === b.dataset.boost));
    if (o) openPost(o.dataset.open) };
  main.ondragstart = main.ondragover = main.ondrop = null;
}
async function boostDialog(postId, channel, row){
  showDialog("Boost this post", `<div class="empty">Loading ad sets ...</div>`, []);
  let sets; try { sets = await sapi("adsets") } catch(e) { $("#dlgB").innerHTML = `<div class="so-prob">${esc(e.message)}</div>`; return }
  $("#dlgB").innerHTML = `<p class="hint">Makes a new ad from this ${esc(CH[channel])} post, <b>Paused</b>, in the Meta ads draft. Nothing changes on Meta until you push the draft in the Ads area (Meta account).</p>
    <div class="so-row"><label>Ad set</label><select id="soBSet">${sets.map(a => `<option value="${esc(a.id)}">${esc(a.campaign)} › ${esc(a.name)} (${esc(String(a.status).toLowerCase())})</option>`).join("")}</select></div>
    <div class="so-row"><label>Ad name</label><input type="text" id="soBName" value="${esc("Boost " + (row && row.text ? row.text.slice(0, 40).replace(/\s+/g, " ").trim() : postId))}"></div>`;
  $("#dlgF").innerHTML = ""; const b = document.createElement("button"); b.className = "primary"; b.textContent = "Add to Meta draft"; $("#dlgF").appendChild(b);
  b.onclick = async () => { b.disabled = true;
    try { const r = await sapi("boost", {post_id: postId, channel, adset_id: $("#soBSet").value, name: $("#soBName").value});
      showDialog(r.ok ? "Added to the Meta draft" : "Added, with problems", `<p>${esc(r.summary)}</p>${(r.problems || []).map(x => `<div class="so-prob">${esc(x)}</div>`).join("")}${(r.warnings || []).map(x => `<div class="so-warn">${esc(x)}</div>`).join("")}<p class="hint">Open Ads, pick the Meta account and use Push live to make it real (it stays Paused).</p>`, []);
    } catch(e) { b.disabled = false; toast(e.message) } };
}

// ---------- editor ----------
async function openPost(id, pre){
  const side = byId("soSide"); side.classList.add("on");
  if (!SO.lib) sapi("library").then(l => { SO.lib = l; if (SO.post) drawEditor() }).catch(() => {});
  if (!SO.tags) sapi("hashtags").then(t => { SO.tags = t; if (SO.post) drawEditor() }).catch(() => { SO.tags = [] });
  if (!id){ SO.post = {id: null, title: "", channels: ["facebook", "instagram"], when: "", caption: "", captions: {}, first_comment: "", hashtags: "", link: "", alt_text: "", location: "", media: [], format: "text", story_links: [], guest_photos: false, consent_confirmed: false, approval: "", note: "", utm: true, results: {}, status: "draft", check: null, final_links: {}, ...(pre || {})}; SO.tab = "all"; SO.quick = null; return drawEditor() }
  side.innerHTML = `<div class="empty">Loading ...</div>`;
  try { SO.post = await sapi("post?" + qs({id})) } catch(e) { side.innerHTML = `<div class="so-prob">${esc(e.message)}</div>`; return }
  if (window.TeamReviews) TeamReviews.ownerNote([`social/${id}`, "social"]); // [team reviews] "Owned by ..."
  SO.tab = "all"; SO.quick = null; drawEditor();
}
const locked = p => Object.values(p.results || {}).some(r => ["scheduled", "publishing", "bs_pending", "bs_scheduled"].includes(r.status));
const bsOpen = p => p.channels.filter(c => !["bs_pending", "bs_scheduled"].includes(((p.results || {})[c] || {}).status));
function drawEditor(){
  const p = SO.post, side = byId("soSide"), ro = locked(p), dis = ro ? "disabled" : "", story = isStory(p);
  if (story) syncLinks(p);
  const li = SO.state && SO.state.linkedin_connected;
  const txt = SO.tab === "all" ? p.caption : ((p.captions || {})[SO.tab] ?? "");
  const res = Object.entries(p.results || {});
  const whenVal = p.when && !isNaN(new Date(p.when)) ? zoneISO(new Date(p.when), ptz()) : "";
  side.innerHTML = `<div class="so-ed" ${p.id ? `data-team-coll="social" data-team-id="${esc(p.id)}" data-team-label="${esc(p.title || (p.caption || "").slice(0, 60))}"` : ""}>
    <div class="so-edh"><h3>${p.id ? "Post" : "New post"} ${stChip(p.status || "draft")}</h3><button id="soClose" title="Close">Close</button></div>
    ${ro ? `<div class="so-warn">${story ? (res.some(([, r]) => r.status === "bs_pending") ? "Waiting for Business Suite: cancel it to edit." : "Scheduled in Business Suite: change or delete it there.") : "Scheduled: cancel it to edit. You can still move it in the calendar."}</div>` : ""}
    <div class="so-row"><label>Post type</label><div class="so-seg" id="soFmt"><button data-f="post" class="${story ? "" : "on"}" ${dis}>Post</button><button data-f="story" class="${story ? "on" : ""}" ${dis} title="1-10 vertical frames with a link sticker, scheduled through Meta Business Suite">Story</button></div></div>
    ${res.length ? `<div class="so-res">${res.map(([c, r]) => `<div class="${r.error ? "so-prob" : "so-okk"}"><b>${esc(CH[c])}</b>: ${esc(stWord(r.status))}${r.scheduled_for && r.status === "scheduled" ? " for " + esc(fmtDate(r.scheduled_for)) + (r.via === "vps" ? " (VPS job)" : r.via === "local" ? " (Studio on this Mac)" : " (Meta)") : ""}${r.scheduled_for && BSW[r.status] ? " for " + esc(bothTimes(r.scheduled_for)) : ""}${r.note ? " · " + esc(r.note) : ""}${r.url ? ` · <a href="${esc(r.url)}" target="_blank" rel="noopener">open</a>` : ""}${r.error ? " · " + esc(r.error) : ""}${r.warning ? " · " + esc(r.warning) : ""}${r.status === "missed" ? " · use Post now if you still want it" : ""}${r.status === "needs_checking" ? ` <button data-checkagain="${esc(c)}">Check again</button>` : ""}</div>`).join("")}</div>` : ""}
    <div class="so-row"><label>Name in Studio (not posted)</label><input type="text" id="so_title" value="${esc(p.title)}" ${dis}></div>
    ${story ? `<div class="so-row"><label>Campaign for the tracked links (utm_campaign; empty = ${esc((p.story_tracking || {}).campaign || "the set's name")})</label><input type="text" id="so_campaign" value="${esc(p.campaign || "")}" ${dis}></div>` : ""}
    <div class="so-row"><label>Channels</label><div class="so-ticks">${CHS.filter(c => !story || c !== "linkedin" || p.channels.includes(c)).map(c => { const off = c === "linkedin" && !li && !p.channels.includes(c);
      return `<label ${off ? `title="LinkedIn is not connected: see SoMe settings"` : ""}><input type="checkbox" data-chan="${c}" ${p.channels.includes(c) ? "checked" : ""} ${dis || (off ? "disabled" : "")}> ${CH[c]}${c === "linkedin" && !li ? ` <span class="chip">not connected</span>` : ""}</label>` }).join("")}</div></div>
    <div class="so-row"><label>${story ? "Planned date and time, 20 minutes to 29 days ahead" : "Date and time"} (posting time zone: ${esc(ptz())})</label><input type="datetime-local" id="so_when" value="${esc(whenVal)}" ${dis}>
      <div class="hint" id="soMacTime" style="margin:4px 0 0">${esc(story ? (p.when ? "Goes out " + bothTimes(p.when) : "") : macNote(p.when))}</div>
      ${ro ? "" : `<div class="so-quick" id="soQuick">${(SO.quick || []).map(x => `<button data-qt="${esc(x.when)}">${esc(x.label)}</button>`).join("")}${p.id ? `<button data-addq="1" title="Give it the next free posting slot of its channels">Add to queue</button>` : ""}</div>`}</div>
    <div class="so-row"><label class="inl"><input type="checkbox" id="so_appr" ${p.approval ? "checked" : ""} ${dis}> Needs approval before it goes out</label>
      ${p.approval ? `<div class="so-consent">${p.approval === "approved" ? "Approved." : "Waiting for approval."} <input type="text" id="so_note" value="${esc(p.note)}" placeholder="Note for the approver" style="width:100%;margin-top:4px" ${dis}>${p.approval === "needed" && p.id ? ` <button id="soApprove" style="margin-top:4px">Approve</button>` : ""}</div>` : ""}</div>
    ${story ? storyRows(p, ro, dis) : `${ro ? "" : `<div class="so-row so-libbar"><select id="soTpl"><option value="">Insert a template ...</option>${((SO.lib || {}).templates || []).map(t => `<option value="${esc(t.id)}">${esc(t.name)}</option>`).join("")}</select>
      <select id="soHs"><option value="">Add a hashtag set ...</option>${((SO.lib || {}).hashtag_sets || []).map(t => `<option value="${esc(t.id)}">${esc(t.name)}</option>`).join("")}</select>
      <button id="soSaveTpl" title="Keep this caption, hashtags, link and first comment as a template">Save as template</button></div>`}
    <div class="so-row"><label>Caption</label><div class="so-tabs" id="soTabs"><button data-tab="all" class="${SO.tab === "all" ? "on" : ""}">All channels</button>${p.channels.map(c => `<button data-tab="${c}" class="${SO.tab === c ? "on" : ""}">${CH[c]}${(p.captions || {})[c] ? " *" : ""}</button>`).join("")}</div>
      <textarea id="so_caption" rows="7" ${dis} placeholder="${SO.tab === "all" ? "The text for every ticked channel" : "Only for " + CH[SO.tab] + ": leave empty to use the shared caption"}">${esc(txt)}</textarea>
      <div class="so-cnt" id="soCnt"></div></div>
    <div class="so-row"><label>Hashtags (added at the end)</label><input type="text" id="so_hashtags" value="${esc(p.hashtags)}" placeholder="liveaboard scubadiving" ${dis}>
      ${ro || !(SO.tags || []).length ? "" : `<div class="so-tagsug"><span class="hint" style="margin:0">Our best hashtags (average engagement of our posts that used them):</span> ${(SO.tags || []).slice(0, 14).map(t => `<button class="chip" data-tag="${esc(t.tag)}" title="${t.posts} posts, ${t.avg_engagement} average engagement">${esc(t.tag)}</button>`).join(" ")}</div>`}</div>
    <div class="so-row"><label>Link (Facebook and LinkedIn only)</label><input type="text" id="so_link" value="${esc(p.link)}" placeholder="https://www.masterliveaboards.com/..." ${dis}>
      <label style="display:flex;gap:6px;margin-top:4px;font-size:12.5px;color:var(--text2)"><input type="checkbox" id="so_utm" ${p.utm !== false ? "checked" : ""} ${dis}> Trackable link (adds utm_source, utm_medium=social, utm_campaign where SoMe settings allow; never to links that have UTMs)</label>
      ${Object.entries(p.final_links || {}).map(([c, u]) => `<div class="hint" style="margin:2px 0;word-break:break-all">${esc(CH[c])}: ${esc(u)}</div>`).join("")}</div>
    <div class="so-row"><label>First comment (Instagram)</label><input type="text" id="so_first_comment" value="${esc(p.first_comment)}" ${dis}></div>
    <div class="so-row"><label>Alt text (what the image shows)</label><input type="text" id="so_alt_text" value="${esc(p.alt_text)}" ${dis}></div>
    <div class="so-row"><label>Location (optional: the location's Facebook Page ID)</label><input type="text" id="so_location" value="${esc(p.location)}" ${dis}></div>
    <div class="so-row"><label>Media: one image, 2-10 images (carousel) or one video / Reel. JPG, PNG, MP4 or MOV (Instagram: JPG only).</label>
      <div class="so-media" id="soMedia">${(p.media || []).map((m, i) => `<div class="so-mi">${m.kind === "image" ? `<img src="${esc(mediaUrl(m.media_id))}" alt="">` : `<video src="${esc(mediaUrl(m.media_id))}#t=0.1" muted playsinline preload="metadata" title="${esc(m.name || "Video")}"></video>`}${ro ? "" : `<button class="x" data-rm="${i}" title="Remove" aria-label="Remove media ${i + 1}">x</button>${i ? `<button class="l" data-left="${i}" title="Move left" aria-label="Move media ${i + 1} left">‹</button>` : ""}`}</div>`).join("")}</div>
      ${ro ? "" : `<input type="file" id="soFile" accept=".jpg,.jpeg,.png,.mp4,.mov" multiple style="margin-top:6px">`}
      ${(p.media || []).some(m => m.kind === "video") ? `<label style="display:flex;gap:6px;margin-top:6px"><input type="checkbox" id="so_reel" ${p.format === "reel" ? "checked" : ""} ${dis}> Post as a Reel on Instagram (videos on Instagram are always Reels)</label>` : ""}</div>
    `}
    <div class="so-row"><label style="display:flex;gap:6px;color:var(--text)"><input type="checkbox" id="so_guest" ${p.guest_photos ? "checked" : ""} ${dis}> The media shows guests or other people</label>
      ${p.guest_photos ? `<div class="so-consent">Image consent must be confirmed before posting: every person shown has agreed to the use of their image.<label style="display:flex;gap:6px;margin-top:4px"><input type="checkbox" id="so_consent" ${p.consent_confirmed ? "checked" : ""} ${dis}> Consent is confirmed</label></div>` : ""}</div>
    <div class="so-row"><label>Checks</label><div id="soChecks">${checksHTML(p.check)}</div>${p.id ? `<button id="soLinks" style="margin-top:4px">Check links too</button>` : ""}</div>
    <div class="so-row"><label>${story ? "Story preview: drag the link sticker (it snaps to the centre lines; red bands = progress bar and Instagram's bottom bar)" : "Preview"}</label><div class="so-phones" id="soPhones"></div></div>
  </div>
  <div class="so-acts">${ro || p.status === "published" ? "" : `<span id="soAuto" class="hint" style="align-self:center" title="Edits are saved as a draft on their own, about a second after you stop">${p.id ? "Edits save on their own" : "Saves as a draft when you start typing"}</span>`}
    ${!story && !ro && p.channels.some(c => !["published", "scheduled"].includes((p.results[c] || {}).status)) ? `<button class="primary" id="soSched">Schedule</button><button class="primary" id="soNow">Post now</button>` : ""}
    ${story && bsOpen(p).length ? `<button class="primary" id="soBs" title="Checks the story set and queues it for the browser agent that schedules it in Meta Business Suite. Nothing is sent to Meta from Studio.">Send to Business Suite</button>` : ""}
    ${p.id && res.some(([, r]) => r.status === "scheduled") ? `<button class="danger" id="soCancel">Cancel schedule</button>` : ""}
    ${p.id && res.some(([, r]) => r.status === "bs_pending") ? `<button class="danger" id="soCancel">Cancel (back to draft)</button>` : ""}
    ${p.id && res.some(([c, r]) => r.status === "published" && c !== "instagram") ? `<button class="danger" id="soDelLive">Delete on channel ...</button>` : ""}
    ${p.id && !res.some(([, r]) => ["scheduled", "published", "publishing", "bs_pending", "bs_scheduled"].includes(r.status)) ? `<button id="soMarkBs" title="Already scheduled by hand in Meta Business Suite? Mark it here so the calendar shows it as planned and Studio never schedules or sends it again. Nothing is sent to Meta.">Mark as scheduled in Business Suite</button>` : ""}
    ${p.id && res.some(([, r]) => r.via === "business_suite_manual") ? `<button id="soUnmarkBs" title="Removes the mark only. If it is still scheduled in Business Suite, delete it there too.">Undo mark (back to draft)</button>` : ""}
    ${p.id && !res.some(([, r]) => ["scheduled", "published", "publishing", "bs_pending", "bs_scheduled"].includes(r.status)) ? `<button class="danger" id="soDel">Delete draft</button>` : ""}</div>`;
  const q = s => side.querySelector(s);
  q("#soClose").onclick = async () => { if (SO.autoT) await autoSave(); side.classList.remove("on"); SO.post = null };
  const capEl = q("#so_caption");
  const upd = () => { collect(); counts(); phones(); const mt = q("#soMacTime"); if (mt) mt.textContent = isStory(p) ? (p.when ? "Goes out " + bothTimes(p.when) : "") : macNote(p.when) };
  side.oninput = e => { if (e.target.matches("input[type=text], textarea, input[type=datetime-local]") && !e.target.closest(".so-lp")){ upd(); if (!ro) scheduleAutoSave() } };
  side.onchange = e => { if (e.target.matches("input[type=checkbox]")){ collect(); drawEditor(); if (!ro) scheduleAutoSave() } };
  q("#soFmt").onclick = e => { const fm = e.target.closest("[data-f]"); if (!fm || ro) return; collect();
    if (fm.dataset.f === "story" && !story){ p.format = "story"; p.channels = p.channels.filter(c => c !== "linkedin"); if (!p.channels.length) p.channels = ["instagram", "facebook"] }
    else if (fm.dataset.f === "post" && story){ p.format = "" }
    else return;
    collect(); drawEditor(); scheduleAutoSave() };
  if (q("#soTabs")) q("#soTabs").onclick = e => { const t = e.target.dataset.tab; if (!t) return; collect(); SO.tab = t; drawEditor() };
  side.querySelectorAll("[data-rm]").forEach(b => b.onclick = () => { collect(); p.media.splice(+b.dataset.rm, 1); drawEditor(); scheduleAutoSave() });
  side.querySelectorAll("[data-left]").forEach(b => b.onclick = () => { collect(); const i = +b.dataset.left; [p.media[i - 1], p.media[i]] = [p.media[i], p.media[i - 1]]; drawEditor(); scheduleAutoSave() });
  side.querySelectorAll("[data-right]").forEach(b => b.onclick = () => { collect(); const i = +b.dataset.right; [p.media[i + 1], p.media[i]] = [p.media[i], p.media[i + 1]]; drawEditor(); scheduleAutoSave() });
  if (q("#soFile")) q("#soFile").onchange = e => addFiles([...e.target.files]);
  side.querySelectorAll("[data-checkagain]").forEach(b => b.onclick = async () => { b.disabled = true;
    try { const r = await sapi("check_again", {id: p.id, channel: b.dataset.checkagain}); SO.post = r.post; toast(r.message); drawEditor(); loadCalendar() } catch(e) { b.disabled = false; toast(e.message) } });
  if (q("#soQuick")) q("#soQuick").onclick = async e => { const t = e.target.closest("[data-qt]"), aq = e.target.closest("[data-addq]");
    if (t){ collect(); p.when = t.dataset.qt; drawEditor(); scheduleAutoSave() }
    if (aq){ collect(); const r = await saveDraft(false); if (!r) return; try { SO.post = await sapi("add_to_queue", {id: r.id}); toast("Next free slot: " + fmtDate(SO.post.when) + ". Press Schedule to make it real."); drawEditor(); loadCalendar() } catch(err) { toast(err.message) } } };
  if (!SO.quick && !ro) sapi("quick_times?" + qs({channels: p.channels.join(",")})).then(x => { SO.quick = x; if (SO.post === p) drawEditor() }).catch(() => { SO.quick = [] });
  if (q("#soApprove")) q("#soApprove").onclick = async () => { collect(); await saveDraft(false); try { SO.post = await sapi("approve", {id: SO.post.id, pressed: "user"}); toast("Approved"); drawEditor() } catch(e) { toast(e.message) } };
  if (q("#soTpl")) q("#soTpl").onchange = e => { const t = ((SO.lib || {}).templates || []).find(x => x.id === e.target.value); if (!t) return; collect();
    for (const k of ["caption", "hashtags", "link", "first_comment"]) if (t[k]) p[k] = t[k]; SO.tab = "all"; drawEditor() };
  if (q("#soHs")) q("#soHs").onchange = e => { const t = ((SO.lib || {}).hashtag_sets || []).find(x => x.id === e.target.value); if (!t) return; collect();
    p.hashtags = [...new Set((p.hashtags + " " + t.tags).split(/[\s,]+/).filter(Boolean))].join(" "); drawEditor() };
  if (q("#soSaveTpl")) q("#soSaveTpl").onclick = async () => { collect(); const name = prompt("Template name:", p.title || ""); if (!name) return;
    try { await sapi("library_save", {kind: "templates", item: {name, caption: p.caption, hashtags: p.hashtags, link: p.link, first_comment: p.first_comment}}); SO.lib = await sapi("library"); toast("Template saved"); drawEditor() } catch(e) { toast(e.message) } };
  side.querySelectorAll("[data-tag]").forEach(b => b.onclick = () => { collect(); const t = b.dataset.tag.replace(/^#/, ""); if (!p.hashtags.split(/[\s,]+/).map(x => x.replace(/^#/, "")).includes(t)) p.hashtags = (p.hashtags + " " + t).trim(); drawEditor() });
  if (q("#soSave")) q("#soSave").onclick = () => saveDraft(true);
  if (q("#soNow")) q("#soNow").onclick = postNow;
  if (q("#soSched")) q("#soSched").onclick = scheduleIt;
  if (q("#soCancel")) q("#soCancel").onclick = cancelIt;
  if (q("#soBs")) q("#soBs").onclick = sendToBs;
  if (q("#soDelLive")) q("#soDelLive").onclick = deleteLive;
  const markBs = async undo => { if (SO.autoT) await autoSave();
    if (!confirm(undo ? "Put this back to draft in Studio? If it is still scheduled in Meta Business Suite, delete it there too." : "Mark this as already scheduled in Meta Business Suite? Studio will show it as planned and won't schedule or send it again. Nothing is sent to Meta.")) return;
    try { const r = await sapi("mark_bs", {id: p.id, undo}); SO.post = r.post; toast(r.message); drawEditor(); loadCalendar() } catch(e) { toast(e.message) } };
  if (q("#soMarkBs")) q("#soMarkBs").onclick = () => markBs(false);
  if (q("#soUnmarkBs")) q("#soUnmarkBs").onclick = () => markBs(true);
  if (q("#soDel")) q("#soDel").onclick = async () => { if (!confirm("Delete this draft from Studio? Nothing is posted or changed on any channel.")) return;
    try { await sapi("delete_draft", {id: p.id}); side.classList.remove("on"); SO.post = null; await loadState(); draw() } catch(e) { toast(e.message) } };
  if (q("#soLinks")) q("#soLinks").onclick = async () => { q("#soChecks").innerHTML = `<div class="hint">Checking links ...</div>`;
    try { const r = await sapi("post?" + qs({id: p.id, links: "1"})); p.check = r.check; q("#soChecks").innerHTML = checksHTML(p.check) } catch(e) { toast(e.message) } };
  counts(); phones();
  if (capEl && !ro) capEl.focus();
}
// ---- story sets: frames and their link stickers, at most one per frame (x, y = the sticker's centre, fractions of
// 1080x1920). A link keeps its frame's file (media_id), so it follows the frame when frames move and goes with it ----
const slinks = p => p.story_links || (p.story_links = []);
const linkAt = (p, i) => slinks(p).find(l => l.frame === i) || null;
function syncLinks(p){  // as _social_store.sync_links
  const ids = (p.media || []).map(m => m.media_id), used = new Set(), out = [];
  for (const l of slinks(p)){
    let fr = l.frame, mid = l.media_id;
    if (mid){ if (!(fr != null && ids[fr] === mid && !used.has(fr))){ fr = ids.findIndex((x, k) => x === mid && !used.has(k)); if (fr < 0) continue } }
    else if (ids.length){ fr = fr == null ? ids.length - 1 : fr; mid = ids[fr] || "" }
    if (used.has(fr)) continue;
    used.add(fr); out.push({...l, frame: fr, media_id: mid || ""});
  }
  p.story_links = out.sort((a, b) => (a.frame ?? 99) - (b.frame ?? 99));
}
function setLink(p, i, part){  // add or change the link on frame i (a new one sits centred, near the bottom)
  const cur = linkAt(p, i);
  if (cur) Object.assign(cur, part);
  else slinks(p).push({frame: i, media_id: ((p.media || [])[i] || {}).media_id || "", url: "", text: "", x: 0.5, y: LINK_Y, ...part});
  syncLinks(p);
}
const dropLink = (p, i) => { p.story_links = slinks(p).filter(l => l.frame !== i) };
const firstLink = p => { const l = slinks(p).find(x => x.frame != null); return l ? l.frame : 0 };
const shortUrl = u => { try { const x = new URL(u); return (x.hostname.replace(/^www\./, "") + x.pathname).replace(/\/$/, "").slice(0, 48) } catch(e) { return String(u).slice(0, 48) } };
function storyRows(p, ro, dis){
  const m = p.media || [];
  return `<div class="so-row"><label>Frames: 1-10, in order. Vertical JPG or PNG (1080x1920) or MP4 / MOV of 3-60 s, up to 100 MB. A blue ring = the frame has a link.</label>
      <div class="so-media" id="soMedia">${m.map((x, i) => `<div class="so-mi ${linkAt(p, i) ? "lk" : ""}" title="Frame ${i + 1}${linkAt(p, i) ? " (has a link)" : ""}">${x.kind === "image" ? `<img src="${esc(mediaUrl(x.media_id))}" alt="">` : `<video src="${esc(mediaUrl(x.media_id))}#t=0.1" muted playsinline preload="metadata" title="${esc(x.name || "Video")}"></video>`}<span class="n">${i + 1}</span>${ro ? "" : `<button class="x" data-rm="${i}" title="Remove" aria-label="Remove frame ${i + 1}">x</button>${i ? `<button class="l" data-left="${i}" title="Move earlier" aria-label="Move frame ${i + 1} earlier">‹</button>` : ""}${i < m.length - 1 ? `<button class="r" data-right="${i}" title="Move later" aria-label="Move frame ${i + 1} later">›</button>` : ""}`}</div>`).join("") || `<span class="hint" style="margin:0">No frames yet.</span>`}</div>
      ${ro || m.length >= 10 ? "" : `<input type="file" id="soFile" accept=".jpg,.jpeg,.png,.mp4,.mov" multiple style="margin-top:6px">`}</div>`;
}
// the link of the frame shown on the phone: add / remove it, its URL (free, a trip, or one already used in the set), its text
function linkPanelHTML(p, i, ro){
  if (!(p.media || []).length) return "";
  const l = linkAt(p, i), dis = ro ? "disabled" : "";
  if (!l) return `<div class="so-lp"><div class="hd"><span>No link on frame ${i + 1}</span>${ro ? "" : `<button data-lpadd aria-label="Add a link to frame ${i + 1}">+ Add link</button>`}</div></div>`;
  const others = [...new Set(slinks(p).filter(x => x.frame !== i && x.url).map(x => x.url))].filter(u => u !== l.url);
  const n = [...(l.text || "")].length;
  return `<div class="so-lp"><div class="hd"><b>Link on frame ${i + 1}</b>${ro ? "" : `<button class="link danger" data-lprm aria-label="Remove the link from frame ${i + 1}">Remove link</button>`}</div>
    <label>Link URL<span class="row"><input type="text" data-lpurl value="${esc(l.url || "")}" placeholder="https://..." aria-label="Link URL for frame ${i + 1}" ${dis}>${ro ? "" : `<button data-lptrip>Link to a trip</button>`}</span></label>
    ${others.length && !ro ? `<div class="qp"><span>Used in this set:</span>${others.map(u => `<button class="chip" data-lpuse="${esc(u)}" title="${esc(u)}">${esc(shortUrl(u))}</button>`).join("")}</div>` : ""}
    <div class="trk" data-lptrk aria-live="polite"></div>
    <label>Sticker text (up to 25; empty = the link's domain)<input type="text" data-lptext maxlength="25" value="${esc(l.text || "")}" placeholder="See this trip" aria-label="Sticker text for frame ${i + 1}" ${dis}></label>
    <div class="so-cnt ${n > 25 ? "over" : ""}" data-lpcnt>${n}/25</div></div>`;
}
// onChange("type"): a field is being typed in (redraw the phone only); onChange("set"): redraw the panel too
// get() -> the post as it is now (a save can replace the object while the panel is open)
function wireLinkPanel(el, get, i, onChange){
  const q = x => el.querySelector(x);
  trackInto(q("[data-lptrk]"), get, () => (linkAt(get(), i) || {}).url, i);
  const trk = () => trackInto(q("[data-lptrk]"), get, () => (linkAt(get(), i) || {}).url, i);
  if (q("[data-lpadd]")) q("[data-lpadd]").onclick = () => { setLink(get(), i, {}); onChange("set"); const u = el.querySelector("[data-lpurl]"); if (u) u.focus() };
  if (q("[data-lprm]")) q("[data-lprm]").onclick = () => { dropLink(get(), i); onChange("set") };
  if (q("[data-lpurl]")) q("[data-lpurl]").oninput = e => { setLink(get(), i, {url: e.target.value.trim()}); onChange("type"); trk() };
  if (q("[data-lptext]")) q("[data-lptext]").oninput = e => { setLink(get(), i, {text: e.target.value}); const c = q("[data-lpcnt]"), n = [...e.target.value].length; c.textContent = n + "/25"; c.classList.toggle("over", n > 25); onChange("type") };
  el.querySelectorAll("[data-lpuse]").forEach(b => b.onclick = () => { setLink(get(), i, {url: b.dataset.lpuse}); onChange("set") });
  if (q("[data-lptrip]")) q("[data-lptrip]").onclick = () => tripPicker(t => { const cur = linkAt(get(), i) || {};
    setLink(get(), i, {url: t.url, ...(cur.text ? {} : {text: "See this trip"})}); onChange("set") });
}
// ---- tracked links: the engine adds the UTMs (story_track); the URL you typed stays clean ----
const trackFields = p => ({title: p.title || "", channels: p.channels || [], campaign: p.campaign || "", utm: p.utm !== false, format: "story"});
function trackInto(box, get, url, frame){
  if (!box) return;
  clearTimeout(box._t);
  box._t = setTimeout(async () => {
    const u = url(); if (!u){ box.innerHTML = ""; return }
    let r; try { r = await sapi("story_track", {...trackFields(get()), url: u, frame}) } catch(e) { box.innerHTML = ""; return }
    if (!r.on){ box.innerHTML = `<div class="off">Tracking is off: no UTMs are added (SoMe settings &gt; Trackable links, or this set's Trackable link).</div>`; return }
    box.innerHTML = Object.entries(r.urls).map(([c, x]) => `<div class="row1"><span class="lab">Tracked link${Object.keys(r.urls).length > 1 ? ", " + esc(CH[c]) : ""}:</span>
        <code title="${esc(x)}">${esc(x)}</code><button class="ghost" data-copy="${esc(x)}" aria-label="Copy the tracked link${Object.keys(r.urls).length > 1 ? " for " + esc(CH[c]) : ""}">Copy</button></div>`).join("")
      + `<div class="note">UTM added automatically (campaign ${esc(r.campaign)}).</div>`;
    box.querySelectorAll("[data-copy]").forEach(b => b.onclick = async () => { try { await navigator.clipboard.writeText(b.dataset.copy); toast("Tracked link copied") } catch(e) { toast("Could not copy: select the link and copy it") } });
  }, 250);
}
// ---- "Link to a trip": the trip feed (Setup > Advanced), kept by the engine; Refresh reads it again ----
const money = (v, cur) => v == null ? "" : new Intl.NumberFormat("en-GB", {style: "currency", currency: cur || "USD", maximumFractionDigits: 0}).format(v);
const tripDate = d => d ? new Date(d + "T12:00").toLocaleDateString("en-GB", {weekday: "short", day: "numeric", month: "short", year: "numeric"}) : "";
async function tripPicker(onPick){
  showDialog("Link to a trip", `<div class="empty">Loading trips ...</div>`, [["Close", () => dlg.close()]]);
  const load = async refresh => { const b = document.getElementById("soTpR"); if (b){ b.disabled = true; b.textContent = "Reading ..." }
    try { SO.trips = await sapi("trips" + (refresh ? "?refresh=1" : "")) } catch(e) { SO.trips = {trips: [], error: e.message} } paint() };
  const paint = () => {
    const T = SO.trips, dests = [...new Set(T.trips.map(t => t.destination).filter(Boolean))].sort(), B = document.getElementById("dlgB"); if (!B) return;
    B.innerHTML = `<div class="so-tpbar"><select id="soTpD" aria-label="Destination"><option value="">All destinations</option>${dests.map(d => `<option value="${esc(d)}" ${SO.tpD === d ? "selected" : ""}>${esc(d)}</option>`).join("")}</select>
        <input type="search" id="soTpQ" placeholder="Search title, vessel or date" aria-label="Search trips" value="${esc(SO.tpQ || "")}"><button id="soTpR" title="Read the trip feed again">Refresh</button></div>
      <p class="hint" style="margin:6px 0">${T.trips.length} trips from the trip feed${T.fetched_at ? ", read " + esc(fmtDate(T.fetched_at)) : ""}. Prices as the feed gives them.</p>
      ${T.error ? `<div class="so-prob">${esc(T.error)}</div>` : ""}<div class="so-tplist" id="soTpL" role="list"></div>`;
    const list = () => { const d = SO.tpD || "", qq = (SO.tpQ || "").toLowerCase().trim();
      const rows = T.trips.map((t, k) => [t, k]).filter(([t]) => (!d || t.destination === d) && (!qq || `${t.title} ${t.vessel} ${t.date} ${tripDate(t.date)}`.toLowerCase().includes(qq)));
      document.getElementById("soTpL").innerHTML = rows.map(([t, k]) => `<button class="so-tp" data-tp="${k}" role="listitem" title="${esc(t.url)}">${t.image ? `<img src="${esc(t.image)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : `<span class="noimg"></span>`}
          <span class="tt"><b>${esc(t.title)}</b><span>${esc([t.destination, tripDate(t.date)].filter(Boolean).join(" · "))}</span></span>
          <span class="pr">${t.sale_price != null ? `<b>${esc(money(t.sale_price, t.currency))}</b> <s>${esc(money(t.price, t.currency))}</s>` : esc(money(t.price, t.currency))}</span></button>`).join("")
        || `<div class="empty">No trips${qq || d ? " match" : " in the feed"}.</div>` };
    list();
    document.getElementById("soTpD").onchange = e => { SO.tpD = e.target.value; list() };
    document.getElementById("soTpQ").oninput = e => { SO.tpQ = e.target.value; list() };
    document.getElementById("soTpR").onclick = () => load(true);
    document.getElementById("soTpL").onclick = e => { const b = e.target.closest("[data-tp]"); if (!b) return; dlg.close(); onPick(T.trips[+b.dataset.tp]) };
    const qi = document.getElementById("soTpQ"); if (qi) qi.focus();
  };
  if (SO.trips && !SO.trips.error) paint(); else await load(false);
}
// ---- the story phone: one preview for the Stories view and the editor. Instagram-style bars, account row, frames you
// step through (click the left / right half, the arrows, or Left / Right on the focused phone), play (5 s per image),
// and the link sticker on the link frame, dragged straight on the phone when it can be edited ----
const PH = {};  // phone key -> {i: frame shown, play, timer}
const inZone = (z, x, y) => x >= z.x[0] && x <= z.x[1] && y >= z.y[0] && y <= z.y[1];
const inSafe = (x, y) => inZone(STORY_SAFE, x, y);
// -> [message, soft]: a problem (red) off the frame or on the bars, a warning (amber) close to them, "" when fine
function zoneMsg(x, y){
  if (!inSafe(x, y)) return [y < STORY_SAFE.y[0] ? "Under the progress bar and account row: drag it down." : y > STORY_SAFE.y[1] ? "Under Instagram's bottom bar, where a tap hits the bar and not the link: drag it up." : "Off the side of the frame: drag it further in.", false];
  if (y > STORY_COMFORT.y[1]) return ["Close to Instagram's bottom bar: check it on a phone.", true];
  if (y < STORY_COMFORT.y[0]) return ["Close to the progress bar: check it on a phone.", true];
  if (x < STORY_COMFORT.x[0] || x > STORY_COMFORT.x[1]) return ["Close to the edge: check it on a phone.", true];
  return ["", false];
}
const SNAP = 0.02;  // dragging within 2% of a centre line snaps to it
const posShort = (x, y) => `${x === 0.5 ? "Centred" : Math.round(x * 100) + "% across"}, ${y === 0.5 ? "middle" : Math.round(y * 100) + "% down"}`;
function linkLabel(lk){ let host = ""; try { host = lk && lk.url ? new URL(lk.url).hostname.replace(/^www\./, "") : "" } catch(e) {} return (lk && lk.text) || host || "Link" }
const LINK_SVG = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 14a4.5 4.5 0 0 0 6.4 0l3-3a4.5 4.5 0 0 0-6.4-6.4l-1.2 1.2"/><path d="M14 10a4.5 4.5 0 0 0-6.4 0l-3 3a4.5 4.5 0 0 0 6.4 6.4l1.2-1.2"/></svg>`;
function phoneHTML(p, key, o){
  const m = p.media || [], st = PH[key] || (PH[key] = {i: firstLink(p), play: false});
  if (st.i >= m.length) st.i = Math.max(0, m.length - 1);
  const f = m[st.i], lk = linkAt(p, st.i) || {}, onLink = !!linkAt(p, st.i);
  const x = lk.x ?? 0.5, y = lk.y ?? 0.5, out = onLink && !inSafe(x, y), [zm, soft] = onLink ? zoneMsg(x, y) : ["", false];
  const ig = (SO.state && SO.state.meta && SO.state.meta.ig_username) || "Instagram";
  const media = !f ? `<div class="none">No frames yet</div>` : f.kind === "image" ? `<img src="${esc(mediaUrl(f.media_id))}" alt="Frame ${st.i + 1}">`
    : `<video src="${esc(mediaUrl(f.media_id))}" muted playsinline preload="metadata" ${st.play ? "autoplay" : ""}></video>`;
  const one = o.single != null;
  return `<div class="so-ph ${o.big ? "big" : ""} ${one ? "sm" : ""} ${o.mini ? "mini" : ""} ${o.pane ? "selv" : ""}" data-ph="${esc(key)}" tabindex="0" role="group" aria-roledescription="story preview"
      aria-label="${esc((p.title || "Story set") + `: frame ${st.i + 1} of ${m.length}.` + (one ? "" : " Left and right arrow keys change the frame."))}">
    <div class="so-phs">${media}
      <div class="bars" aria-hidden="true">${m.map((_, j) => `<span class="${j < st.i ? "done" : j === st.i ? "cur" + (st.play ? " run" : "") : ""}"><i></i></span>`).join("")}</div>
      <div class="ldots" aria-hidden="true">${m.map((_, j) => `<span class="${linkAt(p, j) ? "on" : ""}"></span>`).join("")}</div>
      <div class="acct"><span class="av"></span><span>${esc(ig)}</span><span class="tm">${esc(p.when ? hmIn(p.when, ptz()) : "")}</span></div>
      <span class="band top" aria-hidden="true">progress bar</span><span class="band bot" aria-hidden="true">Instagram bottom bar: links can't be tapped here</span>
      <span class="guide v" aria-hidden="true"></span><span class="guide h" aria-hidden="true"></span>
      ${onLink ? `<span class="stk ${o.edit ? "edit" : ""} ${out ? "out" : ""}" data-stk style="left:${x * 100}%;top:${y * 100}%" ${o.edit ? `title="Drag to place the link sticker"` : ""}>${LINK_SVG}<span>${esc(linkLabel(lk))}</span></span>` : ""}
      ${one ? "" : `<button class="nav prev" data-phnav="-1" aria-label="Previous frame" ${st.i > 0 ? "" : "disabled"}>‹</button>
      <button class="nav next" data-phnav="1" aria-label="Next frame" ${st.i < m.length - 1 ? "" : "disabled"}>›</button>`}
      ${m.length ? `<span class="fno">${st.i + 1}/${m.length}${onLink ? " · link" : ""}</span>` : ""}
      ${!one && (m.length > 1 || (f && f.kind === "video")) ? `<button class="play" data-phplay aria-pressed="${st.play}" aria-label="${st.play ? "Pause" : "Play"} the story">${st.play ? "Pause" : "Play"}</button>` : ""}
    </div>${onLink && !o.mini ? `<div class="so-phf"><span data-phpos>${esc(posShort(x, y))}</span>${o.edit ? `<button data-phcentre aria-label="Centre the link sticker horizontally" ${x === 0.5 ? "disabled" : ""}>Centre horizontally</button>` : ""}</div>` : ""}
    ${o.mini ? `<div data-phw hidden></div>` : `<div class="so-phw ${soft ? "soft" : ""}" data-phw role="status">${esc(zm)}</div>`}</div>`;
}
// o: {get() -> the post, edit (stickers can be dragged), big, onMove(frame, x, y), onFrame(frame) after each draw}
function mountPhone(box, key, o){
  if (!box) return;
  const st = PH[key] || {}; clearTimeout(st.timer);
  const p = o.get(); if (!p) return;
  if (o.single != null) PH[key] = {i: o.single, play: false};  // one frame = one story post: no stepping
  box.innerHTML = phoneHTML(p, key, o);
  const ph = box.querySelector(".so-ph"), stage = box.querySelector(".so-phs");
  const go = n => { const s2 = PH[key], ni = s2.i + n; if (ni < 0 || ni >= (o.get().media || []).length) return;
    s2.i = ni; mountPhone(box, key, o); const nph = box.querySelector(".so-ph"); if (nph) nph.focus({preventScroll: true}) };
  let moved = false;
  stage.onclick = e => {
    if (moved){ moved = false; return }
    if (o.single != null){ if (o.onTap && !e.target.closest("[data-phcentre]")) o.onTap(); return }
    const nav = e.target.closest("[data-phnav]"), play = e.target.closest("[data-phplay]");
    if (play){ PH[key].play = !PH[key].play; if (PH[key].play && PH[key].i >= (o.get().media || []).length - 1 && (o.get().media || []).length > 1) PH[key].i = 0; mountPhone(box, key, o); return }
    if (nav) return go(+nav.dataset.phnav);
    if (e.target.closest("[data-stk]")) return;
    const r = stage.getBoundingClientRect(); go(e.clientX - r.left < r.width / 2 ? -1 : 1);
  };
  if (o.single == null) ph.onkeydown = e => { if (e.key === "ArrowLeft"){ e.preventDefault(); go(-1) } else if (e.key === "ArrowRight"){ e.preventDefault(); go(1) } };
  // play: images 5 s each, videos until they end
  if (PH[key].play){
    const f = (p.media || [])[PH[key].i], vid = stage.querySelector("video");
    const next = () => { if (!document.body.contains(box) || !PH[key].play) return; if (PH[key].i < (o.get().media || []).length - 1){ PH[key].i++; mountPhone(box, key, o) } else { PH[key].play = false; mountPhone(box, key, o) } };
    if (f && f.kind === "video" && vid){ vid.onended = next; vid.onloadedmetadata = () => { const b = stage.querySelector(".bars .cur"); if (b && vid.duration) b.style.setProperty("--dur", vid.duration + "s") } }
    else PH[key].timer = setTimeout(next, 5000);
  }
  const cb = box.querySelector("[data-phcentre]");
  if (cb) cb.onclick = () => { const l = linkAt(o.get(), PH[key].i) || {}; o.onMove(PH[key].i, 0.5, l.y ?? LINK_Y) };
  if (o.onFrame) o.onFrame(PH[key].i);
  const stk = stage.querySelector("[data-stk]"); if (!stk || !o.edit) return;
  let drag = false, sx = 0, sy = 0;
  const gv = stage.querySelector(".guide.v"), gh = stage.querySelector(".guide.h");
  const at = e => { const r = stage.getBoundingClientRect();
    let x = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y = Math.min(1, Math.max(0, (e.clientY - r.top) / r.height));
    if (Math.abs(x - 0.5) < SNAP) x = 0.5;
    if (Math.abs(y - 0.5) < SNAP) y = 0.5;
    return [x, y] };
  stk.onpointerdown = e => { drag = true; sx = e.clientX; sy = e.clientY; stk.setPointerCapture(e.pointerId); ph.classList.add("dragging"); e.preventDefault(); e.stopPropagation() };
  stk.onpointermove = e => { if (!drag) return; const [x, y] = at(e);
    stk.style.left = x * 100 + "%"; stk.style.top = y * 100 + "%"; stk.classList.toggle("out", !inSafe(x, y));
    gv.classList.toggle("on", x === 0.5); gh.classList.toggle("on", y === 0.5);
    const [zm, soft] = zoneMsg(x, y), w = box.querySelector("[data-phw]"); w.textContent = zm; w.classList.toggle("soft", soft);
    const ps = box.querySelector("[data-phpos]"); if (ps) ps.textContent = posShort(x, y);
    if (o.onDrag) o.onDrag(x, y) };
  stk.onpointerup = e => { if (!drag) return; drag = false; ph.classList.remove("dragging"); gv.classList.remove("on"); gh.classList.remove("on");
    moved = Math.abs(e.clientX - sx) + Math.abs(e.clientY - sy) > 2;
    if (!moved) return;
    const [x, y] = at(e); o.onMove(PH[key].i, Math.round(x * 1000) / 1000, Math.round(y * 1000) / 1000) };
}
function storyPreview(p){
  return `<div class="so-story"><div data-phbox="ed"></div>
    <div class="so-sfi"><div data-lpbox></div>
      <p>Step through the frames (click the left or right half, or the arrow keys). Each frame can have one link sticker: drag it where it should sit. Business Suite starts it in the middle; the browser agent drags it to this spot.</p>
      <p id="soPos"></p>
      <p class="hint" style="margin:0">On ${esc(p.channels.map(c => CH[c]).join(" and ") || "no channel")}. Goes out ${esc(bothTimes(p.when))}. Stories have no caption.</p></div></div>`;
}
const posText = (x, y) => `Sticker centre: ${x === 0.5 ? "centred horizontally" : Math.round(x * 100) + "% across"}, ${Math.round(y * 100)}% down (${Math.round(x * 1080)} x ${Math.round(y * 1920)} px on 1080x1920)`;
function wireStoryDrag(el){
  const p = SO.post, key = "ed:" + (p.id || "new"), ro = locked(p), box = el.querySelector("[data-phbox]");
  let shown = -1;
  const pos = i => { const l = linkAt(SO.post, i), x = el.querySelector("#soPos"); if (x) x.textContent = l ? posText(l.x, l.y) : "" };
  const panel = i => { const b = el.querySelector("[data-lpbox]"); b.innerHTML = linkPanelHTML(SO.post, i, ro); pos(i);
    wireLinkPanel(b, () => SO.post, i, kind => { phone(); if (kind === "set") panel(i); scheduleAutoSave() }) };
  const phone = () => mountPhone(box, key, {get: () => SO.post, edit: !ro, big: true,
    onFrame: i => { if (i !== shown){ shown = i; panel(i) } },
    onDrag: (x, y) => { const e2 = el.querySelector("#soPos"); if (e2) e2.textContent = posText(x, y) },
    onMove: (i, x, y) => { setLink(SO.post, i, {x, y}); phone(); pos(i); scheduleAutoSave() }});
  phone();
}
function checksHTML(c){
  if (!c) return `<div class="hint">Save the draft to run the checks.</div>`;
  if (!c.problems.length && !c.warnings.length) return `<div class="so-okk">All checks passed.</div>`;
  return c.problems.map(x => `<div class="so-prob">${esc(x)}</div>`).join("") + c.warnings.map(x => `<div class="so-warn">${esc(x)}</div>`).join("");
}
function collect(){
  const p = SO.post, side = byId("soSide"); if (!p || !side) return;
  const v = id => { const e = side.querySelector("#" + id); return e ? e.value : null };
  for (const k of ["title", "hashtags", "link", "first_comment", "alt_text", "location", "campaign"]){ const x = v("so_" + k); if (x !== null) p[k] = x }
  const w = v("so_when"); if (w !== null){ const d = w ? fromZone(w, ptz()) : null; p.when = d ? d.toISOString() : "" }
  const cap = v("so_caption"); if (cap !== null){ if (SO.tab === "all") p.caption = cap; else { p.captions = p.captions || {}; if (cap) p.captions[SO.tab] = cap; else delete p.captions[SO.tab] } }
  const chans = [...side.querySelectorAll("[data-chan]")]; if (chans.length) p.channels = chans.filter(c => c.checked).map(c => c.dataset.chan);
  const g = side.querySelector("#so_guest"); if (g) p.guest_photos = g.checked;
  const ap = side.querySelector("#so_appr"); if (ap) p.approval = ap.checked ? (p.approval || "needed") : "";
  const nt = v("so_note"); if (nt !== null) p.note = nt;
  const ut = side.querySelector("#so_utm"); if (ut) p.utm = ut.checked;
  const cs = side.querySelector("#so_consent"); if (cs) p.consent_confirmed = cs.checked;
  const reel = side.querySelector("#so_reel");
  if (p.format === "story"){
    syncLinks(p)  } else p.format = !p.media.length ? "text" : p.media.length > 1 ? "carousel" : p.media[0].kind === "video" ? (reel && reel.checked ? "reel" : "video") : "image";
  if (SO.tab !== "all" && !p.channels.includes(SO.tab)) SO.tab = "all";
}
const LIM = {facebook: 3000, instagram: 2200, linkedin: 3000};
function textFor(p, ch){
  let t = (p.captions || {})[ch] || p.caption || "";
  const tags = String(p.hashtags || "").replace(/,/g, " ").split(/\s+/).filter(x => x.replace(/#/g, "")).map(x => x.startsWith("#") ? x : "#" + x).join(" ");
  if (tags && !t.includes(tags)) t = (t.trimEnd() + "\n\n" + tags).trim();
  return t;
}
function counts(){
  const p = SO.post, el = document.getElementById("soCnt"); if (!el) return;
  el.innerHTML = p.channels.map(c => { const n = nChars(textFor(p, c)); return `<span class="${n > LIM[c] ? "over" : ""}">${CH[c]} ${n}/${LIM[c]}</span>` }).join(" · ")
    + (p.channels.includes("instagram") ? (() => { const n = nTags(textFor(p, "instagram")) + nTags(p.first_comment);
        return ` · <span class="${n > 30 ? "over" : ""}">${n}/30 hashtags${nTags(p.first_comment) ? " (with the first comment)" : ""}</span>` })() : "");
}
function phones(){
  const p = SO.post, el = document.getElementById("soPhones"); if (!el) return;
  if (isStory(p)){ el.innerHTML = storyPreview(p); return wireStoryDrag(el) }
  const m = p.media || [], first = m[0];
  const name = (SO.state && SO.state.meta && (SO.state.meta.page_name)) || "Master Liveaboards";
  const ig = (SO.state && SO.state.meta && SO.state.meta.ig_username) || "master_liveaboards";
  el.innerHTML = p.channels.map(c => {
    const md = first ? `<div class="md">${first.kind === "image" ? `<img src="${esc(mediaUrl(first.media_id))}" alt="${esc(p.alt_text)}">` : `<video src="${esc(mediaUrl(first.media_id))}#t=0.1" muted playsinline preload="metadata" aria-label="${c === "instagram" ? "Reel" : "Video"}"></video>`}${m.length > 1 ? `<span class="n">1/${m.length}</span>` : ""}</div>` : (c === "instagram" ? `<div class="md"><span>Needs an image or video</span></div>` : "");
    const link = c !== "instagram" && p.link ? `<div class="lk">${esc(p.link)}</div>` : "";
    return `<div class="so-phone ${c}"><div class="bar"></div><div class="ch">${CH[c]} preview</div><div class="hd"><span class="av"></span>${esc(c === "instagram" ? ig : name)}</div>
      ${c === "instagram" ? md + `<div class="cp"><b>${esc(ig)}</b> ${esc(textFor(p, c))}</div>` + (p.first_comment ? `<div class="cp sub">${esc(ig)} ${esc(p.first_comment)}</div>` : "")
        : `<div class="cp">${esc(textFor(p, c))}</div>` + md + link}</div>`;
  }).join("") || `<div class="hint">Tick a channel.</div>`;
}
async function addFiles(files){
  const p = SO.post; collect();
  for (const f of files){
    try {
      const data = await new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result); r.onerror = rej; r.readAsDataURL(f) });
      const m = await sapi("media", {filename: f.name, data});
      p.media.push({media_id: m.media_id, kind: m.kind, name: m.name});
    } catch(e) { toast(f.name + ": " + e.message) }
  }
  drawEditor(); scheduleAutoSave();
}
// ---- autosave: the open post is saved as a draft ~1s after each edit, without redrawing the editor ----
function soAutoTxt(t){ const x = document.getElementById("soAuto"); if (x) x.textContent = t }
function scheduleAutoSave(){
  const p = SO.post; if (!p || p.status === "published") return;
  clearTimeout(SO.autoT); soAutoTxt("Saving ..."); SO.autoT = setTimeout(autoSave, 1000);
}
function autoSave(){
  clearTimeout(SO.autoT); SO.autoT = null;
  const p = SO.post; if (!p) return SO.autoChain || Promise.resolve();
  collect();
  SO.autoChain = (SO.autoChain || Promise.resolve()).then(async () => {
    const body = {post: {...p, when: p.when || ""}, by: "you"}; if (p.id) body.id = p.id;
    try {
      const r = await sapi("save", body); p.id = r.id; p.check = r.check;
      if (SO.post === p){ soAutoTxt("Saved as draft"); const c = document.getElementById("soChecks"); if (c) c.innerHTML = checksHTML(p.check) }
      await loadState(); if (SO.view === "calendar") loadCalendar(); else if (SO.view === "stories") drawStories();
    } catch(e) { soAutoTxt("Not saved: " + e.message); toast(e.message) }
  });
  return SO.autoChain;
}
async function saveDraft(show){
  if (SO.autoT){ clearTimeout(SO.autoT); SO.autoT = null } await SO.autoChain;
  collect(); const p = SO.post;
  const body = {post: {...p}, by: "you"}; if (p.id) body.id = p.id;
  body.post.when = p.when || "";
  try { const r = await sapi("save", body); SO.post = r; if (show) toast("Draft saved"); drawEditor(); await loadState(); if (SO.view === "calendar") loadCalendar(); else if (SO.view === "stories") drawStories(); return r }
  catch(e) { toast(e.message); return null }
}
// When nothing ran (refused before any step), there is no progress list to show: just the plain answer and the problems.
function resultDialog(title, r, list, notTitle){
  const ran = r.results && Object.keys(r.results).length;
  showDialog(r.ok ? title : (notTitle || "Not done"), `${ran ? (list || "") : ""}<p>${esc(r.message || "")}</p>${(r.problems || []).map(x => `<div class="so-prob">${esc(x)}</div>`).join("")}
    ${r.results ? `<div class="so-res">${Object.entries(r.results).map(([c, x]) => `<div class="${x.error ? "so-prob" : "so-okk"}"><b>${esc(CH[c])}</b>: ${esc(stWord(x.status))}${x.url ? ` · <a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.url)}</a>` : ""}${x.error ? " · " + esc(x.error) : ""}</div>`).join("")}</div>` : ""}`, []);
}
async function confirmThen(title, html, label, fn){
  showDialog(title, html, [["Back", () => dlg.close()], [label, fn, "live"]]);
}
// [team reviews] in a team: what needs approval, and the one-line why, in the Post now / Schedule dialogs
const teamGate = id => window.TeamReviews ? TeamReviews.gate("social", "social", id) : Promise.resolve(null);
const teamSection = t => window.TeamReviews ? TeamReviews.section(t) : "";
const teamExtra = () => window.TeamReviews ? TeamReviews.extra() : {};
function teamWire(t){
  if (!window.TeamReviews) return;
  const bs = [...document.querySelectorAll("#dlgF .live")];
  const upd = () => bs.forEach(b => { b.disabled = !TeamReviews.ready(t) || !!(t && t.required && !t.count) });
  TeamReviews.wire(document.getElementById("dlgB"), null, upd); upd();
}
async function postNow(){
  const p = await saveDraft(false); if (!p) return;
  if (!p.check.ok) return resultDialog("", {ok: false, message: "Fix the problems first.", problems: p.check.problems}, "", "Not posted");
  const chs = p.channels.filter(c => !["published", "scheduled"].includes((p.results[c] || {}).status));
  const t = await teamGate(p.id);
  confirmThen("Post now?", `<p>This posts to <b>${esc(chs.map(c => CH[c]).join(", "))}</b> straight away${SO.state.test_mode ? " (test mode: nothing leaves the Mac)" : ""}.</p>
    ${chs.includes("instagram") ? `<p class="hint">Instagram fetches the files from a public address: Studio first puts them on media.mlmediahub.com.</p>` : ""}
    ${p.check.warnings.length ? `<p class="hint">Warnings:</p>${p.check.warnings.map(x => `<div class="so-warn">${esc(x)}</div>`).join("")}` : ""}${teamSection(t)}`, "Post now", async () => {
    sendNow(p.id, false);
  });
  teamWire(t);
}
function approvalDialog(r, then){
  showDialog("Needs approval", `<p>${esc(r.message)}</p>${r.note ? `<div class="so-consent"><b>Note:</b> ${esc(r.note)}</div>` : ""}`,
    [["Back", () => dlg.close()], ["Approve and continue", async () => { try { SO.post = await sapi("approve", {id: SO.post.id, pressed: "user"}); drawEditor(); then() } catch(e) { toast(e.message) } }, "primary"]]);
}
async function sendNow(id, again){
  try {
    const r = await withProgress("Posting", A + "post_now", {id, pressed: "user", confirm_repost: again, ...teamExtra()}, PROG);
    if (r.post){ SO.post = r.post; drawEditor() }
    if (r.needs_approval) return approvalDialog(r, () => sendNow(id, again));
    if (r.needs_confirm){
      showDialog("It may already be live", `<div class="so-warn">${esc(r.message)}</div><p class="hint">Open the channel and look for the post first. Posting again can make a double post.</p>`,
        [["Don't post", () => dlg.close()], ["Post again anyway", () => sendNow(id, true), "live"]]);
    } else resultDialog("Posted", r, await lastProgress(PROG), "Not posted");
  } catch(e) { toast(e.message) }
  await loadState(); draw();
}
// The dialog shows the engine's own answer (schedule_preview = what Schedule would do): its refusals, the checks, how each
// channel goes out and the shared calendar's clash warnings, before you confirm. It only offers what the engine accepts.
async function scheduleIt(){
  const p = await saveDraft(false); if (!p) return;
  if (!p.when) return toast("Pick a date and time first (or a quick pick)");
  if (p.approval === "needed") return approvalDialog({message: "This post is marked Needs approval: approve it first.", note: p.note}, scheduleIt);
  let pv; try { pv = await sapi("schedule_preview?" + qs({id: p.id})) } catch(e) { return toast(e.message) }
  const refused = Object.values(pv.refused || {}).flat();
  const needsSched = refused.some(x => x.includes("Studio's scheduler"));
  const go = chans => async () => {
    try { const r = await withProgress("Scheduling", A + "schedule", {id: p.id, pressed: "user", channels: chans, ...teamExtra()}, PROG);
      if (r.needs_approval) return approvalDialog(r, scheduleIt);
      resultDialog("Scheduled", r, await lastProgress(PROG), "Not scheduled"); if (r.post){ SO.post = r.post; drawEditor() } }
    catch(e) { toast(e.message) }
    await loadState(); draw();
  };
  const btns = [["Back", () => dlg.close()]];
  for (const o of pv.options || []) btns.push([o.label, go(o.channels), "live"]);
  const t = (pv.options || []).length ? await teamGate(p.id) : null;
  const mac = macNote(pv.when);
  const html = `<p>For <b>${esc(zoneTime(pv.when, pv.posting_tz || ptz()))}</b> (${esc(pv.posting_tz || ptz())}) on ${esc(pv.channels.map(c => CH[c]).join(", "))}.${mac ? `<br><span class="hint">${esc(mac)}</span>` : ""}</p>
    ${(pv.problems || []).length ? `<p class="hint">Fix these first:</p>${pv.problems.map(x => `<div class="so-prob">${esc(x)}</div>`).join("")}` : ""}
    ${refused.map(x => `<div class="so-prob">${esc(x)}</div>`).join("")}${needsSched ? `<button id="soOpenSet" style="margin:4px 0">Open SoMe settings</button>` : ""}
    ${Object.values(pv.how || {}).map(x => `<p class="hint">${esc(x)}</p>`).join("")}
    ${(pv.options || []).length ? "" : `<p class="hint">Nothing can be scheduled like this. Change the time or the channels, or use Post now at the time.</p>`}
    ${(pv.clashes || []).length ? `<p class="hint">Heads-up from the shared calendar (warnings only, nothing is stopped):</p>${pv.clashes.map(x => `<div class="so-warn">${esc(x.message)}</div>`).join("")}` : ""}
    ${(pv.warnings || []).length ? `<p class="hint">Warnings:</p>${pv.warnings.map(x => `<div class="so-warn">${esc(x)}</div>`).join("")}` : ""}${t ? teamSection(t) : ""}`;
  showDialog((pv.options || []).length ? "Schedule?" : "Not scheduled", html, btns);
  const os = document.getElementById("soOpenSet"); if (os) os.onclick = settingsDialog;
  if (t) teamWire(t);
}
// Send to Business Suite (story sets): Studio checks the set and marks it waiting; nothing is sent to Meta from Studio.
async function sendToBs(){
  const p = await saveDraft(false); if (!p) return;
  if (p.approval === "needed") return approvalDialog({message: "This story set is marked Needs approval: approve it first.", note: p.note}, sendToBs);
  if (!p.check.ok) return resultDialog("", {ok: false, message: "Fix the problems first.", problems: p.check.problems}, "", "Not sent");
  const chs = bsOpen(p), t = await teamGate(p.id);
  confirmThen("Send to Business Suite?", `<p>The story set (${(p.media || []).length} frame${(p.media || []).length === 1 ? "" : "s"}) for <b>${esc(chs.map(c => CH[c]).join(" and "))}</b> at <b>${esc(bothTimes(p.when))}</b>.</p>
    <p class="hint">Studio marks it <b>Waiting for Business Suite</b>. A browser agent then schedules it in Meta Business Suite, with the link sticker where you placed it, and marks it <b>Scheduled in Business Suite</b>. Nothing is sent to Meta from Studio. Cancel puts it back to draft.</p>
    ${p.check.warnings.length ? `<p class="hint">Warnings:</p>${p.check.warnings.map(x => `<div class="so-warn">${esc(x)}</div>`).join("")}` : ""}${teamSection(t)}`, "Send to Business Suite", async () => {
    try { const r = await sapi("send_to_bs", {id: p.id, pressed: "user", ...teamExtra()});
      if (r.needs_approval) return approvalDialog(r, sendToBs);
      resultDialog("Sent to Business Suite", r, "", "Not sent"); if (r.post){ SO.post = r.post; drawEditor() } }
    catch(e) { toast(e.message) }
    await loadState(); draw();
  });
  teamWire(t);
}
function cancelIt(){
  const p = SO.post;
  if (Object.values(p.results || {}).some(r => r.status === "bs_pending")){
    const bs = Object.entries(p.results || {}).filter(([, r]) => r.status === "bs_pending").map(([c]) => CH[c]);
    return confirmThen("Back to draft?", `<p>${esc(bs.join(" and "))} will no longer wait for Business Suite. The story set stays here as a draft.</p>
      <p class="hint">If the browser agent has already started in Business Suite, check Content &gt; Stories &gt; Scheduled there.</p>`, "Back to draft", async () => {
      try { const r = await sapi("cancel", {id: p.id, pressed: "user"}); resultDialog("Back to draft", r, "", "Not cancelled"); if (r.post){ SO.post = r.post; drawEditor() } }
      catch(e) { toast(e.message) } await loadState(); draw();
    });
  }
  const chs = Object.entries(p.results || {}).filter(([, r]) => r.status === "scheduled").map(([c]) => c);
  confirmThen("Cancel the schedule?", `<p>${esc(chs.map(c => CH[c]).join(", "))} will not go out. The post stays here as a draft.</p>`, "Cancel schedule", async () => {
    try { const r = await withProgress("Cancelling", A + "cancel", {id: p.id, pressed: "user"}, PROG); resultDialog("Cancelled", r, await lastProgress(PROG), "Not cancelled"); if (r.post){ SO.post = r.post; drawEditor() } }
    catch(e) { toast(e.message) } await loadState(); draw();
  });
}
function deleteLive(){
  const p = SO.post, chs = Object.entries(p.results || {}).filter(([c, r]) => r.status === "published" && c !== "instagram").map(([c]) => c);
  confirmThen("Delete the live post?", `<p>This deletes the post on the channel. It can't be undone.</p>${chs.map(c => `<label style="display:flex;gap:6px"><input type="checkbox" data-dl="${c}" checked> ${CH[c]}</label>`).join("")}
    <p class="hint">Instagram posts can't be deleted through the API: delete those in the Instagram app.</p>`, "Delete", async () => {
    const sel = [...document.querySelectorAll("[data-dl]")].filter(x => x.checked).map(x => x.dataset.dl); if (!sel.length) return toast("Tick a channel");
    try { const r = await withProgress("Deleting", A + "delete_post", {id: p.id, pressed: "user", channels: sel}, PROG); resultDialog("Deleted", r, await lastProgress(PROG), "Not deleted"); if (r.post){ SO.post = r.post; drawEditor() } }
    catch(e) { toast(e.message) } await loadState(); draw();
  });
}

// ---------- settings ----------
async function settingsDialog(){
  await loadState(); const s = SO.state, st = s.settings || {};
  showDialog("SoMe settings", `
    <div class="set-sec"><h3>Meta</h3>${s.meta && s.meta.page_name ? `<p>Facebook Page <b>${esc(s.meta.page_name)}</b> and Instagram <b>@${esc(s.meta.ig_username)}</b> are connected through the Studio Meta token. DiveTravel pages are not connected.</p>` : `<div class="so-prob">${esc(s.meta_error || "Meta not reachable")}</div>`}</div>
    <div class="set-sec"><h3>Scheduling</h3>
      <p class="hint">Facebook is always scheduled by Meta itself when the time is 10 minutes to 30 days ahead. Instagram and LinkedIn (and Facebook further ahead) need something of ours to publish at the time.</p>
      <label style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="soLocal" ${st.local_scheduler ? "checked" : ""}> <b>Let Studio on this Mac publish scheduled Instagram and LinkedIn posts while it is open</b></label>
      <div class="so-consent" id="soLocalNote" style="${st.local_scheduler ? "" : "display:none"}">The Mac must be on and Studio running at the scheduled time. If the Mac is asleep or Studio is closed, the post is <b>not</b> posted late: it shows as Missed, with a Post now button.
        <label style="display:flex;gap:6px;align-items:center;margin-top:6px">Still post up to <input type="number" id="soLate" min="0" max="240" value="${esc(st.late_minutes || 0)}" style="width:70px"> minutes late (0 = never)</label>
        ${s.scheduler_running ? "" : `<div class="hint" style="margin:4px 0 0">The scheduler thread starts with Studio (after a Studio restart).</div>`}</div>
      <label style="display:flex;gap:6px;align-items:center;margin-top:8px;color:var(--muted)"><input type="checkbox" id="soVps" disabled> ${esc(s.vps_parked || "VPS publisher: parked, not available yet. See the README")}</label></div>
    <div class="set-sec"><h3>Posting time zone</h3><p class="hint">Times in the post editor, quick picks, posting slots and the best time are in this zone. Email uses the same one (Setup &gt; Email &gt; Send timezone). This Mac is on ${esc(MAC_TZ || "an unknown zone")}.</p>
      <input type="text" id="soTz" list="soTzList" value="${esc(s.posting_tz || "Europe/London")}" style="width:260px"><datalist id="soTzList">${["Europe/London", "Europe/Copenhagen", "Europe/Berlin", "Asia/Bangkok", "Asia/Dubai", "America/New_York", MAC_TZ].filter((x, i, a) => x && a.indexOf(x) === i).map(z => `<option value="${esc(z)}">`).join("")}</datalist></div>
    <div class="set-sec"><h3>Posting slots (the queue)</h3><p class="hint">Weekly times per channel, for example "Tue 09:00, Thu 18:00". Add to queue picks the next free one.</p>
      ${CHS.map(c => `<div class="so-row"><label>${CH[c]}</label><input type="text" data-slots="${c}" value="${esc(((st.slots || {})[c] || []).join(", "))}" style="width:100%"></div>`).join("")}</div>
    <div class="set-sec"><h3>Trackable links</h3>
      ${["facebook", "linkedin"].map(c => `<label style="display:flex;gap:6px"><input type="checkbox" data-utm="${c}" ${(st.utm || {})[c] ? "checked" : ""}> Add UTMs to ${CH[c]} links</label>`).join("")}
      <label style="display:flex;gap:6px"><input type="checkbox" data-utm="story" ${(st.utm || {}).story !== false ? "checked" : ""}> Add UTMs to story link stickers (Instagram and Facebook stories)</label>
      <div class="so-row" style="margin-top:6px"><label>utm_campaign when a post has no name</label><input type="text" id="soCamp" value="${esc(st.utm_campaign || "")}"></div>
      <p class="hint">utm_source = the channel, utm_medium = social, utm_campaign = the post's name. Links that already have UTMs are left alone. Instagram has no clickable links in posts.<br>Story link stickers: utm_source = the channel, utm_medium = story, utm_campaign = the set's campaign (else this setting, else the set's name), utm_content = the day and frame (27dec-f3), utm_source_platform = marketing-studio, utm_creative_format = story-link. Kept to 200 characters, the most Instagram's sticker opens: the last two go first when a link is long. A UTM already on the link is kept as it is. The link you type stays clean; the UTMs are added when it goes out.</p></div>
    <div class="set-sec"><h3>LinkedIn</h3><p>${s.linkedin_connected ? "Connected." : "Not connected."}</p>
      <p class="hint"><b>Connect LinkedIn:</b> 1. Confirm the Master Liveaboards company page and who its admins are. 2. Create a LinkedIn developer app and apply for the Community Management API (LinkedIn approves it, this can take weeks). 3. A page admin signs in once to give the app w_organization_social. 4. Add the token and the page URN in Setup > LinkedIn (Access token, Organisation URN). Studio never shows the token.</p>
      <button id="soLiTest">Test connection</button> <span id="soLiOut" class="hint"></span></div>`, [["Close", () => dlg.close()], ["Save", saveSet, "primary"]]);
  document.getElementById("soLocal").onchange = e => { document.getElementById("soLocalNote").style.display = e.target.checked ? "" : "none" };
  // fields the team has set (Calendar > Team settings): read-only here
  const tf = s.team_fields || [], tsel = {slots:"[data-slots]", utm:"[data-utm]", utm_campaign:"#soCamp", late_minutes:"#soLate"};
  for (const k of tf) document.querySelectorAll(tsel[k] || "x-none").forEach(x => { x.disabled = true; x.title = "Set by your team"; });
  if (tf.length) document.querySelector(tsel[tf[0]] || "body").closest(".set-sec").insertAdjacentHTML("afterbegin", `<p class="hint"><b>Set by your team:</b> ${esc(tf.join(", ").replace(/_/g, " "))}. Owners and admins change these in Calendar &gt; Team settings.</p>`);
  document.getElementById("soLiTest").onclick = async () => { const o = document.getElementById("soLiOut"); o.textContent = "Checking ...";
    try { const r = await sapi("linkedin_test", {}); o.textContent = r.message } catch(e) { o.textContent = e.message } };
  async function saveSet(){
    const b = {local_scheduler: document.getElementById("soLocal").checked, late_minutes: +document.getElementById("soLate").value || 0,
      slots: Object.fromEntries([...document.querySelectorAll("[data-slots]")].map(x => [x.dataset.slots, x.value])),
      utm: Object.fromEntries([...document.querySelectorAll("[data-utm]")].map(x => [x.dataset.utm, x.checked])), utm_campaign: document.getElementById("soCamp").value,
      posting_tz: document.getElementById("soTz").value.trim()};
    for (const k of tf) delete b[k];
    try { await sapi("settings", b); toast("Saved"); dlg.close(); SO.quick = null; await loadState(); draw() } catch(e) { toast(e.message) }
  }
}

// ---------- Stories: review story sets as real story previews, fix the sticker, approve, send the approved ones ----------
const approved = p => p.approval === "approved" && p.approved_by === "you";
const storyState = p => p.status === "draft" ? (approved(p) ? "approved" : "draft") : p.status === "bs_pending" ? "waiting"
  : p.status === "bs_scheduled" ? "scheduled" : p.status === "bs_failed" ? "failed" : p.status;
const STORY_CHIP = {draft: ["draft", "Draft"], approved: ["approved", "Approved"], waiting: ["bs_pending", "Waiting for Business Suite"],
  scheduled: ["bs_scheduled", "Scheduled in Business Suite"], failed: ["failed", "Failed"]};
const storyChip = p => { const [c, t] = STORY_CHIP[storyState(p)] || [p.status, stWord(p.status)]; return `<span class="so-st ${esc(c)}">${esc(t)}</span>` };
const sendable = p => ["draft", "bs_failed"].includes(p.status) && approved(p) && p.when && p.check && p.check.ok;
const stLocked = p => Object.values(p.results || {}).some(r => ["bs_pending", "bs_scheduled", "scheduled", "publishing"].includes(r.status));
const stFilt = () => ({sf: SO.sf || "all", sq: SO.sq || "", sr: SO.sr || "upcoming"});
function storySets(){
  const {sq, sr} = stFilt(), today = new Date(); today.setHours(0, 0, 0, 0);
  return (SO.state.posts || []).filter(p => p.format === "story")
    .filter(p => sr === "all" || !p.when || new Date(p.when) >= today || ["draft", "bs_pending", "bs_failed"].includes(p.status))  // past: only what still needs you
    .filter(p => !sq || (p.title || "").toLowerCase().includes(sq.toLowerCase()))
    .sort((a, b) => (a.when || "9999").localeCompare(b.when || "9999"));
}
async function loadStories(){
  const main = byId("soMain"); if (!SO.state) main.innerHTML = `<div class="empty">Loading ...</div>`;
  await loadState(); drawStories();
}
function drawStories(){
  const main = byId("soMain"); if (SO.view !== "stories") return;
  const {sf, sq, sr} = stFilt(), all = storySets(), list = all.filter(p => sf === "all" || storyState(p) === sf);
  const n = k => all.filter(p => storyState(p) === k).length, ready = all.filter(sendable);
  const tz = ptz(), dayKey = p => p.when ? new Date(p.when).toLocaleDateString("en-GB", {timeZone: tz, weekday: "long", day: "numeric", month: "long", year: "numeric"}) : "No time yet";
  const groups = []; for (const p of list){ const k = dayKey(p); const g = groups.find(x => x[0] === k); if (g) g[1].push(p); else groups.push([k, [p]]) }
  main.innerHTML = `<div class="so-stbar" role="toolbar" aria-label="Story sets">
      <span class="cnt" id="soStCnt">${all.length} story set${all.length === 1 ? "" : "s"} · ${n("approved")} approved · ${n("waiting")} waiting · ${n("scheduled")} scheduled</span>
      <select id="soStRange" aria-label="Which story sets"><option value="upcoming" ${sr === "upcoming" ? "selected" : ""}>From today</option><option value="all" ${sr === "all" ? "selected" : ""}>All, also past</option></select>
      <select id="soStF" aria-label="Status">${[["all", "All statuses"], ["draft", "Draft"], ["approved", "Approved"], ["waiting", "Waiting for Business Suite"], ["scheduled", "Scheduled in Business Suite"], ["failed", "Failed"]].map(([v, t]) => `<option value="${v}" ${sf === v ? "selected" : ""}>${t}</option>`).join("")}</select>
      <input type="search" id="soStQ" placeholder="Search titles, e.g. Flash Sale" aria-label="Search story set titles" value="${esc(sq)}">
      <button class="primary" id="soStSend" ${ready.length ? "" : "disabled"} title="${ready.length ? "Sends every approved story set whose checks pass" : "Press Approve under a story set first: only approved sets go to Business Suite"}">${ready.length ? `Send approved to Business Suite (${ready.length})` : "Approve a story set to send it"}</button></div>
    <div class="so-stw"><div class="so-stl">${groups.map(([k, ps], gi) => `<section class="so-dsec" aria-label="${esc(k)}"><div class="so-dsech">
        <span class="so-sday">${esc(k)}${k !== "No time yet" ? ` <span class="tz">(${esc(tzCity(tz))} time)</span>` : ""}</span>
        <span class="cnt">${ps.length} set${ps.length === 1 ? "" : "s"} · ${ps.reduce((a, p) => a + (p.media || []).length, 0)} posts</span>
        <button class="ghost" data-daylink="${gi}" title="Put one link on every frame of every story set this day">Same link on all posts this day ...</button></div>
      ${ps.map(setHTML).join("")}</section>`).join("") || `<div class="empty">No story sets${sq || sf !== "all" ? " with these filters" : sr === "upcoming" ? " from today on" : ""}. Make one with New post, post type Story.</div>`}</div>
      <aside class="so-stp" id="soStP" aria-label="Selected post"></aside></div>`;
  const bar = main.querySelector(".so-stbar"); main.style.setProperty("--sth", (bar ? bar.offsetHeight : 0) + "px");
  SO.stDays = groups;
  if (SO.sel && !list.some(p => p.id === SO.sel.id)) SO.sel = null;
  for (const p of list) mountSet(p.id);
  drawSel();
  main.querySelectorAll("[data-daylink]").forEach(b => b.onclick = () => dayLink(+b.dataset.daylink));
  const q = id => main.querySelector(id);
  q("#soStRange").onchange = e => { SO.sr = e.target.value; drawStories() };
  q("#soStF").onchange = e => { SO.sf = e.target.value; drawStories() };
  q("#soStQ").oninput = e => { SO.sq = e.target.value; clearTimeout(SO.sqT); SO.sqT = setTimeout(() => { drawStories(); const x = byId("soStQ"); x.focus(); x.setSelectionRange(x.value.length, x.value.length) }, 250) };
  q("#soStSend").onclick = sendApproved;
  main.onclick = null; main.ondragstart = main.ondragover = main.ondrop = null;
}
const sget = id => (SO.state.posts || []).find(p => p.id === id);
// one story set: a header, then each frame as its own story post card (each frame goes out as its own story)
const dayLink = gi => { const g = (SO.stDays || [])[gi]; if (g) sameLinkDialog(g[1].map(p => p.id), `every story set on ${g[0]}`) };
// the checks that belong to one frame ("Story frame 3: ...", "Story link (frame 3): ...") -> {problems, warnings}
function frameChecks(p, i){
  const mine = x => new RegExp(`frame ${i + 1}\\b`).test(x) && /^Story (frame|link)/.test(x);
  return {problems: ((p.check || {}).problems || []).filter(mine), warnings: ((p.check || {}).warnings || []).filter(mine)};
}
const setLevel = p => ((p.check || {}).problems || []).filter(x => !/^Story (frame|link \(frame)/.test(x));
const isSel = (id, i) => SO.sel && SO.sel.id === id && SO.sel.i === i;
// one story set: a one-line header, then each frame as its own story post card (each frame goes out as its own story)
function setHTML(p){
  return `<div class="so-set" data-set="${esc(p.id)}"><div class="so-seth" data-sethd></div>
    <div class="so-fgrid">${(p.media || []).map((_, i) => `<div class="so-fc ${isSel(p.id, i) ? "sel" : ""}" data-fc="${i}"><div data-phbox></div><div class="so-fcl" data-fcl></div></div>`).join("") || `<div class="hint">No frames yet: open it in the editor.</div>`}</div></div>`;
}
function dynHTML(p){
  const ro = stLocked(p), ap = approved(p), st = storyState(p), chip = ["waiting", "scheduled", "failed"].includes(st) ? storyChip(p) : "";
  const lv = setLevel(p);
  return `<div class="l"><b class="t" title="${esc(p.title || "Story set")}">${esc(p.title || "Story set")}</b>
      <span class="w">${bothTimes(p.when, true)}</span>
      <span class="cl">${(p.channels || []).map(c => `<span class="so-ci ${esc(c)}" title="${esc(CH[c])}" aria-label="${esc(CH[c])}">${c === "instagram" ? "IG" : c === "facebook" ? "FB" : "LI"}</span>`).join("")}</span>
      <span class="n">${(p.media || []).length} posts</span>${chip}</div>
    <div class="r"><button data-scappr class="appr ${ap ? "on" : ""}" aria-pressed="${ap}" ${ro ? "disabled" : ""} title="${ap ? "Approved by you: click to take the approval back" : "The links are on the right designs: approve it"}">${ap ? "Approved" : "Approve"}</button>
      <button class="ghost" data-scplay ${(p.media || []).length ? "" : "disabled"} aria-label="Play ${esc(p.title || "the story set")} as a story">Play</button>
      ${ro ? "" : `<button class="ghost" data-scsame title="Put one link on every frame of this set">Same link on all frames</button>`}
      <button class="ghost icon" data-scopen title="Open in editor" aria-label="Open ${esc(p.title || "the story set")} in the editor"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4z"/><path d="M13.5 6.5l4 4"/></svg></button></div>
    ${lv.length || Object.values(p.results || {}).some(r => r.status === "bs_failed" && r.error) ? `<div class="pr">${esc([...lv, ...Object.values(p.results || {}).filter(r => r.status === "bs_failed" && r.error).map(r => "Business Suite: " + r.error)].join(" · "))}</div>` : ""}`;
}
function lineHTML(p, i){
  const l = linkAt(p, i), c = frameChecks(p, i), dot = c.problems.length ? "bad" : c.warnings.length ? "warn" : "";
  const tip = [...c.problems, ...c.warnings].join("\n");
  return `${dot ? `<span class="dot ${dot}" title="${esc(tip)}" aria-label="${esc(tip)}"></span>` : ""}${l
    ? `<button class="chip" data-fcsel title="${esc(l.url || "No URL yet")}">${esc(linkLabel(l))}</button>`
    : `<span class="no">No link</span>${stLocked(p) ? "" : `<button class="add" data-fcadd aria-label="Add a link to frame ${i + 1}">+ Add</button>`}`}`;
}
function mountSet(id){
  const el = [...document.querySelectorAll("[data-set]")].find(x => x.dataset.set === id); if (!el || !sget(id)) return;
  const hd = el.querySelector("[data-sethd]");
  const card = i => el.querySelector(`[data-fc="${i}"]`);
  const line = i => { const c = card(i).querySelector("[data-fcl]"); c.innerHTML = lineHTML(sget(id), i);
    const sel = c.querySelector("[data-fcsel]"); if (sel) sel.onclick = () => select(id, i);
    const add = c.querySelector("[data-fcadd]"); if (add) add.onclick = () => { setLink(sget(id), i, {}); phone(i); line(i); select(id, i); saveCard(id, refresh) } };
  const phone = i => mountPhone(card(i).querySelector("[data-phbox]"), `fr:${id}:${i}`, {get: () => sget(id), edit: !stLocked(sget(id)), single: i, mini: true,
    onTap: () => select(id, i),
    onMove: (fi, x, y) => { setLink(sget(id), fi, {x, y}); phone(fi); if (isSel(id, fi)) drawSel(); saveCard(id, refresh) }});
  function refresh(){ dyn(); (sget(id).media || []).forEach((_, i) => line(i)); if (SO.sel && SO.sel.id === id) drawSel(true) }
  function dyn(){ hd.innerHTML = dynHTML(sget(id));
    hd.querySelector("[data-scopen]").onclick = () => openPost(id);
    hd.querySelector("[data-scplay]").onclick = () => playSet(id);
    const same = hd.querySelector("[data-scsame]"); if (same) same.onclick = () => sameLinkDialog([id], "this story set");
    hd.querySelector("[data-scappr]").onclick = async e => { const b = e.currentTarget; b.disabled = true;
      try { const r = await sapi(approved(sget(id)) ? "unapprove" : "approve", {id, pressed: "user"}); putPost(r); dyn(); storyCounts() }
      catch(err) { b.disabled = false; toast(err.message) } };
  }
  (SO.stMount = SO.stMount || {})[id] = {phone, line, refresh};
  (sget(id).media || []).forEach((_, i) => { phone(i); line(i) });
  dyn();
}
function select(id, i){
  document.querySelectorAll(".so-fc.sel").forEach(x => x.classList.remove("sel"));
  SO.sel = {id, i};
  const el = [...document.querySelectorAll("[data-set]")].find(x => x.dataset.set === id), c = el && el.querySelector(`[data-fc="${i}"]`);
  if (c) c.classList.add("sel");
  drawSel();
}
// the Selected post panel: that frame large, with every link control. Nothing selected: what to do, and the days' Same link
function drawSel(checksOnly){
  const box = document.getElementById("soStP"); if (!box) return;
  const sel = SO.sel, p = sel && sget(sel.id);
  if (!p){
    box.innerHTML = `<div class="so-stpi"><h3>Selected post</h3><p class="hint" style="margin:0 0 12px">Click a post to check it here, large: step through its link, fix the URL and the sticker text, drag the sticker. Each frame is its own story on Instagram and can have one link.</p>
      <p class="hint" style="margin:0 0 12px">When a set looks right, press <b>Approve</b> on its line, then <b>Send approved to Business Suite</b> at the top.</p>
      ${(SO.stDays || []).length ? `<p class="hint" style="margin:0">Same link on all posts of a day:</p><div class="days">${SO.stDays.map(([k, ps], gi) => `<button class="ghost" data-seldl="${gi}" title="Same link on all posts this day">${esc(ps[0].when ? new Date(ps[0].when).toLocaleDateString("en-GB", {timeZone: ptz(), weekday: "short", day: "numeric", month: "short"}) : "No time yet")}</button>`).join("")}</div>` : ""}</div>`;
    box.querySelectorAll("[data-seldl]").forEach(b => b.onclick = () => dayLink(+b.dataset.seldl));
    return;
  }
  const i = sel.i, n = (p.media || []).length, ro = stLocked(p), c = frameChecks(p, i);
  const checks = `${c.problems.map(x => `<div class="so-prob">${esc(x)}</div>`).join("")}${c.warnings.map(x => `<div class="so-warn">${esc(x)}</div>`).join("")}`;
  if (checksOnly && box.querySelector("[data-selchk]")){ box.querySelector("[data-selchk]").innerHTML = checks; return }
  box.innerHTML = `<div class="so-stpi"><div class="hd"><div><b>${esc(p.title || "Story set")}</b><span class="hint" style="margin:0">Frame ${i + 1} of ${n} · ${esc(bothTimes(p.when))}</span></div>
      <button class="ghost close" data-selx aria-label="Close the selected post">Close</button></div>
    <div class="nav"><button class="ghost" data-selp ${i ? "" : "disabled"} aria-label="Previous frame">‹ Frame ${i}</button><button class="ghost" data-seln ${i < n - 1 ? "" : "disabled"} aria-label="Next frame">Frame ${i + 2} ›</button></div>
    <div data-lpbox></div><div data-selchk>${checks}</div><div data-phbox></div>
    <label class="camp">Campaign for this set (utm_campaign)<input type="text" data-selcamp value="${esc(p.campaign || "")}" placeholder="${esc((p.story_tracking || {}).campaign || "")}" ${ro ? "disabled" : ""}></label></div>`;
  const phone = () => mountPhone(box.querySelector("[data-phbox]"), `sel:${p.id}:${i}`, {get: () => sget(sel.id), edit: !ro, single: i, pane: true,
    onMove: (fi, x, y) => { setLink(sget(sel.id), fi, {x, y}); phone(); other(fi); saveCard(sel.id, after) }});
  const other = fi => { const m = (SO.stMount || {})[sel.id]; if (m){ m.phone(fi); m.line(fi) } };
  const after = () => { const m = (SO.stMount || {})[sel.id]; if (m) m.refresh(); else drawSel(true) };
  const panel = () => { const b = box.querySelector("[data-lpbox]"), cur = sget(sel.id); b.innerHTML = linkPanelHTML(cur, i, stLocked(cur));
    wireLinkPanel(b, () => sget(sel.id), i, kind => { phone(); other(i); if (kind === "set") panel(); saveCard(sel.id, after) }) };
  phone(); panel();
  const camp = box.querySelector("[data-selcamp]");
  if (camp) camp.oninput = e => { sget(sel.id).campaign = e.target.value; const t = box.querySelector("[data-lptrk]");
    trackInto(t, () => sget(sel.id), () => (linkAt(sget(sel.id), i) || {}).url, i); saveCard(sel.id, after) };
  box.querySelector("[data-selx]").onclick = () => { SO.sel = null; document.querySelectorAll(".so-fc.sel").forEach(x => x.classList.remove("sel")); drawSel() };
  box.querySelector("[data-selp]").onclick = () => select(sel.id, i - 1);
  box.querySelector("[data-seln]").onclick = () => select(sel.id, i + 1);
}
function playSet(id){
  const p = sget(id); if (!p) return;
  showDialog("Play: " + (p.title || "Story set"), `<div class="so-play" data-phbox></div><p class="hint" style="text-align:center;margin:8px 0 0">Click the left or right half, or use the arrow keys, to step through the frames.</p>`, [["Close", () => dlg.close()]]);
  const key = "play:" + id; PH[key] = {i: 0, play: (p.media || []).length > 1};
  mountPhone(document.querySelector("#dlgB [data-phbox]"), key, {get: () => sget(id), edit: false, big: true});
}
// Same link on every frame of the given sets (a day, or one set): URL (typed, a trip, or one already used), text, position
function sameLinkDialog(ids, scope, st){
  st = st || {url: "", text: "", pos: "bottom"};
  const sets = ids.map(sget).filter(Boolean), open = sets.filter(p => !stLocked(p)), frames = open.reduce((a, p) => a + (p.media || []).length, 0);
  const used = [...new Set(sets.flatMap(p => (p.story_links || []).map(l => l.url)).filter(Boolean))];
  const srcs = sets.flatMap(p => (p.story_links || []).filter(l => l.frame != null).map(l => ({key: `${p.id}:${l.frame}`, x: l.x, y: l.y,
    label: `Same as frame ${l.frame + 1}${sets.length > 1 ? " of " + (p.title || "a set").slice(0, 40) : ""} (${posShort(l.x, l.y)})`})));
  showDialog("Same link on all posts", `<p>One link on every frame of ${esc(scope)}: <b>${frames} post${frames === 1 ? "" : "s"}</b> in ${open.length} set${open.length === 1 ? "" : "s"}.${sets.length > open.length ? ` ${sets.length - open.length} set(s) with Business Suite are left as they are.` : ""}</p>
    <div class="so-lp"><label>Link URL<span class="row"><input type="text" id="soSlU" value="${esc(st.url)}" placeholder="https://..."><button id="soSlTrip">Link to a trip</button></span></label>
      ${used.length ? `<div class="qp"><span>Used here:</span>${used.map(u => `<button class="chip" data-slu="${esc(u)}" title="${esc(u)}">${esc(shortUrl(u))}</button>`).join("")}</div>` : ""}
      <div class="trk" id="soSlTrk" aria-live="polite"></div>
      <label>Sticker text (up to 25; empty = the link's domain)<input type="text" id="soSlT" maxlength="25" value="${esc(st.text)}" placeholder="See this trip"></label>
      <fieldset class="so-slpos"><legend>Position on every frame</legend>
        <label><input type="radio" name="soSlP" value="bottom" ${st.pos === "bottom" ? "checked" : ""}> Centre bottom</label>
        <label><input type="radio" name="soSlP" value="middle" ${st.pos === "middle" ? "checked" : ""}> Centre middle</label>
        ${srcs.length ? `<label><input type="radio" name="soSlP" value="same" ${st.pos.startsWith("same") ? "checked" : ""}> <select id="soSlS" aria-label="Copy the position of">${srcs.map(x => `<option value="${esc(x.key)}" ${st.pos === "same:" + x.key ? "selected" : ""}>${esc(x.label)}</option>`).join("")}</select></label>` : ""}
      </fieldset></div>`, [["Back", () => dlg.close()], ["Apply", () => apply(), "primary"]]);
  const read = () => { st.url = document.getElementById("soSlU").value.trim(); st.text = document.getElementById("soSlT").value;
    const r = document.querySelector("[name=soSlP]:checked"), sel = document.getElementById("soSlS");
    st.pos = !r ? "bottom" : r.value === "same" && sel ? "same:" + sel.value : r.value };
  document.getElementById("soSlTrip").onclick = () => { read(); tripPicker(t => { st.url = t.url; if (!st.text) st.text = "See this trip"; sameLinkDialog(ids, scope, st) }) };
  const prev = () => { const p0 = open[0] || sets[0]; if (!p0) return; const t = document.getElementById("soSlTrk");
    trackInto(t, () => p0, () => document.getElementById("soSlU").value.trim(), 0);
    if (t && !t._lab){ t._lab = 1; t.insertAdjacentHTML("beforebegin", `<span class="hint" style="margin:0">Example for frame 1 of ${esc(p0.title || "the first set")}; each post gets its own utm_content and utm_source.</span>`) } };
  document.getElementById("soSlU").oninput = prev; prev();
  document.querySelectorAll("[data-slu]").forEach(b => b.onclick = () => { document.getElementById("soSlU").value = b.dataset.slu; prev() });
  const sel = document.getElementById("soSlS"); if (sel) sel.onchange = () => { const r = document.querySelector("[name=soSlP][value=same]"); if (r) r.checked = true };
  async function apply(){
    read();
    if (!st.url) return toast("Give the link a URL");
    const src = st.pos.startsWith("same:") ? srcs.find(x => "same:" + x.key === st.pos) : null;
    const [x, y] = src ? [src.x, src.y] : st.pos === "middle" ? [0.5, 0.5] : [0.5, LINK_Y];
    const body = {ids: open.map(p => p.id), link: {url: st.url, text: st.text.trim(), x, y}};
    let dry; try { dry = await sapi("apply_link", {...body, dry_run: true}) } catch(e) { return toast(e.message) }
    const go = async () => { try { const r = await sapi("apply_link", body); dlg.close();
        toast(`Link set on ${r.frames} post${r.frames === 1 ? "" : "s"}${r.replaced ? `, ${r.replaced} replaced` : ""}`) } catch(e) { return toast(e.message) }
      await loadState(); drawStories() };
    if (!dry.replaced) return go();
    showDialog("Replace the links?", `<p>This replaces <b>${dry.replaced} link${dry.replaced === 1 ? "" : "s"}</b> already on these posts, and puts the new link on all ${dry.frames}.</p>
      ${dry.sets.filter(r => r.replaced).map(r => `<div class="so-warn">${esc(r.title || "Story set")}: ${r.replaced} link${r.replaced === 1 ? "" : "s"} replaced</div>`).join("")}`,
      [["Back", () => sameLinkDialog(ids, scope, st)], [`Replace ${dry.replaced} and apply`, go, "primary"]]);
  }
}
function putPost(r){ const a = SO.state.posts || [], i = a.findIndex(x => x.id === r.id); if (i >= 0) a[i] = r; else a.push(r) }
// the sticker, its text and URL are saved through the editor's own save route, about half a second after the last change
function saveCard(id, then){
  SO.cardT = SO.cardT || {}; clearTimeout(SO.cardT[id]);
  SO.cardT[id] = setTimeout(async () => {
    const p = sget(id); if (!p) return;
    try { const keep = p.story_links, camp = p.campaign || ""; const r = await sapi("save", {id, post: {story_links: keep, campaign: camp}, by: "you"}); putPost({...r, story_links: keep, campaign: r.campaign}); then() }
    catch(e) { toast(e.message) }
  }, 600);
}
function storyCounts(){
  const all = storySets(), n = k => all.filter(p => storyState(p) === k).length, ready = all.filter(sendable);
  const c = byId("soStCnt"); c.textContent = `${all.length} story set${all.length === 1 ? "" : "s"} · ${n("approved")} approved · ${n("waiting")} waiting · ${n("scheduled")} scheduled`;
  const b = byId("soStSend"); b.disabled = !ready.length; b.textContent = ready.length ? `Send approved to Business Suite (${ready.length})` : "Approve a story set to send it";
  b.title = ready.length ? "Sends every approved story set whose checks pass" : "Press Approve under a story set first: only approved sets go to Business Suite";
}
function setRow(p, checked){
  return `<label style="display:flex;gap:8px;align-items:flex-start;margin:6px 0"><input type="checkbox" data-pid="${esc(p.id)}" ${checked ? "checked" : ""}>
    <span><b>${esc(p.title || "Story set")}</b><br><span class="hint" style="margin:0">${(p.media || []).length} frames · ${esc((p.channels || []).map(c => CH[c]).join(" and "))} · ${esc(bothTimes(p.when))}${(p.story_links || []).filter(l => l.url).length ? " · links on " + esc((p.story_links || []).filter(l => l.url).map(l => "frame " + (l.frame + 1)).join(", ")) : " · no link"}</span></span></label>`;
}
// send the ticked story sets one by one (send_to_bs, the user's press) and show what happened to each
async function sendSets(ids, nameOf){
  const out = [];
  for (const id of ids){
    try { out.push([id, await sapi("send_to_bs", {id, pressed: "user", ...teamExtra()})]) }
    catch(e) { out.push([id, {ok: false, message: e.message}]) }
  }
  showDialog("Push SoMe", out.map(([id, r]) => `<div class="${r.ok ? "so-okk" : "so-prob"}"><b>${esc(nameOf(id))}</b>: ${esc(r.ok ? "sent to Business Suite" : r.needs_approval ? "needs approval first" : (r.message || "not sent"))}${(r.problems || []).map(x => `<br>${esc(x)}`).join("")}</div>`).join(""), [["Close", () => dlg.close()]]);
  await loadState();
}
function sendApproved(){
  const ready = storySets().filter(sendable);
  if (!ready.length) return toast("No approved story sets with passing checks");
  showDialog("Send approved to Business Suite?", `<p>These approved story sets are marked <b>Waiting for Business Suite</b>; the browser agent schedules them there. Nothing is sent to Meta from Studio. Untick any you want to keep back.</p>${ready.map(p => setRow(p, true)).join("")}`,
    [["Back", () => dlg.close()], ["Send to Business Suite", async () => {
      const ids = [...document.querySelectorAll("#dlgB [data-pid]:checked")].map(x => x.dataset.pid);
      if (!ids.length) return toast("Tick at least one story set");
      await sendSets(ids, id => (ready.find(p => p.id === id) || {}).title || id); draw();
    }, "live"]]);
}

// ---------- feed preview ----------
async function loadFeed(){
  const main = byId("soMain"); main.innerHTML = `<div class="empty">Loading the Instagram grid ...</div>`;
  let f; try { f = await sapi("feed") } catch(e) { main.innerHTML = `<div class="so-prob">${esc(e.message)}</div>`; return }
  main.innerHTML = `<div class="so-legend">Instagram grid as followers will see it: planned posts (not live yet) first, then what is live. Newest top left.</div>
    <div class="so-feed">${f.items.map(x => `<div class="so-ft ${x.status !== "published" ? "plan" : ""}" ${x.post ? `data-open="${esc(x.post)}"` : x.url ? `data-url="${esc(x.url)}"` : ""} title="${esc(x.text)}">
      ${x.image ? `<img src="${esc(x.image)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : `<span>${esc(x.kind || "Post")}</span>`}
      ${x.status !== "published" ? `<span class="so-fl">${esc(x.when ? fmtDate(x.when) : "no time")} ${stChip(x.status)}</span>` : ""}</div>`).join("") || `<div class="empty">Nothing yet.</div>`}</div>`;
  main.onclick = e => { const o = e.target.closest("[data-open]"), u = e.target.closest("[data-url]"); if (o) openPost(o.dataset.open); else if (u) window.open(u.dataset.url, "_blank", "noopener") };
  main.ondragstart = main.ondragover = main.ondrop = null;
}

// ---------- analytics, best time, competitors ----------
async function loadAnalytics(){
  const main = byId("soMain"); main.innerHTML = `<div class="empty">Reading from Meta ...</div>`;
  let a, hm, comp;
  try { [a, hm, comp] = await Promise.all([sapi("analytics?" + qs({days: SO.anaDays})), sapi("heatmap?" + qs({channel: SO.heatCh})), sapi("competitors")]) }
  catch(e) { main.innerHTML = `<div class="so-prob">${esc(e.message)}</div>`; return }
  const tbl = (head, rows) => `<div class="so-tw"><table><thead><tr>${head.map(h => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table></div>`;
  const tiles = Object.entries(a.channels).map(([c, v]) => `<div class="tile"><div class="k">${esc(CH[c])}</div><div class="v">${num(v.reach)}</div><div class="hint" style="margin:0">reach · ${num(v.posts)} posts · ${v.engagement_rate ?? "-"}% engagement rate${v.followers != null ? ` · ${num(v.followers)} followers` : ""}${v.growth != null ? ` (${v.growth >= 0 ? "+" : ""}${num(v.growth)})` : ""}${v.link_clicks != null ? ` · ${num(v.link_clicks)} link clicks` : ""}</div></div>`).join("");
  const top = new Set((hm.top || []).map(t => t.day + ":" + t.hour));
  const flat = hm.cells.flat(), lo = Math.min(...flat), hi = Math.max(...flat), sh = v => hi > lo ? ((v - lo) / (hi - lo)).toFixed(3) : 0;  // full colour range
  const heat = `<div class="so-heat"><div></div>${[...Array(24)].map((_, h) => `<div class="hh">${h % 3 === 0 ? pad(h) : ""}</div>`).join("")}
    ${hm.cells.map((row, d) => `<div class="hd">${hm.days[d]}</div>` + row.map((v, h) => `<div class="hc ${top.has(d + ":" + h) ? "top" : ""}" style="--a:${sh(v)}" title="${hm.days[d]} ${pad(h)}:00 · score ${Math.round(v * 100)}"></div>`).join("")).join("")}</div>`;
  main.innerHTML = `<div class="so-ana">
    <div class="so-anabar"><select id="soAnaDays">${["7","14","30","90"].map(d => `<option value="${d}" ${SO.anaDays === d ? "selected" : ""}>Last ${d} days</option>`).join("")}</select>
      <button id="soReport">Download report (HTML)</button><span class="hint" style="margin:0">Organic posts only. Engagement rate = engagement / reach of the same posts.</span></div>
    <div class="tiles">${tiles}</div>
    <h3 class="so-h">Best time to post <select id="soHeatCh">${["instagram","facebook"].map(c => `<option value="${c}" ${SO.heatCh === c ? "selected" : ""}>${CH[c]}</option>`).join("")}</select></h3>
    <p class="hint">${esc((hm.basis || []).join(" + ") || "Not enough data yet")}. Darker = better; outlined = the top 3: ${(hm.top || []).map(t => esc(t.label)).join(", ") || "none yet"}. Times are in the posting time zone (${esc(hm.tz || ptz())})${SO.heatCh === "instagram" ? " (Meta's follower hours read as Pacific time, medium confidence)" : ""}.</p>${heat}
    <h3 class="so-h">By post type</h3>${tbl(["Channel","Type","Posts","Reach","Engagement","Engagement rate %"], a.by_type.map(x => `<tr><td>${esc(CH[x.channel])}</td><td>${esc(x.format)}</td><td class="num">${num(x.posts)}</td><td class="num">${num(x.reach)}</td><td class="num">${num(x.engagement)}</td><td class="num">${x.engagement_rate ?? ""}</td></tr>`))}
    <h3 class="so-h">By day of the week</h3>${tbl(["Day","Posts","Reach","Engagement","Engagement rate %"], a.by_day.map(x => `<tr><td>${esc(x.day)}</td><td class="num">${num(x.posts)}</td><td class="num">${num(x.reach)}</td><td class="num">${num(x.engagement)}</td><td class="num">${x.engagement_rate ?? ""}</td></tr>`))}
    <h3 class="so-h">Top posts</h3>${tbl(["Date","Channel","Type","Text","Reach","Engagement",""], a.top.map(x => `<tr><td>${esc(fmtDate(x.when))}</td><td>${esc(CH[x.channel])}</td><td>${esc(x.format)}</td><td class="txt" style="max-width:360px">${esc(x.text)}</td><td class="num">${num(x.reach)}</td><td class="num">${num(x.engagement)}</td><td><a href="${esc(x.url)}" target="_blank" rel="noopener">Open</a></td></tr>`))}
    <h3 class="so-h">Competitors (public facts)</h3><p class="hint">${esc(comp.note)}</p>
    <div style="display:flex;gap:6px;align-items:center;margin-bottom:6px"><input type="text" id="soComp" value="${esc(((SO.state.settings || {}).competitors || []).join(", "))}" placeholder="Instagram usernames, comma separated" style="flex:1"><button id="soCompSave">Save list</button></div>
    ${comp.rows.length ? tbl(["Account","Followers","Posts","Average likes","Average comments","Posts per week"], comp.rows.map(x => x.error ? `<tr><td>@${esc(x.username)}</td><td colspan="5">${esc(x.error)}</td></tr>`
      : `<tr><td>@${esc(x.username)}</td><td class="num">${num(x.followers)}</td><td class="num">${num(x.media_count)}</td><td class="num">${num(x.avg_likes)}</td><td class="num">${x.avg_comments ?? ""}</td><td class="num">${x.posts_per_week ?? ""}</td></tr>`)) : `<p class="hint">No accounts in the list yet.</p>`}</div>`;
  document.getElementById("soAnaDays").onchange = e => { SO.anaDays = e.target.value; loadAnalytics() };
  document.getElementById("soHeatCh").onchange = e => { SO.heatCh = e.target.value; loadAnalytics() };
  document.getElementById("soCompSave").onclick = async () => { try { await sapi("settings", {competitors: document.getElementById("soComp").value.split(/[\s,]+/).filter(Boolean)}); await loadState(); loadAnalytics() } catch(e) { toast(e.message) } };
  document.getElementById("soReport").onclick = async () => { try { const r = await sapi("report", {days: SO.anaDays});
      const url = URL.createObjectURL(new Blob([r.html], {type: "text/html"})); const a2 = document.createElement("a"); a2.href = url; a2.download = r.name; document.body.appendChild(a2); a2.click(); a2.remove(); setTimeout(() => URL.revokeObjectURL(url), 5000);
      toast("Report saved: " + r.name) } catch(e) { toast(e.message) } };
  main.onclick = null; main.ondragstart = main.ondragover = main.ondrop = null;
}

// ---------- library: templates, hashtag sets, evergreen autolists, CSV import ----------
async function loadLibrary(){
  const main = byId("soMain");
  try { SO.lib = await sapi("library") } catch(e) { main.innerHTML = `<div class="so-prob">${esc(e.message)}</div>`; return }
  const L = SO.lib, posts = (SO.state.posts || []);
  main.innerHTML = `<div class="so-ana so-lib">
    <h3 class="so-h" style="margin-top:0">Bulk import (CSV)</h3><p class="hint">Columns: date, time, channels, caption, link, first_comment, hashtags, media (a file path on this Mac or an https address; several split by |). Dates 2026-11-25 or 25/11/2026, times 09:00, channels facebook, instagram, linkedin (or fb, ig, li). Import makes drafts only: nothing is scheduled.</p>
    <input type="file" id="soCsvFile" accept=".csv,text/csv"> <textarea id="soCsv" rows="4" placeholder="date,time,channels,caption,link&#10;2026-11-25,09:00,fb;ig,Seven nights in the northern Red Sea.,https://www.masterliveaboards.com/">${esc(SO.csv || "")}</textarea>
    <div style="margin:6px 0"><button id="soCsvPv">Preview</button> <button class="primary" id="soCsvGo" disabled>Make drafts</button></div><div id="soCsvOut"></div>
    <h3 class="so-h">Templates</h3>${(L.templates || []).map(t => `<div class="so-lrow"><b>${esc(t.name)}</b> <span class="hint" style="margin:0">${esc((t.caption || "").slice(0, 90))}</span> <button class="link" data-rmlib="templates:${esc(t.id)}">Remove</button></div>`).join("") || `<p class="hint">None yet: use Save as template in the post editor.</p>`}
    <h3 class="so-h">Hashtag sets</h3>${(L.hashtag_sets || []).map(t => `<div class="so-lrow"><b>${esc(t.name)}</b> <span class="hint" style="margin:0">${esc(t.tags)}</span> <button class="link" data-rmlib="hashtag_sets:${esc(t.id)}">Remove</button></div>`).join("")}
    <div style="display:flex;gap:6px;margin:6px 0"><input type="text" id="soHsName" placeholder="Name, e.g. Egypt"><input type="text" id="soHsTags" placeholder="redsea egypt liveaboard" style="flex:1"><button id="soHsAdd">Add set</button></div>
    <h3 class="so-h">Evergreen autolists</h3><p class="hint">A list of saved posts that fills free posting slots with copies, in turn, as drafts. You still press Schedule on each: nothing is scheduled by itself.</p>
    ${(L.autolists || []).map(l => `<div class="so-lrow"><b>${esc(l.name)}</b> <span class="hint" style="margin:0">${l.post_ids.length} posts · ${esc((l.channels || []).map(c => CH[c]).join(", ") || "Facebook, Instagram")}</span> <button data-fill="${esc(l.id)}">Fill free slots, next 7 days</button> <button class="link" data-rmlib="autolists:${esc(l.id)}">Remove</button></div>`).join("")}
    <details style="margin:6px 0"><summary>New autolist</summary><div style="padding:6px 0"><input type="text" id="soAlName" placeholder="Name"> ${CHS.map(c => `<label><input type="checkbox" data-alch="${c}" ${c !== "linkedin" ? "checked" : ""}> ${CH[c]}</label>`).join(" ")}
      <div class="so-alposts">${posts.filter(p => !p.autolist).map(p => `<label style="display:block"><input type="checkbox" data-alp="${esc(p.id)}"> ${esc(p.title || (p.caption || "").slice(0, 70) || "(untitled)")} ${stChip(p.status)}</label>`).join("") || `<p class="hint">Save some posts first.</p>`}</div>
      <button id="soAlAdd">Save autolist</button></div></details></div>`;
  const out = document.getElementById("soCsvOut");
  document.getElementById("soCsvFile").onchange = async e => { const f = e.target.files[0]; if (f){ document.getElementById("soCsv").value = await f.text() } };
  document.getElementById("soCsvPv").onclick = async () => { SO.csv = document.getElementById("soCsv").value;
    try { const r = await sapi("csv_preview", {text: SO.csv});
      out.innerHTML = `<p class="hint">${r.ok} of ${r.total} rows are ready. Rows with problems are skipped.</p><div style="overflow:auto"><table><thead><tr><th>Row</th><th>When</th><th>Channels</th><th>Caption</th><th>Media</th><th>Checks</th></tr></thead><tbody>${r.rows.map(x => `<tr><td>${x.row}</td><td>${esc(x.fields.when ? fmtDate(x.fields.when) : "")}</td><td>${esc(x.fields.channels.map(c => CH[c]).join(", "))}</td><td class="txt">${esc(x.fields.caption)}</td><td>${x.media.length}</td><td>${x.problems.length ? x.problems.map(p => `<div class="so-prob">${esc(p)}</div>`).join("") : `<span class="so-okk">OK</span>`}${(x.warnings || []).map(w => `<div class="so-warn">${esc(w)}</div>`).join("")}</td></tr>`).join("")}</tbody></table></div>`;
      document.getElementById("soCsvGo").disabled = !r.ok } catch(e) { out.innerHTML = `<div class="so-prob">${esc(e.message)}</div>` } };
  document.getElementById("soCsvGo").onclick = async () => { try { const r = await sapi("csv_import", {text: document.getElementById("soCsv").value}); toast(r.message); SO.csv = ""; await loadState(); loadLibrary() } catch(e) { toast(e.message) } };
  document.getElementById("soHsAdd").onclick = async () => { try { await sapi("library_save", {kind: "hashtag_sets", item: {name: document.getElementById("soHsName").value, tags: document.getElementById("soHsTags").value}}); loadLibrary() } catch(e) { toast(e.message) } };
  document.getElementById("soAlAdd").onclick = async () => { try { await sapi("library_save", {kind: "autolists", item: {name: document.getElementById("soAlName").value,
      channels: [...main.querySelectorAll("[data-alch]")].filter(x => x.checked).map(x => x.dataset.alch), post_ids: [...main.querySelectorAll("[data-alp]")].filter(x => x.checked).map(x => x.dataset.alp)}}); loadLibrary() } catch(e) { toast(e.message) } };
  main.onclick = async e => { const rm = e.target.closest("[data-rmlib]"), fl = e.target.closest("[data-fill]");
    if (rm){ const [kind, id] = rm.dataset.rmlib.split(":"); try { await sapi("library_remove", {kind, id}); loadLibrary() } catch(err) { toast(err.message) } }
    if (fl){ try { const r = await sapi("autolist_fill", {id: fl.dataset.fill, days: 7}); toast(r.message); await loadState() } catch(err) { toast(err.message) } } };
  main.ondragstart = main.ondragover = main.ondrop = null;
}

window.AREAS = window.AREAS || {};
// Push live while in SoMe pushes only SoMe (never the Ads draft): pick which story sets go to Business Suite. The open one
// is ticked; nothing else is. Each tick is the same Send to Business Suite as the editor button (pressed:"user").
async function pushSome(){
  await loadState();
  const drafts = (SO.state.posts || []).filter(p => p.format === "story" && p.status === "draft");
  const ready = drafts.filter(p => p.when && p.check && p.check.ok), blocked = drafts.filter(p => !ready.includes(p));
  const open = SO.post && SO.post.id;
  const note = `<p class="hint">Push live here only pushes SoMe. The Ads draft is not touched: open Ads to push it. Feed posts use Schedule or Post now in the post.</p>`;
  const bl = blocked.length ? `<p class="hint">Not ready (fix in the post first):</p>${blocked.map(p => `<div class="so-warn">${esc(p.title || "Story set")}: ${esc(((p.check && p.check.problems) || []).join("; ") || "no planned time")}</div>`).join("")}` : "";
  if (!ready.length) return showDialog("Push SoMe", `<p>No story sets are ready to send.</p>${bl}${note}`, [["Close", () => dlg.close()]]);
  const tick = p => SO.view === "stories" ? approved(p) : p.id === open || (!open && ready.length === 1);
  const rows = ready.map(p => setRow(p, tick(p))).join("");
  showDialog("Push SoMe: send story sets to Business Suite", `<p>Tick what goes out now. Each one is marked <b>Waiting for Business Suite</b>; the browser agent schedules it there. Nothing is sent to Meta from Studio.</p>${rows}${bl}${note}`,
    [["Back", () => dlg.close()], ["Send to Business Suite", async () => {
      const ids = [...document.querySelectorAll("#dlgB [data-pid]:checked")].map(x => x.dataset.pid);
      if (!ids.length) return toast("Tick at least one story set");
      await sendSets(ids, id => (ready.find(p => p.id === id) || {}).title || id);
      if (open){ const np = (SO.state.posts || []).find(p => p.id === open); if (np) SO.post = np }
      draw(); if (SO.post && typeof drawEditor === "function") drawEditor();
    }, "live"]]);
}

window.AREAS.social = {label: "SoMe", render, push: pushSome, open: (coll, id) => openPost(id)};  // [team live] open: jump to a post
})();
