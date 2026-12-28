"use strict";
const $ = id => document.getElementById(id);
const EXAMPLES = {
  "Table, mug and cat": "A round table 60 mm across and 40 mm high with a mug on it, and a cat sitting beside the table, on a 120 x 80 mm base",
  "Castle gatehouse": "A castle gatehouse with two round towers, an arch you can see through and battlements along the wall",
  "Rabbit and log": "A rabbit beside a hollow log, with three mushrooms in front of them",
  "Boat and lighthouse": "A sailing boat next to a lighthouse on a 120 x 80 mm base",
};
const DOING = { planner: "Planner writes the plan", modeller: "Modeller writes a shape", builder: "Builder makes the objects",
  checker: "Checker measures the files", auditor: "Auditor compares with your request", vision: "Vision looks at the scene",
  fixer: "Fixer changes the plan", finish: "Supervisor ends the run", plan: "Plan the scene", change: "Change the plan",
  shape: "Write a shape", build: "Build the objects", check: "Measure the files", look: "Look at the scene", none: "Reply could not be used" };
const CHECKS = { closed_mesh: "Closed mesh", one_piece: "One piece", size: "Size", contact: "Contact", overlap: "Overlap",
  through_holes: "Through-holes", printable_fit: "Fits the printer", printable_wall: "Wall thickness", round_trip: "Loads again", layout: "Layout",
  through_hole_size: "Hole diameter", steps: "Steps" };
const STATUS = { running: "building", paused: "stopped, can continue", finished: "", stopped: "reached a limit", failed: "failed" };

let current = null, run = null, shown = "", onMat = "", tab = "checks", panelText = "", stepsText = "", editing = null, timer = null, turnOfRun = 0;

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}
async function api(path, data) {
  let reply;
  try {
    reply = await fetch(path, data ? { method: "POST", headers: { "Content-Type": "application/json", "X-Scene-Builder": "1" }, body: JSON.stringify(data) } : {});
  } catch { throw new Error("The scene builder is not running. Start it again with: python app.py"); }
  const body = await reply.json();
  if (!reply.ok) throw new Error(body.error);
  return body;
}
const guard = work => async (...a) => { $("error").textContent = ""; try { await work(...a); } catch (e) { $("error").textContent = e.message; } };

// ---------- left side ----------

async function fillRuns() {
  const rows = await api("/api/runs");
  $("runs").replaceChildren(el("option", { value: "", textContent: "Choose a scene" }), ...rows.map(r => {
    const text = r.prompt.split("\n")[0], short = text.length > 60 ? text.slice(0, 60) + "…" : text;
    return el("option", { value: r.name, textContent: `${r.name.startsWith("web_") ? "" : r.name + ": "}${short}${STATUS[r.status] ? ` (${STATUS[r.status]})` : ""}` });
  }));
  $("runs").value = current || "";
}

function setEditing(name) {
  editing = name;
  $("prompt-label").textContent = name ? "What should change?" : "Describe the scene";
  $("prompt").placeholder = name ? "Move the lamp to the other side of the sofa" : "A cat beside a round table with a mug on it";
  $("build").textContent = name ? "Build changed scene" : "Build scene";
  $("examples").hidden = $("options").hidden = Boolean(name);
  if (name) { $("prompt").value = ""; $("prompt").focus(); }
  buttons();
}
function buttons() {
  const s = run && run.status;
  $("build").disabled = s === "running";
  $("stop").hidden = s !== "running";
  $("resume").hidden = !(s === "paused" || (s === "failed" && run.prompt)) || Boolean(editing);
  $("change").hidden = !(run && run.scene && (s === "finished" || s === "stopped")) || Boolean(editing);
  $("cancel").hidden = !editing;
}

function drawSteps() {
  const text = JSON.stringify([run.name, run.history.length, run.status, run.message, run.trace.length]);
  if (text === stepsText) return;
  stepsText = text;
  const lines = run.prompt.split("\n");
  $("request").replaceChildren(run.edit ? `Change: ${run.edit}` : lines[0]);
  if (run.fault) $("request").append(el("span", { className: "fault", textContent: `Fault injected: ${run.fault === "api" ? "the first two model calls fail" : run.fault}. The agents are not told.` }));
  const box = document.querySelector(".work"), atEnd = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
  const open = new Set([...document.querySelectorAll(".why.open")].map(p => p.dataset.step));
  const items = run.history.map(h => {
    const kind = h.result.startsWith("REFUSED") ? "refused" : h.result.startsWith("ERROR") || /Failed:/.test(h.result) ? "bad" : "";
    const item = el("li", { className: `step ${kind}` }, el("h3", { textContent: DOING[h.agent] || h.agent || "Reply could not be used" }));
    item.dataset.n = h.step;
    if (h.reason) {
      const why = el("p", { className: "why" + (open.has(String(h.step)) ? " open" : ""), textContent: h.reason });
      why.dataset.step = h.step;
      item.append(why);
      if (h.reason.length > 110) {
        const more = el("button", { type: "button", className: "more", textContent: why.classList.contains("open") ? "Less" : "Full reason" });
        more.onclick = () => { more.textContent = why.classList.toggle("open") ? "Less" : "Full reason"; };
        item.append(more);
      }
    }
    item.append(el("p", { className: "result", textContent: h.result.replace(/^REFUSED: /, "Refused: ").replace(/^ERROR: /, "Error: ") }));
    return item;
  });
  if (run.status === "running") {
    const last = run.trace[run.trace.length - 1];
    const now = el("li", { className: "step now" }, el("h3", { textContent: "Working" }));
    now.dataset.n = run.history.length + 1;
    now.append(el("p", { className: "why", textContent: last && !last.ok ? `A model call failed (${last.error.slice(0, 80)}). Trying again.` : "The supervisor or an agent is busy." }));
    items.push(now);
  } else if (run.status === "failed") {
    items.push(el("li", { className: "step bad" }, el("h3", { textContent: "The run ended with an error" }), el("p", { className: "result", textContent: run.message || "See log.txt in the run folder." })));
  } else if (run.status === "stopped") {
    items.push(el("li", { className: "step bad" }, el("h3", { textContent: "Reached a limit" }), el("p", { className: "result", textContent: `${run.stop_reason}. This is the best scene so far.` })));
  } else if (run.status === "paused") {
    items.push(el("li", { className: "step" }, el("h3", { textContent: "Stopped" }), el("p", { className: "why", textContent: "Every finished step is saved. Press Continue to go on from here." })));
  }
  $("steps").replaceChildren(...items);
  if (run.status === "running" && atEnd) box.scrollTop = box.scrollHeight;
}

// ---------- the scene ----------

async function drawScene(force) {
  const key = `${run.name}/${run.version}/${$("colours").checked}`;
  if (!run.scene) {
    if (onMat) { Viewer.clear(); onMat = shown = ""; }
    $("size").textContent = ""; $("download").hidden = true;
    $("empty").hidden = false;
    $("empty").textContent = run.status === "running" ? "The scene appears here after the first measurement." : "This run has no scene.";
    return;
  }
  if (key === shown && !force) return;
  const same = onMat === run.name, name = run.name;
  const files = $("colours").checked && run.objects.length
    ? [...run.objects].sort((a, b) => (b === "base") - (a === "base")).map(o => ({ url: `/file/${name}/objects/${encodeURIComponent(o)}.stl` }))
    : [{ url: `/file/${name}/scene.stl` }];
  try {
    const size = await Viewer.load(files, same);
    shown = key; onMat = name;
    $("empty").hidden = Viewer.works;
    if (!Viewer.works) $("empty").textContent = "This browser cannot show 3D. Download the STL instead.";
    $("size").textContent = size ? `${size.map(v => v.toFixed(1)).join(" × ")} mm` : "";
    $("download").href = `/file/${name}/scene.stl`; $("download").hidden = false;
  } catch { /* the file is being written; the next look will get it */ }
}

// ---------- the tray ----------

function show(value) {
  if (Array.isArray(value)) return value.map(show).join(", ");
  if (value && typeof value === "object") return Object.entries(value).map(([k, v]) => `${k} ${v === true ? "yes" : v === false ? "no" : show(v)}`).join(", ");
  return value === null || value === undefined ? "any" : String(value);
}
function table(heads, rows) {
  const cell = (tag, v, i) => { const c = el(tag); if (heads[i][1]) c.className = "num"; c.append(v instanceof Node ? v : String(v)); return c; };
  return el("table", {}, el("thead", {}, el("tr", {}, ...heads.map((h, i) => cell("th", h[0], i)))),
    el("tbody", {}, ...rows.map(r => el("tr", {}, ...r.map((v, i) => cell("td", v, i))))));
}
const word = (ok, yes, no) => el("span", { className: ok ? "ok" : "no", textContent: ok ? yes : no });

const PANELS = {
  checks() {
    if (!run.checks.length) return [el("p", { textContent: "Code measures the files after they are built. The results appear here." })];
    const bad = run.checks.filter(c => !c.passed), good = run.checks.filter(c => c.passed);
    return [el("p", {}, word(!bad.length, `All ${good.length} checks passed`, `${bad.length} of ${run.checks.length} checks failed`)),
      table([["Check"], ["Object"], ["Result"], ["Measured"], ["Needed"]], [...bad, ...good].map(c =>
        [CHECKS[c.check] || c.check, c.check === "round_trip" ? "scene.stl" : c.target, word(c.passed, "Pass", "Fail"), show(c.measured), show(c.limit)]))];
  },
  vision() {
    if (!run.pictures.length) return [el("p", { textContent: run.setup === "novision" ? "Vision is turned off for this run." : "The pictures given to the vision model appear here." })];
    return [el("div", { className: "pictures" }, ...run.pictures.map((p, i) => {
      const url = `/file/${run.name}/${p}`;
      return el("a", { href: url, target: "_blank", rel: "noopener" }, el("img", { src: url, alt: `Views of the scene for look ${i + 1}` }), `Look ${i + 1}`);
    }))];
  },
  trace() {
    if (!run.trace.length) return [el("p", { textContent: "Every model call is listed here with its reason, tokens, cost and time." })];
    const sum = key => run.trace.reduce((t, r) => t + (r[key] || 0), 0);
    return [el("p", { textContent: `${run.trace.length} calls, ${(sum("tokens_in") + sum("tokens_out")).toLocaleString("en")} tokens, $${sum("cost").toFixed(4)}` }),
      table([["Agent"], ["Model"], ["Reason"], ["Result"], ["Tokens", 1], ["Cost", 1], ["Time", 1]], run.trace.map(r =>
        [r.agent, el("span", { className: "nowrap", textContent: r.model.split("/").pop() }), r.reason, word(r.ok, "Answered", (r.error || "Failed").slice(0, 90)),
          r.ok ? ((r.tokens_in || 0) + (r.tokens_out || 0)).toLocaleString("en") : "", r.ok ? `$${(r.cost || 0).toFixed(5)}` : "", `${r.seconds.toFixed(1)} s`]))];
  },
  notes() {
    const all = [...run.issues.map(i => `Still open: ${i.problem}`), ...run.notes];
    return [all.length ? el("ul", {}, ...all.map(n => el("li", { textContent: n }))) : el("p", { textContent: "Choices, changes and contradictions are explained here." })];
  },
};
function drawPanel() {
  const text = JSON.stringify(run ? [tab, run.name, run.checks, run.pictures, run.trace.length, run.notes, run.issues] : tab);
  if (text === panelText) return;
  panelText = text;
  $("panel").replaceChildren(...(run ? PANELS[tab]() : [el("p", { textContent: "Results appear here once a scene is being built." })]));
}
function chooseTab(name) {
  tab = name;
  for (const b of $("tabs").children) { const on = b.id === `tab-${name}`; b.setAttribute("aria-selected", on); b.tabIndex = on ? 0 : -1; }
  $("panel").setAttribute("aria-labelledby", `tab-${name}`);
  $("panel").scrollTop = 0;
  drawPanel();
}

// ---------- keeping up with a run ----------

async function open(name) {
  current = name; stepsText = panelText = "";
  history.replaceState(null, "", name ? `#${name}` : "#");
  clearTimeout(timer);
  await follow(++turnOfRun);
  await fillRuns();
}
async function follow(turn) {
  let next;
  try { next = await api(`/api/run?name=${encodeURIComponent(current)}`); }
  catch (e) {
    if (turn !== turnOfRun) return;
    $("error").textContent = e.message;
    if (run && run.status === "running") timer = setTimeout(() => follow(turn), 3000);
    return;
  }
  if (turn !== turnOfRun) return;
  const ended = run && run.name === next.name && run.status === "running" && next.status !== "running";
  run = next;
  drawSteps(); drawPanel(); buttons();
  await drawScene();
  if (ended || (run.history.length && $("runs").value !== current)) await fillRuns();
  if (run.status === "running" && turn === turnOfRun) timer = setTimeout(() => follow(turn), 1000);
}

$("form").onsubmit = e => { e.preventDefault(); guard(async () => {
  const made = await api("/api/start", editing ? { prompt: $("prompt").value, edit_of: editing }
    : { prompt: $("prompt").value, fault: $("fault").value, setup: $("setup").value });
  if (editing) setEditing(null);
  await open(made.name);
})(); };
$("prompt").onkeydown = e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) $("form").requestSubmit(); };
$("change").onclick = () => setEditing(run.name);
$("cancel").onclick = () => setEditing(null);
$("stop").onclick = guard(async () => { await api("/api/stop", { name: current }); await open(current); });
$("resume").onclick = guard(async () => { await api("/api/resume", { name: current }); await open(current); });
$("runs").onchange = guard(async e => { if (e.target.value) { setEditing(null); await open(e.target.value); } });
$("colours").onchange = () => run && drawScene(true);
$("reset").onclick = () => Viewer.reset();
$("tabs").onclick = e => e.target.id && e.target.id !== "tabs" && chooseTab(e.target.id.slice(4));
$("tabs").onkeydown = e => {
  const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
  if (!step) return;
  const all = [...$("tabs").children], next = all[(all.indexOf(document.activeElement) + step + all.length) % all.length];
  next.focus(); chooseTab(next.id.slice(4));
};
for (const [label, text] of Object.entries(EXAMPLES))
  $("examples").append(el("button", { type: "button", textContent: label, onclick: () => { $("prompt").value = text; $("prompt").focus(); } }));

chooseTab("checks");
guard(async () => {
  await fillRuns();
  const wanted = decodeURIComponent(location.hash.slice(1));
  const names = [...$("runs").options].map(o => o.value).filter(Boolean);
  if (names.includes(wanted)) await open(wanted);
})();
