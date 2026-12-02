import { useEffect, useId, useMemo, useRef, useState } from "react";
import { SectionChip } from "../components/SectionChip.jsx";
import StatusLine from "../components/StatusLine.jsx";
import { prefersReducedMotion } from "./motion.js";
import { coverageText, lookUpSection } from "./sectionLookup.js";

const EXAMPLES = ["103", "302", "304A", "34"];
const SETTLE_MS = 250; // results follow the typing once it pauses

/**
 * L6, "Try a section number" (shape-plan 4.6.1). Rows come from GET /mapping/all (`mapping`), so the
 * box and the IPC <-> BNS page share one table. Each line ends with a link that opens that section on
 * the IPC <-> BNS page after sign-in (`onOpenSection`). The answer panel keeps a fixed minimum height
 * and swaps in place, announced once through a polite, atomic live region.
 */
export default function SectionBox({ mapping, onOpenSection, onRetry, signedIn = false }) {
  const [value, setValue] = useState("103");
  // The answer follows `value` ~250ms after the last keystroke (or pill), then fades in; with
  // reduced motion it follows at once and the global rule removes the fade.
  const [shown, setShown] = useState("103");
  const inputRef = useRef(null);
  const id = useId();
  const ready = mapping.status === "ready";
  const result = useMemo(() => (ready ? lookUpSection(shown, mapping.data) : null), [ready, shown, mapping.data]);

  useEffect(() => {
    if (value === shown) return undefined;
    if (prefersReducedMotion()) {
      setShown(value);
      return undefined;
    }
    const timer = setTimeout(() => setShown(value), SETTLE_MS);
    return () => clearTimeout(timer);
  }, [value, shown]);
  const coverage = ready ? coverageText(mapping.data.rows) : "IPC homicide and private-defence sections";

  function fill(number) {
    setValue(number);
    inputRef.current?.focus();
  }

  return (
    <section className="lp-secbox" aria-labelledby={`${id}-title`}>
      <div className="lp-secbox-ask">
        <h2 id={`${id}-title`}>Try a section number</h2>
        <p className="lp-secbox-lede">Type a number to see what it means in each code. No sign-in needed.</p>
        <form
          className="lp-secbox-form"
          role="search"
          aria-label="Look up a section number in both codes"
          onSubmit={(event) => event.preventDefault()}
        >
          <label htmlFor={`${id}-input`} className="lp-secbox-label">Section number</label>
          <input
            id={`${id}-input`}
            ref={inputRef}
            className="lp-secbox-input"
            type="text"
            inputMode="text"
            autoComplete="off"
            spellCheck="false"
            maxLength={12}
            placeholder="103"
            value={value}
            onChange={(event) => setValue(event.target.value)}
            aria-describedby={`${id}-hint`}
          />
        </form>
        <p id={`${id}-hint`} className="lp-secbox-hint">
          A number such as 103, 302 or 304A. Covers {coverage}.
        </p>
        <div className="lp-secbox-examples" role="group" aria-label="Example numbers">
          <span>Examples:</span>
          {EXAMPLES.map((n) => (
            <button key={n} type="button" className="lp-secbox-ex" onClick={() => fill(n)}>
              {n}
            </button>
          ))}
        </div>
      </div>

      <div className="lp-secbox-out" aria-live="polite" aria-atomic="true">
        {mapping.status === "loading" && <p className="lp-secbox-wait">Loading the mapping table…</p>}
        {mapping.status === "unavailable" && (
          <StatusLine
            level="notice"
            word="Not available right now."
            action={
              <button type="button" className="lp-text-button" onClick={onRetry}>
                Try again
              </button>
            }
          >
            The section table is served by the LexBridge server, which isn’t answering at the moment.
          </StatusLine>
        )}
        {result && (
          <div className="lp-secbox-result" key={shown}>
            <SectionResult result={result} onOpenSection={onOpenSection} signedIn={signedIn} />
          </div>
        )}
      </div>
    </section>
  );
}

function SectionResult({ result, onOpenSection, signedIn }) {
  if (result.kind === "empty") {
    return <p className="lp-secbox-wait">Type a section number, or pick an example.</p>;
  }
  if (result.kind === "invalid") {
    return (
      <StatusLine level="info">
        Type a section number such as 103 or 304A. Letters other than a final A–Z are not section numbers.
      </StatusLine>
    );
  }
  if (result.kind === "none") {
    return (
      <StatusLine level="notice" word="Not in this tool.">
        Section {result.number} is not among the {result.count} sections this tool maps ({result.coverage}).
      </StatusLine>
    );
  }
  return (
    <>
      {result.collision && (
        <StatusLine level="caution" word="Collision:" className="lp-secbox-collision">
          section {result.number} means different things in the two codes.
        </StatusLine>
      )}
      <dl className="lp-secbox-list">
        {result.lines.map((line) => (
          <div
            key={line.code}
            className={`lp-secbox-row lp-secbox-${line.code.toLowerCase()}${line.title ? "" : " is-none"}`}
          >
            <dt>
              <SectionChip code={line.code} number={line.section} />
            </dt>
            <dd>
              {line.title ? (
                <span className="lp-secbox-title">{line.title}</span>
              ) : (
                <span className="lp-secbox-unmapped">Not among the {line.code} sections this tool maps.</span>
              )}
              {line.mapped ? (
                <button
                  type="button"
                  className="lp-secbox-link"
                  onClick={() => onOpenSection({ code: line.code, section: line.section })}
                  aria-label={`${line.code} ${line.section} is ${line.other} ${line.otherSection}: open in IPC ↔ BNS${signedIn ? "" : " (sign in first)"}`}
                >
                  <SectionChip code={line.code} number={line.section} />
                  <span className="sec-badge-arrow" aria-hidden="true">→</span>
                  <SectionChip code={line.other} number={line.otherSection} />
                  <span className="lp-secbox-open" aria-hidden="true">Open in IPC ↔ BNS</span>
                </button>
              ) : (
                line.title && <span className="lp-secbox-unmapped">Not mapped in this tool.</span>
              )}
            </dd>
          </div>
        ))}
      </dl>
    </>
  );
}
