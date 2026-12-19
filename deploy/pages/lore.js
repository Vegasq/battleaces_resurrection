"use strict";
const cards = [...document.querySelectorAll("#units li")];
const reader = document.querySelector(".lore dialog");
const prev = reader.querySelector("[rel=prev]");
const next = reader.querySelector("[rel=next]");

function showUnit() {
  const card = cards.find(item => "#units-" + item.dataset.unit === location.hash);
  if (!card) {
    reader.close();
    return;
  }
  if (card.hidden) {
    search.value = "";
    displayCollection();
  }
  const visible = cards.filter(item => !item.hidden);
  const i = visible.indexOf(card);
  reader.querySelector("img").src = card.querySelector("img").src;
  reader.querySelector("h2").textContent = card.querySelector("h3").textContent;
  reader.querySelector(".prose").replaceChildren(...Array.from(card.querySelectorAll("p"), p => p.cloneNode(true)));
  reader.querySelector(".steps span").textContent = (i + 1) + " / " + visible.length;
  prev.href = "#units-" + visible[(i + visible.length - 1) % visible.length].dataset.unit;
  next.href = "#units-" + visible[(i + 1) % visible.length].dataset.unit;
  prev.hidden = next.hidden = visible.length === 1;
  if (!reader.open) reader.showModal();
  reader.querySelector(".reading").scrollTop = 0;
}

for (const select of document.querySelectorAll("select.language")) {
  select.value = select.querySelector("[selected]").value;
  select.onchange = () => location.assign(select.value + (location.hash.startsWith("#units") ? location.hash : "#units"));
}
function closeUnit() {
  history.replaceState(null, "", "#units");
  reader.close();
}
reader.querySelector(".close").onclick = closeUnit;
reader.oncancel = closeUnit;
reader.onclick = event => {
  if (event.target === reader) closeUnit();
};
reader.onkeydown = event => {
  if (event.target.tagName === "SELECT" || next.hidden) return;
  if (event.key === "ArrowLeft") prev.click();
  if (event.key === "ArrowRight") next.click();
};
for (const link of [prev, next]) {
  link.onclick = event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    history.replaceState(null, "", link.hash);
    showUnit();
  };
}
for (const card of cards) {
  card.querySelector("a").onclick = event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    history.pushState(null, "", event.currentTarget.hash);
    showUnit();
  };
}
window.addEventListener("popstate", showUnit);
showUnit();
