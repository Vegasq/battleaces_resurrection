"use strict";
const viewer = document.querySelector("dialog");
if (viewer && typeof viewer.showModal === "function") {
  let shots;
  const image = document.getElementById("full");
  const previous = document.getElementById("prev");
  const next = document.getElementById("next");
  let current = 0;
  function show(index) {
    current = (index + shots.length) % shots.length;
    const shot = shots[current];
    const title = shot.parentElement.querySelector("h1,h2,h3").textContent;
    document.getElementById("shot-title").textContent =
      (current + 1) + " / " + shots.length + "   " + title;
    document.getElementById("original").href = image.src = shot.href;
    document.getElementById("shot-credit").textContent = shot.dataset.credit;
    image.alt = shot.querySelector("img").alt || title;
  }
  document.querySelectorAll("[data-shot]").forEach(shot => {
    shot.addEventListener("click", event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      const group = shot.closest("[data-gallery]");
      shots = Array.from(group.querySelectorAll("[data-shot]")).filter(a => !a.closest("[hidden]"));
      previous.hidden = next.hidden = shots.length < 2;
      show(shots.indexOf(shot));
      viewer.showModal();
    });
  });
  previous.onclick = () => show(current - 1);
  next.onclick = () => show(current + 1);
  document.getElementById("close").onclick = () => viewer.close();
  viewer.addEventListener("keydown", event => {
    if (event.key === "ArrowRight") show(current + 1);
    if (event.key === "ArrowLeft") show(current - 1);
  });
  viewer.addEventListener("click", event => {
    if (event.target === viewer) viewer.close();
  });
}
