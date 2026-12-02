import { useRef, useState } from "react";
import { opText } from "../diffText.js";

/** One side of a word diff from /mapping/detail: shared words, plus this side's own words marked and
 * the other side's words kept as invisible "ghosts" (an insertion or deletion mark, not a hole). */
function DiffLayer({ ops, side }) {
  return (
    <p className="lp-statute">
      {ops.map((o, i) => {
        const own = opText(o, side);
        const shown = own !== "";
        const marked = o.op === "removed" || o.op === "added";
        const cls = marked ? `lp-lens-${o.op}${shown ? "" : " is-ghost"}` : shown ? "" : "is-ghost";
        return (
          <span key={i}>
            {i > 0 ? " " : ""}
            <span className={cls || undefined} aria-hidden={shown ? undefined : "true"}>
              {shown ? own : o.text}
            </span>
          </span>
        );
      })}
    </p>
  );
}

/**
 * L8, the lens (DESIGN.md "Lens"): IPC 304 text with the BNS 105 wording inside a 62px ring that
 * follows the pointer, and a "Show BNS 105 wording" toggle for keyboard and touch. Data:
 * GET /mapping/detail/IPC/304 (official texts and the word diff, computed by the backend).
 */
export default function Lens({ detail }) {
  const [full, setFull] = useState(false);
  const [active, setActive] = useState(false);
  const stageRef = useRef(null);
  const frame = useRef(0);

  if (detail.status !== "ready" || !detail.data.diff) {
    return (
      <p className="lp-quiet-note">
        {detail.status === "loading"
          ? "Loading the official texts of IPC 304 and BNS 105…"
          : "The official texts are served by the LexBridge server, which isn’t answering right now."}
      </p>
    );
  }
  const d = detail.data;
  const ipc = d.mapping.ipc_section;
  const bns = d.mapping.bns_section;

  function move(event) {
    const stage = stageRef.current;
    const rect = stage.getBoundingClientRect();
    const x = event.clientX - rect.left;
    const y = event.clientY - rect.top;
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(() => {
      stage.style.setProperty("--lx", `${x}px`);
      stage.style.setProperty("--ly", `${y}px`);
    });
    setActive(true);
  }

  return (
    <div className="lp-lens">
      <div
        ref={stageRef}
        className={`lp-lens-stage${active ? " is-active" : ""}${full ? " is-full" : ""}`}
        onPointerMove={move}
        onPointerDown={move}
        onPointerLeave={() => setActive(false)}
      >
        <div className="lp-lens-layer lp-lens-ipc" aria-hidden={full ? "true" : undefined}>
          <DiffLayer ops={d.diff} side="ipc" />
        </div>
        <div className="lp-lens-layer lp-lens-bns" aria-hidden={full ? undefined : "true"}>
          <DiffLayer ops={d.diff} side="bns" />
        </div>
        <span className="lp-lens-ring" aria-hidden="true" />
        <span className="lp-lens-dot" aria-hidden="true" />
      </div>
      <div className="lp-lens-foot">
        <button type="button" className="lp-toggle" aria-pressed={full} onClick={() => setFull((v) => !v)}>
          {full ? `Show IPC ${ipc} wording` : `Show BNS ${bns} wording`}
        </button>
        <p className="lp-lens-key">
          <span>
            <i className="k-rem">life],</i>words only in IPC {ipc}
          </span>
          <span>
            <i className="k-add" aria-hidden="true" />
            where BNS {bns} adds words
          </span>
        </p>
      </div>
    </div>
  );
}
