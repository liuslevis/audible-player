// Playlist bottom sheet: breadcrumb folder browser over /api/library.

import { getLibrary, getStatus } from "./api.js";
import { setTree, state } from "./state.js";
import { flattenFiles } from "./library-logic.js";
import { loadTrack } from "./player.js";

const sheet = document.getElementById("playlist-sheet");
const backdrop = document.getElementById("sheet-backdrop");
const breadcrumbsEl = document.getElementById("sheet-breadcrumbs");
const listEl = document.getElementById("sheet-list");
const openBtn = document.getElementById("btn-open-playlist");
const scopeLabel = document.getElementById("scope-label");

let tree = null;
let crumbStack = []; // [{name, path, node}], crumbStack[0] is always the root
let statusPollHandle = null;

function findNodeByPath(root, path) {
  if (!path) return root;
  let node = root;
  for (const part of path.split("/")) {
    node = (node.children || []).find((c) => c.name === part);
    if (!node) return null;
  }
  return node;
}

function icon(kind) {
  if (kind === "folder") {
    return '<svg class="icon" viewBox="0 0 24 24" fill="currentColor"><path d="M10 4H4a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-8l-2-2z"/></svg>';
  }
  return '<svg class="icon" viewBox="0 0 24 24" fill="currentColor"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>';
}

function rowMeta(fileNode) {
  if (fileNode.status === "processing") {
    return '<span class="spinner" title="Transcribing"></span>';
  }
  if (fileNode.status === "done") {
    return '<span class="badge-cc">CC</span>';
  }
  if (fileNode.status === "error") {
    return '<span class="badge-cc" style="background:rgba(217,104,79,0.25);color:#d9684f">!</span>';
  }
  return "";
}

function render() {
  const current = crumbStack[crumbStack.length - 1].node;

  breadcrumbsEl.innerHTML = crumbStack
    .map((crumb, i) => {
      const sep = i > 0 ? '<span class="crumb-sep">›</span>' : "";
      return `${sep}<button class="crumb" data-crumb-index="${i}">${escapeHtml(crumb.name)}</button>`;
    })
    .join("");

  const children = (current.children || []).slice();
  listEl.innerHTML = children
    .map((child, i) => {
      const isFolder = child.kind === "folder";
      const isPlaying = !isFolder && state.currentTrack && state.currentTrack.path === child.path;
      const index = isFolder ? "" : String(i + 1).padStart(2, "0");
      return `
        <button class="sheet-row ${isFolder ? "is-folder" : ""} ${isPlaying ? "is-playing" : ""}"
                data-path="${escapeHtml(child.path)}" data-kind="${child.kind}">
          <span class="index">${index}</span>
          ${icon(child.kind)}
          <span class="row-name">${escapeHtml(child.name.replace(/\.(?:mp3|mp4)$/i, ""))}</span>
          <span class="row-meta">${isFolder ? "" : rowMeta(child)}</span>
        </button>`;
    })
    .join("");
}

function escapeHtml(value) {
  return value.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function descendTo(child) {
  crumbStack.push({ name: child.name.replace(/\.(?:mp3|mp4)$/i, ""), path: child.path, node: child });
  render();
}

function jumpToCrumb(index) {
  crumbStack = crumbStack.slice(0, index + 1);
  render();
}

async function refreshTreeInPlace() {
  try {
    tree = await getLibrary();
    setTree(tree, flattenFiles(tree));
    // Re-resolve every crumb against the fresh tree so status/duration
    // updates show up without losing the user's current folder depth.
    const paths = crumbStack.map((c) => c.path);
    crumbStack = [{ name: "Library", path: "", node: tree }];
    for (const path of paths.slice(1)) {
      const node = findNodeByPath(tree, path);
      if (!node) break;
      crumbStack.push({ name: node.name.replace(/\.(?:mp3|mp4)$/i, ""), path, node });
    }
    render();
  } catch {
    /* transient fetch failure while the sheet is open — keep showing the
       last good tree, the next poll will retry */
  }
}

export async function openSheet() {
  sheet.classList.add("open");
  if (!tree) {
    tree = await getLibrary();
    setTree(tree, flattenFiles(tree));
  }
  if (crumbStack.length === 0) {
    crumbStack = [{ name: "Library", path: "", node: tree }];
  }
  render();
  statusPollHandle = window.setInterval(refreshTreeInPlace, 4000);
}

function closeSheet() {
  sheet.classList.remove("open");
  if (statusPollHandle) {
    window.clearInterval(statusPollHandle);
    statusPollHandle = null;
  }
}

export function initLibrary() {
  openBtn.addEventListener("click", openSheet);
  backdrop.addEventListener("click", closeSheet);

  breadcrumbsEl.addEventListener("click", (event) => {
    const button = event.target.closest("[data-crumb-index]");
    if (!button) return;
    jumpToCrumb(Number(button.dataset.crumbIndex));
  });

  listEl.addEventListener("click", (event) => {
    const row = event.target.closest(".sheet-row");
    if (!row) return;
    const path = row.dataset.path;
    const current = crumbStack[crumbStack.length - 1].node;
    const child = (current.children || []).find((c) => c.path === path);
    if (!child) return;
    if (child.kind === "folder") {
      descendTo(child);
    } else {
      loadTrack(child, { autoplay: true });
      closeSheet();
    }
  });

  // Initial load, so the player's prev/next has a flat file list even
  // before the user ever opens the playlist sheet.
  getLibrary()
    .then((initialTree) => {
      tree = initialTree;
      setTree(tree, flattenFiles(tree));
      if (crumbStack.length === 0) {
        crumbStack = [{ name: "Library", path: "", node: tree }];
      }
    })
    .catch(() => {});

  getStatus()
    .then((status) => {
      scopeLabel.textContent = status.scope === "all" ? "" : "Testing with 2 files for now";
    })
    .catch(() => {});
}
