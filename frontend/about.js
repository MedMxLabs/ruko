"use strict";
// Voice-note bars: a fixed, speech-like envelope (not random), so the page looks the same every load.
const bars = document.getElementById("bars");
if (bars) for (let i = 0; i < 34; i++) { const v = 0.25 + 0.75 * Math.abs(Math.sin(i * 0.9) * Math.sin(i * 0.23 + 1)); const b = document.createElement("i"); b.style.height = Math.round(v * 100) + "%"; bars.appendChild(b); }
const els = document.querySelectorAll(".reveal");
if ("IntersectionObserver" in window) {
  const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } }), { rootMargin: "0px 0px -10% 0px" });
  els.forEach((el) => io.observe(el));
} else els.forEach((el) => el.classList.add("in"));
