import { useEffect, useRef, useState } from "react";
import ChangeRole from "./ChangeRole.jsx";
import { APP_NAME } from "../brand.js";
import { CORPUS } from "../evidence.js";
import Icon from "./Icon.jsx";
import Popover from "./Popover.jsx";

const NAV = {
  search: { label: "Search", icon: "search" },
  question: { label: "Ask", icon: "ask" },
  mapping: { label: "IPC ↔ BNS", icon: "mapping" },
  upload: { label: "Upload", icon: "upload" },
  research: { label: "My research", icon: "folder" },
};
const ROLE_WORDS = { lawyer: "Lawyer", judge: "Judge", student: "Student", public: "Public" };

/** Nav groups for a role, in the role's order (shape-plan 1.3). Empty groups are dropped. */
function navGroupsFor(role) {
  const lawyerOrJudge = role === "lawyer" || role === "judge";
  const groups = [
    { label: "Research", items: lawyerOrJudge ? ["search", "question", "mapping"] : ["question", "mapping"] },
    { label: "Documents", items: lawyerOrJudge ? ["upload"] : [] },
    { label: "Saved", items: ["research"] },
  ];
  return groups.filter((group) => group.items.length > 0);
}

/** "Ctrl K", or "⌘K" on macOS (shape-plan 4.6.2: the shortcut is shown on the button). */
const IS_MAC = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || "");
const SHORTCUT = IS_MAC ? "⌘K" : "Ctrl K";

function JumpButton({ expanded, onJump }) {
  return (
    <button
      type="button"
      className={expanded ? "sidebar-jump" : "sidebar-icon-button sidebar-jump-icon"}
      onClick={onJump}
      aria-keyshortcuts={IS_MAC ? "Meta+K" : "Control+K"}
      aria-label={expanded ? undefined : `Jump to… (${SHORTCUT})`}
      title={expanded ? undefined : `Jump to… (${SHORTCUT})`}
    >
      <Icon name="search" />
      {expanded && (
        <>
          <span className="sidebar-jump-text">Jump to…</span>
          <kbd className="sidebar-kbd hide-on-touch">{SHORTCUT}</kbd>
        </>
      )}
    </button>
  );
}

/** Compare and Counter-arguments are flows launched from Search: Search stays highlighted. */
function navIdFor(page) {
  return page === "compare" || page === "counter-arguments" ? "search" : page;
}

function ScopeDetails({ onHowItWorks }) {
  return (
    <>
      <p>{CORPUS.scopeShort}</p>
      <p>
        {CORPUS.citesIpc} a BNS section you type is searched as its IPC number. Split into {CORPUS.passages}{" "}
        searchable passages; source: {CORPUS.source}.
      </p>
      <p>
        <strong>Not covered:</strong> other offences, High Court judgments, and offences tried under the BNS.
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

function SidebarBody({ activePage, onNavigate, auth, onLogout, onChangeRole, expanded, inSheet, onJump }) {
  const current = navIdFor(activePage);
  const role = auth?.role;
  const roleWord = ROLE_WORDS[role] || role || "";
  const suffix = inSheet ? "-sheet" : "";

  return (
    <>
      {onJump && <JumpButton expanded={expanded} onJump={onJump} />}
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
          triggerClassName={expanded ? "sidebar-scope" : "sidebar-icon-button"}
          triggerLabel={expanded ? undefined : `Collection: ${CORPUS.judgments} ${CORPUS.court} judgments. Details`}
          triggerContent={
            expanded ? (
              <span className="sidebar-scope-text">
                <strong>{CORPUS.judgments}</strong>
                <span>
                  {CORPUS.court} judgments · {CORPUS.label}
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
          className={expanded ? "sidebar-quiet-link" : "sidebar-icon-button"}
          aria-current={activePage === "how-it-works" ? "page" : undefined}
          aria-label={!expanded ? "How it works" : undefined}
          title={!expanded ? "How it works" : undefined}
          onClick={(event) => {
            event.preventDefault();
            onNavigate("how-it-works");
          }}
        >
          {expanded ? "How it works" : <Icon name="book" />}
        </a>

        <div className="sidebar-user">
          {expanded ? (
            <div className="sidebar-user-text">
              <span className="sidebar-username">{auth?.username || "User"}</span>
              <span className="sidebar-user-role">{roleWord}</span>
              {onChangeRole && (
                <ChangeRole key={auth?.role} currentRole={auth?.role} onChangeRole={onChangeRole} inSheet={inSheet} />
              )}
            </div>
          ) : (
            <>
              <span className="sidebar-user-initial" title={`${auth?.username || "User"} · ${roleWord}`} aria-hidden="true">
                {(auth?.username || "U").charAt(0).toUpperCase()}
              </span>
              <span className="visually-hidden">
                {auth?.username || "User"}, {roleWord}
              </span>
            </>
          )}
          <button
            type="button"
            className={expanded ? "sidebar-logout" : "sidebar-icon-button"}
            onClick={onLogout}
            title={!expanded ? "Log out" : undefined}
            aria-label={!expanded ? "Log out" : undefined}
          >
            <Icon name="logout" />
            {expanded && <span>Log out</span>}
          </button>
        </div>
      </div>
    </>
  );
}

export default function Sidebar({ activePage, onNavigate, auth, onLogout, onChangeRole, onHome, onJump }) {
  // Pin / unpin. Width and label fade run together in CSS (no waits); reduced motion makes both instant.
  const [expanded, setExpanded] = useState(true);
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
        <button type="button" className="topbar-wordmark wordmark-button" onClick={onHome} title="Home page">
          {APP_NAME}
        </button>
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
              <button
                type="button"
                className="topbar-wordmark wordmark-button"
                onClick={() => {
                  setMenuOpen(false);
                  onHome();
                }}
                title="Home page"
              >
                {APP_NAME}
              </button>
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
              onChangeRole={onChangeRole}
              expanded
              inSheet
              onJump={
                onJump
                  ? () => {
                      setMenuOpen(false);
                      onJump();
                    }
                  : undefined
              }
            />
          </div>
        </div>
      )}

      <aside className={`sidebar ${expanded ? "sidebar-expanded" : "sidebar-collapsed"}`} aria-label={APP_NAME}>
        <div className="sidebar-head">
          <button
            type="button"
            className="sidebar-wordmark sidebar-fade wordmark-button"
            onClick={onHome}
            aria-hidden={!expanded}
            tabIndex={expanded ? 0 : -1}
            title="Home page"
          >
            {APP_NAME}
          </button>
          <button
            type="button"
            className="sidebar-pin"
            onClick={() => setExpanded((value) => !value)}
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
          onChangeRole={onChangeRole}
          expanded={expanded}
          inSheet={false}
          onJump={onJump}
        />
      </aside>
    </>
  );
}
