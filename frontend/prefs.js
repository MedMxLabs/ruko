/* Language + theme toggles. Boot script in <head> has already set data-theme / data-lang (no flash).
   This file wires the buttons, applies i18n, and persists changes. */
"use strict";
(function () {
  const root = document.documentElement;
  function lang() { return root.getAttribute("data-lang") === "en" ? "en" : "hi"; }
  function theme() { return root.getAttribute("data-theme") === "dark" ? "dark" : "light"; }
  function themeColor() {
    const m = document.querySelector('meta[name="theme-color"]');
    if (m) m.setAttribute("content", theme() === "dark" ? "#0B0B0D" : "#F7F7F8");
  }
  function langAria() {
    const t = window.RukoI18n && RukoI18n.t;
    if (!t) return lang() === "en" ? "EN ⇄ हिं. Switch language. Currently English. Press for Hindi." : "EN ⇄ हिं. भाषा बदलें। अभी हिन्दी। अंग्रेज़ी के लिए दबाएँ।";
    return lang() === "en" ? t("tog.lang.ariaEn") : t("tog.lang.aria");
  }
  function themeAria() {
    const t = window.RukoI18n && RukoI18n.t;
    if (!t) return theme() === "dark" ? "Switch theme. Currently dark. Press for light." : "Switch theme. Currently light. Press for dark.";
    return theme() === "dark" ? t("tog.theme.ariaDark") : t("tog.theme.aria");
  }
  function syncToggles() {
    document.querySelectorAll(".tog-lang").forEach((b) => {
      b.setAttribute("aria-pressed", lang() === "en" ? "true" : "false");
      b.setAttribute("aria-label", langAria());
    });
    document.querySelectorAll(".tog-theme").forEach((b) => {
      b.setAttribute("aria-pressed", theme() === "dark" ? "true" : "false");
      b.setAttribute("aria-label", themeAria());
    });
  }
  function applyLang(next, persist) {
    const l = next === "en" ? "en" : "hi";
    root.lang = l;
    root.setAttribute("data-lang", l);
    if (persist !== false) try { localStorage.setItem("ruko.uiLang", l); } catch (e) {}
    if (window.RukoI18n) RukoI18n.apply();
    root.classList.add("i18n-ready");
    syncToggles();
    window.dispatchEvent(new CustomEvent("ruko:lang", { detail: l }));
  }
  function applyTheme(next, persist) {
    const t = next === "dark" ? "dark" : "light";
    root.setAttribute("data-theme", t);
    root.style.colorScheme = t;
    if (persist !== false) try { localStorage.setItem("ruko.theme", t); } catch (e) {}
    themeColor();
    syncToggles();
    window.dispatchEvent(new CustomEvent("ruko:theme", { detail: t }));
  }
  function bind() {
    document.querySelectorAll(".tog-lang").forEach((b) => {
      if (b.dataset.bound) return;
      b.dataset.bound = "1";
      b.addEventListener("click", () => applyLang(lang() === "hi" ? "en" : "hi"));
    });
    document.querySelectorAll(".tog-theme").forEach((b) => {
      if (b.dataset.bound) return;
      b.dataset.bound = "1";
      b.addEventListener("click", () => applyTheme(theme() === "light" ? "dark" : "light"));
    });
  }
  function init() {
    if (window.RukoI18n) RukoI18n.apply();
    root.classList.add("i18n-ready");
    syncToggles();
    bind();
    requestAnimationFrame(() => requestAnimationFrame(() => root.classList.add("theme-ready")));
  }
  window.RukoPrefs = { lang, theme, applyLang, applyTheme, syncToggles, bind };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
