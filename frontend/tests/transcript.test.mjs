import { test } from "node:test";
import assert from "node:assert/strict";

import { findCurrentIndex, createScrollLock } from "../js/transcript-logic.js";

const segments = [
  { start: 0, end: 2, text: "one" },
  { start: 2, end: 5, text: "two" },
  { start: 7, end: 9, text: "three" }, // gap 5-7 (silence between sentences)
];

test("findCurrentIndex: before the first segment is -1", () => {
  assert.equal(findCurrentIndex(segments, 0 - 0.01), -1);
});

test("findCurrentIndex: exactly at a segment's start selects it", () => {
  assert.equal(findCurrentIndex(segments, 0), 0);
  assert.equal(findCurrentIndex(segments, 2), 1);
  assert.equal(findCurrentIndex(segments, 7), 2);
});

test("findCurrentIndex: inside a segment selects it", () => {
  assert.equal(findCurrentIndex(segments, 3.5), 1);
});

test("findCurrentIndex: during a silence gap keeps the previous sentence highlighted", () => {
  // t=6 is between segment[1].end (5) and segment[2].start (7) — no
  // flicker-off between sentences, see transcript-logic.js docstring.
  assert.equal(findCurrentIndex(segments, 6), 1);
});

test("findCurrentIndex: after the last segment's start stays on it, even past its end", () => {
  assert.equal(findCurrentIndex(segments, 100), 2);
});

test("findCurrentIndex: empty segment list is always -1", () => {
  assert.equal(findCurrentIndex([], 5), -1);
});

test("createScrollLock: auto-scroll allowed with no prior manual scroll", () => {
  const lock = createScrollLock(3000, () => 1000);
  assert.equal(lock.shouldAutoScroll(), true);
});

test("createScrollLock: manual scroll blocks auto-scroll for the lock window", () => {
  let now = 1000;
  const lock = createScrollLock(3000, () => now);

  lock.noteManualScroll();
  assert.equal(lock.shouldAutoScroll(), false, "immediately after a manual scroll, still locked");

  now += 1500;
  assert.equal(lock.shouldAutoScroll(), false, "within the 3s window, still locked");

  now += 2000; // total 3500ms since the manual scroll
  assert.equal(lock.shouldAutoScroll(), true, "past the 3s window, unlocked");
});

test("createScrollLock: a deliberate jump is never blocked, even right after a manual scroll", () => {
  let now = 1000;
  const lock = createScrollLock(3000, () => now);

  lock.noteManualScroll();
  assert.equal(lock.shouldAutoScroll(), false);

  lock.noteJump();
  assert.equal(lock.shouldAutoScroll(), true, "tapping a sentence clears the lock immediately");
});

test("createScrollLock: a jump resets the timer so the *next* auto-tick isn't blocked by stale state", () => {
  let now = 1000;
  const lock = createScrollLock(3000, () => now);
  lock.noteManualScroll();
  now += 100;
  lock.noteJump();
  now += 1; // barely any time has passed since the jump
  assert.equal(lock.shouldAutoScroll(), true);
});
