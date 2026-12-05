// The judgment reader's link (feat/judgment-reader P3), apart from the other reader helpers so
// that App, which only needs the link, does not load them. Tested in reader.test.js.

// #/judgment/<doc_id>[/<block key>][?chunk=<chunk_id>&excerpt=<text>]
const HASH_PREFIX = "#/judgment/";
const DOC_ID = /^[A-Za-z0-9_]{1,64}$/;
// Block keys from backend/judgment_reader.py: para-12, op2-para-3, part-7, intro, op2-intro, other-report.
const BLOCK_KEY = /^(?:(?:op\d{1,2}-)?(?:para-\d{1,4}|intro)|part-\d{1,4}|other-report)$/;
const CHUNK_ID = /^[A-Za-z0-9_]{1,80}$/;
export const EXCERPT_MAX_CHARS = 2000; // the API bound (judgment_reader.EXCERPT_MAX_CHARS)

/** The reader target in a location hash, or null when the hash is not a reader link. */
export function parseReaderHash(hash) {
  const text = String(hash || "");
  if (!text.startsWith(HASH_PREFIX)) return null;
  const [path, query = ""] = text.slice(HASH_PREFIX.length).split("?", 2);
  const [rawDoc = "", rawKey = "", ...rest] = path.split("/");
  let docId;
  let key;
  try {
    docId = decodeURIComponent(rawDoc);
    key = decodeURIComponent(rawKey);
  } catch {
    return null;
  }
  if (!DOC_ID.test(docId) || rest.some(Boolean)) return null;
  const params = new URLSearchParams(query);
  const chunk = params.get("chunk") || "";
  const excerpt = (params.get("excerpt") || "").slice(0, EXCERPT_MAX_CHARS);
  return {
    docId,
    key: BLOCK_KEY.test(key) ? key : null,
    chunkId: CHUNK_ID.test(chunk) ? chunk : null,
    excerpt: excerpt.trim() ? excerpt : null,
  };
}

/** The hash for a reader target (inverse of parseReaderHash). */
export function readerHash({ docId, key = null, chunkId = null, excerpt = null }) {
  let hash = `${HASH_PREFIX}${encodeURIComponent(docId)}`;
  if (key) hash += `/${encodeURIComponent(key)}`;
  const params = new URLSearchParams();
  if (chunkId) params.set("chunk", chunkId);
  if (excerpt) params.set("excerpt", String(excerpt).slice(0, EXCERPT_MAX_CHARS));
  const query = params.toString();
  return query ? `${hash}?${query}` : hash;
}

/** The read request path for a target. */
export function readerQuery({ docId, chunkId = null, excerpt = null }) {
  const params = new URLSearchParams({ doc_id: docId });
  if (chunkId) params.set("chunk_id", chunkId);
  if (excerpt) params.set("excerpt", String(excerpt).slice(0, EXCERPT_MAX_CHARS));
  return `/judgments/read?${params.toString()}`;
}
