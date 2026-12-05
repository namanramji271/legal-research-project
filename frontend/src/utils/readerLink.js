// The judgment reader's link (feat/judgment-reader P3/P4), apart from the other reader helpers so
// that App and the pages that link to the reader do not load them. Tested in reader.test.js.

// #/judgment/<doc_id>[/<block key>][?chunk=<chunk_id>&excerpt=<text>]
// #/judgment/by-name?case=<case_name>   (Compare: its cases carry only a case name; the reader
//                                         swaps in the doc_id link once the judgment is loaded)
const HASH_PREFIX = "#/judgment/";
const BY_NAME = "by-name";
const DOC_ID = /^[A-Za-z0-9_]{1,64}$/;
// Block keys from backend/judgment_reader.py: para-12, op2-para-3, part-7, intro, op2-intro, other-report.
const BLOCK_KEY = /^(?:(?:op\d{1,2}-)?(?:para-\d{1,4}|intro)|part-\d{1,4}|other-report)$/;
const CHUNK_ID = /^([A-Za-z0-9_]{1,64})_c\d{3,}$/;
export const EXCERPT_MAX_CHARS = 2000; // the API bound (judgment_reader.EXCERPT_MAX_CHARS)
export const CASE_NAME_MAX_CHARS = 500; // the API bound for ?case=

/** "2001_3_409_423_c004" -> "2001_3_409_423"; null for anything that is not a chunk id. */
export function docIdOfChunk(chunkId) {
  const match = CHUNK_ID.exec(String(chunkId || ""));
  return match && match[0].length <= 80 ? match[1] : null;
}

function cleanExcerpt(excerpt) {
  const text = String(excerpt || "").slice(0, EXCERPT_MAX_CHARS);
  return text.trim() ? text : null;
}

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
  if (rest.some(Boolean)) return null;
  const params = new URLSearchParams(query);
  const target = { docId: null, caseName: null, key: BLOCK_KEY.test(key) ? key : null, chunkId: null, excerpt: null };
  if (docId === BY_NAME) {
    const caseName = (params.get("case") || "").trim();
    if (!caseName || caseName.length > CASE_NAME_MAX_CHARS) return null;
    return { ...target, caseName };
  }
  if (!DOC_ID.test(docId)) return null;
  const chunk = params.get("chunk") || "";
  return {
    ...target,
    docId,
    // a chunk of another judgment would only highlight nothing: drop it
    chunkId: docIdOfChunk(chunk) === docId ? chunk : null,
    excerpt: cleanExcerpt(params.get("excerpt")),
  };
}

/** The hash for a reader target (inverse of parseReaderHash). */
export function readerHash({ docId = null, caseName = null, key = null, chunkId = null, excerpt = null }) {
  if (!docId && caseName) {
    return `${HASH_PREFIX}${BY_NAME}?${new URLSearchParams({ case: String(caseName).slice(0, CASE_NAME_MAX_CHARS) })}`;
  }
  let hash = `${HASH_PREFIX}${encodeURIComponent(docId)}`;
  if (key) hash += `/${encodeURIComponent(key)}`;
  const params = new URLSearchParams();
  if (chunkId) params.set("chunk", chunkId);
  const text = cleanExcerpt(excerpt);
  if (text) params.set("excerpt", text);
  const query = params.toString();
  return query ? `${hash}?${query}` : hash;
}

/**
 * The link from an entry point: a retrieved chunk (Search, Ask sources, a claim's evidence, with
 * the claim's excerpt), a judgment (IPC <-> BNS linked cases) or only a case name (Compare).
 * Null when there is nothing to open.
 */
export function readerLinkFor({ chunkId = null, docId = null, excerpt = null, caseName = null } = {}) {
  const fromChunk = docIdOfChunk(chunkId);
  if (fromChunk && (!docId || docId === fromChunk)) {
    return readerHash({ docId: fromChunk, chunkId, excerpt });
  }
  if (docId && DOC_ID.test(docId)) return readerHash({ docId, excerpt });
  if (caseName && String(caseName).trim()) return readerHash({ caseName: String(caseName).trim() });
  return null;
}

/** The read request path for a target. */
export function readerQuery({ docId = null, caseName = null, chunkId = null, excerpt = null }) {
  const params = new URLSearchParams(docId ? { doc_id: docId } : { case: caseName });
  if (chunkId) params.set("chunk_id", chunkId);
  const text = cleanExcerpt(excerpt);
  if (text) params.set("excerpt", text);
  return `/judgments/read?${params.toString()}`;
}
