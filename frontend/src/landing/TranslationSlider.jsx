import { useEffect, useRef, useState } from "react";
import Icon from "../components/Icon.jsx";
import { CONSISTENCY } from "../evidence.js";
import { splitCase } from "./motion.js";

function Pane({ list, side, query, retrievalQuery, keySection, bns }) {
  const hits = list.filter((r) => (r.ipc_sections || []).includes(keySection)).length;
  const tag = side === "off" ? "Translation off" : "Translation on";
  const head = side === "off" ? `Searched “${query}” as written` : `Searched as “${retrievalQuery}”`;
  const sub =
    side === "off"
      ? `${hits} of ${list.length} results list IPC 103, private defence of property: the number matched its IPC meaning.`
      : `${hits} of ${list.length} results list IPC ${keySection}, murder: the section BNS ${bns} replaced.`;
  return (
    <div className={`lp-ts-pane lp-ts-${side}`} role="group" aria-label={`${tag}. ${head}. ${sub}`}>
      <p className="lp-ts-tag">{tag}</p>
      <p className="lp-ts-head">{head}</p>
      <p className="lp-ts-sub">{sub}</p>
      <ol className="lp-ts-list">
        {list.map((r) => {
          const { title } = splitCase(r.case_name);
          return (
            <li key={r.case_name} className="lp-ts-item">
              <span className="lp-ts-name" title={title}>
                {title}
              </span>
              <span className="lp-ts-meta">
                <span>{r.year}</span>
                <span>· IPC</span>
                {(r.ipc_sections || []).map((s) => (
                  <span key={s} className={`lp-ts-sec${s === keySection ? " is-key" : ""}`}>
                    {s}
                  </span>
                ))}
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

/**
 * L9, "BNS 103 is murder. IPC 103 is not." Two fixed panes of real top-5 results for "Section 103 BNS"
 * (GET /landing/showcase, production BM25 retrieval) with translation off and on, stacked in one grid
 * cell; the "on" pane is revealed with clip-path, so nothing reflows. Only the round handle drags
 * (pointer capture, rAF); the divider is a slider with arrows, Shift, Page Up/Down, Home/End.
 * Without the server it falls back to the recorded consistency count (evidence.js).
 */
export default function TranslationSlider({ showcase }) {
  // On a phone the two panes can't be read half and half: start with "translation off" fully
  // shown and the handle at the right edge, ready to drag left.
  const [split, setSplit] = useState(() =>
    typeof window !== "undefined" && window.matchMedia?.("(max-width: 640px)").matches ? 100 : 50
  );
  const [dragging, setDragging] = useState(false);
  const stageRef = useRef(null);
  const rectRef = useRef(null);
  const pending = useRef(null);
  const frame = useRef(0);

  useEffect(() => () => cancelAnimationFrame(frame.current), []);

  const t = showcase.status === "ready" ? showcase.data.translation : null;
  if (!t || !t.off?.length || !t.on?.length) {
    return (
      <p className="lp-quiet-note">
        {showcase.status === "loading"
          ? "Loading real search results…"
          : `Recorded result: asked with BNS numbers and with IPC numbers, ${CONSISTENCY.withTranslation} of ${CONSISTENCY.total} questions returned the same top 5 judgments with translation, against ${CONSISTENCY.withoutTranslation} of ${CONSISTENCY.total} without.`}
      </p>
    );
  }
  const tr = t.translations[0];

  function set(value) {
    pending.current = Math.max(0, Math.min(100, value));
    if (!frame.current) {
      frame.current = requestAnimationFrame(() => {
        frame.current = 0;
        setSplit(pending.current);
      });
    }
  }

  function onKeyDown(event) {
    const step = event.shiftKey ? 10 : 2;
    const keys = {
      ArrowLeft: split - step,
      ArrowDown: split - step,
      ArrowRight: split + step,
      ArrowUp: split + step,
      PageDown: split - 10,
      PageUp: split + 10,
      Home: 0,
      End: 100,
    };
    if (!(event.key in keys)) return;
    event.preventDefault();
    setSplit(Math.max(0, Math.min(100, keys[event.key])));
  }

  const rounded = Math.round(split);
  return (
    <div className="lp-ts">
      <div ref={stageRef} className={`lp-ts-stage${dragging ? " is-dragging" : ""}`} style={{ "--split": `${split}%` }}>
        <Pane list={t.off} side="off" query={t.query} retrievalQuery={t.retrieval_query} keySection="103" bns={tr.bns} />
        <Pane list={t.on} side="on" query={t.query} retrievalQuery={t.retrieval_query} keySection={tr.ipc} bns={tr.bns} />
        <div
          className="lp-ts-divider"
          role="slider"
          tabIndex={0}
          aria-orientation="horizontal"
          aria-label="Divider between translation off (left) and translation on (right)"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={rounded}
          aria-valuetext={`${rounded}% translation off, ${100 - rounded}% translation on`}
          onKeyDown={onKeyDown}
          onPointerDown={(event) => {
            if (event.pointerType === "mouse" && event.button !== 0) return;
            event.preventDefault();
            rectRef.current = stageRef.current.getBoundingClientRect();
            event.currentTarget.setPointerCapture(event.pointerId);
            setDragging(true);
          }}
          onPointerMove={(event) => {
            if (!dragging) return;
            const rect = rectRef.current;
            set(((event.clientX - rect.left) / rect.width) * 100);
          }}
          onPointerUp={() => setDragging(false)}
          onPointerCancel={() => setDragging(false)}
          onLostPointerCapture={() => setDragging(false)}
        >
          <span className="lp-ts-grip">
            <Icon name="grip" />
          </span>
        </div>
      </div>
      <p className="lp-ts-note">
        Drag the round handle, or focus it and use the arrow keys. Real top-5 results from this collection (BM25 +
        stopwords). {tr.note}.
      </p>
    </div>
  );
}
