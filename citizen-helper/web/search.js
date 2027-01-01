"use strict";
// Filters the list as you type. Works in English, Urdu and Roman Urdu, and sends nothing anywhere.
const plain = text => text.toLowerCase().normalize("NFKD").replace(/[\u0300-\u036f\u064b-\u0652]/g, "")
  .replace(/\u064a/g, "\u06cc").replace(/\u0643/g, "\u06a9").replace(/[-_.,،؟?!()]/g, " ");
const entries = [...document.querySelectorAll("[data-words]")].map(node =>
  [node, plain(node.dataset.words + " " + node.textContent)]);
const filter = () => {
  const words = plain($("search").value).split(/\s+/).filter(Boolean);
  let found = 0;
  for (const [node, text] of entries) {
    node.hidden = !words.every(word => text.includes(word));
    if (!node.hidden && !node.classList.contains("elsewhere")) found++;
  }
  $("none").hidden = found > 0;
};
$("search").oninput = filter;
document.addEventListener("area", filter);
