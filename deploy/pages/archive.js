"use strict";
const archive = document.querySelector(".collection");
const search = archive.querySelector("input");
const statusLine = archive.querySelector("[role=status]");
const panels = [...archive.querySelectorAll("section")];
const tabs = archive.querySelectorAll("nav a[data-section]");
const filters = archive.querySelector(".filters");

function displayCollection() {
  const hash = location.hash.startsWith("#units-") ? "#units" : location.hash;
  const active = panels.find(panel => "#" + panel.id === hash) || panels[0];
  const language = filters.querySelector("select");
  if (language) language.hidden = active.id !== "units";
  const query = search.value.trim().toLowerCase();
  let total = 0;
  filters.hidden = Boolean(query);
  archive.classList.toggle("searching", Boolean(query));
  for (const link of tabs) {
    const category = filters.contains(link);
    const sameSection = link.dataset.section === active.dataset.section;
    link.hidden = category && !sameSection;
    if (!query && (category ? link.hash === "#" + active.id : sameSection)) {
      link.setAttribute("aria-current", "true");
    } else {
      link.removeAttribute("aria-current");
    }
  }
  for (const panel of panels) {
    let matches = 0;
    for (const card of panel.querySelectorAll("li")) {
      const text = (card.dataset.english || "") + " " + card.textContent;
      card.hidden = !text.toLowerCase().includes(query);
      if (!card.hidden) matches++;
    }
    panel.hidden = query ? !matches : panel !== active;
    total += matches;
  }
  statusLine.hidden = !query;
  statusLine.textContent = total ? total + (total === 1 ? " result" : " results") :
    "No matches. Try a unit, artist or publication.";
}

search.hidden = false;
search.addEventListener("input", displayCollection);
function navigate() {
  search.value = "";
  displayCollection();
}
for (const link of tabs) {
  link.addEventListener("click", event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (location.hash !== link.hash) history.pushState(null, "", link.hash);
    navigate();
  });
}
window.addEventListener("popstate", navigate);
displayCollection();
