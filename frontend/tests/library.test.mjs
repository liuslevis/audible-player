import { test } from "node:test";
import assert from "node:assert/strict";

import { flattenFiles, findAdjacent } from "../js/library-logic.js";

const tree = {
  kind: "folder",
  name: "data",
  path: "",
  children: [
    {
      kind: "folder",
      name: "album",
      path: "album",
      children: [
        { kind: "file", name: "01.mp3", path: "album/01.mp3" },
        { kind: "file", name: "02.mp3", path: "album/02.mp3" },
      ],
    },
    { kind: "file", name: "top.mp3", path: "top.mp3" },
  ],
};

test("flattenFiles: depth-first, files only, preserves tree order", () => {
  const files = flattenFiles(tree);
  assert.deepEqual(
    files.map((f) => f.path),
    ["album/01.mp3", "album/02.mp3", "top.mp3"]
  );
});

test("flattenFiles: empty tree yields empty list", () => {
  assert.deepEqual(flattenFiles({ kind: "folder", name: "x", path: "", children: [] }), []);
});

test("findAdjacent: next/previous within bounds", () => {
  const files = flattenFiles(tree);
  assert.equal(findAdjacent(files, "album/01.mp3", 1).path, "album/02.mp3");
  assert.equal(findAdjacent(files, "album/02.mp3", -1).path, "album/01.mp3");
  // Crossing a folder boundary is fine — it's one flat playback order.
  assert.equal(findAdjacent(files, "album/02.mp3", 1).path, "top.mp3");
});

test("findAdjacent: off either end returns null", () => {
  const files = flattenFiles(tree);
  assert.equal(findAdjacent(files, "album/01.mp3", -1), null);
  assert.equal(findAdjacent(files, "top.mp3", 1), null);
});

test("findAdjacent: unknown current path returns null", () => {
  const files = flattenFiles(tree);
  assert.equal(findAdjacent(files, "nope.mp3", 1), null);
});

test("findAdjacent: empty file list returns null", () => {
  assert.equal(findAdjacent([], "a.mp3", 1), null);
});
