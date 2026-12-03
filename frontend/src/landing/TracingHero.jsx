import { useEffect, useRef, useState } from "react";
import { prefersReducedMotion } from "./motion.js";

const HOMICIDE = /^(299|300|301|302|303|304|304A)$/;

/**
 * L3-L5: the section-number row and the tracing-paper hero (DESIGN.md "Sliders"). The IPC 302 page
 * sits under a BNS 103(1) sheet revealed with clip-path. It follows the mouse over the stage, drags
 * with any pointer, or moves with the native range; it plays once after 700ms (1600ms ease-out);
 * reduced motion shows the mapped end state. Each IPC number in the row flips to its BNS number as
 * the sheet passes it. Texts and numbers come from /mapping/all and /mapping/detail/IPC/302.
 */
export default function TracingHero({ mapping, detail }) {
  const rows = mapping.status === "ready" ? mapping.data.rows.filter((r) => HOMICIDE.test(r.ipc_section)) : [];
  const d = detail.status === "ready" ? detail.data : null;
  const [cover, setCover] = useState(() => (prefersReducedMotion() ? 100 : 0));
  const stageRef = useRef(null);
  const interacted = useRef(false);
  const dragging = useRef(false);

  useEffect(() => {
    if (!d || prefersReducedMotion()) return undefined;
    let frame = 0;
    let start = 0;
    const step = (time) => {
      if (interacted.current) return;
      if (!start) start = time;
      const p = Math.min(1, (time - start) / 1600);
      setCover(Math.round((1 - (1 - p) ** 3) * 100));
      if (p < 1) frame = requestAnimationFrame(step);
    };
    const timer = setTimeout(() => {
      frame = requestAnimationFrame(step);
    }, 700);
    return () => {
      clearTimeout(timer);
      cancelAnimationFrame(frame);
    };
  }, [d]);

  function fromPointer(event) {
    const rect = stageRef.current.getBoundingClientRect();
    setCover(Math.round(Math.max(0, Math.min(100, ((event.clientX - rect.left) / rect.width) * 115))));
  }

  const t = cover / 100;
  const done = t >= 0.99;

  return (
    <div className="lp-tp" style={{ "--cover": t }}>
      <ol className="lp-tp-nums" aria-label="Homicide sections: IPC numbers and their BNS numbers">
        {rows.map((r, i) => (
          <li
            key={r.ipc_section}
            className={`lp-tp-num${r.ipc_section === "302" ? " is-focus" : ""}${(i + 0.5) / rows.length < t ? " is-mapped" : ""}`}
          >
            <span className="lp-tp-ipc" aria-hidden="true">{r.ipc_section}</span>
            <span className="lp-tp-bns" aria-hidden="true">{r.bns_section}</span>
            <span className="visually-hidden">
              IPC {r.ipc_section} is BNS {r.bns_section}, {r.ipc_title || r.title}
            </span>
          </li>
        ))}
      </ol>

      <div
        className={`lp-tp-stage${d ? "" : " is-loading"}`}
        ref={stageRef}
        onPointerDown={(event) => {
          interacted.current = true;
          dragging.current = true;
          event.currentTarget.setPointerCapture(event.pointerId);
          fromPointer(event);
        }}
        onPointerMove={(event) => {
          if (dragging.current || event.pointerType === "mouse") {
            interacted.current = true;
            fromPointer(event);
          }
        }}
        onPointerUp={() => {
          dragging.current = false;
        }}
        onPointerCancel={() => {
          dragging.current = false;
        }}
      >
        {d ? (
          <>
            <div className="lp-tp-page">
              <p className="lp-tp-code">Indian Penal Code, 1860 · section</p>
              <p className="lp-tp-giant">{d.ipc_text.section}</p>
              <p className="lp-tp-body">
                {d.ipc_text.title}. {d.ipc_text.text}
              </p>
            </div>
            <div className="lp-tp-sheet" aria-hidden="true">
              <p className="lp-tp-code">Bharatiya Nyaya Sanhita, 2023 · section</p>
              <p className="lp-tp-giant">{d.bns_text.section}</p>
              <p className="lp-tp-body">
                {d.bns_text.title}. {d.bns_text.text}
              </p>
            </div>
          </>
        ) : (
          <div className="lp-tp-page lp-tp-placeholder">
            <p className="lp-tp-code">
              {detail.status === "loading"
                ? "Loading the official texts…"
                : "The official texts are served by the LexBridge server, which isn’t answering right now."}
            </p>
          </div>
        )}
      </div>

      <input
        type="range"
        min="0"
        max="100"
        value={cover}
        className="lp-tp-range"
        aria-label="Show IPC 302 turning into BNS 103(1)"
        aria-valuetext={done ? "BNS 103(1) shown" : `${cover}% of the way from IPC 302 to BNS 103(1)`}
        disabled={!d}
        onChange={(event) => {
          interacted.current = true;
          setCover(Number(event.target.value));
        }}
      />
      <p className="visually-hidden" aria-live="polite">
        {d && done
          ? `BNS sheet in place: section ${d.ipc_text.section} of the IPC is section ${d.bns_text.section} of the BNS.`
          : ""}
      </p>
      <p className="lp-hint">
        Move across the panel, or use the slider: the BNS sheet slides over and every homicide section takes its new
        number.
      </p>
    </div>
  );
}
