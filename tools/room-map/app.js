"use strict";
const $ = id => document.getElementById(id);
const svg = document.querySelector("svg");
const storage = "ruview-room-v1";
const fallback = {
  router: [88, 250, "Router"], a: [265, 160, "Zone A"], b: [565, 215, "Zone B"],
  c: [425, 355, "Zone C"], fixtures: [], receivers: {}
};
let plan, before, state, preview = false, editing = false, busy = false, drag;
let error = "", lastRender = "";
const scene = key => key === "empty" ? "Empty room" : [...key].map(k => plan[k][2]).join(" + ");
const modes = {
  2: ["empty", "a"], 3: ["empty", "a", "b"], 4: ["empty", "a", "b", "c"],
  pair: ["empty", "a", "b", "ab"], 7: ["empty", "a", "b", "c", "ab", "ac", "bc"]
};
function draw(parent, tag, attrs, value) {
  const el = document.createElementNS(svg.namespaceURI, tag);
  for (const [key, attr] of Object.entries(attrs)) el.setAttribute(key, attr);
  if (value !== undefined) el.textContent = value;
  parent.append(el);
  return el;
}
function marker(parent, point, text, attrs, zone = false) {
  const [x,y] = point;
  const g = draw(parent, "g", {transform: `translate(${x} ${y})`});
  draw(g, "circle", attrs);
  draw(g, "text", {y: zone ? 56 : (y > 420 ? -24 : 37)}, text);
  if (!editing) return;
  g.setAttribute("tabindex", "0");
  g.setAttribute("class", "movable");
  g.setAttribute("aria-label", text);
  g.onpointerdown = e => {
    svg.setPointerCapture(e.pointerId);
    drag = point;
  };
  g.onkeydown = e => {
    const offset = {ArrowLeft:[-5,0],ArrowRight:[5,0],ArrowUp:[0,-5],ArrowDown:[0,5]}[e.key];
    if (!offset) return;
    e.preventDefault();
    const index = [...svg.querySelectorAll(".movable")].indexOf(g);
    move(point, x+offset[0], y+offset[1]);
    svg.querySelectorAll(".movable")[index].focus();
  };
}
function move(point,x,y) {
  point[0] = Math.round(Math.max(60,Math.min(740,x)));
  point[1] = Math.round(Math.max(55,Math.min(450,y)));
  renderPlan();
}
svg.onpointermove = e => {
  if (!drag) return;
  const p = new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());
  move(drag,p.x,p.y);
};
svg.onlostpointercapture = () => { drag = null; };

function renderPlan() {
  for (const id of ["zones","people","pins","paths","furniture"]) $(id).replaceChildren();
  for (const [x,y,width,height,name] of plan.fixtures) {
    draw($("furniture"),"rect",{x,y,width,height,rx:7,class:"fixture"});
    draw($("furniture"),"text",{x:x+width/2,y:y+height/2+6},name);
  }
  const active = preview ? "ab" : editing || !state.match || state.match === "empty" ? "" : state.match;
  for (const key of ["a","b","c"]) {
    if (!editing && !state.labels.includes(key) && !active.includes(key)) continue;
    marker($("zones"),plan[key],plan[key][2],{r:69,class:active.includes(key) ? "zone match" : "zone"},true);
    if (active.includes(key)) draw($("people"),"use",{href:"#person",x:plan[key][0],y:plan[key][1]});
  }
  const [x1,y1] = plan.router;
  marker($("pins"),plan.router,"Router",{r:14,class:"pin router",transform:"rotate(45)"});
  for (const [id,p] of Object.entries(plan.receivers)) {
    const live = state.nodes.some(n => String(n.id) === id);
    draw($("paths"),"line",{x1,y1,x2:p[0],y2:p[1],stroke:live?"#6bd7c9":"#57727e",
      "stroke-width":2,"stroke-dasharray":"7 8"});
    marker($("pins"),p,p[2],{r:13,class:live?"pin online":"pin"});
  }
}
function row(parent, name, detail, ok=false) {
  const el = document.createElement("div");
  el.className = "row";
  const body = document.createElement("div");
  body.textContent = name;
  const note = document.createElement("span");
  note.textContent = detail;
  if (ok) note.className = "ok";
  body.append(note);
  el.append(body);
  parent.append(el);
  return el;
}
function render() {
  const s = state, job = s.capture, checking = s.trained.length === s.labels.length;
  const locked = !!job || editing || preview || busy;
  for (const n of s.nodes) {
    plan.receivers[n.id] ??= [695,100 + Object.keys(plan.receivers).length * 100, "RX " + n.id + " ?"];
  }
  $("watermark").hidden = !preview;
  $("mode").textContent = preview ? "SYNTHETIC EXAMPLE" : editing ? "LAYOUT EDITOR" : "WI-FI SENSING";
  $("connection").textContent = s.lost ? "Disconnected" : !s.online ? "Source unavailable" : s.nodes.length + " receivers online";
  $("preview").textContent = preview ? "Exit preview" : "Preview people";
  $("preview").setAttribute("aria-pressed",String(preview));
  $("preview").disabled = editing || !!job;
  $("edit").disabled = locked || s.lost;
  $("layout").hidden = !editing;
  let title = "Learn your room", detail = "Choose scenes and record the empty room first.";
  if (preview) {
    title = "Example · two people";
    detail = "Illustration only. These markers use no sensor readings.";
  } else if (editing) {
    title = "Position the markers";
    detail = "Drag the router, receivers and zones to match your room.";
  } else if (!s.online) {
    title = "No fresh data"; detail = "Check the SSH connection and Pi sensing service.";
  } else if (!s.compatible) {
    title = "Receiver set changed"; detail = "Restore the same links or start over for this placement.";
  } else if (!s.usable) {
    title = "Waiting for steady links"; detail = "Power at least two ESP32s and keep their positions fixed. A quiet map cannot confirm an empty room.";
  } else if (job) {
    title = scene(job.label); detail = job.wait ? "Get into position now." : "Hold this scene until the trial ends.";
  } else if (s.ready) {
    title = !s.match ? "No clear match" : "Likely · " + scene(s.match);
    detail = "Experimental estimate based on repeated matches to your checked scenes.";
  } else if (checking || s.trained.length) {
    title = checking ? "Check the scenes" : "Collect references";
    detail = "People appear only after all scenes pass a separate check.";
  }
  $("headline").textContent = title;
  $("detail").textContent = detail;
  if (!editing) renderPlan();
  $("links").replaceChildren();
  for (const [id,p] of Object.entries(plan.receivers)) {
    const n = s.nodes.find(n => String(n.id) === id);
    const checks = Object.values(s.checks).filter(c => c.links?.[id] !== undefined);
    const hits = checks.reduce((sum,c) => sum + c.links[id],0);
    const score = checks.length ? ` · ${hits}/${12*checks.length} check windows matched on this link alone` : "";
    row($("links"),p[2],(n ? n.dbm + " dBm · " + n.samples + " distinct samples this window" : "No fresh CSI")+score,!!n);
  }
  if (!Object.keys(plan.receivers).length) row($("links"),"No receivers yet","They appear automatically when data arrives.");
  $("phase").textContent = s.ready ? "Checks complete" : checking ? "Check on a new visit" : "Learn the room";
  $("instructions").textContent = checking ? "Leave and return before each check. The references stay fixed." :
    "Allow 12 seconds to get in position, then hold still for about 16 seconds. For a pair, place one person in each zone.";
  $("scenes").disabled = locked || s.lost;
  $("scenes").value = s.labels.includes("ab") && s.labels.length === 4 ? "pair" : String(s.labels.length);
  for (const [i,k] of ["a","b","c"].entries()) {
    if (i < 2) $("scenes").options[i].textContent = scene(i ? "ab" : "a") + " and empty";
  }
  const key = JSON.stringify([s.labels,s.trained,s.checks,s.usable,locked,plan.a,plan.b,plan.c]);
  if (lastRender !== key) {
    lastRender = key;
    $("trials").replaceChildren();
    for (const label of s.labels) {
      const check = s.checks[label], done = s.trained.includes(label);
      const desc = check ? `${check.pass ? "Passed" : "Failed"} · ${check.hits}/12 matched · ${check.wrong} wrong` :
        done ? "Reference saved" : "No reference";
      const line = row($("trials"),scene(label),desc,check?.pass);
      const btn = document.createElement("button");
      btn.textContent = checking ? "Check" : done ? "Saved" : "Learn";
      btn.disabled = locked || !s.usable || (!checking && (done || (!s.trained.length && label !== "empty")));
      btn.onclick = () => action({action:"begin",label});
      line.append(btn);
    }
  }
  $("timer").hidden = !job;
  if (job) {
    $("countdown").textContent = job.wait ? "Starting in " + job.wait + " s" : "Collecting · " + job.count + " / " + job.total;
    $("progress").max = job.total;
    $("progress").value = job.count;
  }
  $("reset").disabled = locked || s.lost;
  $("notice").textContent = error || (preview ? "Exit preview to use the sensors." : s.message);
}
async function action(data) {
  if (busy) return false;
  busy = true; error = ""; render();
  try {
    const r = await fetch("/trial",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data),signal:AbortSignal.timeout(1800)});
    const result = await r.json();
    if (!r.ok) error = result.error;
    return r.ok;
  } catch { error = "Could not reach the room map."; return false; }
  finally { busy = false; await poll(); }
}
function reset(labels) {
  if (state.trained.length && !confirm("Clear the current room trials and checks?")) {
    render(); return false;
  }
  return action({action:"reset",labels});
}
$("scenes").onchange = e => reset(modes[e.target.value]);
$("reset").onclick = () => reset(state.labels);
$("cancel").onclick = () => action({action:"cancel"});
$("preview").onclick = () => { preview = !preview; render(); };
$("edit").onclick = () => {
  before = structuredClone(plan); editing = true;
  $("names").replaceChildren();
  for (const [name,p] of [...["a","b","c"].map(k => ["Zone "+k.toUpperCase(),plan[k]]),
                            ...Object.entries(plan.receivers).map(([k,v]) => ["Receiver "+k,v])]) {
    const label = document.createElement("label"), input = document.createElement("input");
    label.textContent = name;
    input.maxLength = 16; input.required = true; input.value = p[2];
    input.oninput = () => { p[2] = input.value.trim() || name; renderPlan(); };
    label.append(input); $("names").append(label);
  }
  renderPlan(); render();
};
$("discard").onclick = () => { plan = before; editing = false; render(); };
$("layout").onsubmit = async e => {
  e.preventDefault();
  if (!await reset(state.labels)) return;
  try { localStorage.setItem(storage,JSON.stringify(plan)); }
  catch { error = "Storage unavailable. Layout will last until reload."; }
  editing = false; render();
};
let generation = 0;
async function poll() {
  const token = ++generation;
  let next;
  try {
    const r = await fetch("/status",{signal:AbortSignal.timeout(1000)});
    if (!r.ok) throw Error();
    next = await r.json();
  } catch {
    next = {lost:true,nodes:[],labels:modes[3],checks:{},trained:[],message:"Map server offline."};
  }
  if (token !== generation) return;
  state = next; render();
}
async function start() {
  plan = fallback;
  try {
    plan = {...fallback,...(JSON.parse(localStorage.getItem(storage)) || await (await fetch("/layout")).json())};
  } catch { error = "Using a generic room layout."; }
  await poll();
  while (true) {
    await new Promise(resolve => setTimeout(resolve,450));
    if (!busy) await poll();
  }
}
start();
