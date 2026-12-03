import { Redline } from "../components/MappingParts.jsx";

/**
 * The landing page's exhibit: the real IPC 304 -> BNS 105 redline from GET /mapping/detail/IPC/304,
 * the same component the IPC <-> BNS page uses (struck = only in IPC, tinted = only in BNS, a
 * Changes list under it). It replaced the lens (L8). Nothing here is written by hand.
 */
export default function LandingRedline({ detail }) {
  if (detail.status !== "ready" || !detail.data?.mapping) {
    return (
      <p className="lp-quiet-note">
        {detail.status === "loading"
          ? "Loading the official texts of IPC 304 and BNS 105…"
          : "The official texts are served by the LexBridge server, which isn’t answering right now."}
      </p>
    );
  }
  return (
    <div className="lp-redline">
      <Redline result={detail.data} />
    </div>
  );
}
