"use strict";
// Asks the regia twice a second whether the curtain is down, and what it says. While it is
// down it plays the curtain's running order (chosen in /portale): the card with the logo and
// the screens from the drivers' site. Without data the card stays, as before. Entrance, exit
// and change of screen follow the transitions of /impostazioni.
const $ = (id) => document.getElementById(id);
let lineup = [];
let lineupAt = 0;
let index = 0;
let since = 0;
let shown = null;
let transitions = {};
const t = (key) => transitions[key] || { style: "dissolvenza", s: 0.6 };

async function loadLineup() {
  lineupAt = Date.now();
  try {
    const reply = await fetch("/api/portale/scaletta", { cache: "no-store" });
    if (!reply.ok) return;
    const data = await reply.json();
    lineup = data.items.map((item) => ({ ...item, site: data.site, updated_at: data.updated_at }));
  } catch {
    lineup = [];
  }
}

function play() {
  if (Date.now() - lineupAt > 60000) loadLineup();
  let item = null;
  if (lineup.length) {
    if (index >= lineup.length) index = 0;
    if (lineup.length > 1 && Date.now() - since >= lineup[index].seconds * 1000) {
      index = (index + 1) % lineup.length;
      since = Date.now();
    }
    item = lineup[index];
  }
  // Compare first, build after: render() makes new <img> tags, and the page asks twice a second.
  // Building it every time made OBS fetch the pictures again and again until the page froze.
  const want = item && item.kind !== "cartello" ? item : null;
  const text = want ? JSON.stringify(want) : "card";
  if (text === shown) return;
  const first = shown === null;
  shown = text;
  let slide = null;
  try {
    slide = want ? Schermi.render(want) : null;
  } catch (error) {
    console.error(error); // a screen that cannot be drawn: the card instead
  }
  const spec = first ? { style: "taglio", s: 0 } : t("curtain_change");
  const card = $("card");
  for (const old of [...$("slide").children]) Transizioni.play(old, spec, "out").then(() => old.remove());
  if (slide) {
    Transizioni.play(card, spec, "out").then(() => { if (shown !== "card") card.hidden = true; });
    $("slide").append(slide);
    Transizioni.play(slide, spec, "in");
  } else {
    card.hidden = false;
    Transizioni.play(card, spec, "in");
  }
}

async function look() {
  let state = null;
  try {
    const reply = await fetch("/api/state", { cache: "no-store" });
    if (reply.ok) state = await reply.json();
  } catch {
    // the regia is closed: the game stays visible
  }
  const curtain = state && state.curtain;
  if (state && state.transitions) transitions = state.transitions;
  if (curtain) {
    $("kicker").textContent = curtain.kicker || "";
    $("title").textContent = curtain.title || "";
    $("sub").textContent = curtain.sub || "";
  }
  const node = $("curtain");
  const was = node.classList.contains("down");
  if (curtain && !was) {
    await loadLineup();
    index = 0; // every time it comes down, from the top of the running order
    since = Date.now();
    shown = null;
    node.classList.add("down");
    play();
    Transizioni.play(node, t("curtain_in"), "in");
  } else if (!curtain && was) {
    node.classList.remove("down");
    node.classList.add("leaving");
    Transizioni.play(node, t("curtain_out"), "out").then(() => node.classList.remove("leaving"));
  } else if (curtain) {
    play();
  }
}

// One look at a time: a slow answer must not pile up requests (OBS gives a page only a few).
let busy = false;
async function tick() {
  if (busy) return;
  busy = true;
  try {
    await look();
  } catch (error) {
    console.error(error);
  } finally {
    busy = false;
  }
}
tick();
setInterval(tick, 500);
