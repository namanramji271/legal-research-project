import { useEffect, useRef, useState } from "react";
import { APP_NAME } from "../brand.js";
import { CORPUS } from "../evidence.js";
import Icon from "./Icon.jsx";
import Popover from "./Popover.jsx";

const NAV = {
  search: { label: "Search", icon: "search" },
  question: { label: "Ask", icon: "ask" },
  mapping: { label: "IPC ↔ BNS", icon: "mapping" },
  upload: { label: "Upload", icon: "upload" },
};
const ROLE_WORDS = { lawyer: "Lawyer", judge: "Judge", student: "Student", public: "Public" };

// Collapse choreography (CSS durations match): labels fade, then the width moves (and the reverse).
const LABEL_FADE_MS = 120;
const WIDTH_MS = 240;
const reducedMotion = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/** Nav groups for a role, in the role's order (shape-plan 1.3). Empty groups are dropped. */
function navGroupsFor(role) {
  const lawyerOrJudge = role === "lawyer" || role === "judge";
  const groups = [
    { label: "Research", items: lawyerOrJudge ? ["search", "question", "mapping"] : ["question", "mapping"] },
    { label: "Documents", items: lawyerOrJudge ? ["upload"] : [] },
  ];
  return groups.filter((group) => group.items.length > 0);
}

/** Compare and Counter-arguments are flows launched from Search: Search stays highlighted. */
function navIdFor(page) {
  return page === "compare" || page === "counter-arguments" ? "search" : page;
}

function ScopeDetails({ onHowItWorks }) {
  return (
    <>
      <p>
        {CORPUS.judgments} {CORPUS.court} of India judgments on murder, culpable homicide (IPC 299–304) and
        private defence (IPC 96–106), split into {CORPUS.passages} searchable passages. Built from the{" "}
        {CORPUS.sourceDatasets} datasets.
      </p>
      <p>
        <strong>Pre-BNS:</strong> every judgment was decided before the Bharatiya Nyaya Sanhita, so they cite IPC
        numbers. A BNS section you type is searched as its IPC number.
      </p>
      <p>
        <strong>Not covered:</strong> other offences, High Court judgments, and judgments under the BNS.
      </p>
      <a
        className="popover-more"
        href="#how-it-works"
        onClick={(event) => {
          event.preventDefault();
          onHowItWorks();
        }}
      >
        How it works →
      </a>
    </>
  );
}

function SidebarBody({ activePage, onNavigate, auth, onLogout, expanded, inSheet }) {
  const current = navIdFor(activePage);
  const role = auth?.role;
  const roleWord = ROLE_WORDS[role] || role || "";
  const suffix = inSheet ? "-sheet" : "";

  return (
    <>
      <nav className="sidebar-nav" aria-label="Main">
        {navGroupsFor(role).map((group) => (
          <div className="sidebar-group" key={group.label} role="group" aria-labelledby={`nav-${group.label}${suffix}`}>
            <p className="sidebar-group-label sidebar-fade" id={`nav-${group.label}${suffix}`}>
              {group.label}
            </p>
            {group.items.map((id) => (
              <a
                key={id}
                href={`#${id}`}
                className="sidebar-link"
                aria-current={current === id ? "page" : undefined}
                title={!expanded ? NAV[id].label : undefined}
                onClick={(event) => {
                  event.preventDefault();
                  onNavigate(id);
                }}
              >
                <Icon name={NAV[id].icon} />
                <span className="sidebar-label sidebar-fade">{NAV[id].label}</span>
              </a>
            ))}
          </div>
        ))}
      </nav>

      <div className="sidebar-footer">
        <Popover
          title="What this collection covers"
          placement={inSheet ? "inline" : "side"}
          triggerClassName={expanded ? "sidebar-scope" : "sidebar-scope sidebar-scope-icon"}
          triggerLabel={expanded ? undefined : `Collection: ${CORPUS.judgments} ${CORPUS.court} judgments. Details`}
          triggerContent={
            expanded ? (
              <span className="sidebar-scope-text sidebar-fade">
                <strong>{CORPUS.judgments}</strong>
                <span>
                  {CORPUS.court} judgments · {CORPUS.sections} · pre-BNS
                </span>
              </span>
            ) : (
              <Icon name="info" />
            )
          }
        >
          <ScopeDetails onHowItWorks={() => onNavigate("how-it-works")} />
        </Popover>

        <a
          href="#how-it-works"
          className="sidebar-quiet-link"
          aria-current={activePage === "how-it-works" ? "page" : undefined}
          title={!expanded ? "How it works" : undefined}
          onClick={(event) => {
            event.preventDefault();
            onNavigate("how-it-works");
          }}
        >
          {!expanded && <Icon name="book" />}
          <span className="sidebar-label sidebar-fade">How it works</span>
        </a>

        <div className="sidebar-user">
          {expanded ? (
            <p className="sidebar-user-text sidebar-fade">
              <span className="sidebar-username">{auth?.username || "User"}</span>
              <span className="sidebar-user-role">{roleWord}</span>
            </p>
          ) : (
            <span className="sidebar-user-initial" title={`${auth?.username || "User"} · ${roleWord}`} aria-hidden="true">
              {(auth?.username || "U").charAt(0).toUpperCase()}
            </span>
          )}
          <button
            type="button"
            className="sidebar-logout"
            onClick={onLogout}
            title={!expanded ? "Log out" : undefined}
            aria-label={!expanded ? "Log out" : undefined}
          >
            <Icon name="logout" />
            {expanded && <span className="sidebar-fade">Log out</span>}
          </button>
        </div>
      </div>
    </>
  );
}

export default function Sidebar({ activePage, onNavigate, auth, onLogout }) {
  // `expanded` drives the width and which markup is shown; `labelsShown` drives the label fade.
  const [expanded, setExpanded] = useState(true);
  const [labelsShown, setLabelsShown] = useState(true);
  const [menuOpen, setMenuOpen] = useState(false);
  const timerRef = useRef(null);
  const menuButtonRef = useRef(null);
  const sheetRef = useRef(null);

  useEffect(() => () => clearTimeout(timerRef.current), []);

  function togglePinned() {
    clearTimeout(timerRef.current);
    const instant = reducedMotion();
    if (expanded) {
      setLabelsShown(false); // labels fade out first, then the width shrinks
      timerRef.current = setTimeout(() => setExpanded(false), instant ? 0 : LABEL_FADE_MS);
    } else {
      setExpanded(true); // the width grows first, then the labels fade in
      timerRef.current = setTimeout(() => setLabelsShown(true), instant ? 0 : WIDTH_MS);
    }
  }

  // Phone menu sheet: modal while open. Focus moves in, Tab stays inside, Esc closes and returns focus.
  useEffect(() => {
    if (!menuOpen) return undefined;
    const sheet = sheetRef.current;
    const focusables = () =>
      Array.from(sheet?.querySelectorAll("a[href], button:not([disabled])") || []).filter(
        (node) => !node.closest("[hidden]"),
      );
    focusables()[0]?.focus();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    function onKey(event) {
      if (event.key === "Escape" && !event.defaultPrevented) {
        // A popover open inside the sheet handles Esc first (capture phase, preventDefault).
        setMenuOpen(false);
        menuButtonRef.current?.focus();
        return;
      }
      if (event.key !== "Tab") return;
      const nodes = focusables();
      if (nodes.length === 0) return;
      const first = nodes[0];
      const last = nodes[nodes.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = previousOverflow;
    };
  }, [menuOpen]);

  function navigateFromSheet(page) {
    setMenuOpen(false);
    onNavigate(page);
    menuButtonRef.current?.focus();
  }

  function logoutFromSheet() {
    setMenuOpen(false);
    onLogout();
  }

  return (
    <>
      <header className="topbar">
        <span className="topbar-wordmark">{APP_NAME}</span>
        <button
          type="button"
          className="topbar-menu"
          ref={menuButtonRef}
          aria-expanded={menuOpen}
          aria-controls="menu-sheet"
          onClick={() => setMenuOpen(true)}
        >
          <Icon name="menu" />
          <span>Menu</span>
        </button>
      </header>

      {menuOpen && (
        <div className="menu-backdrop" onClick={() => setMenuOpen(false)}>
          <div
            id="menu-sheet"
            className="menu-sheet"
            role="dialog"
            aria-modal="true"
            aria-label="Menu"
            ref={sheetRef}
            onClick={(event) => event.stopPropagation()}
          >
            <div className="menu-sheet-head">
              <span className="topbar-wordmark">{APP_NAME}</span>
              <button
                type="button"
                className="menu-sheet-close"
                onClick={() => {
                  setMenuOpen(false);
                  menuButtonRef.current?.focus();
                }}
              >
                <Icon name="close" />
                <span>Close</span>
              </button>
            </div>
            <SidebarBody
              activePage={activePage}
              onNavigate={navigateFromSheet}
              auth={auth}
              onLogout={logoutFromSheet}
              expanded
              inSheet
            />
          </div>
        </div>
      )}

      <aside
        className={`sidebar ${expanded ? "sidebar-expanded" : "sidebar-collapsed"}`}
        data-labels={labelsShown && expanded ? "shown" : "hidden"}
        aria-label={APP_NAME}
      >
        <div className="sidebar-head">
          <span className="sidebar-wordmark sidebar-fade" aria-hidden={!expanded}>
            {APP_NAME}
          </span>
          <button
            type="button"
            className="sidebar-pin"
            onClick={togglePinned}
            aria-label={expanded ? "Collapse sidebar" : "Expand sidebar"}
            aria-expanded={expanded}
            title={expanded ? "Collapse sidebar" : "Expand sidebar"}
          >
            <Icon name={expanded ? "collapse" : "expand"} />
          </button>
        </div>
        <SidebarBody
          activePage={activePage}
          onNavigate={onNavigate}
          auth={auth}
          onLogout={onLogout}
          expanded={expanded}
          inSheet={false}
        />
      </aside>
    </>
  );
}
