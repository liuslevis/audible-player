// Pure, DOM-free helpers for turning the /api/library folder tree into a
// flat, playback-ordered file list (for prev/next) — exercised directly by
// node --test, same rationale as transcript-logic.js.

/** Depth-first flatten of the folder tree into file nodes only, preserving
 * the tree's own ordering (the backend sorts case-insensitively by name). */
export function flattenFiles(node, out = []) {
  if (!node) return out;
  if (node.kind === "file") {
    out.push(node);
    return out;
  }
  for (const child of node.children || []) {
    flattenFiles(child, out);
  }
  return out;
}

/** The file at `offset` positions away from `currentPath` in the flattened
 * list (offset = 1 for next, -1 for previous). Returns null at either end
 * or if currentPath/the list is empty — callers decide whether that means
 * "do nothing" or "stop". */
export function findAdjacent(flatFiles, currentPath, offset) {
  if (!flatFiles || flatFiles.length === 0) return null;
  const index = flatFiles.findIndex((f) => f.path === currentPath);
  if (index === -1) return null;
  const target = index + offset;
  if (target < 0 || target >= flatFiles.length) return null;
  return flatFiles[target];
}
