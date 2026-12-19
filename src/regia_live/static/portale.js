"use strict";
// Composes the OBS screens: the list comes from the site's data (/api/portale), the choices
// are saved by the regia in scelte.json at every change.
const $ = (id) => document.getElementById(id);
const CARD = { key: "cartello", kind: "cartello", group: "Sipario", label: "Cartello del sipario", options: {} };
let state = null;
let picked = "prossimi";
let lineupId = null;
let errorTimer = 0;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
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

function fail(message) {
  $("error").hidden = !message;
  $("error").textContent = message || "";
  clearTimeout(errorTimer);
  if (message) errorTimer = setTimeout(() => fail(""), 8000);
}

async function act(path, body = {}) {
  try {
    const reply = await call(path, body);
    fail("");
    await refresh();
    return reply;
  } catch (error) {
    fail(error.message);
    return null;
  }
}

const time = (iso) => (iso ? iso.slice(11, 16) : "");
const screens = () => [...(state?.screens || []), CARD];
const screenOf = (key) => screens().find((s) => s.key === key);
const lineups = () => state?.lineups || [];
const currentLineup = () => lineups().find((l) => l.id === lineupId) || null;

function address(key) {
  const [kind, ref] = key.split(":");
  if (!ref || ref === "auto" || ref === "ultimo") return `/schermo/${kind}`;
  return `/schermo/${kind}?id=${ref}`;
}

// Header

function drawStatus() {
  const s = state;
  let text;
  if (!s.enabled) text = "Spento: portal_url è vuoto in config.json.";
  else if (!s.has_data) text = s.error || "In attesa della prima lettura dal sito…";
  else text = `Dati del sito delle ${time(s.generated_at) || "?"}, letti alle ${time(s.updated_at)}.`;
  if (s.has_data && (s.error || s.warning)) text += ` ${s.warning || s.error}`;
  $("status").textContent = text;
  $("status").className = s.error || s.warning || !s.enabled ? "bad" : "";
  $("refresh").disabled = !s.enabled;
  $("onair").hidden = !(s.on_air.key || s.on_air.lineup);
  $("onair").textContent = `In onda: ${s.on_air.label || ""}`;
  $("off").disabled = $("onair").hidden;
}

// Screens

function drawScreens() {
  const all = screens();
  const sign = all.map((s) => `${s.key}${s.label}`).join("|") + `#${picked}#${state.on_air.key}`;
  const box = $("screens");
  if (box.dataset.key === sign) return;
  box.dataset.key = sign;
  const groups = new Map();
  for (const s of all) {
    if (!groups.has(s.group)) groups.set(s.group, []);
    groups.get(s.group).push(s);
  }
  const nodes = [];
  for (const [name, list] of groups) {
    nodes.push(el("h3", "", name));
    const ul = el("ul");
    for (const s of list) {
      const li = el("li", [s.key === picked && "picked", s.key === state.on_air.key && "live"].filter(Boolean).join(" "));
      if (s.type) li.dataset.type = s.type;
      li.tabIndex = 0;
      li.title = s.label;
      li.append(el("i"), el("span", "", s.label));
      if (s.key !== "cartello") {
        const go = el("button", "", s.key === state.on_air.key ? "In onda" : "Manda");
        go.type = "button";
        go.setAttribute("aria-pressed", String(s.key === state.on_air.key));
        go.onclick = (e) => { e.stopPropagation(); act("/api/portale/onda", { key: s.key }); };
        li.append(go);
      }
      li.onclick = () => pick(s.key);
      li.onkeydown = (e) => { if (e.key === "Enter") pick(s.key); };
      ul.append(li);
    }
    nodes.push(ul);
  }
  box.replaceChildren(...nodes);
}

function pick(key) {
  picked = key;
  $("screens").dataset.key = "";
  drawScreens();
  drawPicked(true);
}

// Preview and options of the picked screen

function drawPicked(force) {
  const s = screenOf(picked) || screenOf("prossimi");
  if (!s) return;
  if (s.key !== picked) picked = s.key;
  $("preview-name").textContent = `· ${s.label}`;
  const card = s.key === "cartello";
  const src = card ? "/sipario" : address(s.key);
  $("address").textContent = card ? "nel sipario: http://127.0.0.1:" + location.port + "/sipario" : `http://127.0.0.1:${location.port}${src}`;
  $("go").disabled = card;
  if (force || $("preview").dataset.src !== src) {
    $("preview").dataset.src = src;
    $("preview").src = card ? "about:blank" : `${src}${src.includes("?") ? "&" : "?"}v=${Date.now()}`;
  }
  if (force || !$("options").contains(document.activeElement)) drawOptions(s);
}

function drawOptions(s) {
  const form = $("options");
  const o = s.options || {};
  const sign = s.key + JSON.stringify(o);
  if (form.dataset.key === sign) return;
  form.dataset.key = sign;
  const nodes = [];
  if ("rows" in o) {
    const [low, high] = state.rows[s.kind];
    const label = el("label", "", "Righe ");
    const input = el("input");
    Object.assign(input, { type: "number", min: low, max: high, value: o.rows, name: "rows" });
    label.append(input, el("span", "hint", `da ${low} a ${high}`));
    nodes.push(label);
  }
  const auto = !s.key.includes(":") || /:(auto|ultimo)$/.test(s.key);
  if ("types" in o && auto) {
    const set = el("fieldset");
    set.append(el("legend", "", "Tipi di evento"));
    for (const [type, label] of Object.entries(state.types)) {
      const line = el("label");
      const box = el("input");
      Object.assign(box, { type: "checkbox", name: "types", value: type, checked: o.types.includes(type) });
      line.append(box, label);
      set.append(line);
    }
    nodes.push(set);
  }
  for (const [name, label] of [["avatars", "Avatar"], ["teams", "Team"]]) {
    if (!(name in o)) continue;
    const line = el("label");
    const box = el("input");
    Object.assign(box, { type: "checkbox", name, checked: o[name] });
    line.append(box, label);
    nodes.push(line);
  }
  if (!nodes.length) nodes.push(el("p", "hint", s.key === "cartello" ? "Il cartello mostra il logo con il titolo del sipario." : "Questa schermata non ha scelte."));
  form.replaceChildren(...nodes);
}

$("options").onchange = async () => {
  const form = $("options");
  const options = {};
  if (form.elements.rows) {
    const rows = Number(form.elements.rows.value);
    if (!Number.isInteger(rows)) return;
    options.rows = rows;
  }
  const types = form.querySelectorAll("input[name=types]");
  if (types.length) options.types = [...types].filter((b) => b.checked).map((b) => b.value);
  for (const name of ["avatars", "teams"]) if (form.elements[name]) options[name] = form.elements[name].checked;
  if (await act("/api/portale/opzioni", { key: picked, options })) drawPicked(true);
};

// Running orders

async function saveLineups(list, curtain) {
  const reply = await act("/api/portale/scalette", { lineups: list, curtain: curtain ?? state.curtain });
  return reply;
}

function drawLineups() {
  const list = lineups();
  if (!list.some((l) => l.id === lineupId)) lineupId = list[0]?.id ?? null;
  const sign = list.map((l) => `${l.id}=${l.name}`).join("|");
  for (const [id, withNone] of [["lineup", false], ["curtain-lineup", true]]) {
    const select = $(id);
    if (select.dataset.key !== sign) {
      select.dataset.key = sign;
      const options = list.map((l) => new Option(l.name, l.id));
      if (withNone) options.unshift(new Option("Solo il cartello", ""));
      select.replaceChildren(...options);
    }
  }
  if (document.activeElement !== $("lineup")) $("lineup").value = lineupId ?? "";
  if (document.activeElement !== $("curtain-lineup")) $("curtain-lineup").value = state.curtain;
  const lineup = currentLineup();
  $("delete").disabled = $("play").disabled = $("lineup-name").disabled = !lineup;
  $("play").setAttribute("aria-pressed", String(Boolean(lineup && state.on_air.lineup === lineup.id)));
  if (document.activeElement !== $("lineup-name")) $("lineup-name").value = lineup?.name ?? "";
  drawItems(lineup);
}

function drawItems(lineup) {
  const box = $("items");
  if (box.contains(document.activeElement)) return;
  const items = lineup?.items || [];
  const sign = JSON.stringify(items) + screens().map((s) => s.key).join();
  if (box.dataset.key === sign) return;
  box.dataset.key = sign;
  if (!items.length) {
    box.replaceChildren(el("li", "empty", lineup ? "Scaletta vuota: scegli una schermata e premi «Aggiungi alla scaletta»." : "Nessuna scaletta: premi «Nuova»."));
    return;
  }
  box.replaceChildren(...items.map((item, i) => {
    const s = screenOf(item.key);
    const li = el("li", s ? "" : "gone");
    li.append(el("span", "", s ? s.label : `${item.key} (ora non disponibile: viene saltata)`));
    li.title = li.firstChild.textContent;
    const seconds = el("input");
    Object.assign(seconds, { type: "number", min: 4, max: 300, value: item.seconds, title: "Secondi" });
    seconds.setAttribute("aria-label", "Secondi");
    seconds.onchange = () => editItems((list) => { list[i].seconds = Number(seconds.value); });
    const up = el("button", "", "↑");
    up.title = "Prima";
    up.disabled = i === 0;
    up.onclick = () => editItems((list) => list.splice(i - 1, 0, list.splice(i, 1)[0]));
    const down = el("button", "", "↓");
    down.title = "Dopo";
    down.disabled = i === items.length - 1;
    down.onclick = () => editItems((list) => list.splice(i + 1, 0, list.splice(i, 1)[0]));
    const remove = el("button", "", "✕");
    remove.title = "Toglie dalla scaletta";
    remove.onclick = () => editItems((list) => list.splice(i, 1));
    li.append(seconds, up, down, remove);
    return li;
  }));
}

function editItems(change) {
  const list = structuredClone(lineups());
  const lineup = list.find((l) => l.id === lineupId);
  if (!lineup) return;
  change(lineup.items);
  $("items").dataset.key = "";
  document.activeElement?.blur();
  saveLineups(list);
}

$("lineup").onchange = () => { lineupId = $("lineup").value; drawLineups(); };
$("lineup-name").onchange = () => {
  const list = structuredClone(lineups());
  const lineup = list.find((l) => l.id === lineupId);
  if (lineup) lineup.name = $("lineup-name").value.trim() || lineup.name;
  saveLineups(list);
};
$("new").onclick = async () => {
  const list = structuredClone(lineups());
  let n = list.length + 1;
  while (list.some((l) => l.name === `Scaletta ${n}`)) n += 1;
  list.push({ name: `Scaletta ${n}`, items: [] });
  const reply = await saveLineups(list);
  if (reply) {
    lineupId = reply.lineups[reply.lineups.length - 1].id;
    drawLineups();
    $("lineup-name").focus();
    $("lineup-name").select();
  }
};
$("delete").onclick = () => {
  const lineup = currentLineup();
  if (!lineup || !confirm(`Eliminare la scaletta «${lineup.name}»?`)) return;
  saveLineups(lineups().filter((l) => l.id !== lineup.id));
};
$("add").onclick = () => editItems((list) => list.push({ key: picked, seconds: picked === "cartello" ? 8 : 12 }));
$("play").onclick = () => lineupId && act("/api/portale/onda", { lineup: lineupId });
$("curtain-lineup").onchange = () => saveLineups(lineups(), $("curtain-lineup").value);
$("go").onclick = () => act("/api/portale/onda", { key: picked });
$("off").onclick = () => act("/api/portale/onda", {});
$("refresh").onclick = async () => {
  $("refresh").disabled = true;
  await act("/api/portale/aggiorna");
  drawPicked(true);
};

async function refresh() {
  try {
    state = await call("/api/portale");
  } catch {
    fail("Il programma della regia non risponde.");
    return;
  }
  drawStatus();
  drawScreens();
  drawPicked(false);
  drawLineups();
}

refresh().then(() => drawPicked(true));
setInterval(refresh, 3000);
