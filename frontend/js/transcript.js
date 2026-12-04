// Tab 2: renders segments as tappable sentences, highlights/auto-scrolls
// the one currently playing, and seeks on tap. All the actual decision
// logic (which sentence is current, whether auto-scroll is locked) lives
// in transcript-logic.js so it can be unit tested without a DOM.

import { audio, onTrackChange } from "./state.js";
import { getSubtitles } from "./api.js";
import { findCurrentIndex, createScrollLock } from "./transcript-logic.js";

const titleEl = document.getElementById("transcript-title");
const sublineEl = document.getElementById("transcript-subline");
const scrollEl = document.getElementById("transcript-scroll");
const bodyEl = document.getElementById("transcript-body");
const emptyEl = document.getElementById("transcript-empty");

const scrollLock = createScrollLock(3000);

let segments = [];
let spans = [];
let lastIndex = -1;

function clearRender() {
  bodyEl.innerHTML = "";
  spans = [];
  segments = [];
  lastIndex = -1;
}

function renderSegments() {
  bodyEl.innerHTML = segments
    .map((segment, i) => `<span class="sentence" data-index="${i}" data-start="${segment.start}">${escapeHtml(segment.text)}</span>`)
    .join(" ");
  spans = Array.from(bodyEl.querySelectorAll(".sentence"));
}

function escapeHtml(value) {
  return value.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function applyHighlight(index) {
  if (index === lastIndex) return;
  if (lastIndex >= 0 && spans[lastIndex]) {
    spans[lastIndex].classList.remove("current");
    spans[lastIndex].classList.add("past");
  }
  if (index >= 0 && spans[index]) {
    spans[index].classList.remove("past");
    spans[index].classList.add("current");
    if (scrollLock.shouldAutoScroll()) {
      spans[index].scrollIntoView({ block: "center", behavior: "smooth" });
    }
  }
  lastIndex = index;
}

async function loadSubtitlesFor(track) {
  clearRender();
  titleEl.textContent = track.name.replace(/\.(?:mp3|mp4)$/i, "");
  sublineEl.textContent = "Loading transcript…";
  emptyEl.style.display = "none";

  const result = await getSubtitles(track.path).catch(() => ({ ok: false, status: "unknown", segments: [] }));

  if (!result.ok || !result.segments || result.segments.length === 0) {
    const statusText = {
      pending: "Not transcribed yet.",
      processing: "Transcribing…",
      error: "Transcription failed.",
      skipped: "No reusable transcript available.",
    }[result.status] || "No transcript available.";
    sublineEl.textContent = statusText;
    emptyEl.textContent = statusText;
    emptyEl.style.display = "";
    return;
  }

  segments = result.segments;
  sublineEl.textContent = `${segments.length} sentences`;
  renderSegments();
}

export function initTranscript() {
  onTrackChange((track) => {
    if (track) loadSubtitlesFor(track);
  });

  audio.addEventListener("timeupdate", () => {
    if (segments.length === 0) return;
    applyHighlight(findCurrentIndex(segments, audio.currentTime));
  });

  // Real user gestures only — scrollIntoView's own 'scroll' event must NOT
  // count as "manual", or auto-scroll would permanently lock itself out.
  scrollEl.addEventListener("wheel", () => scrollLock.noteManualScroll(), { passive: true });
  scrollEl.addEventListener("touchmove", () => scrollLock.noteManualScroll(), { passive: true });

  bodyEl.addEventListener("click", (event) => {
    const span = event.target.closest(".sentence");
    if (!span) return;
    const start = Number(span.dataset.start);
    audio.currentTime = start;
    scrollLock.noteJump();
    applyHighlight(Number(span.dataset.index));
    span.scrollIntoView({ block: "center", behavior: "smooth" });
  });
}
