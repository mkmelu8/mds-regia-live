"use strict";
// The OBS screens made from the drivers' site data (/api/portale/schermata): shared by
// /schermo and the curtain. Every text goes in with textContent; a missing or broken picture
// becomes initials or the dark grid, never a broken image.
const Schermi = (() => {
  const MONTHS = ["GEN", "FEB", "MAR", "APR", "MAG", "GIU", "LUG", "AGO", "SET", "OTT", "NOV", "DIC"];
  const DAYS = ["DOM", "LUN", "MAR", "MER", "GIO", "VEN", "SAB"];

  function node(tag, className, text) {
    const n = document.createElement(tag);
    if (className) n.className = className;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }
  const cut = (text, max) => {
    const s = text === null || text === undefined ? "" : String(text);
    return s.length > max ? `${s.slice(0, max - 1).trimEnd()}…` : s;
  };

  // The site's dates carry the Italian offset: show that wall clock, whatever this PC's zone.
  function when(iso) {
    const m = /^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)/.exec(iso || "");
    if (!m) return null;
    const [, y, mo, d, h, mi] = m;
    const weekday = new Date(Date.UTC(+y, +mo - 1, +d)).getUTCDay();
    return { day: String(+d), month: MONTHS[+mo - 1], weekday: DAYS[weekday], time: `${h}:${mi}`, short: `${d}/${mo}` };
  }

  function picture(url, className) {
    const box = node("div", `pic ${className || ""}`);
    if (url) {
      const img = node("img");
      img.alt = "";
      img.referrerPolicy = "no-referrer";
      img.onerror = () => img.remove();
      img.src = url;
      box.append(img);
    }
    return box;
  }

  function initials(name) {
    const parts = String(name || "?").split(/\s+/).filter(Boolean);
    return ((parts[0]?.[0] || "?") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
  }

  function avatar(person) {
    const box = node("div", "avatar", initials(person.name || person.short_name));
    if (person.avatar_url) {
      const img = node("img");
      img.alt = "";
      img.referrerPolicy = "no-referrer";
      img.onerror = () => img.remove();
      img.src = person.avatar_url;
      box.append(img);
    }
    return box;
  }

  function tag(type, label) {
    const t = node("span", "tag", cut(label || type || "", 22));
    t.dataset.type = type || "";
    return t;
  }

  function frame(kicker, title, payload, type) {
    const box = node("section", "scr-box");
    const head = node("header", "scr-head");
    const logo = node("img", "scr-logo");
    logo.src = "/static/logo-mds.png";
    logo.alt = "";
    const titles = node("div", "scr-titles");
    const k = node("p", "scr-kicker", cut(kicker, 60));
    if (type) k.dataset.type = type;
    titles.append(k, node("h1", "scr-title cut", cut(title, 60)));
    head.append(logo, titles);
    const body = node("div", "scr-body");
    const foot = node("footer", "scr-foot");
    const site = payload.site || {};
    foot.append(node("span", "", cut(site.name || "", 40)), node("span", "", payload.updated_at ? `dati delle ${payload.updated_at.slice(11, 16)}` : ""));
    box.append(head, body, foot);
    return { box, head, body };
  }

  function dateBlock(iso) {
    const w = when(iso);
    const box = node("div", "date");
    if (!w) return box;
    box.append(node("span", "wd", w.weekday), node("span", "d", w.day), node("span", "mo", w.month), node("span", "t", w.time));
    return box;
  }

  function upcoming(p) {
    const f = frame("Portale piloti", "Prossimi eventi", p);
    const list = node("ol", "events");
    for (const e of p.events) {
      const row = node("li", "ev");
      const mid = node("div", "ev-mid");
      mid.append(tag(e.type, e.type_label), node("p", "ev-title cut", cut(e.title, 70)),
        node("p", "ev-sub cut", cut([e.car, e.track].filter(Boolean).join(" · "), 90)));
      row.append(dateBlock(e.race_start || e.start), mid, picture(e.image_url || e.track_image_url, "ev-pic"));
      list.append(row);
    }
    list.style.setProperty("--rows", Math.max(4, p.events.length));
    f.body.append(list);
    return f.box;
  }

  function standingsRows(rows, value, faces = true, split = 10) {
    const half = rows.length > split ? Math.ceil(rows.length / 2) : rows.length;
    const cols = node("div", `table${rows.length > split ? " two" : ""}${faces ? "" : " no-faces"}`);
    for (const part of [rows.slice(0, half), rows.slice(half)]) {
      if (!part.length) continue;
      const list = node("ol", "rows");
      for (const r of part) {
        const li = node("li", "row");
        if (r.pos === 1) li.classList.add("first");
        const who = node("div", "who");
        who.append(node("p", "name cut", cut(r.name || r.short_name, 34)));
        if (r.team) who.append(node("p", "team cut", cut(r.team, 40)));
        const [main, side] = value(r);
        li.append(node("span", "pos", r.pos ?? ""), faces ? avatar(r) : node("span"), who,
          node("span", "val", main ?? "–"), node("span", "gap", side ?? ""));
        list.append(li);
      }
      cols.append(list);
    }
    return cols;
  }

  const faces = (p) => !p.options || p.options.avatars !== false;

  function competition(p) {
    const c = p.competition;
    const sub = [c.type_label, c.events_total ? `evento ${c.events_done ?? 0} di ${c.events_total}` : null].filter(Boolean).join(" · ");
    const f = frame(sub, c.name, p, c.type);
    const timed = c.type === "timeattack" || c.standings.every((r) => r.points === null || r.points === undefined);
    if (!c.standings.length) f.body.append(node("p", "empty", "Classifica ancora vuota"));
    else f.body.append(standingsRows(c.standings, (r) => (timed ? [r.best_lap, r.gap] : [r.points === null || r.points === undefined ? null : `${r.points} pt`, r.gap]), faces(p)));
    return f.box;
  }

  function ranking(p) {
    const f = frame("Classifica piloti", p.title, p);
    f.body.append(standingsRows(p.rows, (r) => [r.value, r.class], faces(p)));
    return f.box;
  }

  function preRace(p) {
    const e = p.event;
    const live = e.status === "in_corso";
    const f = frame(`${e.type_label || ""}${live ? " · in corso" : ""}`, e.title, p, e.type);
    const grid = node("div", "pre");
    const pic = picture(e.image_url || e.track_image_url, "pre-pic");
    const info = node("div", "pre-info");
    const w = when(e.race_start || e.start);
    const facts = node("dl", "facts");
    const add = (label, value) => {
      if (value === null || value === undefined || value === "") return;
      facts.append(node("dt", "", label), node("dd", "cut", cut(value, 60)));
    };
    add("Pista", e.track);
    add("Auto", e.car);
    add(e.race_start ? "Via della gara" : "Inizio", w && `${w.weekday} ${w.short} · ${w.time}`);
    add("Formato", e.format);
    add("Server", e.server);
    if (e.registered !== null && e.registered !== undefined) add("Iscritti", e.max_drivers ? `${e.registered} / ${e.max_drivers}` : e.registered);
    info.append(facts);
    if (e.sessions.length) {
      const s = node("ol", "sessions");
      for (const x of e.sessions.slice(0, 6)) {
        const li = node("li");
        li.append(node("span", "cut", cut(x.name, 18)), node("b", "", x.minutes ? `${x.minutes}'` : ""));
        s.append(li);
      }
      info.append(s);
    }
    if (e.prize) {
      const prize = node("div", "prize");
      prize.append(node("span", "", "In palio"), node("p", "", cut(e.prize, 120)));
      info.append(prize);
    }
    grid.append(pic, info);
    f.body.append(grid);
    return f.box;
  }

  function results(p) {
    const e = p.event;
    const w = when(e.race_start || e.start);
    const f = frame(["Risultati", e.type_label, w && w.short].filter(Boolean).join(" · "), e.title, p, e.type);
    if (e.fastest_lap) {
      const fl = node("div", "fastest");
      fl.append(node("span", "", "Giro più veloce"), node("b", "cut", cut(e.fastest_lap.short_name || e.fastest_lap.name, 24)), node("span", "time", e.fastest_lap.time || ""));
      f.head.append(fl);
    }
    const value = (r) => r.status || (r.points ? `${r.points} pt` : r.best_lap);
    const podium = node("div", "podium");
    for (const pos of [2, 1, 3]) {
      const r = e.results.find((x) => x.pos === pos);
      const step = node("div", `step p${pos}`);
      if (r) {
        if (faces(p)) step.append(avatar(r));
        step.append(node("p", "name cut", cut(r.short_name || r.name, 22)));
        if (r.team) step.append(node("p", "team cut", cut(r.team, 30)));
        step.append(node("p", "gap", pos === 1 ? value(r) || "" : r.gap || value(r) || ""));
      }
      step.append(node("div", "block", pos));
      podium.append(step);
    }
    f.body.append(podium);
    const rest = e.results.filter((r) => !(r.pos >= 1 && r.pos <= 3));
    if (rest.length) f.body.append(standingsRows(rest, (r) => [r.gap || r.best_lap, r.status || (r.points ? `${r.points} pt` : "")], faces(p), 3));
    f.box.classList.add("with-podium");
    return f.box;
  }

  function summary(p) {
    const s = p.season || {};
    const f = frame("Riepilogo", `${(p.site && p.site.name) || "Stagione"}${s.year ? ` ${s.year}` : ""}`, p);
    const nums = node("div", "numbers");
    const add = (value, label) => {
      if (value === null || value === undefined) return;
      const b = node("div", "num");
      b.append(node("b", "", value), node("span", "", label));
      nums.append(b);
    };
    add(s.events_done, "eventi conclusi");
    add(s.events_next, "eventi in programma");
    add(s.pilots, "piloti in classifica");
    add(p.competitions || null, "competizioni attive");
    f.body.append(nums);
    const now = (p.live && p.live[0]) || (p.next && p.next[0]);
    if (now) {
      const line = node("div", "now");
      const w = when(now.race_start || now.start);
      line.append(node("span", "", p.live && p.live.length ? "In corso" : "Prossimo"), tag(now.type, now.type_label),
        node("b", "cut", cut(now.title, 60)), node("span", "", w ? `${w.weekday} ${w.short} · ${w.time}` : ""));
      f.body.append(line);
    }
    return f.box;
  }

  const MAKERS = { prossimi: upcoming, classifica: competition, piloti: ranking, evento: preRace, risultati: results, riepilogo: summary };

  // One screen, ready to put on the page; null when there is nothing to show.
  function render(payload) {
    if (!payload || payload.missing || !MAKERS[payload.kind]) return null;
    const box = MAKERS[payload.kind](payload);
    box.dataset.kind = payload.kind;
    const wrap = node("div", "scr");
    wrap.append(box);
    return wrap;
  }

  // Screen keys from the direct addresses: /schermo/classifica?id=12 -> "classifica:12".
  function keyFromAddress(path, id) {
    const kind = path.split("/").filter(Boolean)[1];
    if (!kind) return null;
    if (kind === "prossimi" || kind === "riepilogo") return kind;
    if (kind === "piloti") return `piloti:${id || "dr"}`;
    if (kind === "risultati") return `risultati:${id || "ultimo"}`;
    return `${kind}:${id || "auto"}`;
  }

  // Countdown of the pre-show: the time is written by setCountdown, four times a second.
  function countdown(c) {
    const box = node("div", `cd at-${c.position}`);
    const logo = node("img", "cd-logo");
    logo.src = "/static/logo-mds.png";
    logo.alt = "";
    const count = node("p", "count");
    count.dataset.end = cut(c.end_text, 40);
    box.append(logo, node("p", "cd-title", cut(c.title, 60)), count);
    return box;
  }

  function setCountdown(count, ms) {
    const s = Math.ceil(ms / 1000);
    const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, sec = String(s % 60).padStart(2, "0");
    const text = s <= 0 ? count.dataset.end || "0:00" : h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
    if (count.textContent !== text) count.textContent = text;
    count.classList.toggle("over", s <= 0);
  }

  // Pop-up card: sponsor, next event (from the drivers' site), site features, channel.
  function popup(v) {
    const box = node("div", `pop at-${v.position}`);
    box.dataset.type = v.type;
    if (v.platform) box.dataset.platform = v.platform;
    const e = v.event;
    const picUrl = v.image_url || (e && (e.image_url || e.track_image_url));
    if (picUrl) box.append(picture(picUrl, v.image_url && v.type !== "evento" ? "pop-logo" : "pop-pic"));
    const body = node("div", "pop-body");
    let kicker = v.title;
    if (v.type === "canale") kicker = v.platform_label || "Canale";
    if (v.type === "evento") kicker = e && e.status === "in_corso" ? "In corso" : "Prossimo evento";
    if (v.type === "sponsor") kicker = v.title ? "Sponsor" : "";
    if (kicker) body.append(node("p", "pop-kicker", cut(kicker, 40)));
    if (v.type === "evento" && e) {
      const w = when(e.race_start || e.start);
      const line = node("div", "pop-line");
      line.append(tag(e.type, e.type_label), node("span", "", w ? `${w.weekday} ${w.short} · ${w.time}` : ""));
      body.append(node("p", "pop-title cut", cut(v.title || e.title, 50)), line,
        node("p", "pop-sub cut", cut([e.car, e.track].filter(Boolean).join(" · "), 70)));
    } else {
      const title = v.type === "portale" || v.type === "evento" ? "" : v.title || v.name;
      if (v.type === "sponsor" || v.type === "canale") body.append(node("p", "pop-title cut", cut(v.type === "canale" ? v.title || v.name : title, 50)));
    }
    if (v.text) body.append(node("p", "pop-text", cut(v.text, 160)));
    if (v.url) body.append(node("p", "pop-url cut", cut(v.url.replace(/^https?:\/\//, "").replace(/\/$/, ""), 60)));
    box.append(body);
    return box;
  }

  return { render, keyFromAddress, cut, countdown, setCountdown, popup };
})();
