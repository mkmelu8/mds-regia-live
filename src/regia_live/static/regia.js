"use strict";
const $ = (id) => document.getElementById(id);
const DRIVER_OPTS = $("driver-opts"); // moved next to the driver box buttons
const KINDS = { contact: "Contatto", spin: "Testacoda", offtrack: "Uscita", overtake: "Sorpasso", leader: "Leader", out: "Ritiro", finish: "Arrivo" };
const SPAN_S = 600; // the timeline shows the last ten minutes
const REPLAY_KEEPS_S = 180; // instant replay at its longest, per the plugin's notes: DA VERIFICARE
let state = null;
let actionError = "";
let errorTimer = 0;
let formsFilled = false;
const PANEL = new URLSearchParams(location.search).get("p");
const TITLES = { mark: "Regia · Mark", piloti: "Regia · Piloti", comandi: "Regia · Comandi", gioco: "Gioco simulato" };
if (TITLES[PANEL]) {
  document.body.dataset.panel = PANEL;
  document.title = TITLES[PANEL];
}

async function call(path, body) {
  const options = { method: body === undefined ? "GET" : "POST", headers: { "x-regia": "1" } };
  if (body !== undefined) {
    options.headers["content-type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const reply = await fetch(path, options);
  const data = await reply.json().catch(() => ({}));
  if (!reply.ok) throw new Error(data.detail || "Errore del programma");
  return data;
}

async function act(path, body = {}) {
  try {
    await call(path, body);
    actionError = "";
  } catch (error) {
    actionError = error.message;
    clearTimeout(errorTimer);
    errorTimer = setTimeout(() => { actionError = ""; }, 6000);
  }
  refresh();
}

function rebuild(id, items, key, make) {
  const list = $(id);
  const wanted = items.map(key).join("|");
  if (list.dataset.key === wanted) return false;
  list.dataset.key = wanted;
  list.replaceChildren(...items.map(make));
  return true;
}

function button(text, onclick, value) {
  const node = el("button", "", text);
  node.type = "button";
  if (value !== undefined) node.dataset.value = value;
  node.onclick = onclick;
  return node;
}

function press(id, isOn) {
  for (const node of $(id).querySelectorAll("button")) node.setAttribute("aria-pressed", String(isOn(node.dataset.value)));
}

// Header

function drawLights() {
  const lights = [
    [state.race && state.session ? `Gioco · ${state.session}` : "Gioco", state.race ? "on" : ""],
    [state.plugin_on ? "Plugin" : "Plugin spento", state.plugin_on ? "on" : "warn"],
    ["Grafiche", state.graphics?.error ? "warn" : state.graphics?.in_game ? "on" : ""],
  ];
  rebuild("lights", lights, (l) => l.join(), ([text, cls]) => el("li", cls, text));
  const text = actionError || state.error || state.graphics?.error;
  $("error").hidden = !text;
  $("error").textContent = text;
}

// Camera

// In the replay the game shows the past: the car is the one the replay was asked for.
const onCamera = (c) => (state.on_air ? c.slot === state.on_air.slot : c.focus);

function drawCamera() {
  const car = state.race?.cars.find(onCamera);
  const who = car ? `${car.position}° ${car.name}` : "nessuno";
  const by = state.on_air ? "nel replay" : state.held !== null ? "scelto da te" : "scelto dal plugin";
  $("oncam").innerHTML = "";
  $("oncam").append("In camera: ", el("b", "", who), ` (${by})`);
  if (state.camera_refused) $("oncam").append(el("div", "", "Il gioco non segue la scelta: premi Ctrl+A"));
  $("auto").setAttribute("aria-pressed", String(state.held === null));
  $("sync").hidden = !state.hotkey;
  rebuild("cameras", Object.entries(state.cameras), ([k]) => k, ([key, label]) => button(label, () => act("/api/camera", { name: key })));
}

// Replay

function drawReplay() {
  $("live").hidden = !state.on_air;
  $("last").hidden = !!state.on_air;
  $("last").disabled = !state.marks.length;
  $("onair").hidden = !state.on_air;
  if (state.on_air) $("onair").textContent = `IN ONDA IL REPLAY · ${state.on_air.text} · ${state.on_air.left} s`;
  press("replay-mode", (v) => v === String(state.settings.replay_auto));
  const form = $("replay-set");
  if (!formsFilled || !form.contains(document.activeElement)) {
    for (const name of ["replay_s", "preroll_s", "replay_min"]) form.elements[name].value = String(state.settings[name]);
    form.elements.slow.checked = state.settings.slow;
    formsFilled = true;
  }
}

function playMark(id) { act(`/api/replay/${id}`); }

function drawMarks() {
  const playing = state.on_air?.mark;
  const items = state.marks.length ? state.marks : [null];
  rebuild("marks", items, (m) => (m ? `${m.id}${m.aired}${m.id === playing}${m.text}${state.live_at - m.start > REPLAY_KEEPS_S}${state.live_at - m.at < FRESH_MARK_S}` : "none"), (m) => {
    if (!m) return el("li", "empty", "Ancora nessun mark: compaiono a ogni contatto, uscita, sorpasso o ritiro.");
    const old = state.live_at !== null && state.live_at - m.start > REPLAY_KEEPS_S;
    const fresh = !m.aired && state.live_at !== null && state.live_at - m.at < FRESH_MARK_S;
    const row = el("li", [m.aired && "aired", m.id === playing && "playing", old && "old", fresh && "fresh"].filter(Boolean).join(" "));
    row.tabIndex = 0;
    row.title = `${KINDS[m.kind] || m.kind}: replay da ${clock(Math.round(m.start))}`;
    if (old) row.title += " (più di 3 minuti fa: il gioco potrebbe non averlo più)";
    row.append(el("span", `kind k-${m.kind}`), el("span", "when", clock(Math.round(m.at))), el("span", "tag", (KINDS[m.kind] || m.kind) + (m.aired ? " · visto" : "")), el("span", "what", m.text));
    row.onclick = () => playMark(m.id);
    row.onkeydown = (e) => { if (e.key === "Enter") playMark(m.id); };
    return row;
  });
}

function drawTimeline() {
  const to = state.live_at;
  const ticks = $("ticks");
  if (to === null) {
    ticks.replaceChildren();
    $("t-from").textContent = $("t-to").textContent = "";
    return;
  }
  const from = Math.max(0, to - SPAN_S);
  const span = Math.max(60, to - from);
  const x = (t) => `${Math.min(100, Math.max(0, ((t - from) / span) * 100))}%`;
  const nodes = state.marks.filter((m) => m.at >= from).map((m) => {
    const tick = button("", () => playMark(m.id));
    tick.className = `k-${m.kind}${m.aired ? " aired" : ""}`;
    tick.style.left = x(m.at);
    tick.title = `${clock(Math.round(m.at))} ${m.text}`;
    tick.setAttribute("aria-label", tick.title);
    return tick;
  });
  const now = el("div", "now");
  now.style.left = "100%";
  nodes.push(now);
  ticks.replaceChildren(...nodes);
  $("t-from").textContent = clock(Math.round(from));
  $("t-to").textContent = `${clock(Math.round(to))} · diretta`;
}

// Field

function drawDrivers() {
  const cars = state.race?.cars || [];
  const items = cars.length ? cars : [null];
  rebuild("drivers", items, (c) => (c ? `${c.slot}${c.position}${onCamera(c)}${c.name}${gapText(c, state.race)}${state.held === c.slot}` : "none"), (c) => {
    if (!c) return el("li", "empty", "Il gioco non risponde: aprilo ed entra nel server come spettatore.");
    const row = el("li", [onCamera(c) && "focus", state.held === c.slot && "held", c.out && "out"].filter(Boolean).join(" "));
    row.tabIndex = 0;
    row.append(el("span", "pos", c.position || "–"), el("span", "num", c.number ? `#${c.number}` : ""), el("span", "name", c.name), el("span", "gap", gapText(c, state.race)));
    row.title = c.note || c.team || "";
    const pick = () => act("/api/hold", { slot: c.slot });
    row.onclick = pick;
    row.onkeydown = (e) => { if (e.key === "Enter") pick(); };
    return row;
  });
}

// The game's own graphics: the game draws them, OBS and the monitor show them.

function drawGraphics() {
  const g = state.graphics;
  $("gfx-wait").hidden = !!g;
  $("gfx-more").hidden = !g || !state.game_web;
  if (state.game_web) $("rf2-panel").href = `${state.game_web}/overlays/controlpanel.html`;
  for (const node of $("in-game").querySelectorAll("button")) node.disabled = !g;
  if (!g) {
    DRIVER_OPTS.disabled = true;
    $("graphics").after(DRIVER_OPTS);
    $("graphics").replaceChildren();
    $("graphics").dataset.key = "";
    return;
  }
  press("in-game", (v) => v === String(g.in_game));
  $("gfx-set").textContent = g.custom ? `Grafiche: ${g.custom}` : "Grafiche: quelle di rFactor 2";
  const labels = Object.fromEntries(g.items.map(([k, label]) => [k, label]));
  const rows = g.rows.map((row) => row.filter((k) => k in labels));
  const built = rebuild("graphics", rows, (row) => row.join(","), (row) => {
    const line = el("div", "gfx-row");
    line.style.setProperty("--n", row.length);
    line.append(...row.map((key) => button(labels[key], () => act("/api/graphic", { key }), key)));
    if (row.includes("driverInfo")) {
      line.classList.add("with-opts");
      line.append(DRIVER_OPTS);
    }
    return line;
  });
  if (built && !$("graphics").contains(DRIVER_OPTS)) $("graphics").after(DRIVER_OPTS);
  const on = Object.fromEntries(g.items.map(([k, , v]) => [k, v]));
  press("graphics", (k) => on[k]);
  drawDriverOptions(g);
}

function drawDriverOptions(g) {
  const box = DRIVER_OPTS;
  box.disabled = false;
  rebuild("entry-info", g.entry_choices, ([v]) => v, ([value, label]) => {
    const input = el("input");
    Object.assign(input, { type: "radio", name: "entry-info", value });
    input.onchange = () => act("/api/graphic/driver", { entry_info: value });
    const line = el("label");
    line.append(input, ` ${label}`);
    return line;
  });
  if (box.contains(document.activeElement)) return; // the director is choosing: do not undo it
  $("car-data").checked = g.driver.car_data;
  for (const input of box.querySelectorAll("input[type=radio]")) input.checked = input.value === g.driver.entry_info;
}

function drawForms() {
  $("simulator").hidden = !state.simulated;
  $("curtain").setAttribute("aria-pressed", String(Boolean(state.curtain)));
  $("curtain").textContent = state.curtain ? "Alza il sipario" : "Sipario";
  $("curtain-auto").setAttribute("aria-pressed", String(state.settings.curtain_auto));
  $("session-gfx").setAttribute("aria-pressed", String(state.settings.session_gfx));
}

const FRESH_MARK_S = 20; // a new mark stands out for this long

async function refresh() {
  try {
    state = await call("/api/state");
  } catch {
    $("error").hidden = false;
    $("error").textContent = "Il programma non risponde: la finestra nera è aperta? Se c'è scritto «Seleziona», premi Esc lì dentro.";
    return;
  }
  try {
    drawLights();
    drawCamera();
    drawReplay();
    drawMarks();
    drawTimeline();
    drawDrivers();
    drawGraphics();
    drawForms();
    $("game-note").textContent = state.desktop?.note || "";
    $("game-note").hidden = !$("game-note").textContent;
    const obs = Boolean(state.desktop?.obs);
    $("layout-reset").hidden = $("reopen").hidden = obs;
    $("closing-text").textContent = obs
      ? "Il programma della regia si ferma e i pannelli in OBS restano vuoti. Il gioco e OBS restano aperti."
      : "Si chiudono i pannelli. Il gioco resta aperto.";
  } catch (error) {
    console.error(error);
    $("error").hidden = false;
    $("error").textContent = `Errore della pagina: ${error.message}. Fotografalo e mandalo a chi ti ha dato il programma.`;
  }
}

function drawSimulated() {
  const sim = state?.simulated;
  if (sim) {
    const canvas = $("simfeed");
    const g = canvas.getContext("2d");
    const t = performance.now() / 1000;
    g.fillStyle = sim.replay ? "#1b2433" : "#16301f";
    g.fillRect(0, 0, 1280, 720);
    g.strokeStyle = "rgba(255,255,255,.08)";
    g.lineWidth = 30;
    for (let i = -2; i < 12; i++) {
      const x = ((i * 160 - t * (sim.replay ? 120 : 400)) % 1920) + 160;
      g.beginPath(); g.moveTo(x, 720); g.lineTo(x + 300, 300); g.stroke();
    }
    g.fillStyle = "rgba(255,255,255,.85)";
    g.font = "600 54px Segoe UI";
    g.fillText(sim.replay ? "Replay del gioco (simulato)" : "Immagine del gioco (simulata)", 330, 420);
    g.font = "32px Segoe UI";
    g.fillText(`${state.cameras[sim.camera] || sim.camera} su ${sim.driver} · tempo ${clock(Math.round(sim.time))}`, 330, 470);
    // What the game itself would draw: the names of its graphics, where they sit.
    g.font = "600 26px Segoe UI";
    sim.graphics.forEach((name, i) => {
      g.fillStyle = "rgba(0,0,0,.55)";
      g.fillRect(40, 40 + i * 50, 420, 40);
      g.fillStyle = "#fff";
      g.fillText(`Grafica del gioco: ${name}`, 56, 69 + i * 50);
    });
  }
  requestAnimationFrame(drawSimulated);
}

// Commands

$("layout-reset").onclick = () => act("/api/desktop/layout");
$("reopen").onclick = () => act("/api/desktop/reopen");
$("quit").onclick = () => $("closing").showModal();
$("closing").onclose = () => $("closing").returnValue === "yes" && act("/api/desktop/quit");
$("curtain").onclick = () => act("/api/curtain");
$("curtain-auto").onclick = () => act("/api/settings", { curtain_auto: !state.settings.curtain_auto });
$("session-gfx").onclick = () => act("/api/settings", { session_gfx: !state.settings.session_gfx });
$("auto").onclick = () => act("/api/hold", { slot: null });
$("sync").onclick = () => act("/api/plugin/toggle");
$("live").onclick = () => act("/api/replay/stop");
$("last").onclick = () => state?.marks.length && playMark(state.marks[0].id);
$("car-data").onchange = () => act("/api/graphic/driver", { car_data: $("car-data").checked });
for (const node of $("in-game").querySelectorAll("button")) {
  node.onclick = () => state?.graphics && String(state.graphics.in_game) !== node.dataset.value && act("/api/graphic", { key: "ingameOverlay" });
}
for (const node of $("replay-mode").querySelectorAll("button")) node.onclick = () => act("/api/settings", { replay_auto: node.dataset.value === "true" });
$("replay-set").onchange = (e) => {
  const field = e.target;
  const value = field.type === "checkbox" ? field.checked : Number(field.value);
  act("/api/settings", { [field.name]: value });
};
for (const node of $("simulator").querySelectorAll("button")) node.onclick = () => act(`/api/simulate/${node.dataset.event}`);

document.addEventListener("keydown", (e) => {
  // The program presses Ctrl+A for the plugin: the page must not select everything.
  if (e.ctrlKey && e.key.toLowerCase() === "a" && !e.target.matches("input, textarea")) {
    e.preventDefault();
    return;
  }
  if (document.querySelector("dialog[open]")) return;
  if (e.target.matches("input, textarea, select") || e.ctrlKey || e.altKey || e.metaKey) return;
  const key = e.key.toLowerCase();
  if (key === "escape") {
    if (state?.on_air) act("/api/replay/stop");
  } else if (key === "a") act("/api/hold", { slot: null });
  else if (key === "r" && state?.marks.length) playMark(state.marks[0].id);
  else return;
  e.preventDefault();
});

// Drivers' site: a small box here, the screens are composed in /portale.

async function drawPortal() {
  let p;
  try {
    p = await call("/api/portale");
  } catch {
    return;
  }
  const time = (iso) => (iso ? iso.slice(11, 16) : "");
  let text = !p.enabled ? "Spento (portal_url vuoto)" : p.has_data ? `Dati delle ${time(p.updated_at)}` : "In attesa del sito…";
  if (p.warning || p.error) text += ` · ${p.warning || p.error}`;
  if (p.on_air.label) text += ` · In onda: ${p.on_air.label}`;
  $("portal-status").textContent = text;
  $("portal-status").classList.toggle("bad", Boolean(p.error || p.warning));
  rebuild("portal-lineups", p.lineups, (l) => `${l.id}=${l.name}`, (l) => {
    const node = button(l.name, null, l.id); // onclick below, with the latest state
    node.title = "Su /schermo in rotazione; di nuovo: la toglie";
    return node;
  });
  press("portal-lineups", (id) => id === p.on_air.lineup);
  for (const node of $("portal-lineups").querySelectorAll("button")) {
    node.onclick = () => act("/api/portale/onda", p.on_air.lineup === node.dataset.value ? {} : { lineup: node.dataset.value });
  }
  $("portal-off").disabled = !(p.on_air.key || p.on_air.lineup);
  try {
    const layers = await call("/api/livelli");
    const c = layers.countdown;
    $("countdown-go").setAttribute("aria-pressed", String(Boolean(c)));
    $("countdown-go").textContent = c ? "Ferma il conto alla rovescia" : "Conto alla rovescia";
    $("popup-off").disabled = !layers.popup.current && !layers.popup.queue.length;
  } catch {
    // shown at the next round
  }
}
$("countdown-go").onclick = () => act("/api/conto", { action: $("countdown-go").getAttribute("aria-pressed") === "true" ? "ferma" : "avvia" }).then(drawPortal);
$("popup-off").onclick = () => act("/api/schede/togli").then(drawPortal);
$("portal-off").onclick = () => act("/api/portale/onda", {});

refresh();
setInterval(refresh, 500);
drawPortal();
setInterval(drawPortal, 3000);
if (!PANEL || PANEL === "gioco") requestAnimationFrame(drawSimulated);
