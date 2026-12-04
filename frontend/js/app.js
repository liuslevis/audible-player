// Entry point: tab routing, the one-time token gate, service worker
// registration, and wiring the three feature modules together.

import { captureTokenFromLocation, setToken, getStatus, AuthError } from "./api.js";
import { initPlayer } from "./player.js";
import { initLibrary } from "./library.js";
import { initTranscript } from "./transcript.js";

const isStandalone =
  window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
document.documentElement.classList.toggle("is-standalone", isStandalone);

// Keep the page itself from rubber-banding on iOS; only real scroll lists
// (transcript, playlist) and inputs like the seek slider get touch drags.
const SCROLLABLE = ".transcript-scroll, .sheet-list";
document.addEventListener(
  "touchmove",
  (event) => {
    if (event.touches.length > 1) return;
    const target = event.target;
    if (target.closest("input, textarea")) return;
    const scroller = target.closest(SCROLLABLE);
    if (scroller && scroller.scrollHeight > scroller.clientHeight) return;
    event.preventDefault();
  },
  { passive: false },
);

const views = {
  player: document.getElementById("view-player"),
  transcript: document.getElementById("view-transcript"),
};
const tabButtons = {
  player: document.getElementById("tab-btn-player"),
  transcript: document.getElementById("tab-btn-transcript"),
};

function switchTab(name) {
  for (const key of Object.keys(views)) {
    views[key].classList.toggle("active", key === name);
    tabButtons[key].classList.toggle("active", key === name);
  }
}

function wireTabBar() {
  for (const [name, button] of Object.entries(tabButtons)) {
    button.addEventListener("click", () => switchTab(name));
  }
}

function boot() {
  wireTabBar();
  initPlayer();
  initLibrary();
  initTranscript();

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("sw.js").catch(() => {
      /* offline app-shell caching is a nice-to-have, never block boot on it */
    });
  }
}

function showTokenGate(message) {
  const gate = document.getElementById("token-gate");
  const input = document.getElementById("token-input");
  const submit = document.getElementById("token-submit");
  const error = document.getElementById("token-error");
  error.textContent = message || "";
  gate.classList.remove("hidden");

  submit.addEventListener("click", async () => {
    setToken(input.value.trim());
    try {
      await getStatus();
      gate.classList.add("hidden");
      boot();
    } catch (err) {
      error.textContent = err instanceof AuthError ? "That token was rejected." : "Couldn't reach the server.";
    }
  });
}

async function main() {
  captureTokenFromLocation();
  try {
    await getStatus();
    boot();
  } catch (err) {
    if (err instanceof AuthError) {
      showTokenGate();
    } else {
      // Server unreachable for a non-auth reason — still boot; individual
      // fetches will fail visibly rather than stall the whole app on a
      // blank screen.
      boot();
    }
  }
}

main();
