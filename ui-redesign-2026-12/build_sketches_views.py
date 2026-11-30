"""Round-3 sketches: grouped view bar, Model toolbar, Organisation view, merged Family view, Scenarios tabs."""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
src = (HERE / "build2.py").read_text(encoding="utf-8")
head = src.split("# ------------------------------------------------------------------ 01")[0]
OUT = Path(sys.argv[1]).resolve()
sys.argv = [sys.argv[0], str(OUT), sys.argv[2]]
exec(head)  # CSS, PHONE_CSS, rail(), LOGO, SRC, page(), PAGES ...

CSS += r"""
.gbar{display:flex;align-items:flex-end;gap:14px;border-bottom:1px solid #ececea;padding-bottom:8px;flex-wrap:wrap}
.grp{display:flex;flex-direction:column;gap:3px}
.gl{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--mute);padding-left:6px}
.gt{display:flex;gap:2px;background:#f6f6f3;border-radius:10px;padding:3px}
.grp.ghost .gt{border:1.5px dashed #d5d5cf;background:#fff}.grp.ghost .vt{color:#b9b9b4}
.gsel{display:none}
.tool{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:12px}
.seg{display:flex;border:1px solid var(--line);border-radius:8px;overflow:hidden}.seg span{padding:5px 12px;font-size:14px}.seg .on{background:var(--pri);color:#fff;font-weight:600}
.subtabs{display:flex;gap:18px;border-bottom:1px solid #ececea;margin-top:14px}
.subtabs span{padding:8px 2px;font-size:15px;color:#666}.subtabs .on{color:#b3322b;font-weight:700;box-shadow:inset 0 -3px 0 var(--pri)}
.kpi{display:flex;gap:28px;flex-wrap:wrap;margin-top:10px}.kpi div{font-size:13px;color:var(--mute)}.kpi b{display:block;font-size:22px;color:var(--ink);font-weight:600}
.panel{border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.exp{border:1px solid var(--line);border-radius:10px;padding:9px 14px;display:flex;gap:10px;align-items:center;font-size:14.5px}
.up{color:#b3322b}.dn{color:#2a5d9f}
@media (max-width:1180px){ .gl{display:none} }
@media (max-width:820px){ .gbar .grp{display:none}.gsel{display:flex;gap:8px;flex:1;margin-top:26px}.gsel .sel{border:1px solid var(--line);flex:1;white-space:nowrap;font-size:13.5px}.dd{display:none}.guide{margin-top:26px} }
"""

def rail3(active=None):
    r = rail(active)
    # Notation leaves the rail (it moves to the Model toolbar)
    return r.split('<div class="h">◇ Notation</div>')[0] + "</div>"

GROUPS = [("Process (UCM)", [("🗺","Model"),("🎬","Scenarios"),("👥","Family"),("🏢","Organisation")], False),
          ("Analytics", [("📊","Dashboards")], False),
          ("Goals (GRL) — later", [("🎯","Goal model"),("⚖","Strategies"),("🔗","Traceability")], True)]
def gbar(on):
    g = ""
    for name, views, ghost in GROUPS:
        v = "".join(f'<div class="vt{" on" if n==on else ""}">{i}<span class="lbl">{n}</span></div>' for i,n in views)
        g += f'<div class="grp{" ghost" if ghost else ""}"><div class="gl">{name}</div><div class="gt">{v}</div></div>'
    grp = next(gn for gn, vs, _ in GROUPS if any(n == on for _, n in vs)).split(" —")[0]
    mob = f'<div class="gsel"><span class="btn burger sm">☰</span><div class="sel">{grp} ▾</div><div class="sel">{on} ▾</div></div>'
    return f'<div class="gbar">{mob}{g}<div class="btn guide" style="margin-bottom:2px">🧭 <span class="lbl">Next steps</span></div></div>'

def view_page(name, tag, on, body, phone=False, active=None):
    page(name, f"""<div class="app">{rail3(active)}<div class="main" style="overflow:auto">{gbar(on)}{body}</div></div><div class="tag">SKETCH · {tag}</div>""", phone)

# ---------------------------------------------------------------- UCM-like diagram (claims, cost heat)
UCM = """<svg viewBox="0 0 900 330" style="width:100%;height:auto;background:#fff;border:1px solid #e5e5e0;border-radius:10px">
<g font-size="12" font-family="Source Sans 3, sans-serif">
<rect x="20" y="20" width="250" height="140" rx="8" fill="#fbfaf6" stroke="#9a9a92"/><text x="30" y="38" font-weight="700">Claims Officer</text>
<rect x="300" y="20" width="250" height="140" rx="8" fill="#fbfaf6" stroke="#9a9a92"/><text x="310" y="38" font-weight="700">Claims Manager</text>
<rect x="580" y="20" width="300" height="140" rx="8" fill="#fbfaf6" stroke="#9a9a92"/><text x="590" y="38" font-weight="700">Funding Officer</text>
<rect x="300" y="180" width="250" height="130" rx="8" fill="#fbfaf6" stroke="#9a9a92"/><text x="310" y="198" font-weight="700">Customer Service</text>
<rect x="20" y="180" width="250" height="130" rx="8" fill="#fbfaf6" stroke="#9a9a92"/><text x="30" y="198" font-weight="700">Claims Administrator</text>
<circle cx="45" cy="95" r="8" fill="#31333f"/>
<path d="M53 95 L150 95 L230 95 L330 95 L420 95 C470 95 470 60 520 60 L620 60 L780 60 L850 60" fill="none" stroke="#2a5d9f" stroke-width="5"/>
<path d="M420 95 C470 95 470 245 420 245 L380 245" fill="none" stroke="#9fb7d8" stroke-width="2.5"/>
<path d="M150 95 C150 140 150 230 160 245 L230 245" fill="none" stroke="#9fb7d8" stroke-width="2.5"/>
<line x1="850" y1="48" x2="850" y2="72" stroke="#31333f" stroke-width="5"/>
<g stroke-width="3"><path d="M100 87 l14 16 m0 -16 l-14 16" stroke="#e7928b"/><path d="M200 87 l14 16 m0 -16 l-14 16" stroke="#d8453c"/>
<path d="M350 87 l14 16 m0 -16 l-14 16" stroke="#9e2b24"/><path d="M640 52 l14 16 m0 -16 l-14 16" stroke="#d8453c"/><path d="M740 52 l14 16 m0 -16 l-14 16" stroke="#e7928b"/>
<path d="M400 237 l14 16 m0 -16 l-14 16" stroke="#e7928b"/><path d="M190 237 l14 16 m0 -16 l-14 16" stroke="#f1b9b4"/></g>
<text x="80" y="122">Register</text><text x="185" y="122">Verify</text><text x="335" y="122">Assess</text><text x="625" y="88">Approve funding</text><text x="728" y="88">Schedule payment</text>
<text x="380" y="275">Inform customer</text><text x="170" y="275">Close claim</text>
<text x="470" y="52" fill="#2a5d9f" font-size="11">72%</text><text x="470" y="150" fill="#2a5d9f" font-size="11">28%</text>
<rect x="620" y="250" width="250" height="60" rx="8" fill="#fff" stroke="#e5e5e0"/><text x="632" y="270" font-size="11" fill="#808495">contours: cost_median (brown ramp would apply)</text>
<text x="632" y="288" font-size="11" fill="#808495">edges: traversal_percentage</text><text x="632" y="304" font-size="11" fill="#808495">illustrative map, not the mined one</text>
</g></svg>"""

# ---------------------------------------------------------------- 12 grouped bar + model toolbar
exp_menu = """<div class="dd" style="position:absolute;right:40px;top:150px;width:230px"><div class="small muted">Export this map</div><div>🖼 SVG (vector)</div><div>🖼 PNG…</div><div class="on">🧭 jUCMNav .jucm (with scenarios)</div><div>⬡ BPMN 2.0…</div><div class="sep"></div><div>▦ Pin to a dashboard</div></div>"""
model_body = f"""
<div style="display:flex;align-items:baseline;gap:18px;flex-wrap:wrap;margin-top:12px"><h1 style="margin:0;font-size:26px">Model</h1><span class="muted small">25 activities · 5,600 cases · 78,126 events · 164 variants · <b style="color:var(--ink)">89% fit exactly</b></span></div>
<div class="tool" style="position:relative">
 <div class="seg"><span class="on">UCM</span><span>BPMN</span></div>
 <div class="btn sm">Height 620 ⌄</div><div class="btn sm">⤢ Fit</div><div class="btn sm">− 100% +</div>
 <div class="btn sm hl" style="margin-left:auto">⬇ Export ▾</div><div class="btn sm">▦ Pin</div>
</div>
<div style="margin-top:10px">{UCM}</div>
<div style="display:flex;flex-direction:column;gap:8px;margin-top:10px">
 <div class="exp">👥 <b>Performers</b><span class="muted small">org:role · 10 components on the map</span><span style="margin-left:auto" class="muted">⌄</span></div>
 <div class="exp">₵ <b>Costs by performer</b><span class="muted small">1,280,019.70 in all · Funding Officer 291,170 · Claims Manager 233,886 · …</span><span style="margin-left:auto" class="muted">⌄</span></div>
 <div class="exp muted">🛠 Show technical details<span style="margin-left:auto">⌄</span></div>
</div>
<div class="anno" style="margin-top:12px"><b>Model keeps the basics:</b> performers as components, the cost overlay and <i>Costs by performer</i> stay here (no other view needed). The notation switch, height, zoom, export and pin move into one toolbar; the log export moves to Save…; the hand-over network moves to Organisation.</div>
{exp_menu}"""
view_page("12_views_model", "grouped view bar + Model toolbar", "Model", model_body, phone=True)

# ---------------------------------------------------------------- 14 organisation
roles = [("Claims Manager",12,13904,3,233886.0,0.5),("Funding Officer",8,11269,6,291170.3,0.6),("Claims Administrator",6,11200,2,97120.4,0.4),
         ("Claims Officer",3,10524,5,38434.8,0.0),("Customer Service",11,6764,5,200699.9,0.8),("Medium Complexity Claims",7,6757,6,172255.0,0.3),
         ("High Complexity Claims",5,5459,6,151320.8,0.3),("System",1,4990,1,0.0,0.0),("Low Complexity Claims",4,4300,6,81521.2,0.3),("Finance",1,2959,2,13611.3,0.1)]
rt = "<table><tr><th>Performer (org:role)</th><th>People</th><th>Events</th><th>Activities</th><th>Cost</th><th class='hide-sm'>Median service</th><th class='hide-sm'>Hands work to most</th></tr>"
most = {"Claims Officer":"Claims Manager (5,534)","Claims Manager":"System (4,990)","System":"Claims Officer (4,990)","Funding Officer":"Claims Administrator (3,604)",
        "Finance":"Funding Officer (2,959)","Claims Administrator":"Claims Officer (2,810)","Customer Service":"Claims Administrator (1,996)","High Complexity Claims":"Funding Officer (1,399)","Medium Complexity Claims":"Funding Officer (1,421)","Low Complexity Claims":"Funding Officer (1,000)"}
for n,p,e,a,c,s in roles:
    w = int(120*c/291170.3)
    rt += f"<tr><td>{n}</td><td>{p}</td><td>{e:,}</td><td>{a}</td><td><span class='fb' style='width:{w}px;background:#b08a6a'></span> {c:,.0f}</td><td class='hide-sm'>{s:.1f} h</td><td class='hide-sm'>{most.get(n,'—')}</td></tr>"
rt += "</table>"
nodes = {"Claims Officer":(90,70),"Claims Manager":(330,50),"System":(250,190),"Medium Complexity":(90,250),"Claims Administrator":(520,170),"Funding Officer":(640,60),"Finance":(800,140),"Customer Service":(700,260)}
edges = [("Claims Officer","Claims Manager",5534),("Claims Manager","System",4990),("System","Claims Officer",4990),("Funding Officer","Claims Administrator",3604),
         ("Finance","Funding Officer",2959),("Claims Administrator","Claims Officer",2810),("Claims Administrator","Claims Manager",2790),("Claims Officer","Medium Complexity",2151),("Customer Service","Claims Administrator",1996)]
es = ""
for a,b,n in edges:
    (x1,y1),(x2,y2) = nodes[a],nodes[b]
    w = 1.5 + 6*n/5534
    mx,my = (x1+x2)/2+(y2-y1)*0.12,(y1+y2)/2-(x2-x1)*0.12
    es += f'<path d="M{x1} {y1} Q{mx} {my} {x2} {y2}" fill="none" stroke="#2a5d9f" stroke-opacity=".75" stroke-width="{w:.1f}" marker-end="url(#ar)"/><text x="{mx}" y="{my}" font-size="10" fill="#2a5d9f" text-anchor="middle">{n:,}</text>'
ns = "".join(f'<g><rect x="{x-62}" y="{y-14}" width="124" height="28" rx="14" fill="#fff" stroke="#31333f"/><text x="{x}" y="{y+4}" font-size="11.5" text-anchor="middle">{k}</text></g>' for k,(x,y) in nodes.items())
hsvg = f'<svg viewBox="0 0 880 300" style="width:100%;height:auto;background:#fafaf8;border:1px solid #e5e5e0;border-radius:10px"><defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0 L10 5 L0 10z" fill="#2a5d9f"/></marker></defs>{es}{ns}</svg>'
org_body = f"""
<div style="display:flex;align-items:baseline;gap:18px;flex-wrap:wrap;margin-top:12px"><h1 style="margin:0;font-size:26px">Organisation</h1><span class="muted small">who does the work, who hands it to whom, at what cost · performers = org:role (10)</span></div>
<div class="subtabs"><span class="on">Hand-over network</span><span>Performers</span><span class="muted">Rates &amp; calendar <span class="chip">#175</span></span></div>
<div class="cols md" style="margin-top:12px">
 <div style="flex:3">{hsvg}<div class="small muted" style="margin-top:4px">Edges = hand-offs between different performers (self-hand-offs folded); thickness = count. Numbers here are consecutive events in the log; the app counts them along the replayed model.</div></div>
 <div style="flex:1;display:flex;flex-direction:column;gap:10px">
  <div><div class="lab small">Colour edges by</div><div class="seg"><span class="on">Count</span><span>Delay</span><span>Cost</span></div></div>
  <div><div class="lab small">Show hand-offs above</div><div class="slider" style="margin-top:12px"><div class="fill" style="width:30%"></div><div class="knob" style="left:28%"></div></div><div class="small muted">1,500 · 9 of 31 edges</div></div>
  <div class="note">Click a performer to highlight its in- and out-flow; pin the network to a dashboard.</div>
 </div>
</div>
<div class="sec" style="margin-top:14px">Performers at a glance</div><div class="tw">{rt}</div>
<div class="anno" style="margin-top:12px"><b>Both views, different depth:</b> the Model view keeps performers as components and the costs-by-performer summary; Organisation adds the hand-over network (moved from Model), the per-performer profile, and later the rates and calendar of #175.</div>"""
view_page("14_organisation", "Organisation view (new)", "Organisation", org_body)

# ---------------------------------------------------------------- 15 family: cells | compare | report
cmp = [("Quick Assessment",0.51,0.48),("Assess Claim",0.49,0.52),("Analyze Claim",0.51,0.55),("Request Customer Info",0.13,0.14),("Cancel Claim",0.11,0.10),("Close Assessment_Human",1.46,1.46)]
ct = "<table><tr><th>Activity</th><th>A Online</th><th>B Email</th><th>Δ (B−A)</th><th>Ratio</th></tr>"
for n,a,b in cmp:
    d = b-a; cls = "up" if d>0.005 else ("dn" if d<-0.005 else "muted")
    ct += f"<tr><td>{n}</td><td>{a:.2f}</td><td>{b:.2f}</td><td class='{cls}'>{d:+.2f}</td><td>{(b/a):.2f}</td></tr>"
ct += "</table>"
fam_body = f"""
<div style="display:flex;align-items:baseline;gap:18px;flex-wrap:wrap;margin-top:12px"><h1 style="margin:0;font-size:26px">Family</h1><span class="muted small">one model per value of a case attribute, compared side by side</span></div>
<div class="tool"><div><div class="lab small">First attribute</div><div class="sel" style="border:1px solid var(--line);min-width:200px">Channel (3 values) ⌄</div></div><div><div class="lab small">Second attribute</div><div class="sel" style="border:1px solid var(--line);min-width:160px">(none) ⌄</div></div><div class="btn sm" style="align-self:flex-end">💡 Suggest attributes</div></div>
<div class="subtabs"><span>▦ Cells</span><span class="on">⚖ Compare</span><span>📄 Report</span></div>
<div class="tool" style="margin-top:12px"><div><div class="lab small">Process A</div><div class="sel" style="border:1px solid #6aa96a;min-width:220px">🟩 Online · 2,830 cases ⌄</div></div><div class="small muted" style="align-self:flex-end;padding-bottom:8px">vs</div><div><div class="lab small">Process B</div><div class="sel" style="border:1px solid #e0a050;min-width:220px">🟧 Email · 879 cases ⌄</div></div></div>
<div class="kpi"><div>Median case duration<b>15.8 d · 16.0 d</b></div><div>Cases<b>2,830 · 879</b></div><div>Verdict<b style="font-size:16px">alike: same activities, shares within ±0.04</b></div></div>
<div class="cols md" style="margin-top:12px">
 <div style="flex:1.2"><div class="sec">Activity comparison <span class="small muted" style="font-weight:400">— executions per case</span></div><div class="tw">{ct}</div></div>
 <div style="flex:1"><div class="sec">Choices <span class="small muted" style="font-weight:400">— OR-fork branch shares, aligned</span></div>
  <div class="panel small"><b>After Verify Claim</b><div style="margin-top:8px">Quick Assessment</div><div class="bar"><i style="width:51%;background:#6aa96a"></i></div><div class="bar" style="margin-top:3px"><i style="width:48%;background:#e0a050"></i></div>
  <div style="margin-top:8px">Assess Claim</div><div class="bar"><i style="width:49%;background:#6aa96a"></i></div><div class="bar" style="margin-top:3px"><i style="width:52%;background:#e0a050"></i></div></div></div>
</div>
<div class="anno" style="margin-top:12px"><b>Family + Compare merged:</b> the attribute choice is made once, above the tabs; <i>Cells</i> is today's Family view, <i>Compare</i> today's Compare view, <i>Report</i> the HTML family report and downloads. The A/B pickers use the same green/orange as the Scenarios simulation.</div>"""
view_page("15_family_compare", "Family view (Family + Compare merged)", "Family", fam_body)

# ---------------------------------------------------------------- 16 scenarios tabs
sc_body = """
<div style="display:flex;align-items:baseline;gap:18px;flex-wrap:wrap;margin-top:12px"><h1 style="margin:0;font-size:26px">Scenarios</h1><span class="muted small">executable scenarios synthesised from the log's variants</span></div>
<div class="subtabs"><span class="on">🎬 Scenarios</span><span>🔀 Conditions</span><span>▶ Simulation</span><span class="muted">⬇ Export ▾</span></div>
<div class="cols md" style="margin-top:12px">
 <div style="flex:1.3"><div class="tw"><table><tr><th>#</th><th>Scenario (variant)</th><th>Cases</th><th>Share</th></tr>
 <tr><td>1</td><td>Register › Verify › Quick Assessment › … › Close Claim</td><td>illustr.</td><td><span class="fb" style="width:90px"></span></td></tr>
 <tr><td>2</td><td>Register › Verify › Assess › Amend Assessment › …</td><td>illustr.</td><td><span class="fb" style="width:70px"></span></td></tr>
 <tr><td>3</td><td>Register › Verify › Analyze › Claim Declined › …</td><td>illustr.</td><td><span class="fb" style="width:50px"></span></td></tr>
 <tr><td></td><td class="muted">⋯ 161 more</td><td></td><td></td></tr></table></div></div>
 <div style="flex:1" class="anno"><b>Three jobs, three tabs:</b> <i>Scenarios</i> (variants turned into scenario definitions), <i>Conditions</i> (OR-fork condition mining), <i>Simulation</i> (coverage, compare A vs B). Downloads become one Export menu, as in Model.</div>
</div>"""
view_page("16_scenarios_tabs", "Scenarios view with tabs", "Scenarios", sc_body)

SIZES = {"wide": (1440, 900), "narrow": (1024, 768)}
with sync_playwright() as pw:
    br = pw.chromium.launch(channel="msedge")
    for tag, (w, h) in SIZES.items():
        (OUT / tag).mkdir(parents=True, exist_ok=True)
        pg = br.new_page(viewport={"width": w, "height": h}, device_scale_factor=1.25)
        for name in PAGES:
            pg.goto((SRC / f"{name}.html").as_uri()); pg.wait_for_timeout(500)
            pg.add_style_tag(content="body{height:auto!important;overflow:visible!important}.app{height:auto!important}.main{overflow:visible!important}.rail{min-height:100vh}")
            pg.screenshot(path=str(OUT / tag / f"{name}.png"), full_page=True)
        pg.close()
    (OUT / "phone").mkdir(exist_ok=True)
    pg = br.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
    for name, phone in PAGES.items():
        if not phone: continue
        pg.goto((SRC / f"{name}.html").as_uri())
        pg.add_style_tag(content="body{height:auto!important;overflow:visible!important}.app{height:auto!important}.main{overflow:visible!important;padding:12px!important}")
        pg.wait_for_timeout(500)
        pg.screenshot(path=str(OUT / "phone" / f"{name}.png"), full_page=True)
    br.close()
print("ok", list(PAGES))
