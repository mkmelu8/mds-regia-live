"use strict";
// Asks the regia twice a second whether the curtain is down, and what it says.
const $ = (id) => document.getElementById(id);

async function look() {
  let curtain = null;
  try {
    const reply = await fetch("/api/state", { cache: "no-store" });
    if (reply.ok) curtain = (await reply.json()).curtain;
  } catch {
    // the regia is closed: the game stays visible
  }
  if (curtain) {
    $("kicker").textContent = curtain.kicker || "";
    $("title").textContent = curtain.title || "";
    $("sub").textContent = curtain.sub || "";
  }
  $("curtain").classList.toggle("down", Boolean(curtain));
}

look();
setInterval(look, 500);
