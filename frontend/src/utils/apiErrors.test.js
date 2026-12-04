// node --test: the 429 wait text (apiErrors.js) and errorState passing Retry-After through.
import assert from "node:assert/strict";
import { test } from "node:test";
import { apiError, errorState, waitText } from "../apiErrors.js";

test("waitText rounds to seconds, minutes or hours", () => {
  assert.equal(waitText(1), "in about 1 second");
  assert.equal(waitText(42), "in about 42 seconds");
  assert.equal(waitText(600), "in about 10 minutes");
  assert.equal(waitText(30000), "in about 8 hours");
});

test("a 429 keeps its calm detail and Retry-After", async () => {
  const response = {
    status: 429,
    json: async () => ({ detail: "Too many requests right now. Please wait a minute and try again." }),
    headers: { get: (name) => (name === "Retry-After" ? "42" : null) },
  };
  const state = errorState(await apiError(response, "Ask failed"));
  assert.deepEqual(
    { limited: state.limited, busy: state.busy, retryAfter: state.retryAfter, message: state.message },
    { limited: true, busy: false, retryAfter: 42, message: "Too many requests right now. Please wait a minute and try again." }
  );
  assert.equal(errorState(new Error("x")).retryAfter, null);
});
