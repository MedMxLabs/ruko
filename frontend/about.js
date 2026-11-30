"use strict";
// Voice-note bars: fixed speech-like envelope, then a soft live pulse.
const bars = document.getElementById("bars");
if (bars) {
  for (let i = 0; i < 34; i++) {
    const v = 0.25 + 0.75 * Math.abs(Math.sin(i * 0.9) * Math.sin(i * 0.23 + 1));
    const b = document.createElement("i");
    b.style.setProperty("--h", Math.round(v * 100) + "%");
    b.style.animationDelay = (i * 0.045) + "s";
    bars.appendChild(b);
  }
  bars.classList.add("live");
}

const intercept = document.getElementById("intercept");
if (intercept && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
  intercept.classList.add("in");
}

const els = document.querySelectorAll(".reveal");
if ("IntersectionObserver" in window) {
  const io = new IntersectionObserver((es) => es.forEach((e) => {
    if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
  }), { rootMargin: "0px 0px -10% 0px" });
  els.forEach((el) => io.observe(el));
} else els.forEach((el) => el.classList.add("in"));
