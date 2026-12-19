"use strict";
// /schermo: what the panel puts on air (one screen or a running order in rotation), and over it
// the layers of /impostazioni: picture, corner logo, countdown, pop-ups. Transitions from the
// regia's settings. /schermo/<kind>?id=...: one screen, read again every 30 seconds.
// /popup and /countdown: only that layer.
const $ = (id) => document.getElementById(id);
const PATH = location.pathname.replace(/\/+$/, "");
const ONLY = PATH === "/popup" ? "popup" : PATH === "/countdown" ? "countdown" : null;
const FIXED = ONLY ? null : Schermi.keyFromAddress(PATH, new URLSearchParams(location.search).get("id"));
let transitions = {};
const t = (key) => transitions[key] || { style: "dissolvenza", s: 0.5 };

async function get(path) {
  const reply = await fetch(path, { cache: "no-store" });
  if (!reply.ok) throw new Error(reply.status);
  return reply.json();
}

// Screens

let shownText = "";
function show(payload) {
  const text = payload ? JSON.stringify(payload) : "";
  if (text === shownText) return;
  shownText = text;
  const spec = t("screen_change");
  for (const old of [...$("stage").children]) Transizioni.play(old, spec, "out").then(() => old.remove());
  const screen = Schermi.render(payload);
  if (screen) {
    $("stage").append(screen);
    Transizioni.play(screen, spec, "in");
  }
}

async function fixed() {
  try {
    show(await get(`/api/portale/schermata?key=${encodeURIComponent(FIXED)}`));
  } catch {
    // the regia is closed: keep what is on screen
  }
}

let onAir = { seq: -1, items: [] };
let index = 0;
let since = 0;

async function follow() {
  try {
    const now = await get("/api/portale/onda");
    if (now.seq !== onAir.seq) {
      index = 0;
      since = Date.now();
    }
    onAir = now;
  } catch {
    return;
  }
  step();
}

function step() {
  const items = onAir.items.map((item) => ({ ...item, site: onAir.site, updated_at: onAir.updated_at }));
  if (!items.length) return show(null);
  if (index >= items.length) index = 0;
  const seconds = items[index].seconds;
  if (items.length > 1 && seconds && Date.now() - since >= seconds * 1000) {
    index = (index + 1) % items.length;
    since = Date.now();
  }
  show(items[index]);
}

// Layers

function swap(layer, key, make, spec) {
  const box = $(layer);
  if (box.dataset.key === key) return;
  box.dataset.key = key;
  for (const old of [...box.children]) Transizioni.play(old, spec, "out").then(() => old.remove());
  const node = key ? make() : null;
  if (node) {
    box.append(node);
    Transizioni.play(node, spec, "in");
  }
}

function img(url, className) {
  const node = document.createElement("img");
  node.className = className;
  node.alt = "";
  node.onerror = () => node.remove();
  node.src = url;
  return node;
}

function drawPicture(p) {
  swap("picture", p && p.url ? p.url : "", () => img(p.url, "picture"), t("screen_change"));
}

function drawBug(b) {
  const key = b && b.url ? `${b.url}|${b.corner}|${b.size}` : "";
  swap("bug", key, () => {
    const node = img(b.url, `bug at-${b.corner}`);
    node.style.height = `${b.size}vh`;
    return node;
  }, t("bug"));
}

let clockFrom = null; // { left_ms, at, paused }
function drawCountdown(c) {
  const key = c ? `${c.seconds}|${c.title}|${c.end_text}|${c.position}` : "";
  swap("countdown", key, () => Schermi.countdown(c), t("countdown"));
  clockFrom = c ? { left: c.left_ms, at: Date.now(), paused: c.paused } : null;
  tickCountdown();
}

function tickCountdown() {
  const node = $("countdown").querySelector(".count");
  if (!node || !clockFrom) return;
  const left = clockFrom.paused ? clockFrom.left : Math.max(0, clockFrom.left - (Date.now() - clockFrom.at));
  Schermi.setCountdown(node, left);
}

let popupSeq = null;
let popupLeaving = false;
function drawPopup(p) {
  const current = p && p.current;
  const box = $("popup");
  if (!current) {
    for (const old of [...box.children]) old.remove(); // its exit is over on the regia's clock
    popupSeq = null;
    popupLeaving = false;
    return;
  }
  if (current.seq !== popupSeq) {
    popupSeq = current.seq;
    popupLeaving = false;
    for (const old of [...box.children]) old.remove();
    const node = Schermi.popup(current.view);
    box.append(node);
    Transizioni.play(node, current.view.enter, "in");
  }
  if (current.leaving && !popupLeaving) {
    popupLeaving = true;
    const node = box.firstElementChild;
    if (node) Transizioni.play(node, current.view.exit, "out");
  }
}

async function layers() {
  let data;
  try {
    data = await get("/api/livelli");
  } catch {
    return;
  }
  transitions = data.transitions || {};
  if (!ONLY || ONLY === "popup") drawPopup(data.popup);
  if (!ONLY || ONLY === "countdown") drawCountdown(data.countdown);
  if (!ONLY) {
    drawPicture(data.picture);
    drawBug(data.bug);
  }
}

if (FIXED) {
  layers().then(fixed);
  setInterval(fixed, 30000);
} else {
  layers();
  setInterval(layers, 1000);
  setInterval(tickCountdown, 250);
  if (!ONLY) {
    follow();
    setInterval(follow, 2000);
    setInterval(step, 500);
  }
}
