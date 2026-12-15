"use strict";

const copy = document.getElementById("copy-server");
const address = document.getElementById("address");
const feedback = copy.querySelector("span");
let timer;
copy.hidden = false;
copy.addEventListener("click", async () => {
  clearTimeout(timer);
  try {
    await navigator.clipboard.writeText(address.textContent);
    feedback.textContent = "Copied";
  } catch {
    const range = document.createRange();
    range.selectNodeContents(address);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    feedback.textContent = "Selected";
  }
  timer = setTimeout(() => { feedback.textContent = "Copy"; }, 2500);
});

// A cached page can outlive a release. Keep its verified download, guide and
// article together, and offer a newer stable build separately during rollout.
async function refreshRelease() {
  const repo = "Vegasq/battleaces_resurrection";
  const res = await fetch("https://api.github.com/repos/" + repo + "/releases/latest");
  if (!res.ok) return;
  const release = await res.json();
  const tag = release.tag_name;
  if (release.draft !== false || release.prerelease !== false ||
      typeof tag !== "string" || !/^v\d+\.\d+\.\d+$/.test(tag)) return;
  const current = document.querySelector("[data-release]").textContent.slice(1).split(".").map(Number);
  const next = tag.slice(1).split(".").map(Number);
  const changed = next.findIndex((part, i) => part !== current[i]);
  if (changed < 0 || next[changed] < current[changed]) return;
  const launcher = "BattleAces-Launcher-" + tag.slice(1) + ".exe";
  const name = release.assets.some(item => item.name === launcher)
    ? launcher : "BattleAces-Installer-" + tag.slice(1) + ".exe";
  const base = "https://github.com/" + repo + "/releases/download/" + tag + "/";
  const asset = release.assets.find(item => item.name === name &&
    item.state === "uploaded" && item.browser_download_url === base + name);
  if (!asset || !Number.isSafeInteger(asset.size) || asset.size < 1) return;
  const link = document.getElementById("new-release");
  link.href = base + name;
  link.textContent = "New release available · Download " + tag + " ↗";
  link.hidden = false;
}

refreshRelease().catch(() => { /* Keep the static release links. */ });

// The relay serves one cached public snapshot for all visitors. Never fetch
// a roster or dashboard, and remove stale counts if the host stops reporting.
const activity = document.getElementById("activity");
function activityText(data) {
  const parts = [];
  if (Number.isSafeInteger(data.players) && data.players > 0)
    parts.push(data.players + (data.players === 1 ? " player online" : " players online"));
  if (Number.isSafeInteger(data.matches) && data.matches > 0)
    parts.push(data.matches + (data.matches === 1 ? " active match" : " active matches"));
  return parts.join(" · ");
}

let activityTimer, pending;
async function refreshActivity() {
  clearTimeout(activityTimer);
  if (pending) pending.abort();
  if (document.hidden) {
    activity.hidden = true;
    return;
  }
  const request = pending = new AbortController();
  const timeout = setTimeout(() => request.abort(), 5000);
  let text = "";
  try {
    const response = await fetch("https://be.sendsignal.cc/activity.json", {
      signal: request.signal, credentials: "omit", cache: "no-store", referrerPolicy: "no-referrer"
    });
    if (response.ok) {
      const data = await response.json();
      const age = Date.now() / 1000 - data.updated;
      if (Number.isSafeInteger(data.updated) && age >= -60 && age < 90) text = activityText(data);
    }
  } catch { /* The download and Discord links work independently. */ }
  clearTimeout(timeout);
  if (pending !== request || document.hidden) return;
  pending = null;
  activity.textContent = text;
  activity.hidden = !text;
  activityTimer = setTimeout(refreshActivity, 30000);
}
if (activity) {
  document.addEventListener("visibilitychange", refreshActivity);
  refreshActivity();
}
