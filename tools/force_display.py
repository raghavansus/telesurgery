#!/usr/bin/env python3
"""
Force simulator display: two bar graphs showing the force a haptic device
should render, fed live by the simulation. A bar is completely filled when
the force reaches the configured maximum.

    python3 tools/force_display.py                       # then open the printed URL
    python3 tools/force_display.py --demo                # synthetic data, no simulation
    python3 tools/force_display.py --wall-max-mN 50 --insertion-max-mN 200

The simulation (sim/force_feedback.py) sends JSON datagrams over UDP to
127.0.0.1:5557; this process serves a page at http://localhost:8765 that
polls the latest sample. Standard library only, separate process, so it
cannot slow down or crash SOFA.
"""

import argparse
import json
import math
import os
import socket
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STATE = {"sample": None, "received": 0.0, "wire": None, "wire_received": 0.0, "scene": None}
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
PARTICIPANT_PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "participant.html")
CONFIG = {"wall_max_mN": 100.0, "insertion_max_mN": 100.0}
COMMAND = {"port": 5558, "socket": None}
COMMAND_KEYS = "daeq"
LOCK = threading.Lock()

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Force Simulator</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--ink:#16191d;--mute:#667085;--line:#d9dde3;--track:#e6e9ee;
--g1:#2f9e44;--g2:#f2b01e;--g3:#e03131;--peak:#16191d}
@media(prefers-color-scheme:dark){:root{--bg:#0f1114;--card:#171a1f;--ink:#e9ecf1;--mute:#98a2b3;
--line:#2a2f37;--track:#262b33;--g1:#3fbf5f;--g2:#f5bd3a;--g3:#ff5d5d;--peak:#e9ecf1}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 -apple-system,system-ui,sans-serif}
main{max-width:820px;margin:0 auto;padding:20px 16px 40px}
header{display:flex;align-items:center;justify-content:space-between;margin-bottom:16px}
h1{font-size:18px;margin:0}
#status{font-size:13px;color:var(--mute);display:flex;align-items:center;gap:6px}
#dot{width:9px;height:9px;border-radius:50%;background:var(--g3)}
#dot.live{background:var(--g1)}
.bars{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media(max-width:600px){.bars{grid-template-columns:1fr}}
.panel{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px 14px}
.name{font-weight:600}.sub{color:var(--mute);font-size:13px;min-height:38px}
.val{font-size:34px;font-weight:650;font-variant-numeric:tabular-nums;letter-spacing:-.5px;margin-top:6px}
.badge{display:inline-block;font-size:12px;font-weight:600;padding:2px 9px;border-radius:99px;
border:1px solid var(--line);color:var(--mute);margin-left:8px;vertical-align:middle;min-width:92px;text-align:center}
.badge.max{color:#fff;background:var(--g3);border-color:var(--g3);animation:pulse 0.8s ease-in-out infinite alternate}
@keyframes pulse{to{opacity:.55}}
.chart{display:flex;gap:8px;margin:14px 0 6px;height:260px}
.axis{position:relative;width:54px;font-size:11.5px;color:var(--mute);font-variant-numeric:tabular-nums}
.axis span{position:absolute;right:0;transform:translateY(50%)}
.bar{position:relative;flex:1;border-radius:8px;overflow:hidden;border:1px solid var(--line);
background:linear-gradient(to top,var(--g1) 0%,var(--g1) 25%,var(--g2) 62%,var(--g3) 100%)}
.cover{position:absolute;left:0;right:0;top:0;background:var(--track);transition:height .06s linear}
.grid{position:absolute;left:0;right:0;height:1px;background:#0000002e}
.peak{position:absolute;left:0;right:0;height:3px;margin-bottom:-1px;background:var(--peak)}
.row{display:flex;align-items:center;gap:10px;margin-top:10px;font-size:13px;color:var(--mute);flex-wrap:wrap}
select,button{font:inherit;color:var(--ink);background:var(--card);border:1px solid var(--line);
border-radius:7px;padding:3px 8px}
button{cursor:pointer}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px 18px;margin-top:14px}
.k{color:var(--mute);font-size:12.5px}.v{font-variant-numeric:tabular-nums;font-size:16px;font-weight:600}
.note{color:var(--mute);font-size:12.5px;margin-top:12px}
.ctl{display:flex;gap:10px;flex-wrap:wrap;margin:12px 0 4px}
.ctl button{padding:10px 16px;font-weight:600;user-select:none;-webkit-user-select:none}
.ctl button.down{background:var(--g1);border-color:var(--g1);color:#fff}
kbd{font:12px ui-monospace,monospace;border:1px solid var(--line);border-radius:4px;padding:0 5px;margin-left:6px;color:var(--mute)}
.ctl button.down kbd{color:#fff;border-color:#fff8}
</style></head><body><main>
<header><h1>Guidewire force simulator <span style="font-weight:400;color:var(--mute);font-size:12px">page v3</span></h1>
<div id="status"><a href="/participant" target="_blank" style="color:var(--mute);margin-right:14px">Participant view &rarr;</a><span id="dot"></span><span id="stext">waiting for simulation…</span></div></header>

<div class="bars">
 <section class="panel">
  <div class="name">Wall contact force</div>
  <div class="sub">total normal force of the wire on the vessel wall</div>
  <div class="val"><span id="v-wall">0.0 mN</span><span class="badge" id="b-wall"></span></div>
  <div class="chart"><div class="axis" id="a-wall"></div>
   <div class="bar" id="bar-wall"><div class="cover"></div><div class="peak"></div></div></div>
  <div class="row">Max <select id="mx-wall"></select><span>Peak <b id="pk-wall">0.0 mN</b></span>
   <button id="rs-wall">Reset peak</button></div>
 </section>
 <section class="panel">
  <div class="name">Insertion resistance</div>
  <div class="sub">axial force at the hand, shown as magnitude; the label gives its direction</div>
  <div class="val"><span id="v-ins">0.0 mN</span><span class="badge" id="b-ins"></span></div>
  <div class="chart"><div class="axis" id="a-ins"></div>
   <div class="bar" id="bar-ins"><div class="cover"></div><div class="peak"></div></div></div>
  <div class="row">Max <select id="mx-ins"></select><span>Peak <b id="pk-ins">0.0 mN</b></span>
   <button id="rs-ins">Reset peak</button></div>
 </section>
</div>

<section class="panel" style="margin-top:14px" id="controls">
 <div class="name">Wire control</div>
 <div class="sub">Use the buttons, or press the keys while this page is focused. Hold to repeat.</div>
 <div class="ctl">
  <button data-k="d">Insert<kbd>d</kbd></button><button data-k="a">Retract<kbd>a</kbd></button>
  <button data-k="e">Rotate +<kbd>e</kbd></button><button data-k="q">Rotate &minus;<kbd>q</kbd></button>
 </div>
 <div class="row"><span>Wire depth <b id="ctl-depth">&mdash;</b></span>
  <span>Sent <b id="ctl-sent">0</b></span><span>Server accepted <b id="ctl-ok">0</b></span>
  <span>Simulation applied <b id="ctl-applied">0</b> <span id="ctl-dropped"></span></span></div>
 <div class="row"><span id="ctl-last"></span></div>
</section>

<section class="panel" style="margin-top:14px"><div class="stats">
 <div><div class="k">Contacts</div><div class="v" id="n_contacts">0</div></div>
 <div><div class="k">Largest single contact</div><div class="v" id="max_contact_mN">0</div></div>
 <div><div class="k">Wall friction</div><div class="v" id="wall_friction_mN">0</div></div>
 <div><div class="k">Introducer friction</div><div class="v" id="introducer_friction_mN">0</div></div>
 <div><div class="k">Insertion depth</div><div class="v" id="xtip_mm">0</div></div>
 <div><div class="k">Speed</div><div class="v" id="velocity_mm_s">0</div></div>
</div>
<div class="note">A bar is completely filled at its maximum force. Forces come from the simulation&rsquo;s
contact solver (wall contact and wall friction) plus a modelled introducer/valve friction;
see PROGRESS.md for the assumptions.</div></section>
</main>
<script>
const NICE=[5,10,20,50,100,200,500,1000,2000,5000];
const fmt=mn=>Math.abs(mn)>=1000?(mn/1000).toFixed(2)+" N":mn.toFixed(Math.abs(mn)<10?2:1)+" mN";
const fmtScale=mn=>mn>=1000?(mn/1000)+" N":mn+" mN";
const stored=k=>{try{return +localStorage.getItem(k)||0}catch(e){return 0}};
const store=(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}};

function Bar(key,signed){
  const b={key,signed,max:100,peak:0,
    el:document.getElementById("bar-"+key),sel:document.getElementById("mx-"+key),
    axis:document.getElementById("a-"+key),badge:document.getElementById("b-"+key)};
  b.cover=b.el.querySelector(".cover"); b.peakEl=b.el.querySelector(".peak");
  [25,50,75].forEach(p=>{const g=document.createElement("div");g.className="grid";g.style.bottom=p+"%";b.el.appendChild(g)});
  b.setMax=m=>{b.max=m; b.peak=0;
    if(![...b.sel.options].some(o=>+o.value===m))b.sel.add(new Option(fmtScale(m),m));
    b.sel.value=m; store("ff_max_"+key,m);
    b.axis.innerHTML=[0,25,50,75,100].map(p=>`<span style="bottom:${p}%">${fmtScale(+(m*p/100).toFixed(2))}</span>`).join("");};
  b.sel.innerHTML=NICE.map(n=>`<option value="${n}">${fmtScale(n)}</option>`).join("");
  b.sel.onchange=()=>{b.setMax(+b.sel.value);b.sel.blur();};
  document.getElementById("rs-"+key).onclick=()=>{b.peak=0};
  b.update=v=>{
    const a=Math.abs(v), frac=Math.min(1,a/b.max);
    if(a>b.peak)b.peak=a;
    b.cover.style.height=(100-frac*100)+"%";
    b.peakEl.style.bottom=Math.min(1,b.peak/b.max)*100+"%";
    document.getElementById("v-"+key).textContent=(signed&&v>=0.005?"+":signed&&v<=-0.005?"−":"")+fmt(a);
    document.getElementById("pk-"+key).textContent=fmt(b.peak);
    const atMax=a>=b.max;
    b.badge.classList.toggle("max",atMax);
    if(atMax)b.badge.textContent="MAX";
    else if(signed)b.badge.textContent=a<0.05?"at rest":v>0?"▶ pushing in":"◀ pulling out";
    else b.badge.textContent=a<0.001?"no contact":Math.round(frac*100)+"% of max";
  };
  return b;
}
const wall=Bar("wall",false), ins=Bar("ins",true);
let liveNow=false, sent=0, accepted=0;
const keyRequests = new Set();
async function sendKey(k,tap=false){
  if(keyRequests.has(k))return;
  keyRequests.add(k);
  sent++; document.getElementById("ctl-sent").textContent=sent;
  document.getElementById("ctl-last").textContent=liveNow?"last: "+k.toUpperCase():"simulation not connected - start it first";
  try{
    const r=await fetch("/command",{method:"POST",headers:{"Content-Type":"application/json","X-Requested-With":"fetch"},body:JSON.stringify({key:k,tap}),signal:AbortSignal.timeout(800)});
    if(r.ok){accepted++;document.getElementById("ctl-ok").textContent=accepted;}
    else document.getElementById("ctl-last").textContent="server rejected the command (HTTP "+r.status+")";
  }catch(e){document.getElementById("ctl-last").textContent="could not reach the display server: "+e;}
  finally{keyRequests.delete(k);}
}
const held=new Map();
function startKey(k){
  if(held.has(k))return;
  const btn=document.querySelector(`#controls button[data-k="${k}"]`);
  btn?.classList.add("down");
  sendKey(k,true);
  held.set(k,setInterval(()=>sendKey(k),80));
}
function stopKey(k){
  clearInterval(held.get(k)); held.delete(k);
  document.querySelector(`#controls button[data-k="${k}"]`)?.classList.remove("down");
}
document.querySelectorAll("#controls button").forEach(btn=>{
  const k=btn.dataset.k;
  btn.addEventListener("pointerdown",e=>{btn.setPointerCapture(e.pointerId);startKey(k);});
  ["pointerup","pointercancel","lostpointercapture"].forEach(ev=>btn.addEventListener(ev,()=>stopKey(k)));
});
document.addEventListener("keydown",e=>{
  if(e.metaKey||e.ctrlKey||e.altKey||["INPUT","SELECT","TEXTAREA"].includes(document.activeElement.tagName))return;
  const k=e.key.length===1?e.key.toLowerCase():"";
  if(k&&"daeq".includes(k)){e.preventDefault();if(!e.repeat)startKey(k);}
});
document.addEventListener("keyup",e=>{
  const k=e.key.toLowerCase();if(held.has(k))stopKey(k);});
window.addEventListener("blur",()=>held.forEach((_,k)=>stopKey(k)));
let configured=false;
const dot=document.getElementById("dot"),stext=document.getElementById("stext");
const setv=(id,t)=>document.getElementById(id).textContent=t;
async function tick(){
  try{
    const r=await (await fetch("/state",{cache:"no-store"})).json();
    if(!configured){configured=true;
      wall.setMax(stored("ff_max_wall")||r.config.wall_max_mN);
      ins.setMax(stored("ff_max_ins")||r.config.insertion_max_mN);}
    const live=r.sample&&r.age_s<1.5; liveNow=!!live; dot.className=live?"live":"";
    stext.textContent=live?"live":(r.sample?"no data for "+r.age_s.toFixed(0)+" s":"waiting for simulation…");
    if(r.sample){const s=r.sample;
      wall.update(s.wall_contact_mN); ins.update(s.insertion_mN);
      setv("n_contacts",s.n_contacts); setv("max_contact_mN",fmt(s.max_contact_mN));
      setv("wall_friction_mN",fmt(s.wall_friction_mN)); setv("introducer_friction_mN",fmt(s.introducer_friction_mN));
      setv("xtip_mm",s.xtip_mm.toFixed(1)+" mm"); setv("ctl-depth",s.xtip_mm.toFixed(1)+" mm");
      if(s.remote_presses===undefined)setv("ctl-applied","- (simulation has no remote keys)");
      else{setv("ctl-applied",s.remote_presses);setv("ctl-dropped",s.remote_dropped?"("+s.remote_dropped+" dropped: wire busy)":"");} setv("velocity_mm_s",s.velocity_mm_s.toFixed(1)+" mm/s");}
  }catch(e){dot.className="";stext.textContent="display server unreachable";}
}
async function pollState(){await tick();setTimeout(pollState,100);}
pollState();
</script></body></html>
"""


def udp_listener(sock):
    while True:
        # A full-length XL wire can exceed 4 KiB; UDP discards the rest of a
        # datagram on a short read, leaving invalid JSON and a frozen display.
        data, _ = sock.recvfrom(65535)
        try:
            sample = json.loads(data)
        except ValueError:
            continue
        with LOCK:
            if sample.get("kind") == "wire":
                STATE["wire"] = sample
                STATE["wire_received"] = time.monotonic()
            elif sample.get("kind") == "scene":
                STATE["scene"] = sample["scene"]
            else:
                STATE["sample"] = sample
                STATE["received"] = time.monotonic()


def scene_path():
    return os.path.abspath(os.environ.get("SCENE_FILE", os.path.join(REPO, "run", "scene.json")))


def demo_feeder():
    t0 = time.monotonic()
    while True:
        t = time.monotonic() - t0
        spike = 140 if int(t) % 12 >= 9 else 0           # periodically exceeds the maximum
        wall = max(0.0, 25 + 20 * math.sin(t * 0.9) + spike)
        direction = math.sin(t * 0.5)
        insertion = direction * (10 + 0.25 * wall)
        sample = {
            "wall_contact_mN": wall, "wall_contact_raw_mN": wall,
            "max_contact_mN": wall * 0.6, "n_contacts": 1 + int(wall // 8),
            "wall_friction_mN": wall * 0.05, "introducer_friction_mN": 10 * direction,
            "insertion_mN": insertion, "velocity_mm_s": direction * 30,
            "xtip_mm": 60 + 40 * math.sin(t * 0.2),
        }
        with LOCK:
            STATE["sample"] = sample
            STATE["received"] = time.monotonic()
        time.sleep(0.03)


class Handler(BaseHTTPRequestHandler):

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.split("?")[0] == "/state":
            with LOCK:
                body = json.dumps({
                    "sample": STATE["sample"],
                    "age_s": time.monotonic() - STATE["received"]
                    if STATE["sample"] else None,
                    "config": CONFIG,
                }).encode()
            self._send(200, "application/json", body)
        elif self.path.split("?")[0] == "/wire":
            with LOCK:
                msg = STATE["wire"]
                body = json.dumps({
                    "wire": msg["wire"] if msg else None,
                    "xtip": msg["xtip"] if msg else None,
                    "scene_version": msg["scene_version"] if msg else None,
                    "frame_time": STATE["wire_received"] if msg else None,
                    "age_s": time.monotonic() - STATE["wire_received"] if msg else None,
                }, separators=(",", ":")).encode()
            self._send(200, "application/json", body)
        elif self.path.split("?")[0] == "/geometry":
            with LOCK:
                live_scene = STATE["scene"]
            if live_scene is not None:       # from the same stream as the wire
                self._send(200, "application/json", json.dumps(live_scene, separators=(",", ":")).encode())
                return
            try:                              # fallback: the file the simulation wrote
                with open(scene_path(), "rb") as f:
                    self._send(200, "application/json", f.read())
            except OSError:
                self._send(404, "text/plain", b"no scene yet: start the simulation")
        elif self.path.split("?")[0] == "/participant":
            try:
                with open(PARTICIPANT_PAGE, "rb") as f:
                    self._send(200, "text/html; charset=utf-8", f.read())
            except OSError:
                self._send(404, "text/plain", b"participant page missing")
        elif self.path.split("?")[0] in ("/", "/index.html"):
            self._send(200, "text/html; charset=utf-8", PAGE.encode())
        else:
            self._send(404, "text/plain", b"not found")

    def do_POST(self):
        # The custom header cannot be set by another website without a CORS
        # preflight, which this server never grants, so only this page can send.
        if (self.path != "/command"
                or self.headers.get("X-Requested-With") != "fetch"):
            self._send(403, "text/plain", b"forbidden")
            return
        try:
            length = min(int(self.headers.get("Content-Length", 0)), 256)
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("expected an object")
            key = str(payload.get("key", "")).lower()
        except (ValueError, TypeError):
            self._send(400, "text/plain", b"bad request")
            return
        if len(key) != 1 or key not in COMMAND_KEYS:
            self._send(400, "text/plain", b"unknown key")
            return
        tap = payload.get("tap", True) is True
        try:
            COMMAND["socket"].sendto(
                json.dumps({"key": key, "sent_at": time.monotonic(), "tap": tap}).encode(),
                ("127.0.0.1", COMMAND["port"]))
        except OSError:
            pass
        self._send(200, "application/json", b'{"ok": true}')

    def _send(self, code, ctype, body):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--http-port", type=int, default=8765)
    parser.add_argument("--udp-port", type=int, default=5557)
    parser.add_argument("--wall-max-mN", type=float, default=CONFIG["wall_max_mN"],
                        help="wall contact force at which its bar is completely filled")
    parser.add_argument("--insertion-max-mN", type=float, default=CONFIG["insertion_max_mN"],
                        help="insertion resistance at which its bar is completely filled")
    parser.add_argument("--command-port", type=int, default=COMMAND["port"],
                        help="udp port the simulation listens on for d/a/e/q (sim/remote_keys.py)")
    parser.add_argument("--demo", action="store_true",
                        help="feed synthetic data instead of listening for the simulation")
    parser.add_argument("--open", action="store_true", help="open the page in a browser")
    parser.add_argument("--ready-fd", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()

    CONFIG["wall_max_mN"] = args.wall_max_mN
    CONFIG["insertion_max_mN"] = args.insertion_max_mN
    COMMAND["port"] = args.command_port
    COMMAND["socket"] = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.http_port), Handler)
    except OSError as exc:
        raise SystemExit(
            f"Cannot listen on http port {args.http_port} ({exc}). "
            "Is the force display already running? Try --http-port."
        )

    if args.demo:
        threading.Thread(target=demo_feeder, daemon=True).start()
    else:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind(("127.0.0.1", args.udp_port))
        except OSError as exc:
            raise SystemExit(f"Cannot bind udp port {args.udp_port}: {exc}")
        threading.Thread(target=udp_listener, args=(sock,), daemon=True).start()

    url = f"http://localhost:{args.http_port}"
    print(f"Force display on {url}  "
          f"({'demo data' if args.demo else f'listening for the simulation on udp {args.udp_port}'})",
          flush=True)
    if args.ready_fd is not None:
        with os.fdopen(args.ready_fd, "wb") as ready:
            ready.write(b"1")
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
