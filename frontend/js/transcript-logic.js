// Pure, DOM-free logic for Tab 2 (transcript). Exercised directly by
// frontend/tests/transcript.test.mjs via Node's test runner — no browser
// needed for this part. DOM wiring lives in transcript.js.

/**
 * Index of the sentence that should be highlighted "current" at `time`.
 *
 * Semantics: the last segment whose `start <= time`, not strictly "time is
 * inside [start, end)". That keeps the highlight steady through a silence
 * gap between two segments instead of flickering off between sentences.
 * Returns -1 if `time` is before the first segment (nothing read yet).
 *
 * `segments` must be sorted by start ascending (guaranteed by the backend).
 */
export function findCurrentIndex(segments, time) {
  if (!segments || segments.length === 0 || time < segments[0].start) {
    return -1;
  }
  let lo = 0;
  let hi = segments.length - 1;
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2);
    if (segments[mid].start <= time) {
      lo = mid;
    } else {
      hi = mid - 1;
    }
  }
  return lo;
}

/**
 * Tracks "did the user manually scroll recently" so auto-scroll can pause
 * for a few seconds without fighting someone mid-read (DESIGN.md §6).
 *
 * `now` is injectable so tests can use a fake clock instead of real timers.
 */
export function createScrollLock(lockMs = 3000, now = () => Date.now()) {
  let lastManualAt = -Infinity;
  return {
    /** Call on any wheel/touchmove/scroll event the user initiated. */
    noteManualScroll() {
      lastManualAt = now();
    },
    /**
     * Call when the user deliberately taps a sentence to jump there. This
     * is navigation, not "scrolling away mid-read", so it must NOT count
     * as a manual scroll — and it clears any existing lock so the very
     * next auto-scroll tick isn't blocked by a stale timer either.
     */
    noteJump() {
      lastManualAt = -Infinity;
    },
    shouldAutoScroll() {
      return now() - lastManualAt > lockMs;
    },
  };
}
