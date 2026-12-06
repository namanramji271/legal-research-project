import { Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";
import { AUTH_EXPIRED_EVENT } from "./api.js";
import { changeRole } from "./pages/authRequests.js";
import QuickJump from "./components/QuickJump.jsx";
import { pageTitle } from "./brand.js";
import DocumentUploadPage from "./DocumentUploadPage.jsx";
import MappingLookup from "./components/MappingLookup.jsx";
import QuestionPage from "./components/QuestionPage.jsx";
import SearchPage from "./components/SearchPage.jsx";
import Sidebar from "./components/Sidebar.jsx";
import ErrorBoundary from "./components/ErrorBoundary.jsx";
import AuthPage from "./pages/AuthPage.jsx";
import LandingPage from "./pages/LandingPage.jsx";
import ComparisonPage from "./pages/ComparisonPage.jsx";
import CounterArgumentsPage from "./pages/CounterArgumentsPage.jsx";
import HowItWorksPage from "./pages/HowItWorksPage.jsx";
import MyResearchPage from "./pages/MyResearchPage.jsx";
import { refreshSaved } from "./components/savedStore.js";
import { OPEN_RESEARCH_EVENT } from "./utils/research.js";
import { parseReaderHash } from "./utils/readerLink.js";
import { ServiceProvider } from "./components/ServiceStatus.jsx";
import "./App.css";
import "./research.css";

/** Where a role starts after login, and where it goes when sent away from a page it can't use
 * (shape-plan 1.2): lawyer and judge land on Search, student and public on Ask. */
function landingPageFor(role) {
  return role === "lawyer" || role === "judge" ? "search" : "question";
}

// Browser tab title per page (APP_NAME from brand.js).
const PAGE_TITLES = {
  mapping: "IPC ↔ BNS",
  search: "Search",
  question: "Ask",
  upload: "Upload",
  compare: "Compare",
  "counter-arguments": "Counter-arguments",
  "how-it-works": "How it works",
  research: "My research",
  reader: "Judgment",
};

// Its own chunk: only loaded when a judgment is opened.
const JudgmentReaderPage = lazy(() => import("./pages/JudgmentReaderPage.jsx"));

/** The location without its hash (leaving the reader drops its #/judgment/... link). */
function clearHash() {
  window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
}
const PUBLIC_TITLES = { landing: "", login: "Sign in", signup: "Create account" };


function App() {
  const [auth, setAuth] = useState(() => {
    try {
      const stored = localStorage.getItem("auth");
      return stored ? JSON.parse(stored) : null;
    } catch {
      return null;
    }
  });
  // A judgment reader link (#/judgment/<doc_id>[/<block>], utils/reader.js). It stays in the address
  // bar through sign-in, so a link opened while logged out opens the judgment after signing in.
  const [reader, setReader] = useState(() => parseReaderHash(window.location.hash));
  // Logged out: the public landing page first, then sign in / sign up (shape-plan 1.2, D9); a reader
  // link goes straight to Sign in.
  const [publicView, setPublicView] = useState(() => (reader && !auth ? "login" : "landing"));
  // A reason shown on Sign in (e.g. "Your session expired"), cleared by the next login or logout.
  const [authNotice, setAuthNotice] = useState(() => (reader && !auth ? "Sign in to open the judgment." : ""));
  // A section picked in the landing box: opened on the IPC <-> BNS page right after sign-in.
  const [pendingLookup, setPendingLookup] = useState(null);
  const [mappingInitial, setMappingInitial] = useState(null);
  // Logged in: the wordmark opens the public landing page without logging out.
  const [landingOpen, setLandingOpen] = useState(false);
  const [activePage, setActivePage] = useState(() => (auth && reader ? "reader" : landingPageFor(auth?.role)));
  // The page the reader returns to on "Close judgment". It stays mounted (hidden) while the reader
  // is open, so an Ask conversation, Search results or a comparison are still there, at the same
  // scroll position, when the judgment is closed.
  const [readerReturn, setReaderReturn] = useState(null);
  const returnScroll = useRef(0);
  const activePageRef = useRef(activePage);
  useEffect(() => {
    activePageRef.current = activePage;
  }, [activePage]);
  const [compareNames, setCompareNames] = useState([]);
  const [counterArgumentNames, setCounterArgumentNames] = useState([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState([]);
  const [searchHasSearched, setSearchHasSearched] = useState(false);
  // A case opened from the mapping page: {caseName, query}; SearchPage runs the query and highlights it.
  const [searchFocus, setSearchFocus] = useState(null);
  const [howItWorksAnchor, setHowItWorksAnchor] = useState("");
  const [jumpOpen, setJumpOpen] = useState(false);
  const [askPrefill, setAskPrefill] = useState(null);
  const [searchRun, setSearchRun] = useState(null);
  // My research opened at a saved item (a "Saved" button): {folderId, itemId}.
  const [researchFocus, setResearchFocus] = useState(null);

  const isLawyerOrJudge = auth?.role === "lawyer" || auth?.role === "judge";

  // A reader link typed, pasted or followed (also a paragraph label's link inside the reader).
  useEffect(() => {
    function onHash() {
      const target = parseReaderHash(window.location.hash);
      setReader(target);
      if (!target) {
        setActivePage((page) => (page === "reader" ? landingPageFor(auth?.role) : page));
        return;
      }
      if (auth) {
        setLandingOpen(false);
        if (activePageRef.current !== "reader") {
          setReaderReturn(activePageRef.current);
          returnScroll.current = window.scrollY;
        }
        setActivePage("reader");
      }
    }
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, [auth]);

  // Saved items belong to the signed-in user: load them again for each sign-in.
  useEffect(() => {
    refreshSaved();
  }, [auth?.token]);

  // A "Saved" button anywhere opens My research at that item.
  useEffect(() => {
    function onOpen(event) {
      setResearchFocus({ ...event.detail });
      setReaderReturn(null);
      setActivePage("research");
    }
    window.addEventListener(OPEN_RESEARCH_EVENT, onOpen);
    return () => window.removeEventListener(OPEN_RESEARCH_EVENT, onOpen);
  }, []);

  // Leaving the reader for another page drops its link from the address bar.
  useEffect(() => {
    if (auth && activePage !== "reader" && parseReaderHash(window.location.hash)) {
      clearHash();
      setReader(null);
    }
  }, [auth, activePage]);

  function closeReader() {
    clearHash();
    setReader(null);
    const y = readerReturn ? returnScroll.current : 0;
    setActivePage(readerReturn || landingPageFor(auth?.role));
    setReaderReturn(null);
    requestAnimationFrame(() => window.scrollTo(0, y));
  }

  useEffect(() => {
    if (!auth) {
      document.title = pageTitle(PUBLIC_TITLES[publicView]);
      return;
    }
    document.title = pageTitle(landingOpen ? PUBLIC_TITLES.landing : PAGE_TITLES[activePage]);
  }, [auth, publicView, activePage, landingOpen]);

  // Each public view starts at the top of the page.
  useEffect(() => {
    if (!auth || landingOpen) window.scrollTo(0, 0);
  }, [auth, publicView, landingOpen]);

  function handleNavigate(target) {
    // "how-it-works#search" opens How it works at that method note.
    const [page, anchor = ""] = target.split("#");
    if (page === "mapping") setMappingInitial(null);
    if (page === "research") setResearchFocus(null);
    setHowItWorksAnchor(anchor);
    if ((page === "search" || page === "upload") && !isLawyerOrJudge) {
      setActivePage(landingPageFor(auth?.role));
      return;
    }
    setActivePage(page);
  }

  // Ctrl+K (⌘K on macOS) opens the quick jump from every app page, fields included: it is a
  // modifier chord, so it never takes a typed character.
  useEffect(() => {
    if (!auth || landingOpen) return undefined;
    function onKey(event) {
      if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setJumpOpen((open) => !open);
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [auth, landingOpen]);

  // Where a quick-jump option goes. Every destination is one the role can open (quickJump.js);
  // a question is only filled into Ask, never sent.
  function handleJump(action) {
    if (action.type === "section") {
      handleOpenSection({ code: action.code, section: action.section });
    } else if (action.type === "ask") {
      setAskPrefill({ text: action.text });
      setActivePage("question");
    } else if (action.type === "search" && isLawyerOrJudge) {
      setSearchFocus(null);
      setSearchRun({ query: action.query });
      setActivePage("search");
    } else if (action.type === "page") {
      handleNavigate(action.page);
    }
  }

  function handleCompare(caseNames) {
    setCompareNames(caseNames);
    setActivePage("compare");
  }

  function handleBackFromCompare() {
    setCompareNames([]);
    setActivePage("search");
  }

  function handleFindCounterArguments(caseNames) {
    setCounterArgumentNames(caseNames);
    setActivePage("counter-arguments");
  }

  function handleBackFromCounterArguments() {
    setCounterArgumentNames([]);
    setActivePage("search");
  }

  // A mapping badge on a result row opens that section on IPC <-> BNS (any role can use that page).
  function handleOpenSection(lookup) {
    setMappingInitial(lookup);
    setActivePage("mapping");
  }

  function handleSearchCase(item) {
    setSearchQuery(item.search_query);
    setSearchResults([]);
    setSearchHasSearched(false);
    setSearchFocus({ caseName: item.case_name, query: item.search_query });
    setActivePage("search");
  }

  // Each login opens the tool at that role's landing page (no dashboard in between).
  // A section chosen on the landing page opens on IPC <-> BNS instead (any role can use that page).
  function handleLogin(data) {
    setAuthNotice("");
    setAuth(data);
    const target = parseReaderHash(window.location.hash);
    if (target) {
      setReader(target);
      setPendingLookup(null);
      setActivePage("reader");
      return;
    }
    if (pendingLookup) {
      setMappingInitial(pendingLookup);
      setPendingLookup(null);
      setActivePage("mapping");
      return;
    }
    setActivePage(landingPageFor(data?.role));
  }

  // U1: a signed-in user changes their own (self-declared) role; open that role's landing page.
  async function handleChangeRole(role) {
    const data = await changeRole(role);
    setAuth(data);
    setCompareNames([]);
    setCounterArgumentNames([]);
    setActivePage(landingPageFor(data?.role));
  }

  const handleLogout = useCallback(() => {
    localStorage.removeItem("auth");
    setAuth(null);
    setLandingOpen(false);
    // Logout goes to Sign in, which links to Create account and back to the landing page.
    setPublicView("login");
    setPendingLookup(null);
    setMappingInitial(null);
    setCompareNames([]);
    setCounterArgumentNames([]);
    setSearchQuery("");
    setSearchResults([]);
    setSearchHasSearched(false);
    setSearchFocus(null);
  }, []);

  // U6: api.js reports a 401 on an authenticated request; the login has expired, so clear it and
  // open Sign in with a plain reason instead of leaving "Could not validate credentials" on the page.
  useEffect(() => {
    function onExpired() {
      handleLogout();
      setAuthNotice("Your session expired. Sign in again.");
    }
    window.addEventListener(AUTH_EXPIRED_EVENT, onExpired);
    return () => window.removeEventListener(AUTH_EXPIRED_EVENT, onExpired);
  }, [handleLogout]);

  if (!auth) {
    if (publicView === "landing") {
      return (
        <LandingPage
          onSignIn={() => setPublicView("login")}
          onSignUp={() => setPublicView("signup")}
          onOpenSection={(lookup) => {
            setPendingLookup(lookup);
            setPublicView("login");
          }}
        />
      );
    }
    return (
      <AuthPage
        mode={publicView}
        onModeChange={setPublicView}
        onBack={() => {
          setPendingLookup(null);
          setPublicView("landing");
        }}
        onLogin={handleLogin}
        pendingLookup={pendingLookup}
        notice={authNotice}
      />
    );
  }

  const landingPage = landingPageFor(auth?.role);

  if (landingOpen) {
    return (
      <LandingPage
        signedIn={{
          label: `Back to ${PAGE_TITLES[landingPage]}`,
          onBack: () => {
            setLandingOpen(false);
            setActivePage(landingPage);
          },
        }}
        onOpenSection={(lookup) => {
          setMappingInitial(lookup);
          setLandingOpen(false);
          setActivePage("mapping");
        }}
      />
    );
  }

  function renderPage(page) {
    if ((page === "search" || page === "upload") && !isLawyerOrJudge) {
      return renderPage(landingPage);
    }

    if (page === "compare") {
      // Only judges can reach compare page
      if (auth?.role !== "judge" || compareNames.length < 2) {
        return renderPage(landingPage);
      }
      return (
        <ComparisonPage
          caseNames={compareNames}
          onBack={handleBackFromCompare}
          onOpenSection={handleOpenSection}
        />
      );
    }

    if (page === "counter-arguments") {
      // Lawyer and judge can reach counter-arguments page
      if (!isLawyerOrJudge || counterArgumentNames.length < 1) {
        return renderPage(landingPage);
      }
      return (
        <CounterArgumentsPage
          caseNames={counterArgumentNames}
          onBack={handleBackFromCounterArguments}
          onOpenSection={handleOpenSection}
        />
      );
    }

    switch (page) {
      case "mapping":
        return (
          <MappingLookup
            onSearchCase={isLawyerOrJudge ? handleSearchCase : undefined}
            initialLookup={mappingInitial}
            plain={auth?.role === "public"}
          />
        );
      case "search":
        return (
          <SearchPage
            auth={auth}
            onCompare={handleCompare}
            onFindCounterArguments={handleFindCounterArguments}
            onNavigate={handleNavigate}
            onOpenSection={handleOpenSection}
            query={searchQuery}
            setQuery={setSearchQuery}
            results={searchResults}
            setResults={setSearchResults}
            hasSearched={searchHasSearched}
            setHasSearched={setSearchHasSearched}
            focusCase={searchFocus}
            onClearFocus={() => setSearchFocus(null)}
            runRequest={searchRun}
          />
        );
      case "question":
        return (
          <QuestionPage
            auth={auth}
            onNavigate={handleNavigate}
            onOpenSection={handleOpenSection}
            prefill={askPrefill}
          />
        );
      case "upload":
        return <DocumentUploadPage auth={auth} onOpenSection={handleOpenSection} />;
      case "how-it-works":
        return <HowItWorksPage anchor={howItWorksAnchor} />;
      case "research":
        return <MyResearchPage role={auth?.role} focus={researchFocus} onOpenSection={handleOpenSection} />;
      case "reader":
        if (!reader) return renderPage(landingPage);
        return (
          <Suspense fallback={<p className="jr-loading" role="status">Opening the judgment…</p>}>
            <JudgmentReaderPage
              target={reader}
              role={auth?.role}
              onClose={closeReader}
              onOpenSection={handleOpenSection}
            />
          </Suspense>
        );
      default:
        return page === landingPage ? null : renderPage(landingPage);
    }
  }

  // While the reader is open, the page it was opened from stays mounted underneath, hidden.
  const basePage = activePage === "reader" ? readerReturn : activePage;

  return (
    <ServiceProvider>
      <div className="app-layout">
        <Sidebar
          activePage={activePage}
          onNavigate={handleNavigate}
          auth={auth}
          onLogout={() => {
            setAuthNotice("");
            // A deliberate logout drops a reader link; an expired session keeps it for the next sign-in.
            clearHash();
            setReader(null);
            handleLogout();
          }}
          onChangeRole={handleChangeRole}
          onHome={() => setLandingOpen(true)}
          onJump={() => setJumpOpen(true)}
        />
        <div className="app-content">
          <main className={`app-main${activePage === "compare" ? " app-main-wide" : ""}`}>
            {basePage && (
              <div className="app-page" hidden={activePage === "reader"}>
                <ErrorBoundary key={basePage}>{renderPage(basePage)}</ErrorBoundary>
              </div>
            )}
            {activePage === "reader" && <ErrorBoundary key="reader">{renderPage("reader")}</ErrorBoundary>}
          </main>
        </div>
      </div>
      {jumpOpen && <QuickJump role={auth?.role} onClose={() => setJumpOpen(false)} onGo={handleJump} />}
    </ServiceProvider>
  );
}

export default App;
