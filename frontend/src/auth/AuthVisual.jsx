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

/** The word diff from /mapping/detail as one text: words the BNS dropped struck, words it added tinted. */
function ChangedText({ ops }) {
  return (
    <p className="av-text is-bns">
      {ops.map((o, i) => {
        // Shared words show the BNS side's punctuation; a clause label only on its side.
        if (o.op === "removed" || o.op === "added") {
          const Tag = o.op === "removed" ? "del" : "ins";
          return (
            <span key={i}>
              {i > 0 ? " " : ""}
              <Tag className={`av-${o.op}`}>{o.text}</Tag>
            </span>
          );
        }
        const own = opText(o, "bns");
        return own ? (
          <span key={i}>
            {i > 0 ? " " : ""}
            {own}
          </span>
        ) : null;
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
        </p>
      </div>
      <p className="av-source">Official texts: India Code. Word changes computed by {APP_NAME}.</p>
    </aside>
  );
}
