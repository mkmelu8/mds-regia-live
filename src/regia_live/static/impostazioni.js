"use strict";
// Settings of the regia: config.json, transitions, countdown, pop-ups, pictures.
// Every change is saved by the regia at once; the page reads the state every 2 seconds and
// redraws only what changed, never the field you are typing in.
const $ = (id) => document.getElementById(id);
let S = null;
let portal = null;
let cardId = null;
let errorTimer = 0;
let tab = location.hash.slice(1) || "generali";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
function option(value, label, selected) {
  const o = new Option(label, value);
  o.selected = selected;
  return o;
}
const secs = (s) => `${String(s).replace(".", ",")} s`;

async function call(path, body, raw) {
  const options = { method: body === undefined ? "GET" : "POST", headers: { "x-regia": "1" } };
  if (raw) {
    options.body = body;
    options.headers["content-type"] = "application/octet-stream";
    options.headers["x-nome"] = encodeURIComponent(raw);
  } else if (body !== undefined) {
    options.headers["content-type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const reply = await fetch(path, options);
  const data = await reply.json().catch(() => ({}));
  if (!reply.ok) throw new Error(data.detail || "Errore del programma");
  return data;
}

function fail(message) {
  $("error").hidden = !message;
  $("error").textContent = message || "";
  clearTimeout(errorTimer);
  if (message) errorTimer = setTimeout(() => fail(""), 9000);
}
function tell(message) {
  $("note").hidden = !message;
  $("note").textContent = message || "";
}

async function act(path, body, raw) {
  try {
    const reply = await call(path, body, raw);
    fail("");
    if (reply.game_note) tell(reply.game_note);
    if (reply.restart && reply.restart.length) tell(`Salvato. Serve riavviare la regia per: ${reply.restart.join(", ")}.`);
    await refresh(true);
    return reply;
  } catch (error) {
    fail(error.message);
    for (const node of document.querySelectorAll("[data-key]")) node.dataset.key = ""; // back to the saved values
    await refresh(true);
    return null;
  }
}

const busy = (box) => box.contains(document.activeElement) && document.activeElement.matches("input:not([type=checkbox]), select, textarea");
function once(box, sign) {
  if (box.dataset.key === sign) return false;
  box.dataset.key = sign;
  return true;
}

// Tabs

function showTab(name) {
  tab = name;
  history.replaceState(null, "", `#${name}`);
  for (const b of document.querySelectorAll(".tabs button")) b.setAttribute("aria-selected", String(b.dataset.tab === name));
  for (const p of document.querySelectorAll("[role=tabpanel]")) p.hidden = p.id !== `tab-${name}`;
}
for (const b of document.querySelectorAll(".tabs button")) b.onclick = () => showTab(b.dataset.tab);
window.addEventListener("hashchange", () => {
  const name = location.hash.slice(1);
  if (document.querySelector(`.tabs [data-tab="${name}"]`)) showTab(name);
});

// General settings

function drawGeneral() {
  const form = $("general");
  $("folder").textContent = S.folder ? `· ${S.folder}` : "";
  if (busy(form) || !once(form, JSON.stringify(S.fields))) return;
  const groups = new Map();
  for (const f of S.fields) {
    if (!groups.has(f.group)) groups.set(f.group, []);
    groups.get(f.group).push(f);
  }
  const nodes = [];
  for (const [group, fields] of groups) {
    const set = el("fieldset", "wide");
    set.append(el("legend", "", group));
    for (const f of fields) {
      const label = el("label", f.kind === "bool" ? "check" : "field");
      const input = el("input");
      input.name = f.name;
      if (f.kind === "bool") {
        input.type = "checkbox";
        input.checked = f.value;
        label.append(input, ` ${f.label}`);
      } else {
        if (f.kind === "int") Object.assign(input, { type: "number", min: f.min, max: f.max, step: 1 });
        input.value = f.value;
        label.append(`${f.label}${f.kind === "int" ? ` (${f.min}-${f.max})` : ""}`, input);
      }
      if (f.help) label.append(el("small", "hint", f.help));
      if (f.restart) label.append(el("small", "badge", "serve riavviare la regia"));
      else if (!f.live) label.title = "Vale dal prossimo avvio della regia";
      set.append(label);
    }
    nodes.push(set);
  }
  form.replaceChildren(...nodes);
}
$("general").onchange = (e) => {
  const input = e.target;
  const f = S.fields.find((x) => x.name === input.name);
  if (!f) return;
  const value = f.kind === "bool" ? input.checked : f.kind === "int" ? Number(input.value) : input.value.trim();
  if (f.kind === "int" && !Number.isInteger(value)) return fail(`${f.label}: un numero intero`);
  tell("");
  act("/api/impostazioni", { [f.name]: value }).then((r) => r && !r.restart.length && tell("Salvato."));
};

// Transitions

function drawTransitions() {
  const box = $("transitions");
  if (busy(box) || !once(box, JSON.stringify(S.transitions))) return;
  const { presets, styles } = S.transitions;
  box.replaceChildren(...S.transitions.items.map((t) => {
    const row = el("div", "trans");
    row.append(el("b", "", t.label));
    const style = el("select");
    style.setAttribute("aria-label", `${t.label}: tipo`);
    for (const s of t.styles) style.append(option(s, styles[s], s === t.style));
    style.disabled = t.styles.length === 1;
    const cut = t.style === "taglio";
    const ready = el("div", "presets");
    for (const p of presets) {
      const b = el("button", "", secs(p));
      b.type = "button";
      b.disabled = cut || (t.min && p < t.min);
      b.setAttribute("aria-pressed", String(!cut && t.s === p));
      b.onclick = () => save(t.key, { style: style.value, s: p });
      ready.append(b);
    }
    const own = el("input");
    Object.assign(own, { type: "number", min: t.min || 0.1, max: 5, step: 0.1, value: t.s, disabled: cut, title: "Secondi, a mano" });
    own.setAttribute("aria-label", `${t.label}: secondi`);
    own.onchange = () => save(t.key, { style: style.value, s: Number(own.value) });
    style.onchange = () => save(t.key, { style: style.value, s: style.value === "taglio" ? 0 : t.s || 0.5 });
    row.append(style, ready, own);
    if (t.help) row.append(el("small", "hint", t.help));
    return row;
  }));
  function save(key, value) { act("/api/transizioni", { [key]: value }); }
}

// Countdown

function drawCountdown() {
  const c = S.countdown;
  const form = $("countdown");
  const live = S.on_air.countdown;
  $("cd-state").textContent = live ? (live.paused ? "· in pausa" : "· in onda") : "· fermo";
  $("cd-pause").textContent = live && live.paused ? "Riprendi" : "Pausa";
  $("cd-pause").disabled = $("cd-stop").disabled = !live;
  if (busy(form) || !once(form, JSON.stringify(c))) return;
  form.elements.minutes.value = Math.floor(c.seconds / 60);
  form.elements.secs.value = c.seconds % 60;
  form.elements.title.value = c.title;
  form.elements.end_text.value = c.end_text;
  form.elements.hide_after_s.value = c.hide_after_s;
  form.elements.position.replaceChildren(...Object.entries(c.positions).map(([k, v]) => option(k, v, k === c.position)));
}
$("countdown").onsubmit = (e) => {
  e.preventDefault();
  const f = $("countdown").elements;
  const settings = {
    seconds: Number(f.minutes.value) * 60 + Number(f.secs.value),
    title: f.title.value, end_text: f.end_text.value, position: f.position.value,
    hide_after_s: Number(f.hide_after_s.value),
  };
  tell("");
  act("/api/conto/impostazioni", { settings, game: f.game.checked }).then((r) => r && !r.game_note && tell("Salvato."));
};
$("cd-start").onclick = () => act("/api/conto", { action: "avvia" });
$("cd-pause").onclick = () => act("/api/conto", { action: "pausa" });
$("cd-stop").onclick = () => act("/api/conto", { action: "ferma" });

// Pop-ups

const blankCard = () => ({
  name: "Nuova scheda", type: "sponsor", title: "", text: "", url: "", image: "", event_id: "",
  platform: "", position: "basso-sinistra", seconds: 10,
});

function saveCards(cards, rotation) {
  return act("/api/schede", rotation ? { cards, rotation } : { cards });
}

function drawCards() {
  const pop = S.on_air.popup;
  const current = pop.current && S.cards.find((c) => c.id === pop.current.card);
  let text = current ? `· in onda: ${current.name}` : "· nessuno in onda";
  if (pop.queue.length) text += ` · in coda: ${pop.queue.map((id) => S.cards.find((c) => c.id === id)?.name || id).join(", ")}`;
  if (pop.rotation_next_s !== null) text += ` · prossimo della rotazione tra ${Math.max(0, Math.round(pop.rotation_next_s / 60))} min`;
  $("pop-state").textContent = text;
  $("pop-clear").disabled = !current && !pop.queue.length;
  if (!S.cards.some((c) => c.id === cardId)) cardId = S.cards[0]?.id ?? null;
  const list = $("cards");
  if (once(list, JSON.stringify([S.cards, cardId, pop.current && pop.current.card]))) {
    list.replaceChildren(...S.cards.map((c, i) => {
      const li = el("li", [c.id === cardId && "picked", current && current.id === c.id && "live"].filter(Boolean).join(" "));
      li.append(el("span", "", `${c.name} · ${S.card_types[c.type]}`));
      const send = el("button", "", "Manda ora");
      send.type = "button";
      send.onclick = (e) => { e.stopPropagation(); act("/api/schede/manda", { id: c.id }); };
      const copy = el("button", "", "Duplica");
      copy.type = "button";
      copy.onclick = (e) => {
        e.stopPropagation();
        const cards = structuredClone(S.cards);
        cards.splice(i + 1, 0, { ...structuredClone(c), id: null, name: `${c.name} (copia)`.slice(0, 40) });
        saveCards(cards);
      };
      const drop = el("button", "", "✕");
      drop.type = "button";
      drop.title = "Elimina la scheda";
      drop.onclick = (e) => {
        e.stopPropagation();
        if (confirm(`Eliminare la scheda «${c.name}»?`)) saveCards(S.cards.filter((x) => x.id !== c.id));
      };
      li.append(send, copy, drop);
      li.onclick = () => { cardId = c.id; list.dataset.key = ""; $("card").dataset.key = ""; drawCards(); };
      return li;
    }));
  }
  drawCardEditor();
  drawRotation();
}

function drawCardEditor() {
  const form = $("card");
  const c = S.cards.find((x) => x.id === cardId);
  form.hidden = !c;
  if (!c || busy(form) || !once(form, JSON.stringify([c, S.images.length, portal && portal.updated_at]))) return;
  const field = (label, node) => { const l = el("label", "field", label); l.append(node); return l; };
  const input = (name, value, max) => { const i = el("input"); Object.assign(i, { name, value: value ?? "", maxLength: max }); return i; };
  const select = (name, entries, value) => {
    const s = el("select");
    s.name = name;
    s.append(...entries.map(([k, v]) => option(k, v, k === value)));
    return s;
  };
  const nodes = [
    field("Nome (solo per te)", input("name", c.name, 40)),
    field("Tipo", select("type", Object.entries(S.card_types), c.type)),
    field(c.type === "portale" ? "Titolo (sopra il testo)" : "Titolo", input("title", c.title, 60)),
    field("Testo", input("text", c.text, 160)),
    field(c.type === "portale" ? "Indirizzo (vuoto: quello del sito)" : c.type === "evento" ? "Indirizzo (vuoto: la pagina dell'evento)" : "Indirizzo", input("url", c.url, 300)),
    field("Immagine", select("image", [["", c.type === "evento" ? "Foto dell'evento" : "Nessuna"], ...S.images.map((i) => [i.id, i.name])], c.image)),
  ];
  if (c.type === "evento") {
    const events = portal ? [...portal.screens.filter((s) => s.key.startsWith("evento:") && s.key !== "evento:auto")] : [];
    nodes.push(field("Evento", select("event_id", [["", "Il prossimo (dal Portale piloti)"], ...events.map((s) => [s.key.slice(7), s.label])], c.event_id)));
  }
  if (c.type === "canale") nodes.push(field("Piattaforma", select("platform", Object.entries(S.platforms), c.platform || "youtube")));
  const seconds = input("seconds", c.seconds);
  Object.assign(seconds, { type: "number", min: 3, max: 300 });
  nodes.push(field("Posizione", select("position", Object.entries(S.positions), c.position)), field("A schermo (secondi)", seconds));
  for (const [side, key, label] of [["enter", "popup_in", "Entrata"], ["exit", "popup_out", "Uscita"]]) {
    const item = S.transitions.items.find((t) => t.key === key);
    const spec = c[side];
    const style = select(`${side}_style`, [["", `Predefinita (${S.transitions.styles[item.style]}, ${secs(item.s)})`], ...item.styles.map((s) => [s, S.transitions.styles[s]])], spec ? spec.style : "");
    const dur = input(`${side}_s`, spec ? spec.s : item.s);
    Object.assign(dur, { type: "number", min: 0.1, max: 5, step: 0.1 });
    const pair = el("div", "pair");
    pair.append(style, dur, el("span", "hint", "s"));
    nodes.push(field(label, pair));
  }
  const buttons = el("div", "row wide");
  const save = el("button", "primary", "Salva la scheda");
  save.type = "submit";
  const send = el("button", "", "Manda ora");
  send.type = "button";
  send.onclick = () => act("/api/schede/manda", { id: c.id });
  buttons.append(save, send);
  nodes.push(buttons);
  form.replaceChildren(...nodes);
  form.elements.type.onchange = () => { // the fields depend on the type: save and redraw
    form.requestSubmit();
  };
}

$("card").onsubmit = (e) => {
  e.preventDefault();
  const f = $("card").elements;
  const cards = structuredClone(S.cards);
  const c = cards.find((x) => x.id === cardId);
  if (!c) return;
  for (const name of ["name", "type", "title", "text", "url", "image", "position"]) c[name] = f[name].value;
  c.event_id = f.event_id ? f.event_id.value : c.type === "evento" ? c.event_id : "";
  c.platform = f.platform ? f.platform.value : c.type === "canale" ? c.platform || "youtube" : "";
  c.seconds = Number(f.seconds.value);
  for (const side of ["enter", "exit"]) {
    const style = f[`${side}_style`].value;
    if (style) c[side] = { style, s: style === "taglio" ? 0 : Number(f[`${side}_s`].value) };
    else delete c[side];
  }
  document.activeElement?.blur();
  saveCards(cards).then((r) => r && tell("Scheda salvata."));
};
$("card-new").onclick = async () => {
  const reply = await saveCards([...structuredClone(S.cards), blankCard()]);
  if (reply) {
    cardId = reply.cards[reply.cards.length - 1].id;
    $("cards").dataset.key = "";
    drawCards();
  }
};
$("pop-clear").onclick = () => act("/api/schede/togli", {});

function drawRotation() {
  const form = $("rotation");
  const r = S.rotation;
  if (busy(form) || !once(form, JSON.stringify([r, S.cards.map((c) => [c.id, c.name])]))) return;
  form.elements.enabled.checked = r.enabled;
  form.elements.every_min.value = r.every_min;
  const ordered = [...r.cards.map((id) => S.cards.find((c) => c.id === id)).filter(Boolean), ...S.cards.filter((c) => !r.cards.includes(c.id))];
  $("rot-cards").replaceChildren(...ordered.map((c) => {
    const l = el("label", "check");
    const box = el("input");
    Object.assign(box, { type: "checkbox", name: "card", value: c.id, checked: r.cards.includes(c.id) });
    l.append(box, ` ${c.name}`);
    return l;
  }));
}
$("rotation").onchange = () => {
  const f = $("rotation").elements;
  const cards = [...$("rot-cards").querySelectorAll("input:checked")].map((b) => b.value);
  act("/api/rotazione", { enabled: f.enabled.checked, every_min: Number(f.every_min.value), cards });
};

// Pictures

function drawImages() {
  $("max-mb").textContent = S.max_image_mb;
  const { picture, bug } = S.on_air;
  $("gfx-state").textContent = [picture && "schermo intero in onda", bug && "logo in onda"].filter(Boolean).join(" · ");
  $("pic-off").disabled = !picture;
  $("bug-off").disabled = !bug;
  const corner = $("bug-corner");
  if (!corner.options.length) corner.append(...Object.entries(S.corners).map(([k, v]) => option(k, v, k === "alto-destra")));
  const list = $("images");
  if (!once(list, JSON.stringify([S.images, picture, bug]))) return;
  if (!S.images.length) {
    list.replaceChildren(el("li", "empty", "Nessuna immagine: caricane una."));
    return;
  }
  list.replaceChildren(...S.images.map((i) => {
    const li = el("li");
    const img = el("img");
    img.src = i.url;
    img.alt = "";
    const full = el("button", "", "Schermo intero");
    full.setAttribute("aria-pressed", String(Boolean(picture && picture.url === i.url)));
    full.onclick = () => act("/api/grafica", { image: i.id });
    const logo = el("button", "", "Logo in angolo");
    logo.setAttribute("aria-pressed", String(Boolean(bug && bug.image === i.id)));
    logo.onclick = () => act("/api/logo", { image: i.id, corner: $("bug-corner").value, size: Number($("bug-size").value) });
    const drop = el("button", "", "Elimina");
    drop.onclick = () => confirm(`Eliminare «${i.name}»? Il file si cancella dalla cartella dei dati.`) && act(`/api/immagini/${i.id}/elimina`, {});
    li.append(img, el("b", "", i.name), el("small", "hint", `${(i.bytes / 1024).toFixed(0)} KB`), full, logo, drop);
    return li;
  }));
}
$("upload").onchange = async () => {
  const file = $("upload").files[0];
  $("upload").value = "";
  if (!file) return;
  if (file.size > S.max_image_mb * 1048576) return fail(`Immagine troppo grande: al massimo ${S.max_image_mb} MB`);
  const reply = await act("/api/immagini", file, file.name);
  if (reply) tell(`Caricata: ${reply.image.name}.`);
};
$("pic-off").onclick = () => act("/api/grafica", { image: null });
$("bug-off").onclick = () => act("/api/logo", { image: null });

// Loop

async function refresh(withPortal) {
  try {
    S = await call("/api/impostazioni");
    if (withPortal || !portal) portal = await call("/api/portale").catch(() => portal);
  } catch {
    fail("Il programma della regia non risponde.");
    return;
  }
  drawGeneral();
  drawTransitions();
  drawCountdown();
  drawCards();
  drawImages();
}

showTab(document.querySelector(`.tabs [data-tab="${tab}"]`) ? tab : "generali");
refresh(true);
setInterval(refresh, 2000);
setInterval(() => refresh(true), 60000);
