import assert from "node:assert/strict";
import { mock } from "node:test";

/** Fake setTimeout and Date, the clocks the shell waits on. */
export function useFakeTimers() {
  mock.timers.enable({ apis: ["setTimeout", "Date"] });
}

const flush = () => new Promise((resolve) => setImmediate(resolve));

/**
 * Moves the fake clock on by `ms`, a step at a time, letting the promises a
 * timer settles run before the next step, as the shell's waits need.
 */
export async function advanceTimers(ms, step = 100) {
  await flush();
  for (let elapsed = 0; elapsed < ms; elapsed += step) {
    mock.timers.tick(Math.min(step, ms - elapsed));
    await flush();
  }
}

/**
 * Whether `actual` holds `expected`: every key of an expected object, with a
 * matching value, and arrays of the same length that match item by item.
 */
export function matches(actual, expected) {
  if (Array.isArray(expected)) {
    return (
      Array.isArray(actual) &&
      actual.length === expected.length &&
      expected.every((item, i) => matches(actual[i], item))
    );
  }
  if (typeof expected === "object" && expected !== null) {
    return (
      typeof actual === "object" &&
      actual !== null &&
      Object.entries(expected).every(([key, value]) => matches(actual[key], value))
    );
  }
  return Object.is(actual, expected);
}

export function assertMatches(actual, expected) {
  assert.ok(
    matches(actual, expected),
    `expected ${JSON.stringify(actual)} to hold ${JSON.stringify(expected)}`
  );
}
