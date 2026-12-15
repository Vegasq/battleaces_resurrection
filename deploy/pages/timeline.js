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
const touch = matchMedia("(pointer: coarse)");
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
const last = scenes.length - 1;
const view = document.querySelector("#view");
const requested = new URL(location.href).searchParams.get("view");
if ([...view.options].some(option => option.value === requested)) view.value = requested;
view.hidden = false;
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
  if (event.target === view || !distance || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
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
  if (view.value === "reel") {
    const stop = stops[index];
    rail.scrollLeft = stop.offsetLeft - (rail.clientWidth - stop.offsetWidth) / 2;
  }
  previous.disabled = index === 0;
  next.disabled = index === last;
  counter.textContent = String(index + 1).padStart(2, "0") + " / " + scenes.length;
  hint.classList.toggle("finished", index === last);
  hint.textContent = index === last ? "End of timeline" : (touch.matches ? "Swipe up" : "Scroll down");
}

// Measure the artwork and copy separately because they stack on phones.
// offsetTop ignores the reveal transforms, so they cannot retrigger themselves.
const moments = stage.querySelector(".moments");
const panels = scenes.flatMap(scene => [...scene.children]);
function paintChronicle() {
  const height = innerHeight;
  const bounds = moments.getBoundingClientRect();
  const progress = Math.max(0, Math.min(1, (height / 2 - bounds.top) / bounds.height));
  const positions = panels.map(panel => bounds.top + panel.parentElement.offsetTop + panel.offsetTop);
  stage.style.setProperty("--read", progress);
  moments.classList.add("ready");
  panels.forEach((panel, i) => {
    // Only replay once the panel has moved completely below the viewport.
    if (positions[i] > height + 32) panel.classList.remove("revealed");
    else if (positions[i] < height * .92) panel.classList.add("revealed");
  });
  scenes.forEach((scene, i) => {
    scene.classList.toggle("reached", i <= current);
    scene.classList.toggle("reading-now", i === current);
  });
}

// The pinned stage follows native scroll position in either direction.
// Hold each scene still near its stop, then move the layers at different rates.
function paint() {
  scheduled = false;
  if (!distance) {
    // Remember the story being read if rotation temporarily requires list view.
    if (!list || view.value === "chronicle") {
      const middle = innerHeight / 2;
      const index = scenes.findIndex(scene => scene.getBoundingClientRect().bottom > middle);
      current = index < 0 ? last : index;
      if (view.value === "chronicle") paintChronicle();
    }
    return;
  }
  const position = Math.max(0, Math.min(last, scrollY / distance));
  stage.style.setProperty("--progress", position / last);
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
    if (view.value === "cinema") {
      frame.style.opacity = delta > 0 ? 1 - t : 1;
      frame.querySelector("img").style.transform = "scale(" + (1.06 - shift * .06) + ")";
    } else if (view.value === "reel") {
      const offset = 100 * t + "%";
      frame.style.clipPath = shift > 0 ? "inset(0 0 0 " + offset + ")" : "inset(0 " + offset + " 0 0)";
      frame.querySelector("img").style.transform = "translateX(" + shift * 100 + "%)";
    } else {
      // Adjacent frames share a moving diagonal edge.
      const edge = (delta > 0 ? t : 1 - t) * 112;
      const cut = edge + "% 0," + (edge - 12) + "% 100%";
      frame.style.clipPath = delta > 0 ? "polygon(" + cut + ",100% 100%,100% 0)" :
        "polygon(" + cut + ",0 100%,0 0)";
      frame.querySelector("img").style.transform = "scale(" + (1 + t * .14) + ")";
    }
    const account = scene.querySelector(".account");
    account.style.opacity = i === index ? 1 : 0;
    account.style.transform = "translateY(" + shift * 10 + "%)";
  });
}

const header = document.querySelector("header");
let measuredWidth = 0;
let measuredHeight = 0;
let measuredBar = 0;
let initialized = false;

function layout() {
  const animate = !reduced.matches && !list && view.value !== "chronicle";
  journey.dataset.view = view.value;
  // Clearing the timeline height before measuring clamps scrollY to the first
  // scene in WebKit. Keep it until the replacement layout is ready.
  const oldDistance = distance;
  const position = oldDistance ? Math.max(0, scrollY / oldDistance) : current;
  measuredBar = header.offsetHeight;
  journey.style.setProperty("--bar", measuredBar + "px");
  journey.classList.toggle("playing", animate);
  transport.hidden = !animate;
  mode.hidden = reduced.matches;
  mode.textContent = list ? "Play timeline" : "List view";
  scenes.forEach(scene => {
    scene.hidden = scene.inert = false;
    scene.querySelectorAll("[style]").forEach(el => el.removeAttribute("style"));
  });

  // Large text, short windows and landscape phones must never clip a story.
  const cinema = view.value === "cinema";
  const top = stage.querySelector(".chapter").getBoundingClientRect().bottom;
  const bottom = transport.getBoundingClientRect().top;
  const fits = animate && scenes.every(scene => {
    const bounds = scene.getBoundingClientRect();
    return [...scene.children].every(child => {
      const rect = child.getBoundingClientRect();
      if (cinema) return child.matches(".frame") || (rect.top >= top && rect.bottom <= bottom);
      return rect.top >= bounds.top - 1 && rect.bottom <= bounds.bottom + 1;
    });
  });
  if (!fits) {
    distance = 0;
    journey.classList.remove("playing");
    journey.style.height = "";
    transport.hidden = true;
    mode.hidden = !list;
    if (oldDistance && scrollY > 0) {
      scenes[current].scrollIntoView({ block: "center" });
    }
  } else {
    measuredWidth = stage.offsetWidth;
    measuredHeight = stage.offsetHeight;
    distance = Math.round(measuredHeight * .85);
    journey.style.height = measuredHeight + last * distance + "px";
    if (initialized && distance !== oldDistance) {
      window.scrollTo(0, Math.round(position * distance));
    }
    select(current);
    paint();
  }
  initialized = true;
  if (!distance) paint();
}

function prepareView() {
  if (view.value === "reel" && !rail.querySelector("img")) {
    stops.forEach((stop, i) => {
      const thumb = scenes[i].querySelector("img").cloneNode();
      thumb.alt = "";
      thumb.loading = "lazy";
      stop.append(thumb);
    });
  }
}
view.onchange = () => {
  const url = new URL(location.href);
  url.searchParams.set("view", view.value);
  history.replaceState(null, "", url);
  const saved = current;
  list = false;
  prepareView();
  layout();
  if (distance) window.scrollTo(0, saved * distance);
  else if (saved) scenes[saved].scrollIntoView({ block: "center" });
  else window.scrollTo(0, 0);
  paint();
};
mode.onclick = () => {
  list = !list;
  layout();
};
window.addEventListener("scroll", () => {
  if (!scheduled) {
    scheduled = true;
    requestAnimationFrame(paint);
  }
}, { passive: true });

// Mobile browser chrome can fire many resize events during one swipe.
// The small-viewport stage usually stays the same size throughout.
let resizeFrame;
window.addEventListener("resize", () => {
  cancelAnimationFrame(resizeFrame);
  resizeFrame = requestAnimationFrame(() => {
    if (list || reduced.matches) return;
    if (distance && stage.offsetWidth === measuredWidth &&
        stage.offsetHeight === measuredHeight && header.offsetHeight === measuredBar) return;
    layout();
  });
});
reduced.addEventListener("change", layout);
prepareView();
document.fonts.ready.then(layout);
layout();
