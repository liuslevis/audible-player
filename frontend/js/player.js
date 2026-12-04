// Tab 1 controls: transport buttons, scrubber, disc spin, prev/next across
// the flattened library, mini-strip mirror on Tab 2.

import { audio, state, onTrackChange, setCurrentTrack } from "./state.js";
import { audioUrl } from "./api.js";
import { findAdjacent } from "./library-logic.js";

const disc = document.getElementById("disc");
const nowTitle = document.getElementById("now-title");
const nowAlbum = document.getElementById("now-album");
const timeCurrent = document.getElementById("time-current");
const timeTotal = document.getElementById("time-total");
const seek = document.getElementById("seek");
const btnPlayPause = document.getElementById("btn-play-pause");
const iconPlay = document.getElementById("icon-play");
const iconPause = document.getElementById("icon-pause");
const btnPrev = document.getElementById("btn-prev");
const btnNext = document.getElementById("btn-next");

const miniTitle = document.getElementById("mini-title");
const miniPlayPause = document.getElementById("mini-play-pause");
const miniIconPlay = document.getElementById("mini-icon-play");
const miniIconPause = document.getElementById("mini-icon-pause");

let isSeeking = false;

function formatTime(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
  const total = Math.floor(seconds);
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

function folderLabel(path) {
  const idx = path.lastIndexOf("/");
  return idx === -1 ? "" : path.slice(0, idx);
}

function updateNowPlayingUi(track) {
  nowTitle.textContent = track.name.replace(/\.(?:mp3|mp4)$/i, "");
  nowAlbum.textContent = folderLabel(track.path) || "Audible Player";
  miniTitle.textContent = track.name.replace(/\.(?:mp3|mp4)$/i, "");
}

function setPlayingIcon(isPlaying) {
  iconPlay.style.display = isPlaying ? "none" : "";
  iconPause.style.display = isPlaying ? "" : "none";
  miniIconPlay.style.display = isPlaying ? "none" : "";
  miniIconPause.style.display = isPlaying ? "" : "none";
  disc.classList.toggle("spinning", isPlaying);
  btnPlayPause.setAttribute("aria-label", isPlaying ? "Pause" : "Play");
  miniPlayPause.setAttribute("aria-label", isPlaying ? "Pause" : "Play");
}

/** Load a track into the shared <audio> element. Called by library.js on
 * row-tap and by prev/next here; transcript.js reacts via onTrackChange. */
export function loadTrack(track, { autoplay = true } = {}) {
  audio.src = audioUrl(track.path);
  setCurrentTrack(track);
  updateNowPlayingUi(track);
  seek.value = 0;
  timeCurrent.textContent = "0:00";
  timeTotal.textContent = "0:00";
  if (autoplay) {
    audio.play().catch(() => {
      /* autoplay can be blocked until a user gesture; the play button still works */
    });
  }
}

function togglePlayPause() {
  if (!state.currentTrack) {
    document.getElementById("btn-open-playlist").click();
    return;
  }
  if (audio.paused) {
    audio.play();
  } else {
    audio.pause();
  }
}

function step(offset) {
  if (!state.currentTrack) return;
  const next = findAdjacent(state.flatFiles, state.currentTrack.path, offset);
  if (next) loadTrack(next, { autoplay: true });
}

export function initPlayer() {
  btnPlayPause.addEventListener("click", togglePlayPause);
  miniPlayPause.addEventListener("click", togglePlayPause);
  btnPrev.addEventListener("click", () => step(-1));
  btnNext.addEventListener("click", () => step(1));

  seek.addEventListener("pointerdown", () => {
    isSeeking = true;
  });
  seek.addEventListener("input", () => {
    if (!Number.isFinite(audio.duration)) return;
    const fraction = Number(seek.value) / 1000;
    timeCurrent.textContent = formatTime(fraction * audio.duration);
    seek.style.setProperty("--played", `${fraction * 100}%`);
  });
  const commitSeek = () => {
    if (Number.isFinite(audio.duration)) {
      audio.currentTime = (Number(seek.value) / 1000) * audio.duration;
    }
    isSeeking = false;
  };
  seek.addEventListener("change", commitSeek);
  seek.addEventListener("pointerup", commitSeek);

  audio.addEventListener("play", () => setPlayingIcon(true));
  audio.addEventListener("pause", () => setPlayingIcon(false));
  audio.addEventListener("ended", () => step(1));

  audio.addEventListener("loadedmetadata", () => {
    timeTotal.textContent = formatTime(audio.duration);
  });

  audio.addEventListener("timeupdate", () => {
    if (isSeeking || !Number.isFinite(audio.duration) || audio.duration === 0) return;
    const fraction = audio.currentTime / audio.duration;
    seek.value = String(Math.round(fraction * 1000));
    seek.style.setProperty("--played", `${fraction * 100}%`);
    timeCurrent.textContent = formatTime(audio.currentTime);
  });

  onTrackChange(() => {
    /* room for future per-track UI beyond updateNowPlayingUi, which
       loadTrack already calls directly before this fires */
  });
}
