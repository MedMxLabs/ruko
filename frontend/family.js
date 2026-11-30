"use strict";
const $ = (id) => document.getElementById(id);
const API = (localStorage.getItem("ruko.api") ?? window.RUKO_DEFAULT_API ?? "").replace(/\/+$/, "");
const tx = (k, vars) => (window.RukoI18n ? RukoI18n.t(k, vars) : k);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const pct = (x) => (x == null ? "–" : Math.round(x * 100) + "%");
const when = (ts) => new Date(ts * 1000).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", day: "2-digit", month: "short" });
const inr = (n) => "₹" + Number(n || 0).toLocaleString("en-IN");
const icon = (id) => `<svg class="ico" aria-hidden="true"><use href="icons.svg#${id}"/></svg>`;
const headers = () => ({ "Content-Type": "application/json", "X-Ruko-UI-Lang": window.RukoI18n ? RukoI18n.lang() : "hi" });
let seenTickets = new Set(), seenAlerts = null, lastKey = "";

function toast(msg) { const el = $("toast"); el.textContent = msg; el.classList.add("on"); setTimeout(() => el.classList.remove("on"), 3000); }
async function verify(id, verdict) {
  const r = await fetch(API + "/api/verify", { method: "POST", headers: headers(), body: JSON.stringify({ payment_id: id, verdict }) });
  if (!r.ok) toast((await r.json()).detail || "Could not update");
  else toast(verdict === "me" ? tx("family.toastMe") : tx("family.toastNot"));
  load(true);
}
document.addEventListener("click", (e) => { const b = e.target.closest("[data-verify]"); if (b) verify(b.dataset.id, b.dataset.verify); });

async function load(force) {
  let d; try { d = await (await fetch(API + "/api/dashboard", { headers: { "X-Ruko-UI-Lang": window.RukoI18n ? RukoI18n.lang() : "hi" } })).json(); } catch (e) { return; }
  const key = JSON.stringify([d.stats, d.open_payments.map((p) => p.id + p.state), d.alerts.length, d.checks.length, window.RukoI18n ? RukoI18n.lang() : "hi"]);
  if (key === lastKey && !force) return; lastKey = key;
  const s = d.stats;
  $("stats").innerHTML = `<div><b class="num">${s.checks}</b><span>${tx("family.statChecks")}</span></div><div class="hot"><b class="num">${s.held_or_verifying}</b><span>${tx("family.statHeld")}</span></div><div class="good"><b class="num">${s.cancelled}</b><span>${tx("family.statStopped")}</span></div><div><b class="num">${inr(s.money_saved)}</b><span>${tx("family.statSaved")}</span></div>`;
  const checksById = Object.fromEntries(d.checks.map((c) => [c.id, c]));
  const elder = d.profile && d.profile.contact_name ? tx("family.elder") : tx("family.elderGeneric");
  $("openCount").textContent = d.open_payments.length ? tx("family.waiting", { n: d.open_payments.length }) : "";
  $("open").innerHTML = d.open_payments.length ? d.open_payments.map((p) => {
    const c = checksById[p.check_id] || {}; const fresh = !seenTickets.has(p.id); seenTickets.add(p.id);
    return `<article class="ticket${fresh ? " enter" : ""}" aria-label="${esc(tx("family.ticketAria", { amount: inr(p.amount) }))}">
      <div><div class="amt num">${inr(p.amount)}</div><div class="to">${tx("family.to", { upi: esc(p.upi_id || p.payee), risk: c.risk ?? "–", level: esc((c.level || "").toUpperCase()) })} · <span class="pill ${esc(p.state)}">${esc(p.state)}</span></div>
        <blockquote>“${esc(c.transcript || "")}”</blockquote><p class="why">${esc((c.reasons || []).join(" · "))}</p></div>
      <div><p class="ask">${tx("family.ask", { elder: esc(elder) })}</p>
        <div class="acts"><button class="me" data-verify="me" data-id="${esc(p.id)}">${icon("tick")}<span>${tx("family.me")}<small>${tx("family.meSub", { elder: esc(elder) })}</small></span></button>
        <button class="notme" data-verify="not_me" data-id="${esc(p.id)}">${icon("cross")}<span>${tx("family.notme")}<small>${tx("family.notmeSub")}</small></span></button></div></div>
    </article>`;
  }).join("") : `<div class="empty">${tx("family.empty")}</div>`;
  const firstLoad = seenAlerts === null; seenAlerts = seenAlerts || new Set();
  $("alerts").innerHTML = d.alerts.slice(0, 12).map((a) => {
    const id = a.id ?? a.created_at + a.kind; const fresh = !firstLoad && !seenAlerts.has(id); seenAlerts.add(id);
    return `<li class="${a.kind === "callback" ? "callback" : ""}${fresh ? " fresh" : ""}"><div class="when">${when(a.created_at)} IST · ${esc(a.status)}</div>
      <div class="what">${a.kind === "callback" ? tx("family.call") : tx("family.alert")} ${tx("family.toName", { name: esc(a.to_name) })} <span class="num">${esc(a.to_phone)}</span></div><div class="msg">${esc(a.message)}</div></li>`;
  }).join("") || `<li><div class="msg">${tx("family.noAlerts")}</div></li>`;
  $("checks").innerHTML = d.checks.map((c) => {
    const p = c.payment; const lvl = (c.level || "").toLowerCase();
    const act = p && !["released", "cancelled"].includes(p.state) ? `<button data-verify="me" data-id="${esc(p.id)}">${tx("family.approve")}</button><button data-verify="not_me" data-id="${esc(p.id)}">${tx("family.block")}</button>` : "";
    return `<tr><td class="num">${when(c.created_at)}<br><span class="sub">${esc(c.source)}</span></td><td class="tr">${esc(c.transcript || tx("family.unclear"))}<br><span class="sub">${esc((c.languages || [c.language]).filter(Boolean).join(" + "))}</span></td>
      <td class="num">${pct(c.clone)}</td><td class="num">${pct(c.scam)}</td><td class="num"><b>${c.risk ?? "–"}</b><br><span class="lvl ${lvl}">${esc(c.level || c.status)}</span></td>
      <td class="num">${c.amount ? inr(c.amount) : "–"}<br><span class="sub">${esc(c.upi_id || "")}</span></td><td>${p ? `<span class="pill ${esc(p.state)}">${esc(p.state)}</span>` : "–"}</td><td>${act}</td></tr>`;
  }).join("") || `<tr><td colspan="8" class="sub">${tx("family.none")}</td></tr>`;
}
load(); setInterval(load, 2000);
window.addEventListener("ruko:lang", () => load(true));
