"use strict";
const catalog = document.querySelector(".lore");
const cards = [...catalog.querySelectorAll("article")];
const reader = catalog.querySelector("dialog");
const search = catalog.querySelector("input");
const count = catalog.querySelector("[role=status]");
const fold = text => text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const index = cards.map(card => fold(card.dataset.english + " " + card.textContent));
const prev = reader.querySelector("[rel=prev]");
const next = reader.querySelector("[rel=next]");

function filter() {
  const term = fold(search.value.trim());
  cards.forEach((card, i) => card.hidden = !index[i].includes(term));
  const total = cards.filter(card => !card.hidden).length;
  count.textContent = total ? total + " / " + cards.length : count.dataset.empty;
}

function showUnit() {
  const card = cards.find(item => item.dataset.unit === location.hash.slice(1));
  if (!card) {
    reader.close();
    return;
  }
  if (card.hidden) {
    search.value = "";
    filter();
  }
  const visible = cards.filter(item => !item.hidden);
  const i = visible.indexOf(card);
  reader.querySelector("img").src = card.querySelector("img").src;
  reader.querySelector("h2").textContent = card.querySelector("h2").textContent;
  reader.querySelector(".prose").replaceChildren(card.querySelector(".story-text").cloneNode(true));
  reader.querySelector(".steps span").textContent = (i + 1) + " / " + visible.length;
  prev.href = "#" + visible[(i + visible.length - 1) % visible.length].dataset.unit;
  next.href = "#" + visible[(i + 1) % visible.length].dataset.unit;
  prev.hidden = next.hidden = visible.length === 1;
  if (!reader.open) reader.showModal();
  reader.querySelector(".reading").scrollTop = 0;
}

for (const select of catalog.querySelectorAll("select")) {
  select.value = select.querySelector("[selected]").value;
  select.onchange = () => location.assign(select.value + location.hash);
}
function closeUnit() {
  history.replaceState(null, "", location.pathname + location.search);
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
search.addEventListener("input", filter);
window.addEventListener("hashchange", showUnit);
catalog.querySelector(".controls").hidden = false;
catalog.classList.add("enhanced");
filter();
showUnit();
