"use strict";
// Everything important is already in the page. This file only adds comfort:
// language choice, nearest hospital, map, old-data warnings and offline use.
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
document.querySelector(".lang").hidden = document.querySelector(".tools").hidden = false;
for (const button of document.querySelectorAll("[data-set]"))
  button.onclick = () => setLanguage(button.dataset.set);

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

// Nearest hospitals. The sums happen here, and the location is never sent anywhere.
function distance(a, b) {
  const rad = Math.PI / 180, dLat = (b[0] - a[0]) * rad, dLon = (b[1] - a[1]) * rad;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[0] * rad) * Math.cos(b[0] * rad) * Math.sin(dLon / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(h));
}
const place = item => [Number(item.dataset.lat), Number(item.dataset.lon)];
let map, here;
function sortFrom(position) {
  here = position;
  let nearest = Infinity;
  for (const list of [$("general"), $("special")]) {
    const items = [...list.children].map(item => [distance(position, place(item)), item]).sort((a, b) => a[0] - b[0]);
    for (const [km, item] of items) item.querySelector(".km").textContent = km.toFixed(1) + " km";
    list.append(...items.map(pair => pair[1]));
    if (list.id === "general" && items.length) nearest = items[0][0];
  }
  $("where").replaceChildren(...message(nearest > 60 ? "far" : "sorted"));
  if (map) drawHere();
}
$("locate").onclick = () => {
  if (!navigator.geolocation) return $("where").replaceChildren(...message("no-location"));
  $("where").replaceChildren(...message("finding"));
  navigator.geolocation.getCurrentPosition(
    found => sortFrom([found.coords.latitude, found.coords.longitude]),
    () => $("where").replaceChildren(...message("no-location")),
    { enableHighAccuracy: true, timeout: 15000, maximumAge: 120000 });
};

function drawHere() {
  if (map.here) map.here.remove();
  map.here = L.circleMarker(here, { radius: 9, color: "#fff", weight: 3, fillColor: "#1b5cab", fillOpacity: 1 }).addTo(map);
  map.setView(here, 13);
}
$("show-map").onclick = () => {
  if (map) { $("map").hidden = !$("map").hidden; map.invalidateSize(); return; }
  if (!window.L || !navigator.onLine) return $("where").replaceChildren(...message("no-map"));
  $("map").hidden = false;
  map = L.map("map");
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' }).addTo(map);
  const items = [...document.querySelectorAll(".hospitals li")];
  for (const item of items) L.marker(place(item)).addTo(map).bindPopup(() => {
    const box = document.createElement("div");
    box.append(item.querySelector("b").cloneNode(true), item.querySelector(".actions").cloneNode(true));
    return box;
  });
  map.fitBounds(items.map(place), { padding: [30, 30] });
  if (here) drawHere();
};

// Offline copy, and a notice when newer numbers have arrived.
if ("serviceWorker" in navigator) {
  const hadCopy = !!navigator.serviceWorker.controller;
  navigator.serviceWorker.addEventListener("controllerchange", () => { if (hadCopy) $("update").hidden = false; });
  navigator.serviceWorker.register("sw.js").catch(() => {});
}
$("refresh").onclick = () => location.reload();
