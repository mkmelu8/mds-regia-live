"use strict";
// Shared by the graphics, the commentator's page and the panel.
const lapTime = (s) => {
  if (!s) return "–";
  const ms = Math.round(s * 1000);
  return `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")},${String(ms % 1000).padStart(3, "0")}`;
};
const clock = (s) => {
  const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, sec = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
};
const lapsText = (n) => (n === 1 ? "1 giro" : `${n} giri`);
const secondsText = (s) => s.toFixed(s < 100 ? 1 : 0).replace(".", ",");
function gapText(car, race) {
  if (car.out) return car.out;
  if (race.session !== "race") return lapTime(car.best);
  if (car.pit) return "BOX";
  if (car.position === 1) return "Leader";
  return `+${car.gap_laps > 0 ? lapsText(car.gap_laps) : secondsText(car.gap)}`;
}
const intervalText = (car) => (car.interval_laps > 0 ? lapsText(car.interval_laps) : `${secondsText(car.interval)} s`);
function remaining(race) {
  const done = Math.max(0, ...race.cars.map((c) => c.laps));
  if (race.session === "race" && race.laps_total) return `Giro ${Math.min(done + 1, race.laps_total)} di ${race.laps_total}`;
  return race.time_left === null ? "" : clock(race.time_left);
}
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
