"""Round-2 UI sketches (responsive). Renders wide / narrow / phone PNGs."""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT = Path(sys.argv[1]).resolve()
LOGO = Path(sys.argv[2]).as_uri()
SRC = OUT / "html"; SRC.mkdir(parents=True, exist_ok=True)

CSS = r"""
@import url('https://fonts.googleapis.com/css2?family=Source+Sans+3:wght@400;600;700&family=Source+Serif+4:wght@600;700&display=swap');
:root{--pri:#EE5A52;--pri-soft:#fde7e5;--rail:#efeee9;--line:#dcdcd6;--ink:#31333f;--mute:#808495;--ok:#21a366;--okbg:#e6f6ee;--card:#f6f6f3;--sel:#fff3f2;--blue:#2a5d9f}
*{box-sizing:border-box} html,body{margin:0}
body{width:100vw;height:100vh;font-family:'Source Sans 3','Segoe UI',sans-serif;color:var(--ink);font-size:15px;overflow:hidden;background:#fff}
code{font-family:Consolas,monospace;font-size:.92em;background:#f3f3ef;padding:0 4px;border-radius:4px}
.app{display:flex;height:100vh}
.rail{width:300px;background:var(--rail);padding:18px;display:flex;flex-direction:column;gap:9px;flex-shrink:0;overflow:hidden}
.logo{display:flex;justify-content:center}.logo img{width:88px;height:88px;border-radius:8px;background:#fff;padding:4px}
.ver{text-align:center;font-size:11px;color:var(--mute);margin-top:-4px}
.h{font-family:'Source Serif 4',serif;font-weight:700;font-size:15px;margin-top:6px;display:flex;gap:6px;align-items:center}
.lab{font-size:13px;margin-bottom:3px}
.btn{border:1px solid var(--line);background:#fff;border-radius:8px;padding:7px 12px;font-size:14.5px;display:flex;align-items:center;gap:8px;white-space:nowrap}
.btn.pri{background:var(--pri);color:#fff;border-color:var(--pri);justify-content:center;font-weight:600}
.btn.ghost{justify-content:center}.btn.sm{padding:3px 10px;font-size:13px}
.hl{outline:3px solid #e6c85c;outline-offset:1px}
.badge{margin-left:auto;background:var(--pri);color:#fff;border-radius:10px;font-size:11.5px;padding:0 7px;font-weight:600}
.badge.g{background:#e3e3dd;color:var(--ink)}
.row{display:flex;gap:10px}.row>*{flex:1;min-width:0}
.slider{height:4px;background:#d9d9d3;border-radius:3px;position:relative;margin:10px 0 6px}
.slider .fill{position:absolute;top:0;height:4px;background:var(--pri);border-radius:3px}
.slider .knob{position:absolute;top:-6px;width:16px;height:16px;border-radius:50%;background:var(--pri)}
.sel{background:#fff;border-radius:8px;padding:7px 12px;display:flex;justify-content:space-between;font-size:14.5px;border:1px solid #fff}
.radio{display:flex;flex-direction:column;gap:5px;font-size:14.5px}
.rd{display:flex;gap:8px;align-items:center}.rd i{width:14px;height:14px;border-radius:50%;border:2px solid #bbb;display:inline-block;flex-shrink:0}.rd i.on{border:4px solid var(--pri)}
.chk{display:flex;gap:8px;align-items:center;font-size:14.5px}.chk i{width:15px;height:15px;border:1.5px solid #aaa;border-radius:3px;display:inline-block;background:#fff;flex-shrink:0}.chk i.on{background:var(--pri);border-color:var(--pri)}
.logcard{background:#fff;border-radius:10px;padding:10px 12px;border:1px solid var(--line);display:flex;flex-direction:column;gap:4px}
.logcard .n{font-weight:700;font-size:15px}.logcard .s{font-size:12.5px;color:var(--mute)}
.chips{display:flex;gap:5px;flex-wrap:wrap}
.chip{font-size:11.5px;background:#eeeee8;border-radius:10px;padding:1px 8px;color:#555;white-space:nowrap}
.chip.o{background:var(--pri-soft);color:#b3322b}.chip.g{background:var(--okbg);color:#14774a}.chip.b{background:#e6effa;color:var(--blue)}.chip.y{background:#fff4cc;color:#7a5a00}
.main{flex:1;min-width:0;padding:22px 40px;position:relative;overflow:hidden}
.viewbar{display:flex;align-items:center;gap:6px;border-bottom:1px solid #ececea;padding-bottom:10px;flex-wrap:wrap}
.vt{padding:7px 14px;border-radius:8px;font-size:15px;display:flex;gap:7px;align-items:center;color:#555}
.vt.on{background:var(--sel);color:#b3322b;font-weight:700;box-shadow:inset 0 -3px 0 var(--pri)}
.guide{margin-left:auto;border:1.5px solid var(--blue);color:var(--blue);background:#f3f7fd;font-weight:700}
.main h1{font-size:32px;margin:14px 0 4px;font-weight:700}
.muted{color:var(--mute)}.small{font-size:13px}
.metrics{display:flex;gap:56px;margin-top:14px;flex-wrap:wrap}.metrics div b{display:block;font-size:30px;font-weight:400}
.ph{margin-top:20px;height:600px;border:1px dashed var(--line);border-radius:10px;background:repeating-linear-gradient(45deg,#fafaf8,#fafaf8 10px,#f4f4f1 10px,#f4f4f1 20px)}
.dim{position:fixed;inset:0;background:rgba(38,39,48,.46)}
.modal{position:fixed;left:50%;top:28px;transform:translateX(-50%);background:#fff;border-radius:12px;box-shadow:0 18px 60px rgba(0,0,0,.28);padding:22px 28px 18px;width:min(var(--mw,1120px),calc(100vw - 32px));max-height:calc(100vh - 56px);overflow:auto}
.modal h2{margin:0 0 4px;font-size:24px;font-weight:700;display:flex;align-items:center;gap:10px}
.x{margin-left:auto;font-size:22px;color:var(--mute);font-weight:400}
.cols{display:flex;gap:24px;margin-top:14px}.cols>*{min-width:0}
.sec{font-weight:700;font-size:15px;margin:0 0 8px;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.drop{border:2px dashed #c9c9c2;border-radius:12px;background:#fafaf8;padding:22px 18px;text-align:center}
.drop .big{font-size:18px;font-weight:600;margin:6px 0 4px}
.list{display:flex;flex-direction:column;gap:8px}
.it{border:1px solid var(--line);border-radius:10px;padding:9px 12px;display:flex;gap:10px;align-items:flex-start;background:#fff;min-width:0}
.it.on{border:2px solid var(--pri);background:var(--sel);padding:8px 11px}
.it .t{font-weight:700}.it .d{font-size:13px;color:#555;margin:1px 0 4px}
.foot{display:flex;gap:10px;justify-content:flex-end;align-items:center;margin-top:16px;border-top:1px solid #eee;padding-top:14px;flex-wrap:wrap}
.foot .btn{padding:8px 22px}
.note{font-size:13px;color:#555;background:#f6f6f3;border-radius:8px;padding:8px 12px}
.ok{background:var(--okbg);color:#145c3b;border-radius:8px;padding:9px 12px;font-size:14px}
.tw{border:1px solid var(--line);border-radius:10px;overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border-bottom:1px solid #eee;padding:5px 8px;text-align:left;white-space:nowrap}
th{background:#fafaf8;font-weight:600}
.maprow td{background:#fff;padding:6px}
.map{border:1px solid var(--line);border-radius:6px;padding:4px 8px;font-size:12.5px;display:flex;justify-content:space-between;gap:6px;min-width:96px}
.map.k{border-color:var(--pri);background:var(--sel);font-weight:600}
.dd{position:absolute;background:#fff;border:1px solid var(--line);border-radius:8px;box-shadow:0 8px 24px rgba(0,0,0,.14);padding:4px;font-size:13px;z-index:5;width:190px}
.dd div{padding:4px 8px;border-radius:5px}.dd .on{background:var(--sel);font-weight:700}.dd .sep{border-top:1px solid #eee;margin:3px 0;padding:0}
.steps{display:flex;gap:8px;align-items:center;font-size:13.5px;color:var(--mute);margin-top:2px;flex-wrap:wrap}
.steps b{color:var(--ink)}.dot{width:20px;height:20px;border-radius:50%;background:#e3e3dd;display:inline-flex;align-items:center;justify-content:center;font-size:12px;font-weight:700;color:#555}
.dot.on{background:var(--pri);color:#fff}.dot.done{background:var(--ok);color:#fff}
.tabsv{width:200px;flex-shrink:0;display:flex;flex-direction:column;gap:3px;border-right:1px solid #eee;padding-right:12px}
.tv{padding:7px 10px;border-radius:8px;display:flex;align-items:center;gap:9px;font-size:14.5px;white-space:nowrap}
.tv .ic{width:20px;text-align:center}
.tv.on{background:var(--sel);color:#b3322b;font-weight:700}
.bar{height:12px;border-radius:6px;background:#eceae4;overflow:hidden;display:flex}.bar i{display:block;height:12px}
.fb{height:9px;background:#c7c4bb;border-radius:5px;display:inline-block;vertical-align:middle}
.strike td{color:#aaa}.strike td.n{text-decoration:line-through}
.card3{flex:1;border:1px solid var(--line);border-radius:12px;padding:14px 16px;display:flex;flex-direction:column;gap:8px;min-width:0}
.card3 .t{font-weight:700;font-size:16px}.ext{font-family:Consolas,monospace;font-size:12.5px;color:#666;word-break:break-all}
.input{border:1px solid var(--line);border-radius:8px;padding:7px 12px;font-size:14.5px;background:#fff;display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.tag{position:fixed;top:8px;right:12px;font-size:12px;color:#fff;background:#8a6100;padding:2px 9px;border-radius:10px;z-index:9}
.anno{background:#fffbe6;border:1px solid #e6c85c;border-radius:8px;padding:8px 11px;font-size:13px;box-shadow:0 2px 8px rgba(0,0,0,.08)}.anno b{color:#8a6100}
.num{display:inline-flex;width:17px;height:17px;border-radius:50%;background:var(--pri);color:#fff;font-size:11px;font-weight:700;align-items:center;justify-content:center;margin-right:3px}
.num.two{background:#fff;color:var(--pri);border:1.5px solid var(--pri)}
.mode{border:1px solid var(--line);border-radius:10px;padding:8px 10px;display:flex;flex-direction:column;gap:4px;min-width:0}
.mode.on{border:2px solid var(--pri);background:var(--sel);padding:7px 9px}
.mode .t{font-weight:700;font-size:14px}.mode .d{font-size:12px;color:#555}
.journey{display:flex;align-items:center;gap:4px;flex-wrap:wrap;margin:10px 0 4px}
.js{display:flex;align-items:center;gap:6px;padding:5px 10px;border-radius:16px;font-size:13.5px;background:#f1f1ec;color:#555}
.js.done{background:var(--okbg);color:#145c3b}.js.now{background:#e6effa;color:var(--blue);font-weight:700;outline:2px solid var(--blue)}
.arrow{color:#bbb}
.sug{border:1px solid var(--line);border-left:4px solid var(--blue);border-radius:10px;padding:10px 14px;display:flex;gap:12px;align-items:flex-start}
.sug .t{font-weight:700}.sug .d{font-size:13px;color:#555;margin-top:2px}.sug .ev{font-size:12px;color:#7a5a00;margin-top:4px}
.sug .btn{margin-left:auto;flex-shrink:0}
.burger{display:none}
/* ---- narrower screens ---- */
@media (max-width:1180px){
 .main{padding:18px 22px}.vt{padding:6px 9px;font-size:14px}.metrics{gap:30px}
 .tabsv{width:170px}
 .hide-md{display:none!important}
}
@media (max-width:900px){ .cols.md{flex-direction:column} }
@media (max-width:820px){
 .rail{display:none}.burger{display:inline-flex}
 .cols{flex-direction:column}.row.st{flex-direction:column}
 .tabsv{width:auto;flex-direction:row;overflow-x:auto;border-right:0;border-bottom:1px solid #eee;padding:0 0 8px}
 .vt .lbl{display:none}.modal{padding:18px 16px}.modal h2{font-size:21px}
 .hide-sm{display:none!important}
}
"""

PHONE_CSS = """
body{height:auto!important;overflow:visible!important;background:#8c8d92}
.app{height:auto}.main{padding:0;overflow:visible}
.main > *:not(.modal){display:none!important}
.modal{position:static!important;transform:none!important;width:auto!important;max-height:none!important;margin:12px!important}
.tag{position:absolute}
"""

def rail(active=None, loaded=True):
    def b(label, icon, key=None, badge=None):
        bd = f'<span class="badge">{badge}</span>' if badge else ""
        return f'<div class="btn{" hl" if key == active else ""}"><span>{icon}</span>{label}{bd}</div>'
    lc = ("""<div class="logcard"><div class="n">🗂 ClaimsPaymentLog.zip</div>
      <div class="s">5,600 cases · 78,126 events · 25 activities</div>
      <div class="chips"><span class="chip">XES</span><span class="chip">org:role ✓</span><span class="chip">5 case attrs</span><span class="chip o">2 filters on</span></div></div>"""
          if loaded else """<div class="logcard"><div class="n muted">No log open</div><div class="s">Open a sample, your own log or a saved project.</div></div>""")
    return f"""<div class="rail">
  <div class="logo"><img src="{LOGO}"></div><div class="ver">v0.10 · Daniel Amyot, uOttawa</div>
  {lc}
  <div class="row"><div class="btn pri{' hl' if active=='open' else ''}">📂 Open…</div><div class="btn ghost{' hl' if active=='save' else ''}">💾 Save…</div></div>
  {b("Log columns & costs…","▦","cols")}
  {b("Rename activities…","✎","ren")}
  {b("Filter the log…","⏷","filt","2" if loaded else None)}
  <div class="h">⇢ Inductive miner</div>
  <div class="lab">Noise threshold</div><div class="slider"><div class="fill" style="width:20%"></div><div class="knob" style="left:18%"></div></div>
  <div class="chk"><i></i>✂ Infrequent paths</div>
  <div class="h">⑂ Decomposition</div>
  <div class="row" style="gap:6px"><div class="sel{' hl' if active=='decomp' else ''}" style="flex:1">{'Custom' if active=='decomp' else 'auto'} <span>⌄</span></div>{'<div class="btn" style="flex:none;padding:7px 10px">✎</div>' if active=='decomp' else ''}</div>
  {b("Split by attribute…","⑂","split")}
  {b("Performance overlay…","◔","ovl")}
  <div class="h">◇ Notation</div>
  <div class="radio" style="flex-direction:row;gap:18px"><div class="rd"><i class="on"></i>UCM</div><div class="rd"><i></i>BPMN</div></div>
</div>"""

VIEWS = [("🗺","Model"),("🎬","Scenarios"),("👥","Family"),("⚖","Compare"),("📊","Dashboards")]
def viewbar(on="Model", guide_hl=False):
    v = "".join(f'<div class="vt{" on" if n==on else ""}">{i}<span class="lbl">{n}</span></div>' for i,n in VIEWS)
    return f'<div class="viewbar"><span class="btn burger sm">☰</span>{v}<div class="btn guide{" hl" if guide_hl else ""}">🧭 <span class="lbl">Next steps</span></div></div>'

def main_bg(guide_hl=False):
    return f"""<div class="main">{viewbar(guide_hl=guide_hl)}<h1>Mine a Use Case Map model</h1>
<div class="metrics"><div>Activities<b>25</b></div><div>Cases<b>5,600</b></div><div>Events<b>78,126</b></div><div>Variants<b>164</b></div></div>
<div class="ph"></div>"""

PAGES = {}
def page(name, body, phone=False):
    PAGES[name] = phone
    (SRC / f"{name}.html").write_text(
        f"<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width'><style>{CSS}</style></head><body>{body}</body></html>", encoding="utf-8")

def modal_page(name, tag, active, inner, mw=1120, phone=False, loaded=True, guide_hl=False):
    page(name, f"""<div class="app">{rail(active, loaded)}{main_bg(guide_hl)}<div class="dim"></div>
<div class="modal" style="--mw:{mw}px">{inner}</div></div></div><div class="tag">SKETCH · {tag}</div>""", phone)

# ------------------------------------------------------------------ 01 rail + view bar
page("01_rail_and_views", f"""<div class="app">{rail()}<div class="main">{viewbar()}<h1>Mine a Use Case Map model</h1>
<div class="metrics"><div>Activities<b>25</b></div><div>Cases<b>5,600</b></div><div>Events<b>78,126</b></div><div>Variants<b>164</b></div></div>
<div class="cols" style="margin-top:22px">
 <div class="anno" style="flex:1"><b>Views move to the top</b> as a tab bar, always visible, never below the fold. On a narrow window the sidebar collapses (Streamlit does this below ~768 px) and today the view radio disappears with it; a bar in the main area survives.</div>
 <div class="anno" style="flex:1"><b>🧭 Next steps</b> sits at the end of the bar, on every view: what to do now, given the log and what has been done.</div>
 <div class="anno" style="flex:1"><b>The rail keeps</b> the log card, Open / Save, the three log windows (in the order they apply), and what you tweak while watching the map. Decomposition's button is gone: <i>Custom</i> in the box opens its window.</div>
</div><div class="ph" style="height:420px"></div></div></div><div class="tag">SKETCH · rail + view bar</div>""")

# ------------------------------------------------------------------ 02 open
samples = [
 ("ClaimsPaymentLog","synthetic insurance claims-payment process",["XES","2.7 MB","roles","costs","case attrs"],True),
 ("CitizenJourneys","2000 citizens using 55 Greek government services (synthetic)",["XES","3.4 MB","437 activities"],False),
 ("Procure-to-Pay","purchasing process with start and complete timestamps, roles and resources",["CSV","1.0 MB","start+complete","roles"],False),
 ("RefundProcess","customer refund process across three channels",["CSV","0.6 MB","channel attr"],False),
 ("devlog","real AI-assisted developer-activity log over two periods, rich case attributes",["CSV","1.7 MB","case attrs"],False),
 ("IssueTrackerSyntheticLog","synthetic software issue-tracking workflow",["XES","78 KB"],False)]
sl = "".join(f"""<div class="it{' on' if on else ''}"><div class="rd" style="margin-top:3px"><i class="{'on' if on else ''}"></i></div><div style="min-width:0"><div class="t">{n}</div><div class="d">{d}</div><div class="chips">{''.join(f'<span class="chip">{c}</span>' for c in cs)}</div></div></div>""" for n,d,cs,on in samples)
recent = [("Claims — Q3 review","Project · settings · ClaimsPaymentLog","today 10:42","📄"),
          ("CitizenJourneys — by service","Project · settings · CitizenJourneys","28 Nov","📄"),
          ("p2p-2011","Project bundle (log inside)","26 Nov","📦")]
rl = "".join(f"""<div class="it" style="align-items:center;padding:7px 12px"><span>{ic}</span><div style="flex:1;min-width:0"><div class="t" style="font-size:14px">{n}</div><div class="d" style="margin:0">{d}</div></div><span class="small muted hide-sm">{w}</span><span class="btn sm">Reopen</span></div>""" for n,d,w,ic in recent)
modal_page("02_open", "Open… (choose)", "open", f"""<h2>📂 Open a log or a project<span class="x">✕</span></h2>
<div class="note">Open now: <b>ClaimsPaymentLog.zip</b> with 2 filters and a renaming. Opening something else replaces it — <u>save the project first</u>.</div>
<div class="cols md">
 <div style="flex:1.05;display:flex;flex-direction:column;gap:14px">
  <div><div class="sec">⬆ From your computer</div>
  <div class="drop"><div style="font-size:28px">🗎</div><div class="big">Drop an event log or a saved project</div>
   <div class="small muted">Logs: XES · CSV · Excel · Parquet (zipped or not) · Projects: .ucmproj.json · .ucmproj.zip</div>
   <div style="margin-top:12px;display:flex;justify-content:center"><span class="btn" style="padding:6px 18px">Browse files</span></div>
   <div class="small muted" style="margin-top:10px">Recognised automatically: a table goes to the column step, a project restores everything. 1 GB locally · 75 MB on the public demo.</div></div></div>
  <div><div class="sec">🕘 Recent in this browser</div><div class="list">{rl}</div>
   <div class="small muted" style="margin-top:6px">Kept in this browser only (settings, never the log). A project whose log is a bundled sample reopens in one click; otherwise the window asks for the log.</div></div>
 </div>
 <div style="flex:1"><div class="sec">🧪 Bundled samples</div><div class="list">{sl}</div></div>
</div>
<div class="foot"><div class="btn">Cancel</div><div class="btn pri">Open sample</div></div>""", phone=True)

# ------------------------------------------------------------------ 03 open: columns (cost as a column role)
rows = [("339","2011/02/16 14:31","2011/02/16 15:23","Create Purchase Requisition","Nico Ojenbeer","Requester"),
        ("339","2011/02/17 09:34","2011/02/17 09:40","Analyze Purchase Requisition","Maris Freeman","Requester Manager"),
        ("339","2011/02/17 21:29","2011/02/17 21:52","Amend Purchase Requisition","Elvira Lores","Requester"),
        ("339","2011/02/18 17:24","2011/02/18 17:30","Analyze Purchase Requisition","Heinz Gutschmidt","Requester Manager")]
hdr = ["Case ID","Start Timestamp","Complete Timestamp","Activity","Resource","Role"]
maps = ["Case","Start time","Timestamp","Activity","Resource","Role"]
t = "<table><tr class='maprow'>" + "".join(f"<td><div class='map k'>{m}<span>⌄</span></div></td>" for m in maps) + "</tr>"
t += "<tr>" + "".join(f"<th>{h}</th>" for h in hdr) + "</tr>"
t += "".join("<tr>" + "".join(f"<td>{v}</td>" for v in r) + "</tr>" for r in rows) + "</table>"
dd = """<div class="dd" style="left:calc(50% + 120px);top:150px" ><div class="small muted">Column “Resource” is…</div><div>Case</div><div>Activity</div><div>Timestamp (completion)</div><div>Start time</div><div class="sep"></div><div class="on">Resource (performer)</div><div>Role (performer)</div><div class="sep"></div><div>Cost — summed per event</div><div>Case attribute</div><div>Event attribute</div><div>Ignore</div></div>"""
modal_page("03_open_columns", "Open… (a table needs its columns)", "open", f"""<h2>📂 Open a log or a project<span class="x">✕</span></h2>
<div class="steps"><span class="dot done">✓</span><b>Choose</b> — Procure-to-Pay.csv (1.0 MB) <span>›</span><span class="dot on">2</span><b>Columns</b><span>›</span><span class="dot">3</span>Open</div>
<div class="sec" style="margin-top:14px">▦ What each column means <span class="small muted" style="font-weight:400">— guessed from the headers; change any dropdown.</span></div>
<div class="tw">{t}</div>
<div class="small muted" style="margin-top:6px">Every role is in the dropdown, <b>cost included</b> (several columns may be costs; they are summed per event). Unmapped columns are kept as case or event attributes.</div>
<div class="cols md" style="margin-top:12px">
 <div style="flex:1;display:flex;flex-direction:column;gap:10px">
  <div class="row st"><div><div class="lab small">Date order</div><div class="input">Year first — 2011/02/16 ✓ detected</div></div><div><div class="lab small">Currency (if a cost column)</div><div class="input muted">€</div></div></div>
  <div class="note">Layout: <b>one row per event</b> · <span class="muted">one row per case (wide) → #183</span></div>
 </div>
 <div style="flex:1"><div class="ok">✓ <b>608 cases · 9,119 events · 24 activities</b><br>✓ Every start is at or before its completion<br>✓ Roles and resources on every event</div></div>
</div>
<div class="foot"><div class="btn" style="margin-right:auto">‹ Back</div><div class="btn">Cancel</div><div class="btn pri">Open log</div></div>{dd}""", phone=True)

# ------------------------------------------------------------------ 04 open: project needs its log
modal_page("04_open_project", "Open… (a project without its log)", "open", """<h2>📂 Open a log or a project<span class="x">✕</span></h2>
<div class="steps"><span class="dot done">✓</span><b>Choose</b> — Claims — Q3 review.ucmproj.json <span>›</span><span class="dot on">2</span><b>Its log</b><span>›</span><span class="dot">3</span>Open</div>
<div style="display:flex;flex-direction:column;gap:12px;margin-top:14px">
 <div class="it" style="align-items:center"><span style="font-size:26px">📄</span><div style="flex:1;min-width:0"><div class="t">Claims — Q3 review</div><div class="d" style="margin:0">Saved 28 Nov 2026 · Model view · 2 filters · 3 renamed activities · 2 dashboards · overlay median_time</div></div></div>
 <div class="sec">Saved on <code>ClaimsPaymentLog.zip</code> (sha 8f3c…a21)</div>
 <div class="it on"><div class="rd" style="margin-top:3px"><i class="on"></i></div><div><div class="t">Use the bundled sample ClaimsPaymentLog <span class="chip g">✓ same file</span></div><div class="d">Matches the saved fingerprint, nothing to upload.</div></div></div>
 <div class="it"><div class="rd" style="margin-top:3px"><i></i></div><div style="flex:1;min-width:0"><div class="t">Supply the log myself</div><div class="d">A different file is accepted with a warning (filters and renames are re-applied by name).</div>
   <div class="drop" style="padding:10px;margin-top:6px"><span class="small muted">Drop the log</span></div></div></div>
</div>
<div class="foot"><div class="btn" style="margin-right:auto">‹ Back</div><div class="btn">Cancel</div><div class="btn pri">Open project</div></div>""", mw=820, loaded=False)

# ------------------------------------------------------------------ filter tabs
FT = [("🧩","Activities"),("🗂","Cases (attributes, ƒ)"),("🗓","Time window"),("⏱","Cycle time"),("🔀","Variants"),("🧹","Cleaning"),("🕶","Privacy")]
def ftabs(on, badges):
    out = ""
    for ic,n in FT:
        b = badges.get(n, "")
        bd = f'<span class="badge{" g" if b=="new" else ""}">{b}</span>' if b else ""
        out += f"<div class='tv{' on' if n==on else ''}'><span class='ic'>{ic}</span>{n}{bd}</div>"
    return f"<div class='tabsv'>{out}</div>"
SUMMARY = """<div style="margin-top:10px;border:1px solid var(--line);border-radius:10px;padding:9px 14px;display:flex;gap:22px;align-items:center;flex-wrap:wrap">
 <div style="flex:1;min-width:220px"><div class="bar"><i style="width:{w}%;background:var(--pri)"></i></div><div class="small" style="margin-top:4px"><b>{c}</b> kept ({w}%)</div></div>
 <div><b>{e}</b> <span class="muted small">events</span></div><div><b>{a}</b> <span class="muted small">activities</span></div><div class="hide-sm"><b>{v}</b> <span class="muted small">variants</span></div></div>"""

# 05 activities at scale (CitizenJourneys, 437 activities)
acts = [(1,"User consent to access personal data of the natural persons registry",3070,False),
        (2,"User authentication using Taxisnet codes",2342,False),(3,"Successful user authentication",2173,False),
        (4,"The Data Overview",1431,False),(5,"Verification of good review data",1242,False),
        (6,"Physical identification of citizen",1053,False)]
tail = [(300,"Consumption of the e-fee by the agency",38,True),(400,"Check of data",6,True),(437,"Re-check - issue of rejection decision",1,True)]
def arow(r,n,c,out):
    w = max(2,int(200*c/3070))
    why = "<span class='chip o'>rank &gt; 200</span>" if out else ""
    return f"<tr class='{'strike' if out else ''}'><td><span class='chk'><i class='{'' if out else 'on'}'></i></span></td><td>{r}</td><td class='n' style='max-width:360px;overflow:hidden;text-overflow:ellipsis'>{n}</td><td><span class='fb' style='width:{w}px;{'background:#e5e3dc' if out else ''}'></span> {c:,}</td><td>{why}</td></tr>"
at = "<table><tr><th style='width:28px'></th><th>#</th><th>Activity</th><th>Events</th><th class='hide-sm'>Why out</th></tr>" + "".join(arow(*a) for a in acts)
at += "<tr><td></td><td></td><td class='muted'>⋯ 194 more kept · 231 more out ⋯</td><td></td><td></td></tr>" + "".join(arow(*a) for a in tail) + "</table>"
pareto = """<svg viewBox="0 0 420 120" style="width:100%;max-width:520px;height:auto;background:#fafaf8;border:1px solid #e5e5e0;border-radius:8px">
<rect x="30" y="10" width="160" height="90" fill="#fde7e5"/>
<path d="M30 100 L39 82 L51 70 L70 53 L107 34 L190 14 L300 7 L410 4" fill="none" stroke="#EE5A52" stroke-width="2.5"/>
<line x1="190" y1="10" x2="190" y2="100" stroke="#b3322b" stroke-dasharray="4 3"/>
<line x1="30" y1="100" x2="410" y2="100" stroke="#bbb"/><text x="30" y="114" font-size="10" fill="#808495">rank 1</text><text x="182" y="114" font-size="10" fill="#b3322b">200</text><text x="384" y="114" font-size="10" fill="#808495">437</text>
<text x="196" y="30" font-size="11" fill="#b3322b">top 200 = 90.4% of events</text><text x="110" y="62" font-size="10" fill="#808495">top 50 = 52.5%</text><circle cx="107" cy="34" r="0" /></svg>"""
modal_page("05_filter_activities", "Filter the log… (437 activities)", "filt", f"""<h2>⏷ Filter the log<span class="x">✕</span></h2>
<div class="small muted">CitizenJourneys: 437 activities. Applied before mining, in the order of the tabs; nothing is re-mined until <b>Apply</b>.</div>
{SUMMARY.format(w=91, c="10,721 of 11,781 cases", e="77,390 of 85,604", a="206 of 437", v="1,912 of 3,480")}
<div class="cols">
 {ftabs("Activities", {"Activities":"2","Cleaning":"new","Privacy":"new"})}
 <div style="flex:1;display:flex;flex-direction:column;gap:10px;min-width:0">
  <div class="cols md" style="margin-top:0;gap:16px"><div style="flex:1.2">
   <div class="lab small">Keep the most frequent activities: <b>top 200</b> <span class="muted">(drag on the curve)</span></div>{pareto}</div>
   <div style="flex:1;display:flex;flex-direction:column;gap:8px">
    <div class="lab small">Find activities</div><div class="input">🔎 <span>authentic</span><span class="muted small" style="margin-left:auto">6 match</span></div>
    <div class="row"><div class="btn sm" style="justify-content:center">Exclude matches</div><div class="btn sm" style="justify-content:center">Keep only matches</div></div>
    <div class="lab small" style="margin-top:4px">Excluded by hand</div><div class="input"><span class="chip o">Payment of e-fee ✕</span><span class="chip o">Check of data ✕</span></div>
   </div></div>
  <div class="row" style="align-items:center"><div class="small muted">Showing 9 of 437 · sorted by frequency</div><div style="flex:none" class="chips"><span class="chip o">All</span><span class="chip">Kept</span><span class="chip">Out</span></div></div>
  <div class="tw">{at}</div>
 </div>
</div>
<div class="foot"><div class="btn" style="margin-right:auto">↺ Reset all</div><div class="btn">Cancel</div><div class="btn pri">Apply &amp; re-mine</div></div>""", phone=True)

# 06 time window
def glyph(kind):
    # window = x 60..180 ; case bars
    win = '<rect x="60" y="4" width="120" height="44" fill="#e6effa" stroke="#2a5d9f" stroke-dasharray="3 2"/>'
    bars = {"contained":[(80,150,1),(20,100,0),(150,230,0)],
            "intersecting":[(80,150,1),(20,100,1),(150,230,1),(10,40,0)],
            "started":[(80,150,1),(20,100,0),(150,230,1)],
            "completed":[(80,150,1),(20,100,1),(150,230,0)],
            "trim":[(80,150,1),(20,100,2),(150,230,2)]}[kind]
    s = ""
    for i,(a,b,k) in enumerate(bars):
        y = 10 + i*12
        if k == 2:
            a2,b2 = max(a,60),min(b,180)
            s += f'<line x1="{a}" y1="{y}" x2="{b}" y2="{y}" stroke="#bbb" stroke-width="5" stroke-dasharray="3 3"/><line x1="{a2}" y1="{y}" x2="{b2}" y2="{y}" stroke="#EE5A52" stroke-width="5"/>'
        else:
            s += f'<line x1="{a}" y1="{y}" x2="{b}" y2="{y}" stroke="{"#EE5A52" if k else "#cfcfca"}" stroke-width="5" stroke-linecap="round"/>'
    return f'<svg viewBox="0 0 240 52" style="width:100%;height:auto">{win}{s}</svg>'
modes = [("contained","Inside the window","starts and ends inside","today"),("intersecting","Touching the window","any overlap","today"),
         ("started","Started in the window","may end after","new"),("completed","Completed in the window","may start before","new"),
         ("trim","Trim to the window","keep only the events inside","new")]
mc = "".join(f"""<div class="mode{' on' if k=='started' else ''}">{glyph(k)}<div class="t">{t}</div><div class="d">{d}</div><span class="chip{' g' if s=='today' else ' y'}" style="align-self:flex-start">{'in the app today' if s=='today' else 'new'}</span></div>""" for k,t,d,s in modes)
hist = [631,913,940,956,901,867,392]; mon = ["Sep","Oct","Nov","Dec","Jan","Feb","Mar"]
hb = "".join(f'<rect x="{20+i*58}" y="{100-h/10}" width="44" height="{h/10}" fill="{"#EE5A52" if 1<=i<=4 else "#d8d6cf"}"/><text x="{42+i*58}" y="114" font-size="10" text-anchor="middle" fill="#808495">{m}</text>' for i,(h,m) in enumerate(zip(hist,mon)))
histsvg = f'<svg viewBox="0 0 440 120" style="width:100%;max-width:560px;height:auto;background:#fafaf8;border:1px solid #e5e5e0;border-radius:8px">{hb}<rect x="72" y="2" width="282" height="100" fill="none" stroke="#b3322b" stroke-width="2"/><circle cx="72" cy="52" r="6" fill="#EE5A52"/><circle cx="354" cy="52" r="6" fill="#EE5A52"/></svg>'
modal_page("06_filter_time", "Filter the log… (time window)", "filt", f"""<h2>⏷ Filter the log<span class="x">✕</span></h2>
{SUMMARY.format(w=66, c="3,710 of 5,600 cases", e="≈51,800 of 78,126", a="25 of 25", v="≈140 of 164")}
<div class="cols">
 {ftabs("Time window", {"Activities":"1","Time window":"1","Cleaning":"new","Privacy":"new"})}
 <div style="flex:1;display:flex;flex-direction:column;gap:12px;min-width:0">
  <div class="row st" style="align-items:flex-end"><div><div class="lab small">From</div><div class="input">2022-10-01 00:00</div></div><div><div class="lab small">To</div><div class="input">2023-01-31 23:59</div></div><div class="hide-sm" style="flex:none"><div class="btn sm">Whole log</div></div></div>
  <div>{histsvg}<div class="small muted">cases starting per month · drag the handles</div></div>
  <div class="sec" style="margin:4px 0 0">Which cases count as “in the window”?</div>
  <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px">{mc}</div>
  <div class="small muted">Red = kept. pm4py's own modes are <i>contained</i>, <i>intersecting</i> and <i>events</i> (trim); <i>started in</i> / <i>completed in</i> select on the case's first or last event.</div>
 </div>
</div>
<div class="foot"><div class="btn" style="margin-right:auto">↺ Reset all</div><div class="btn">Cancel</div><div class="btn pri">Apply &amp; re-mine</div></div>""")

# ------------------------------------------------------------------ 07 save
modal_page("07_save", "Save…", "save", """<h2>💾 Save or export<span class="x">✕</span></h2>
<div class="row st" style="margin-top:8px;align-items:flex-end"><div style="flex:2"><div class="lab small">Name (used for every file below)</div><div class="input">Claims — Q3 review</div></div><div style="flex:3" class="small muted">Captures the log reference, miner settings, filters, renames, performers, costs, overlay, split / family / scenario settings, the open view and 2 dashboards.</div></div>
<div class="sec" style="margin-top:16px">Project — to resume later or share</div>
<div class="cols md" style="margin-top:0;gap:14px">
 <div class="card3"><div class="t">📄 Settings only</div><div class="ext">Claims — Q3 review.ucmproj.json · 6 KB</div><div class="small">Reopens on the same log. Best for a bundled sample or a log the other person already has.</div><div class="btn" style="justify-content:center;margin-top:auto">⬇ Download</div></div>
 <div class="card3" style="border:2px solid var(--pri);background:var(--sel)"><div class="t">📦 Bundle (log inside) <span class="chip o">to share</span></div><div class="ext">Claims — Q3 review.ucmproj.zip · 2.8 MB</div><div class="small">Self-contained: anyone can reopen it with <b>Open…</b>.</div><div class="chk small"><i class="on"></i>Pseudonymise cases, people and chosen attributes first <span class="chip">#186</span></div><div class="btn pri" style="margin-top:auto">⬇ Download</div></div>
 <div class="card3"><div class="t">🐍 Python pipeline</div><div class="ext">.py + .ipynb</div><div class="chk small"><i class="on"></i>Scenario synthesis</div><div class="chk small"><i class="on"></i>Model family</div><div class="chk small"><i class="on"></i>Dashboards (2)</div><div class="btn" style="justify-content:center;margin-top:auto">⬇ Download</div></div>
</div>
<div class="sec" style="margin-top:18px">Data</div>
<div class="cols md" style="margin-top:0;gap:14px"><div class="it" style="align-items:center;flex:1"><span>🗎</span><div style="flex:1;min-width:0"><div class="t">Filtered event log</div><div class="d" style="margin:0">4,990 cases · the log the model was mined from</div></div><span class="btn sm">XES</span><span class="btn sm">CSV</span></div>
 <div class="it" style="align-items:center;background:#fafaf8;flex:1"><span>🗺</span><div style="flex:1;min-width:0"><div class="t">Model files</div><div class="d" style="margin:0">SVG · PNG · .jucm · BPMN stay next to the diagram in the Model view</div></div></div></div>
<div class="foot"><span class="small muted" style="margin-right:auto">Dashboards read from this browser 2 min ago · <u>refresh</u></span><div class="btn">Close</div></div>""", mw=1060)

# ------------------------------------------------------------------ 08 columns, performers & costs
perf = """<table><tr><th>Event attribute</th><th>Values</th><th>Per activity</th><th>Recommendation</th></tr>
<tr style="background:var(--sel)"><td><b>org:role</b></td><td>10</td><td>1 (median)</td><td><span class="chip g">✓ recommended</span> one role per activity: a clean component per role</td></tr>
<tr><td>org:resource</td><td>58</td><td>11 (median)</td><td><span class="chip b">individuals</span> many people share each activity: busy maps, use with Min support</td></tr>
<tr class="strike"><td>Broker</td><td>12</td><td>12</td><td><span class="chip">case-level</span> constant within a case: not a performer</td></tr></table>"""
modal_page("08_columns_costs", "Log columns, performers & costs…", "cols", f"""<h2>▦ Log columns, performers &amp; costs<span class="x">✕</span></h2>
<div class="small muted">What the log's attributes mean. For a CSV, Excel or Parquet log the column table of <b>Open…</b> (sketch 3) appears here too and can be changed later.</div>
<div class="sec" style="margin-top:14px">👥 Performers — who executes the activities (UCM components)</div>
<div class="tw">{perf}</div>
<div class="small muted" style="margin-top:5px">Only event-level attributes that vary within a case are candidates; ranked by how cleanly they assign each activity to a performer.</div>
<div class="cols md">
 <div style="flex:1;display:flex;flex-direction:column;gap:10px">
  <div class="row st"><div><div class="lab small">Performer attribute</div><div class="sel" style="border:1px solid var(--line)">org:role <span>⌄</span></div></div><div><div class="lab small">Min support</div><div class="slider" style="margin-top:14px"><div class="fill" style="width:10%"></div><div class="knob" style="left:8%"></div></div><div class="small muted">0.10 of an activity's events</div></div></div>
 </div>
 <div style="flex:1;display:flex;flex-direction:column;gap:10px">
  <div class="sec" style="margin:0">₵ Costs</div>
  <div class="row st"><div style="flex:2"><div class="lab small">Cost columns (summed per event)</div><div class="input"><span class="chip o">ResourceCost ✕</span><span class="chip o">FixedCost ✕</span></div></div><div><div class="lab small">Currency</div><div class="input">€</div></div></div>
  <div class="note" style="opacity:.75">🔒 <b>Rates and business calendar</b> — hourly rates per role / resource, fixed cost per activity, working hours and holidays. Planned in #175 stages 1–2; they would be tabs of a <b>Costs…</b> window of their own.</div>
 </div>
</div>
<div class="foot"><div class="btn">Cancel</div><div class="btn pri">Apply</div></div>""", mw=1080)

# ------------------------------------------------------------------ 09 overlay
NODE = [("Frequency",["traversal_frequency","frequency","case_coverage","relative_frequency","repeat_frequency"]),
        ("Service time",["median_time","mean_time","total_time","p90_time","p95_time","max_time","+ min, std"]),
        ("Sojourn time",["sojourn_median_time","sojourn_mean_time","sojourn_total_time","+ 4"]),
        ("Cost",["cost_median","cost_mean","cost_total","+ p90, p95, max, min, std"])]
EDGE = [("Frequency",["traversal_frequency","traversal_percentage","frequency","case_frequency","relative_frequency","percentage"]),
        ("Time",["median_time","mean_time","total_time","p90_time","p95_time","max_time","+ min, std"])]
def metcol(title, order, mets):
    h = f"<div class='sec'>{title} <span class='small muted' style='font-weight:400'>pick up to 2</span></div>"
    for g, ms in mets:
        h += f"<div class='small muted' style='margin:6px 0 3px'>{g}</div><div class='chips'>"
        for m in ms:
            if m in order:
                i = order.index(m)
                h += f"<span class='chip o' style='font-size:12.5px;padding:2px 9px 2px 3px;display:inline-flex;align-items:center'><span class='num{' two' if i else ''}'>{i+1}</span>{m}</span>"
            else:
                h += f"<span class='chip' style='font-size:12.5px;padding:3px 10px'>{m}</span>"
        h += "</div>"
    return h
svg = """<svg viewBox="0 0 380 210" style="width:100%;height:auto;background:#fafaf8;border:1px solid #e5e5e0;border-radius:10px">
<circle cx="25" cy="105" r="9" fill="#31333f"/>
<path d="M34 105 L95 105" stroke="#2a5d9f" stroke-width="7"/><path d="M155 105 C190 105,190 50,220 50" stroke="#2a5d9f" stroke-width="5" fill="none"/><path d="M155 105 C190 105,190 160,220 160" stroke="#9fb7d8" stroke-width="2.5" fill="none"/>
<path d="M280 50 C310 50,310 105,330 105" stroke="#2a5d9f" stroke-width="5" fill="none"/><path d="M280 160 C310 160,310 105,330 105" stroke="#9fb7d8" stroke-width="2.5" fill="none"/>
<rect x="95" y="90" width="60" height="30" rx="6" fill="#f3b3ad" stroke="#c24a43"/><text x="125" y="109" font-size="11" text-anchor="middle">Register</text>
<rect x="220" y="35" width="60" height="30" rx="6" fill="#d8453c" stroke="#9e2b24"/><text x="250" y="54" font-size="11" fill="#fff" text-anchor="middle">Assess</text>
<text x="250" y="80" font-size="10" text-anchor="middle" fill="#31333f">① 2.1 d  ② 2,790</text>
<rect x="220" y="145" width="60" height="30" rx="6" fill="#fbe0dd" stroke="#c24a43"/><text x="250" y="164" font-size="11" text-anchor="middle">Quick</text>
<text x="120" y="66" font-size="10" fill="#2a5d9f">① 50%  ② 2,790</text>
<path d="M330 93 L352 105 L330 117 Z" fill="#31333f"/></svg>"""
scope = [("Local (per map)","each map on its own min/max",True,True),("Per family member","each member across its maps",False,False),("Global","one range across all members",False,False)]
sc = "".join(f"""<div class="rd" style="align-items:flex-start"><i class="{'on' if on else ''}" style="margin-top:3px"></i><div><div>{n} {'' if ok else '<span class="chip">needs a family</span>'}</div><div class="small muted">{d}</div></div></div>""" for n,d,on,ok in scope)
modal_page("09_overlay", "Performance overlay…", "ovl", f"""<h2>◔ Performance overlay<span class="x">✕</span></h2>
<div class="small muted"><span class="num">1</span> drives the heat-map (colour and thickness) and is printed first; <span class="num two">2</span> is printed beside it. Click a chosen chip to make it ①. Most-used statistics come first.</div>
<div class="cols md">
 <div style="flex:1.1">{metcol('On activities', ['median_time','traversal_frequency'], NODE)}</div>
 <div style="flex:1">{metcol('On edges', ['traversal_percentage','traversal_frequency'], EDGE)}</div>
 <div style="flex:1;display:flex;flex-direction:column;gap:10px"><div class="sec" style="margin:0">Preview</div>{svg}
  <div class="small muted">red = ① median_time · blue/thicker = ① traversal_percentage</div>
  <div class="chk"><i class="on"></i>Heat-map emphasis</div>
  <div class="lab small" style="margin-top:2px"><b>Heat-map scale</b></div><div class="radio">{sc}</div>
  <div class="chk"><i class="on"></i>Replay the log for traversal counts</div></div>
</div>
<div class="foot"><div class="btn">Cancel</div><div class="btn pri">Apply</div></div>""")

# ------------------------------------------------------------------ 10 decomposition
tree = """<svg viewBox="0 0 420 190" style="width:100%;height:auto;background:#fafaf8;border:1px solid #e5e5e0;border-radius:10px">
<rect x="150" y="10" width="120" height="34" rx="6" fill="#fff" stroke="#31333f"/><text x="210" y="31" font-size="12" text-anchor="middle">Root map · 7</text>
<g font-size="11" text-anchor="middle">
<path d="M170 44 L60 100 M195 44 L160 100 M225 44 L260 100 M250 44 L360 100" stroke="#bbb"/>
<rect x="15" y="100" width="90" height="30" rx="6" fill="#fde7e5" stroke="#c24a43"/><text x="60" y="119">Assess · 8</text>
<rect x="115" y="100" width="90" height="30" rx="6" fill="#fff" stroke="#31333f"/><text x="160" y="119">Fund · 5</text>
<rect x="215" y="100" width="90" height="30" rx="6" fill="#fff" stroke="#31333f"/><text x="260" y="119">Pay · 4</text>
<rect x="315" y="100" width="90" height="30" rx="6" fill="#fff" stroke="#31333f"/><text x="360" y="119">Decline · 4</text>
<path d="M60 130 L60 150" stroke="#bbb"/><rect x="15" y="150" width="90" height="28" rx="6" fill="#fff" stroke="#31333f"/><text x="60" y="168">Amend loop · 3</text>
</g><text x="300" y="175" font-size="10" fill="#808495">· n = activities on the map</text></svg>"""
modal_page("10_decomposition", "Decomposition (Custom)", "decomp", f"""<h2>⑂ Custom decomposition<span class="x">✕</span></h2>
<div class="small muted">Opens when <b>Custom</b> is chosen in the Decomposition box (and from its ✎ while Custom is on). <i>off</i>, <i>auto</i> and the presets need no window.</div>
<div class="cols md">
 <div style="flex:1;display:flex;flex-direction:column;gap:14px">
  <div><div class="lab">Largest map: at most <b>8</b> activities</div><div class="slider" style="margin-top:12px"><div class="fill" style="width:16%"></div><div class="knob" style="left:14%"></div></div><div class="small muted">bigger maps are cut at their largest sub-process</div></div>
  <div><div class="lab">Smallest plug-in: at least <b>4</b> activities</div><div class="slider" style="margin-top:12px"><div class="fill" style="width:30%"></div><div class="knob" style="left:28%"></div></div><div class="small muted">smaller pieces stay inline</div></div>
  <div><div class="lab">Balance: <b>0.20</b></div><div class="slider" style="margin-top:12px"><div class="fill" style="width:20%"></div><div class="knob" style="left:18%"></div></div><div class="small muted">a branch needs this share of its parent's activities to become a plug-in</div></div>
  <div class="note">Start from: <span class="chip">auto (8 / 4 here)</span> <span class="chip">small maps 6 / 3</span> <span class="chip">larger maps 8 / 4</span></div>
  <div class="note">The four “cut on sequence / parallel / choice / loop” boxes are gone from the app (always on); the API and saved projects keep them.</div>
 </div>
 <div style="flex:1"><div class="sec">Preview</div>{tree}<div class="ok" style="margin-top:10px">Root map + 5 plug-ins · largest 8 activities · 2 levels</div></div>
</div>
<div class="foot"><div class="btn">Cancel</div><div class="btn pri">Apply</div></div>""", mw=1000)

# ------------------------------------------------------------------ 11 next steps
J = [("Open","done"),("Prepare","done"),("Mine","done"),("Explain","now"),("Compare",""),("Share","")]
jr = "".join(f'<span class="js {c}">{"✓ " if c=="done" else ("● " if c=="now" else "")}{n}</span>' + ('<span class="arrow">›</span>' if i < len(J)-1 else "") for i,(n,c) in enumerate(J))
SUG = [("🎬","Look at the 610 cases that do not fit","4,990 of 5,600 cases (89%) follow the map exactly; the others take paths it does not draw.","Evidence: replay fitness of this model","Open Scenarios"),
       ("👥","Do the channels run the claims differently?","The split advisor found one process, not several, so a <b>model family</b> per <code>Channel</code> is the way to compare its 3 values.","Evidence: 5 categorical case attributes; no split suggested","Open Family view"),
       ("₵","Price the process","<code>ResourceCost</code> and <code>FixedCost</code> are mapped: 1,280,019.68 in all. Which performer costs most?","Evidence: cost columns found","Open Costs by performer"),
       ("💾","Save your work","2 filters, 3 renamed activities and an overlay are not saved anywhere yet.","","Save…")]
sg = "".join(f'<div class="sug"><span style="font-size:22px">{i}</span><div style="min-width:0"><div class="t">{t}</div><div class="d">{d}</div>{f"<div class=ev>{e}</div>" if e else ""}</div><div class="btn sm">{b} ›</div></div>' for i,t,d,e,b in SUG)
modal_page("11_next_steps", "🧭 Next steps", None, f"""<h2>🧭 Next steps<span class="x">✕</span></h2>
<div class="small muted">Suggestions from the log and what you have done so far: plain rules, no AI, nothing is changed until you click.</div>
<div class="journey">{jr}</div>
<div class="cols md">
 <div style="flex:1.5;display:flex;flex-direction:column;gap:10px"><div class="sec" style="margin:0">Suggested now</div>{sg}</div>
 <div style="flex:1;display:flex;flex-direction:column;gap:10px">
  <div class="sec" style="margin:0">In the Model view you can also</div>
  <div class="list small">
   <div class="it" style="padding:7px 10px">🎬 <div>Turn the map into <b>scenarios</b> and replay them <span class="muted">— Scenarios view</span></div></div>
   <div class="it" style="padding:7px 10px">🤝 <div>Mine the <b>hand-over network</b> between performers</div></div>
   <div class="it" style="padding:7px 10px">◔ <div>Show <b>waiting times</b> on the edges</div></div>
   <div class="it" style="padding:7px 10px">⬇ <div>Export to <b>jUCMNav</b> or <b>BPMN</b></div></div></div>
  <div class="sec" style="margin:6px 0 0">Learn</div>
  <div class="small">📘 <u>Walkthrough on the claims log</u> · <u>What the metrics mean</u> · <u>UCM notation in 2 minutes</u></div>
  <div class="chk small" style="margin-top:6px"><i></i>Show a hint under the view bar after each step</div>
 </div>
</div>
<div class="foot"><span class="small muted" style="margin-right:auto">Done: Open · Prepare · Mine. Each step lights up once used.</span><div class="btn">Close</div></div>""", mw=1100, guide_hl=True, phone=True)

# ------------------------------------------------------------------ render
SIZES = {"wide": (1440, 900), "narrow": (1024, 768)}
with sync_playwright() as pw:
    br = pw.chromium.launch(channel="msedge")
    for tag, (w, h) in SIZES.items():
        (OUT / tag).mkdir(exist_ok=True)
        pg = br.new_page(viewport={"width": w, "height": h}, device_scale_factor=1.25)
        for name in PAGES:
            pg.goto((SRC / f"{name}.html").as_uri()); pg.wait_for_timeout(500)
            pg.screenshot(path=str(OUT / tag / f"{name}.png"))
        pg.close()
    (OUT / "phone").mkdir(exist_ok=True)
    pg = br.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
    for name, phone in PAGES.items():
        if not phone: continue
        pg.goto((SRC / f"{name}.html").as_uri()); pg.add_style_tag(content=PHONE_CSS); pg.wait_for_timeout(500)
        pg.screenshot(path=str(OUT / "phone" / f"{name}.png"), full_page=True)
    br.close()
print("ok", len(PAGES))
