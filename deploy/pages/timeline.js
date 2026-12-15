"use strict";
const journey = document.querySelector(".journey");
const stage = journey.querySelector(".stage");
const scenes = [...stage.querySelectorAll("article")];
const rail = stage.querySelector(".track");
const stops = [...rail.children];
const transport = stage.querySelector(".transport");
const mode = document.querySelector("#mode");
const previous = document.querySelector("#earlier");
const next = document.querySelector("#later");
const counter = transport.querySelector("strong");
const hint = transport.querySelector("span");
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
const last = scenes.length - 1;
let list = false;
let current = 0;
let distance = 0;
let scheduled = false;
rail.style.setProperty("--inset", 50 / scenes.length + "%");

function jump(index) {
  const top = index * distance;
  window.scrollTo({ top, behavior: "smooth" });
}
stops.forEach((stop, i) => stop.onclick = () => jump(i));
previous.onclick = () => jump(current - 1);
next.onclick = () => jump(current + 1);
document.addEventListener("keydown", event => {
  if (!distance || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  if (event.key === "ArrowRight" && current < last) jump(current + 1);
  if (event.key === "ArrowLeft" && current > 0) jump(current - 1);
});

function select(index) {
  const direction = Math.sign(index - current);
  current = index;
  if (index < last) scenes[index + 1].querySelector("img").loading = "eager";
  if (direction) {
    // Stagger the incoming copy, even when a wheel or key skips a whole stop.
    [...scenes[index].querySelector(".account").children].forEach((el, n) => {
      el.getAnimations().forEach(animation => animation.cancel());
      el.animate([{ opacity: 0, transform: "translateY(" + direction * 22 + "px)" },
                  { opacity: 1, transform: "translateY(0)" }],
                 { duration: 320, delay: n * 45, easing: "ease-out", fill: "backwards" });
    });
  }
  scenes.forEach((scene, i) => {
    scene.inert = i !== index;
    stops[i].classList.toggle("passed", i <= index);
    if (i === index) stops[i].setAttribute("aria-current", "step");
    else stops[i].removeAttribute("aria-current");
  });
  previous.disabled = index === 0;
  next.disabled = index === last;
  counter.textContent = String(index + 1).padStart(2, "0") + " / " + scenes.length;
  hint.textContent = index === last ? "End of timeline" : "Scroll to explore ↓";
}

// The pinned stage follows native scroll position in either direction.
// Hold each scene still near its stop, then move the layers at different rates.
function paint() {
  scheduled = false;
  if (!distance) return;
  const position = Math.max(0, Math.min(last, scrollY / distance));
  rail.style.setProperty("--progress", position / last);
  const index = Math.round(position);
  if (current !== index) select(index);
  scenes.forEach((scene, i) => {
    const delta = i - position;
    const visible = Math.abs(delta) < .82;
    scene.hidden = !visible;
    if (!visible) return;
    const t = Math.max(0, (Math.abs(delta) - .18) / .64);
    const shift = Math.sign(delta) * t;
    const frame = scene.querySelector(".frame");
    // Adjacent frames share a moving diagonal edge.
    const edge = (delta > 0 ? t : 1 - t) * 112;
    const cut = edge + "% 0," + (edge - 12) + "% 100%";
    frame.style.clipPath = delta > 0 ? "polygon(" + cut + ",100% 100%,100% 0)" :
      "polygon(" + cut + ",0 100%,0 0)";
    frame.querySelector("img").style.transform = "scale(" + (1 + t * .14) + ")";
    const account = scene.querySelector(".account");
    account.style.opacity = i === index ? 1 : 0;
    account.style.transform = "translateY(" + shift * 10 + "%)";
  });
}

function layout() {
  const animate = !reduced.matches && !list;
  distance = 0;
  journey.style.height = "";
  journey.style.setProperty("--bar", document.querySelector("header").offsetHeight + "px");
  journey.classList.toggle("playing", animate);
  transport.hidden = !animate;
  mode.hidden = reduced.matches;
  mode.textContent = list ? "Play timeline" : "List view";
  scenes.forEach(scene => {
    scene.hidden = scene.inert = false;
    scene.querySelectorAll("[style]").forEach(el => el.removeAttribute("style"));
  });
  if (!animate) return;
  // Large text, short windows and landscape phones must never clip a story.
  if (scenes.some(scene => {
    const bounds = scene.getBoundingClientRect();
    return [...scene.children].some(child => {
      const rect = child.getBoundingClientRect();
      return rect.top < bounds.top - 1 || rect.bottom > bounds.bottom + 1;
    });
  })) {
    journey.classList.remove("playing");
    mode.hidden = transport.hidden = true;
    return;
  }
  distance = Math.round(stage.offsetHeight * .85);
  journey.style.height = stage.offsetHeight + last * distance + "px";
  select(current);
  paint();
}
mode.onclick = () => {
  const saved = current;
  list = !list;
  layout();
  if (list) scenes[current].scrollIntoView({ block: "center" });
  else window.scrollTo(0, saved * distance);
};
window.addEventListener("scroll", () => {
  if (distance && !scheduled) {
    scheduled = true;
    requestAnimationFrame(paint);
  }
}, { passive: true });
window.addEventListener("resize", layout);
reduced.addEventListener("change", layout);
document.fonts.ready.then(layout);
layout();
