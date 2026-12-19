"use strict";
// The transitions chosen in /impostazioni, for the OBS pages: { style, s } from the regia.
// play(node, { style, s }, "in" | "out") returns a promise that ends with the animation.
const Transizioni = (() => {
  const FRAMES = {
    dissolvenza: [{ opacity: 0 }, { opacity: 1 }],
    tendina: [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0 0 0)" }],
    scorrimento: [{ opacity: 0, transform: "translateX(-8vw)" }, { opacity: 1, transform: "none" }],
    alto: [{ opacity: 0, transform: "translateY(-120%)" }, { opacity: 1, transform: "none" }],
    basso: [{ opacity: 0, transform: "translateY(120%)" }, { opacity: 1, transform: "none" }],
  };

  function play(node, spec, direction) {
    const style = spec && spec.style;
    const ms = Math.round(((spec && spec.s) || 0) * 1000);
    if (node && node.getAnimations) for (const old of node.getAnimations()) old.cancel();
    if (!node || !FRAMES[style] || ms <= 0 || !node.animate) {
      node.style.visibility = direction === "out" ? "hidden" : "";
      return Promise.resolve();
    }
    node.style.visibility = "";
    const frames = direction === "out" ? [...FRAMES[style]].reverse() : FRAMES[style];
    const animation = node.animate(frames, { duration: ms, easing: "cubic-bezier(.2,.7,.2,1)", fill: "both" });
    // A page that draws no frames (hidden source, busy PC) would stay mid-way: jump to the end.
    setTimeout(() => animation.playState === "running" && animation.finish(), ms + 400);
    return animation.finished.catch(() => {});
  }

  return { play };
})();
