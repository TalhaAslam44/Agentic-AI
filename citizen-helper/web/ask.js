"use strict";
// Shows one answer at a time. Text from the AI is added as text, never as HTML, and phone
// numbers come only from the cards already in the page.
const parts = $("parts"), answer = $("answer");
const copy = node => { const c = node.cloneNode(true); c.removeAttribute("id"); return c; };
const note = (name, className = "soft") => {
  const p = copy(parts.querySelector(`[data-note="${name}"]`));
  p.className = className;
  return p;
};
function block(tag, className, ...children) {
  const node = document.createElement(tag);
  node.className = className;
  node.append(...children);
  return node;
}
const heading = name => block("h2", "", ...note(name).childNodes);

function showUrgent(kind, question) {
  const box = copy(parts.querySelector(`[data-urgent="${kind}"]`));
  box.classList.add("both");  // shown in both languages at once
  if (kind !== "danger" && kind !== "fire") box.append(copy($("nearest")));
  const again = copy($("anyway").parentElement);
  again.querySelector("button").onclick = () => send(question, true);
  answer.replaceChildren(box, again);
}

function showSources(sources) {
  const list = block("ul", "list");
  for (const source of sources) {
    const item = block("li", "office", block("b", "", source.title));
    const links = block("div", "actions");
    // Our own page first, then one link to each official website.
    if (!source.link.startsWith("https://")) {
      const link = Object.assign(document.createElement("a"), { href: source.link });
      link.append(...note("open").childNodes);
      links.append(link);
    }
    const sites = new Map(source.official.map(url => [new URL(url).hostname.replace("www.", ""), url]).reverse());
    for (const [site, url] of [...sites].reverse())
      links.append(Object.assign(document.createElement("a"), { href: url, textContent: site, target: "_blank", rel: "noopener" }));
    item.append(links);
    list.append(item);
  }
  return [heading("sources"), list];
}

let waiting = "";  // a question whose answer depends on the area, asked again once the person picks one
document.addEventListener("area", () => { if (waiting && $("area").value) send(waiting); });

function show(result, question) {
  if (result.kind === "urgent") return showUrgent(result.urgent, question);
  const out = [];
  if (result.warn) out.push(note("warn", "note"));
  if (result.kind === "answer") {
    const text = block("div", "box reply", result.answer);
    text.dir = result.language === "ur" ? "rtl" : "ltr";
    text.lang = result.language === "en" ? "en" : "ur" + (result.language === "roman" ? "-Latn" : "");
    out.push(text, note("ai"));
  } else {
    out.push(note(result.kind, "box"));
  }
  if (result.removed) out.push(note("removed"));
  if (result.pick_area) out.push(note("area", "note"));
  // Kept after the area is picked, so that changing it again also changes the answer.
  waiting = result.pick_area || waiting === question ? question : "";
  const cards = [...(result.helplines || []).map(id => parts.querySelector(`[data-helpline="${id}"]`)),
    ...(result.offices || (result.kind === "none" ? ["citizen-portal"] : [])).map(id => parts.querySelector(`li[id="${id}"]`))].filter(Boolean);
  if (cards.length) out.push(heading("contact"), block("ul", "list", ...cards.map(card => {
    const c = copy(card); c.classList.add("office"); return c; })));
  if (result.sources) out.push(...showSources(result.sources));
  answer.replaceChildren(...out);
}

let busy = false;
async function send(question, skipUrgent = false) {
  if (busy) return;
  busy = $("send").disabled = true;
  answer.replaceChildren(note("thinking"));
  try {
    const response = await fetch("/api/ask", { method: "POST",
      headers: { "Content-Type": "application/json", "X-Citizen-Helper": "1" },
      body: JSON.stringify({ question, skip_urgent: skipUrgent, area: $("area").value }) });
    const result = await response.json();
    if (response.ok) show(result, question);
    else answer.replaceChildren(block("p", "box", result.error || "Please write a question of 2 to 500 letters."));
  } catch {
    answer.replaceChildren(note("offline", "box"));
  }
  busy = $("send").disabled = false;
}
$("ask").onsubmit = event => { event.preventDefault(); send($("question").value.trim()); };
$("question").onkeydown = event => {
  if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); $("ask").requestSubmit(); }
};
for (const button of document.querySelectorAll(".example"))
  button.onclick = () => { $("question").value = button.textContent; send(button.textContent); };
