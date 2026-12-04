// Shared, singleton pieces every other module reaches into: the one
// <audio> element playback must survive tab switches with, and the small
// bit of "what's loaded right now" state player.js/library.js/transcript.js
// all need to agree on.

export const audio = document.getElementById("audio");

export const state = {
  tree: null,
  flatFiles: [],
  currentTrack: null, // { path, name, kind: "file", status, duration_sec }
};

const trackListeners = [];

export function onTrackChange(callback) {
  trackListeners.push(callback);
}

export function setCurrentTrack(track) {
  state.currentTrack = track;
  for (const callback of trackListeners) callback(track);
}

export function setTree(tree, flatFiles) {
  state.tree = tree;
  state.flatFiles = flatFiles;
}
