import { APP_NAME } from "../brand.js";
import Icon from "../components/Icon.jsx";
import { opText } from "../diffText.js";
import { AUTH_PAIRS, useDetailPairs } from "../landing/useLandingData.js";

/**
 * Optional photo behind the panel. Leave null: the panel is built from project data only. To add one
 * real photo later, import it and set e.g. { src: photoUrl, alt: "" } (decorative: alt stays empty);
 * it sits under the navy field at low opacity and never replaces the text. No stock photos, gavels,
 * scales or marble (shape-plan 4.5).
 */
export const AUTH_PHOTO = null;

// IPC clause labels ("First.—", "Secondly.—") and BNS ones ("(a)", "(b)"), and a bare section number
// in a cross-reference ("99," -> "37,"): renumbering, not a change in wording.
const IPC_LABEL = /^(First|Secondly|Thirdly|Fourthly|Fifthly|Sixthly|Seventhly|Eighthly|Ninthly|Tenthly)\.\s*[—-]\s*/;
const BNS_LABEL = /^\([a-z]{1,4}\)\s*/;
const SECTION_REF = /^\d+[A-Z]?[,.;]?$/;

const words = (text) => text.split(/\s+/).filter(Boolean);
const same = (a, b) => a.toLowerCase() === b.toLowerCase();

/**
 * One removed op and the added op after it, split for display (fix/security UI note): the clause label
 * and words that differ only in case are shown plain; only the words that really changed are struck or
 * tinted. Returns [{ kind: "label" | "same" | "removed" | "added", text }].
 */
function refinePair(removed, added) {
  if (SECTION_REF.test(removed.trim()) && SECTION_REF.test(added.trim())) {
    return [{ kind: "label", text: added }];
  }
  const label = (added.match(BNS_LABEL) || [""])[0];
  const oldWords = words(removed.replace(IPC_LABEL, ""));
  const newWords = words(added.replace(BNS_LABEL, ""));
  let head = 0;
  while (head < oldWords.length && head < newWords.length && same(oldWords[head], newWords[head])) head += 1;
  let tail = 0;
  while (tail < oldWords.length - head && tail < newWords.length - head &&
         same(oldWords[oldWords.length - 1 - tail], newWords[newWords.length - 1 - tail])) tail += 1;
  const parts = [];
  if (label) parts.push({ kind: "label", text: label.trim() });
  if (head) parts.push({ kind: "same", text: newWords.slice(0, head).join(" ") });
  const gone = oldWords.slice(head, oldWords.length - tail).join(" ");
  const put = newWords.slice(head, newWords.length - tail).join(" ");
  if (gone) parts.push({ kind: "removed", text: gone });
  if (put) parts.push({ kind: "added", text: put });
  if (tail) parts.push({ kind: "same", text: newWords.slice(newWords.length - tail).join(" ") });
  return parts;
}

/** The ops as display parts: plain words, quiet renumbering, and the real removals and additions. */
function displayParts(ops) {
  const parts = [];
  for (let i = 0; i < ops.length; i += 1) {
    const o = ops[i];
    const next = ops[i + 1];
    if (o.op === "removed" && next?.op === "added") {
      parts.push(...refinePair(o.text, next.text));
      i += 1;
    } else if (o.op === "removed" || o.op === "added") {
      parts.push({ kind: o.op, text: o.text });
    } else {
      const own = opText(o, "bns");
      if (own) parts.push({ kind: "same", text: own });
    }
  }
  return parts;
}

/** The word diff from /mapping/detail as one text: words the BNS dropped struck, words it added
 * tinted, renumbering (clause labels, cross-referenced section numbers, case only) plain and quiet. */
function ChangedText({ ops }) {
  return (
    <p className="av-text is-bns">
      {displayParts(ops).map((part, i) => {
        const gap = i > 0 ? " " : "";
        if (part.kind === "removed" || part.kind === "added") {
          const Tag = part.kind === "removed" ? "del" : "ins";
          return (
            <span key={i}>
              {gap}
              <Tag className={`av-${part.kind}`}>{part.text}</Tag>
            </span>
          );
        }
        return (
          <span key={i} className={part.kind === "label" ? "av-label" : undefined}>
            {gap}
            {part.text}
          </span>
        );
      })}
    </p>
  );
}

/**
 * The panel beside the sign-in form: one real example, IPC 103 turned into BNS 41 (GET
 * /mapping/detail; private defence of property: "after sunset and before sunrise", "explosive substance").
 * Static: no carousel, nothing moves. Below 640px only the wordmark row is shown, so the form comes
 * first.
 */
export default function AuthVisual({ onBack }) {
  const pairs = useDetailPairs(AUTH_PAIRS);
  const d = pairs?.[0] || null;

  return (
    <aside className={`av${AUTH_PHOTO ? " has-photo" : ""}`} aria-label="How a section changed from IPC to BNS">
      {AUTH_PHOTO && <img className="av-photo" src={AUTH_PHOTO.src} alt={AUTH_PHOTO.alt || ""} />}
      <div className="av-top">
        <button type="button" className="av-back" onClick={onBack}>
          <Icon name="back" />
          <span className="av-wordmark">{APP_NAME}</span>
        </button>
      </div>

      <p className="av-claim">The number changed. Most of the precedent didn’t.</p>

      <div className="av-stage">
        {d ? (
          <figure className="av-pair">
            <figcaption className="av-head">
              <span className="av-num av-num-ipc">
                <small>IPC</small>
                {d.mapping.ipc_section}
              </span>
              <Icon name="arrow" className="av-arrow" />
              <span className="av-num av-num-bns is-on">
                <small>BNS</small>
                {d.mapping.bns_section}
              </span>
              <span className="av-title">{d.mapping.title}</span>
            </figcaption>
            <ChangedText ops={d.diff} />
          </figure>
        ) : (
          <p className="av-wait">{pairs ? "Official texts unavailable right now." : "Loading official texts…"}</p>
        )}
      </div>

      <div className="av-foot">
        <p className="av-key">
          <span>
            <i className="av-k-rem" aria-hidden="true" />
            struck: in the IPC, dropped by the BNS
          </span>
          <span>
            <i className="av-k-add" aria-hidden="true" />
            tinted: added by the BNS
          </span>
          <span>renumbered clauses and cross-references shown plain</span>
        </p>
      </div>
      <p className="av-source">Official texts: India Code. Word changes computed by {APP_NAME}.</p>
    </aside>
  );
}
