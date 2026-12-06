// node --test: the 429 wait text (apiErrors.js) and errorState passing Retry-After through.
import assert from "node:assert/strict";
import { test } from "node:test";
import { apiError, apiFetch, errorState, readJson, waitText } from "../apiErrors.js";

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

// fix/research-delete: a 4xx/5xx shows the server's words; only a request that never reached the
// server is "offline"; a 204 is never parsed.
const reply = (status, body, type = "application/json") => ({
  status,
  ok: status >= 200 && status < 300,
  headers: { get: (name) => (name === "Content-Type" ? type : null) },
  text: async () => (body == null ? "" : typeof body === "string" ? body : JSON.stringify(body)),
  json: async () => {
    throw new Error("json() must not be called");
  },
});

test("a 204 resolves without parsing a body", async () => {
  const response = await apiFetch(async () => reply(204, null), "/research/items/1", { method: "DELETE" }, "Removing failed");
  assert.equal(response.status, 204);
  assert.equal(await readJson(response), null);
});

test("a 400 carries the server's message and is not offline", async () => {
  const fetch400 = async () => reply(400, { detail: "The default folder cannot be deleted." });
  const error = await apiFetch(fetch400, "/research/folders/1", { method: "DELETE" }, "Deleting failed").catch((e) => e);
  const state = errorState(error);
  assert.equal(state.message, "The default folder cannot be deleted.");
  assert.equal(state.unreachable, false);
  assert.equal(error.status, 400);
});

test("a plain-text 4xx from a middleware is shown in words, not as offline", async () => {
  const error = await apiFetch(async () => reply(400, "Disallowed CORS method", "text/plain"), "/x", {}, "Removing the item failed").catch((e) => e);
  assert.deepEqual([errorState(error).message, errorState(error).unreachable], ["Removing the item failed: Disallowed CORS method", false]);
  const bare = await apiFetch(async () => reply(500, ""), "/x", {}, "Removing the item failed").catch((e) => e);
  assert.deepEqual([bare.message, errorState(bare).unreachable], ["Removing the item failed (500)", false]);
});

test("a network failure is offline; a TypeError from our own code is not", async () => {
  const down = await apiFetch(async () => { throw new TypeError("Failed to fetch"); }, "/x", {}, "x").catch((e) => e);
  assert.equal(errorState(down).unreachable, true);
  assert.equal(errorState(new TypeError("Failed to fetch")).unreachable, true);
  assert.equal(errorState(new TypeError("Cannot read properties of undefined (reading 'items')")).unreachable, false);
});
