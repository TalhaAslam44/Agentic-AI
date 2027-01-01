"use strict";
// Everything important is already in the page. This file only adds comfort:
// language choice, old-data warnings and offline use. The emergency page adds emergency.js.
const $ = id => document.getElementById(id);
const root = document.documentElement;

function read(key) { try { return localStorage.getItem(key); } catch { return null; } }
function setLanguage(lang) {
  root.dataset.lang = root.lang = lang;
  root.dir = lang === "ur" ? "rtl" : "ltr";
  for (const button of document.querySelectorAll("[data-set]"))
    button.setAttribute("aria-pressed", button.dataset.set === lang);
  try { localStorage.setItem("lang", lang); } catch { /* private mode */ }
}
// Copies a ready-made message in both languages, replacing {x} with a value.
function message(name, x = "") {
  return [...document.querySelectorAll(`#messages [data-message="${name}"] .t`)].map(node => {
    const copy = node.cloneNode(true);
    copy.textContent = copy.textContent.replace("{x}", x);
    return copy;
  });
}

setLanguage(["en", "ur"].includes(read("lang")) ? read("lang") : navigator.language.startsWith("ur") ? "ur" : "en");
for (const node of document.querySelectorAll(".lang, .tools, .area")) node.hidden = false;
for (const button of document.querySelectorAll("[data-set]"))
  button.onclick = () => setLanguage(button.dataset.set);

// Show only what applies where the person is. Without a choice, or without this script, everything is shown.
function setArea(area) {
  $("area").value = area;
  for (const node of document.querySelectorAll("[data-areas]"))
    node.classList.toggle("elsewhere", area !== "" && !node.dataset.areas.split(" ").includes(area));
  try { localStorage.setItem("area", area); } catch { /* private mode */ }
  document.dispatchEvent(new Event("area"));
}
$("area").onchange = () => setArea($("area").value);
setArea([...$("area").options].some(option => option.value === read("area")) ? read("area") : "");

// Warn when an entry has not been checked for a long time.
for (const node of document.querySelectorAll("[data-checked]")) {
  const days = (Date.now() - new Date(node.dataset.checked + "T00:00")) / 86400000;
  if (days > Number(node.dataset.stale)) {
    const mark = document.createElement("span");
    mark.className = "stale";
    mark.append(" ", ...message("stale"));
    node.append(mark);
  }
}

// Offline copy, and a notice when newer numbers have arrived.
if ("serviceWorker" in navigator) {
  const hadCopy = !!navigator.serviceWorker.controller;
  navigator.serviceWorker.addEventListener("controllerchange", () => { if (hadCopy) $("update").hidden = false; });
  navigator.serviceWorker.register("sw.js").catch(() => {});
}
$("refresh").onclick = () => location.reload();

// Only in the version for this computer: say so when the program behind the page is not running.
async function checkProgram() {
  let running = false;
  try {
    await fetch("/api/status", { cache: "no-store", signal: AbortSignal.timeout(4000) });
    running = true;  // any reply will do, even "not found" from a program started before an update
  } catch { /* no reply: not running */ }
  const wasOff = !$("program").hidden;
  $("program").hidden = running;
  // It has just been started, so look for a newer version of the page too.
  if (wasOff && running && "serviceWorker" in navigator)
    navigator.serviceWorker.getRegistration().then(saved => saved && saved.update()).catch(() => {});
}
if ($("program")) {
  checkProgram();
  addEventListener("focus", checkProgram);
  setInterval(() => { if (!$("program").hidden && !document.hidden) checkProgram(); }, 5000);
}
