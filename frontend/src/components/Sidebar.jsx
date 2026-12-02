import { useEffect, useRef, useState } from "react";
import { APP_NAME } from "../brand.js";
import { CORPUS } from "../evidence.js";
import Popover from "./Popover.jsx";

const ICONS = {
  search: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
      <circle cx="11" cy="11" r="6" />
      <path d="M20 20l-4.5-4.5" strokeLinecap="round" />
    </svg>
  ),
  question: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
      <path d="M5 5h14v10H10l-4 4v-4H5z" strokeLinejoin="round" />
    </svg>
  ),
  mapping: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
      <path d="M4 7h10M4 17h16M14 4l3 3-3 3M10 14l-3 3 3 3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  ),
  upload: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
      <path d="M12 15V4m0 0L8 8m4-4 4 4M5 20h14" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  ),
  info: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
      <circle cx="12" cy="12" r="9" />
      <path d="M12 11v5M12 8h.01" strokeLinecap="round" />
    </svg>
  ),
  howItWorks: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
      <path d="M5 4.5h9.5L19 9v10.5H5z" strokeLinejoin="round" />
      <path d="M8.5 12.5h7M8.5 16h5" strokeLinecap="round" />
    </svg>
  ),
  logout: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
      <path d="M14 5H6v14h8M10 12h10m0 0-3-3m3 3-3 3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  ),
  menu: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
      <path d="M4 7h16M4 12h16M4 17h16" strokeLinecap="round" />
    </svg>
  ),
  close: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
      <path d="M6 6l12 12M18 6L6 18" strokeLinecap="round" />
    </svg>
  ),
  collapse: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
      <path d="M15 6l-6 6 6 6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  ),
  expand: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
      <path d="M9 6l6 6-6 6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  ),
};

const LABELS = { search: "Search", question: "Ask", mapping: "IPC ↔ BNS", upload: "Upload" };
const ROLE_WORDS = { lawyer: "Lawyer", judge: "Judge", student: "Student", public: "Public" };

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

  return (
    <>
      <nav className="sidebar-nav" aria-label="Main">
        {navGroupsFor(role).map((group) => (
          <div className="sidebar-group" key={group.label} role="group" aria-labelledby={`nav-${group.label}${inSheet ? "-sheet" : ""}`}>
            <p className="sidebar-group-label" id={`nav-${group.label}${inSheet ? "-sheet" : ""}`}>
              {group.label}
            </p>
            {group.items.map((id) => (
              <a
                key={id}
                href={`#${id}`}
                className="sidebar-link"
                aria-current={current === id ? "page" : undefined}
                title={!expanded ? LABELS[id] : undefined}
                onClick={(event) => {
                  event.preventDefault();
                  onNavigate(id);
                }}
              >
                {ICONS[id]}
                <span className="sidebar-label">{LABELS[id]}</span>
              </a>
            ))}
          </div>
        ))}
      </nav>

      <div className="sidebar-footer">
        <Popover
          title="What this collection covers"
          placement={inSheet ? "below" : "side"}
          triggerClassName={expanded ? "sidebar-scope" : "sidebar-scope sidebar-scope-icon"}
          triggerLabel={expanded ? undefined : `Collection: ${CORPUS.judgments} ${CORPUS.court} judgments. Details`}
          triggerContent={
            expanded ? (
              <>
                <strong>{CORPUS.judgments}</strong>
                <span>
                  {CORPUS.court} judgments · {CORPUS.sections} · pre-BNS
                </span>
              </>
            ) : (
              ICONS.info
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
          {!expanded && ICONS.howItWorks}
          <span className="sidebar-label">How it works</span>
        </a>

        <div className="sidebar-user">
          {expanded ? (
            <p className="sidebar-user-text">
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
            {ICONS.logout}
            {expanded && <span>Log out</span>}
          </button>
        </div>
      </div>
    </>
  );
}

export default function Sidebar({ activePage, onNavigate, auth, onLogout }) {
  const [pinnedOpen, setPinnedOpen] = useState(true);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuButtonRef = useRef(null);
  const sheetRef = useRef(null);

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
          {ICONS.menu}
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
                {ICONS.close}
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

      <aside className={`sidebar ${pinnedOpen ? "sidebar-expanded" : "sidebar-collapsed"}`} aria-label={APP_NAME}>
        <div className="sidebar-head">
          {pinnedOpen && <span className="sidebar-wordmark">{APP_NAME}</span>}
          <button
            type="button"
            className="sidebar-pin"
            onClick={() => setPinnedOpen((value) => !value)}
            aria-label={pinnedOpen ? "Collapse sidebar" : "Expand sidebar"}
            aria-expanded={pinnedOpen}
            title={pinnedOpen ? "Collapse sidebar" : "Expand sidebar"}
          >
            {pinnedOpen ? ICONS.collapse : ICONS.expand}
          </button>
        </div>
        <SidebarBody
          activePage={activePage}
          onNavigate={onNavigate}
          auth={auth}
          onLogout={onLogout}
          expanded={pinnedOpen}
          inSheet={false}
        />
      </aside>
    </>
  );
}
