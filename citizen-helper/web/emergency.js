"use strict";
// Nearest hospitals. The sums happen here, and the location is never sent anywhere.
function distance(a, b) {
  const rad = Math.PI / 180, dLat = (b[0] - a[0]) * rad, dLon = (b[1] - a[1]) * rad;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[0] * rad) * Math.cos(b[0] * rad) * Math.sin(dLon / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(h));
}
const place = item => [Number(item.dataset.lat), Number(item.dataset.lon)];
const mapped = item => item.dataset.lat !== "";  // some hospitals have a phone number but no known position
const SHOWN = 10;
let map, here;
function sortFrom(position) {
  here = position;
  let nearest = Infinity, unplaced = false;
  for (const list of [$("general"), $("special")]) {
    const items = [...list.children].map(item => [mapped(item) ? distance(position, place(item)) : Infinity, item])
      .sort((a, b) => a[0] - b[0]);
    const region = $("area").value || (items.length ? items[0][1].dataset.areas.split(" ")[0] : "");
    // The nearest hospital may be across a provincial border, so the area picker does not count here.
    items.forEach(([km, item], rank) => {
      // One without a position may be closer than all the others, so it is listed if it is in this region.
      const possible = km === Infinity && item.dataset.areas.split(" ").includes(region);
      item.classList.toggle("elsewhere", !possible && (km === Infinity || rank >= SHOWN));
      unplaced ||= possible;
      item.querySelector(".km").textContent = km === Infinity ? "" : km.toFixed(1) + " km";
    });
    list.append(...items.map(pair => pair[1]));
    if (list.id === "general" && items.length) nearest = items[0][0];
  }
  $("where").replaceChildren(...message(nearest > 60 ? "far" : "sorted"), ...(unplaced ? [" ", ...message("unplaced")] : []));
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
  const items = [...document.querySelectorAll(".hospitals li")].filter(mapped);
  for (const item of items) L.marker(place(item)).addTo(map).bindPopup(() => {
    const box = document.createElement("div");
    box.append(item.querySelector("b").cloneNode(true), item.querySelector(".actions").cloneNode(true));
    return box;
  });
  const near = items.filter(item => !item.classList.contains("elsewhere"));
  map.fitBounds((near.length ? near : items).map(place), { padding: [30, 30], maxZoom: 13 });
  if (here) drawHere();
};
