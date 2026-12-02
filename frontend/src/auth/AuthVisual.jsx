import { useEffect, useState } from "react";
import { APP_NAME } from "../brand.js";
import Icon from "../components/Icon.jsx";
import { opText } from "../diffText.js";
import { AUTH_PAIRS, useDetailPairs } from "../landing/useLandingData.js";
import { prefersReducedMotion } from "../landing/motion.js";

/**
 * Optional photo behind the panel. Leave null: the panel is built from project data only. To add one
 * real photo later, import it and set e.g. { src: photoUrl, alt: "" } (decorative: alt stays empty);
 * it sits under the navy field at low opacity and never replaces the text. No stock photos, gavels,
 * scales or marble (shape-plan 4.5).
 */
export const AUTH_PHOTO = null;

const STEP_MS = 6000; // one pair: IPC wording, then it turns into the BNS wording, then the next pair
const TURN_MS = 1700;

/** The word diff from /mapping/detail, as one text that turns from the IPC wording into the BNS one. */
function TurningText({ ops, phase }) {
  return (
    <p className={`av-text is-${phase}`}>
      {ops.map((o, i) => {
        // Shared words show each side's own punctuation; a clause label only on its side.
        if (o.op === "removed" || o.op === "added") {
          return (
            <span key={i} className={`av-${o.op}`}>
              {i > 0 ? " " : ""}
              {o.text}
            </span>
          );
        }
        const own = opText(o, phase);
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
 * The interactive panel beside the sign-in form: real IPC sections turning into their BNS sections,
 * removed words in ochre, added words in petrol (GET /mapping/detail for four short pairs). Cycles on
 * its own, pauses on hover or keyboard focus, and has previous / pause / next buttons. With reduced
 * motion it starts paused on the BNS wording. On a phone it shrinks to a short strip above the form.
 */
export default function AuthVisual({ onBack }) {
  const pairs = useDetailPairs(AUTH_PAIRS);
  const reduced = prefersReducedMotion();
  const [index, setIndex] = useState(0);
  const [phase, setPhase] = useState(reduced ? "bns" : "ipc");
  const [paused, setPaused] = useState(reduced);
  const [hovered, setHovered] = useState(false);
  const [announce, setAnnounce] = useState(false);
  const count = pairs?.length || 0;
  const running = count > 0 && !paused && !hovered;

  useEffect(() => {
    if (!running) return undefined;
    const turn = setTimeout(() => setPhase("bns"), TURN_MS);
    const next = setTimeout(() => {
      setAnnounce(false);
      setPhase("ipc");
      setIndex((i) => (i + 1) % count);
    }, STEP_MS);
    return () => {
      clearTimeout(turn);
      clearTimeout(next);
    };
  }, [running, index, count]);

  function go(delta) {
    setAnnounce(true);
    setIndex((i) => (i + delta + count) % count);
    setPhase(paused || reduced ? "bns" : "ipc");
  }

  const d = count ? pairs[index % count] : null;

  return (
    <aside
      className={`av${AUTH_PHOTO ? " has-photo" : ""}`}
      aria-label="How sections changed from IPC to BNS"
      onPointerEnter={() => setHovered(true)}
      onPointerLeave={() => setHovered(false)}
      onFocus={() => setHovered(true)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setHovered(false);
      }}
    >
      {AUTH_PHOTO && <img className="av-photo" src={AUTH_PHOTO.src} alt={AUTH_PHOTO.alt || ""} />}
      <div className="av-top">
        <button type="button" className="av-back" onClick={onBack}>
          <Icon name="back" />
          <span className="av-wordmark">{APP_NAME}</span>
        </button>
      </div>

      <p className="av-claim">The number changed. The precedent didn’t.</p>

      <div className="av-stage">
        {d ? (
          <figure className="av-pair" key={d.mapping.ipc_section} aria-live={announce ? "polite" : "off"}>
            <figcaption className="av-head">
              <span className="av-num av-num-ipc">
                <small>IPC</small>
                {d.mapping.ipc_section}
              </span>
              <Icon name="arrow" className="av-arrow" />
              <span className={`av-num av-num-bns${phase === "bns" ? " is-on" : ""}`}>
                <small>BNS</small>
                {d.mapping.bns_section}
              </span>
              <span className="av-title">{d.mapping.title}</span>
            </figcaption>
            <TurningText ops={d.diff} phase={phase} />
            <p className="visually-hidden">
              IPC {d.mapping.ipc_section} is BNS {d.mapping.bns_section}.{" "}
              {d.diff_stats.removed} words removed and {d.diff_stats.added} added.
            </p>
          </figure>
        ) : (
          <p className="av-wait">{pairs ? "Official texts unavailable right now." : "Loading official texts…"}</p>
        )}
      </div>

      <div className="av-foot">
        <p className="av-key" aria-hidden="true">
          <span>
            <i className="av-k-rem" />IPC words the BNS dropped
          </span>
          <span>
            <i className="av-k-add" />words the BNS added
          </span>
        </p>
        {count > 0 && (
          <div className="av-controls" role="group" aria-label="Section pairs">
            <button type="button" className="av-ctl" onClick={() => go(-1)} aria-label="Previous pair">
              <Icon name="back" />
            </button>
            <button
              type="button"
              className="av-ctl"
              onClick={() => {
                setPaused((p) => !p);
                if (!paused) setPhase("bns");
              }}
              aria-label={paused ? "Play" : "Pause"}
              aria-pressed={paused}
            >
              <Icon name={paused ? "play" : "pause"} />
            </button>
            <button type="button" className="av-ctl" onClick={() => go(1)} aria-label="Next pair">
              <Icon name="forward" />
            </button>
            <span className="av-count" aria-hidden="true">
              {(index % count) + 1} / {count}
            </span>
          </div>
        )}
      </div>
      <p className="av-source">Official texts: India Code. Word changes computed by {APP_NAME}.</p>
    </aside>
  );
}
