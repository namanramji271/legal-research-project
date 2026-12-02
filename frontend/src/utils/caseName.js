// Display-only formatting of corpus case names ("ABID versus STATE OF U. P. [1990] 1 S.C.R. 12").
// The raw name stays the key for every API call; only what is printed changes.
//  - The reported citation ("[1990] 1 S.C.R. 12") is split off and printed as written.
//  - Only ALL-CAPS words are title-cased; mixed-case words are left as written.
//  - Kept as written: initials with inner periods (U.P., M.P., A.P., Cr.L.J.), short dotted forms
//    (AP.), known abbreviations (AIR, SCC, SCR, CBI, ...), two-letter capitals (KM, SC), roman
//    numerals (II, IV, XIV), "v." / "vs.".
//  - Dotted word abbreviations of 3+ letters are title-cased like words (ANR. -> Anr., SMT. -> Smt.).
//  - "versus" prints as "v." (as on the landing page); short joining words are lower case, except
//    first and right after "v." / "&" / "@" (a new party name starts there).

const ABBREVIATIONS = new Set([
  "AIR", "SCC", "SCR", "SCALE", "CRLJ", "CBI", "NCT", "NDPS", "UP", "MP", "AP", "UT", "NIA", "CID", "ED", "PS",
  "SI", "ASI", "DSP", "SP", "SHO", "IPC", "CRPC", "BNS", "UOI", "LRS", "HUF", "PW", "DW", "TADA", "POTA",
]);
const SMALL_WORDS = new Set(["of", "and", "the", "in", "by", "for", "at", "on", "to", "through", "alias", "a", "an", "or"]);
const ROMAN = /^(?=[IVXLCDM]+$)M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$/;

const PARTY_START = new Set(["v.", "vs.", "vs", "versus", "&", "@"]);

function formatWord(word, isFirst) {
  // Split leading/trailing punctuation: "(DELHI" -> "(", "DELHI", "".
  const match = /^([^A-Za-z0-9]*)(.*?)([^A-Za-z0-9.]*)$/.exec(word);
  const [, lead, core, trail] = match;
  if (!core) return word;
  const lower = core.toLowerCase();
  if (lower === "v." || lower === "vs." || lower === "vs") return `${lead}${lower}${trail}`;
  if (lower === "versus") return `${lead}v.${trail}`;
  // Initials (U.P., Cr.L.J.) and short dotted forms (AP.) as written; "ANR." / "SMT." are words.
  if (core.includes(".") && !/^[A-Z]{3,}\.$/.test(core)) return word;
  if (/^[A-Z]{3,}\.$/.test(core) && ABBREVIATIONS.has(core.slice(0, -1))) return word;
  if (core !== core.toUpperCase() || !/[A-Z]/.test(core)) return word; // already mixed case or no letters
  if (ABBREVIATIONS.has(core) || ROMAN.test(core)) return word;
  // Two-letter capitals that aren't joining words are initials or court codes (KM, SC): as written.
  if (core.length <= 2 && !SMALL_WORDS.has(lower)) return word;
  if (!isFirst && SMALL_WORDS.has(lower)) return `${lead}${lower}${trail}`;
  const titled = lower.replace(/(^|[-'&@/])([a-z])/g, (m, sep, ch) => sep + ch.toUpperCase());
  return `${lead}${titled}${trail}`;
}

/** "ABID versus STATE OF U. P." -> "Abid v. State of U. P." (display only). */
export function displayCaseTitle(title) {
  const words = String(title || "").trim().split(/\s+/);
  return words.map((w, i) => formatWord(w, i === 0 || PARTY_START.has(words[i - 1].toLowerCase()))).join(" ");
}

/** { title, cite } with the title formatted for display and the citation as written. */
export function splitCaseName(name) {
  const raw = String(name || "");
  const match = /^(.*?)\s*(\[\d{4}\].*)$/.exec(raw);
  const title = match ? match[1] : raw;
  return { title: displayCaseTitle(title), cite: match ? match[2].trim() : "" };
}
