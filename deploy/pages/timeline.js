"use strict";

const moments = document.querySelector(".moments");
const scenes = [...moments.querySelectorAll("article")];
const panels = scenes.flatMap(scene => [...scene.children]);
let scheduled = false;

function paintChronicle() {
  scheduled = false;
  const height = innerHeight;
  const bounds = moments.getBoundingClientRect();
  const progress = Math.max(0, Math.min(1, (height / 2 - bounds.top) / bounds.height));
  const index = scenes.findIndex(scene => scene.getBoundingClientRect().bottom > height / 2);
  const current = index < 0 ? scenes.length - 1 : index;

  // Measure the artwork and copy separately because they stack on phones.
  // offsetTop ignores the reveal transforms, so they cannot retrigger themselves.
  const positions = panels.map(panel => bounds.top + panel.parentElement.offsetTop + panel.offsetTop);
  moments.style.setProperty("--read", progress);
  moments.classList.add("ready");
  panels.forEach((panel, i) => {
    if (positions[i] > height + 32) panel.classList.remove("revealed");
    else if (positions[i] < height * .92) panel.classList.add("revealed");
  });
  scenes.forEach((scene, i) => {
    scene.classList.toggle("reached", i <= current);
    scene.classList.toggle("reading-now", i === current);
  });
}

function schedulePaint() {
  if (scheduled) return;
  scheduled = true;
  requestAnimationFrame(paintChronicle);
}

window.addEventListener("scroll", schedulePaint, { passive: true });
window.addEventListener("resize", schedulePaint);
document.fonts.ready.then(schedulePaint);
paintChronicle();
