import { useEffect, useState } from "react";
import { pageTitle } from "./brand.js";
import DocumentUploadPage from "./DocumentUploadPage.jsx";
import MappingLookup from "./components/MappingLookup.jsx";
import QuestionPage from "./components/QuestionPage.jsx";
import SearchPage from "./components/SearchPage.jsx";
import Sidebar from "./components/Sidebar.jsx";
import ErrorBoundary from "./components/ErrorBoundary.jsx";
import LoginPage from "./pages/LoginPage.jsx";
import SignupPage from "./pages/SignupPage.jsx";
import ComparisonPage from "./pages/ComparisonPage.jsx";
import CounterArgumentsPage from "./pages/CounterArgumentsPage.jsx";
import HowItWorksPage from "./pages/HowItWorksPage.jsx";
import "./App.css";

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
};


function App() {
  const [auth, setAuth] = useState(() => {
    try {
      const stored = localStorage.getItem("auth");
      return stored ? JSON.parse(stored) : null;
    } catch {
      return null;
    }
  });
  const [authView, setAuthView] = useState("login");
  const [activePage, setActivePage] = useState(() => landingPageFor(auth?.role));
  const [compareNames, setCompareNames] = useState([]);
  const [counterArgumentNames, setCounterArgumentNames] = useState([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState([]);
  const [searchHasSearched, setSearchHasSearched] = useState(false);
  // A case opened from the mapping page: {caseName, query}; SearchPage runs the query and highlights it.
  const [searchFocus, setSearchFocus] = useState(null);
  const [howItWorksAnchor, setHowItWorksAnchor] = useState("");

  const isLawyerOrJudge = auth?.role === "lawyer" || auth?.role === "judge";

  useEffect(() => {
    if (!auth) {
      document.title = pageTitle(authView === "signup" ? "Sign up" : "Sign in");
      return;
    }
    document.title = pageTitle(PAGE_TITLES[activePage]);
  }, [auth, authView, activePage]);

  function handleNavigate(target) {
    // "how-it-works#search" opens How it works at that method note.
    const [page, anchor = ""] = target.split("#");
    setHowItWorksAnchor(anchor);
    if ((page === "search" || page === "upload") && !isLawyerOrJudge) {
      setActivePage(landingPageFor(auth?.role));
      return;
    }
    setActivePage(page);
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

  function handleSearchCase(item) {
    setSearchQuery(item.search_query);
    setSearchResults([]);
    setSearchHasSearched(false);
    setSearchFocus({ caseName: item.case_name, query: item.search_query });
    setActivePage("search");
  }

  // Each login opens the tool at that role's landing page (no dashboard in between).
  function handleLogin(data) {
    setAuth(data);
    setActivePage(landingPageFor(data?.role));
  }

  function handleLogout() {
    localStorage.removeItem("auth");
    setAuth(null);
    setAuthView("login");
    setCompareNames([]);
    setCounterArgumentNames([]);
    setSearchQuery("");
    setSearchResults([]);
    setSearchHasSearched(false);
    setSearchFocus(null);
  }

  if (!auth) {
    return authView === "signup" ? (
      <SignupPage
        onLogin={handleLogin}
        onSwitchToLogin={() => setAuthView("login")}
      />
    ) : (
      <LoginPage
        onLogin={handleLogin}
        onSwitchToSignup={() => setAuthView("signup")}
      />
    );
  }

  const landingPage = landingPageFor(auth?.role);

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
        />
      );
    }

    switch (page) {
      case "mapping":
        return <MappingLookup onSearchCase={isLawyerOrJudge ? handleSearchCase : undefined} />;
      case "search":
        return (
          <SearchPage
            auth={auth}
            onCompare={handleCompare}
            onFindCounterArguments={handleFindCounterArguments}
            query={searchQuery}
            setQuery={setSearchQuery}
            results={searchResults}
            setResults={setSearchResults}
            hasSearched={searchHasSearched}
            setHasSearched={setSearchHasSearched}
            focusCase={searchFocus}
            onClearFocus={() => setSearchFocus(null)}
          />
        );
      case "question":
        return <QuestionPage auth={auth} />;
      case "upload":
        return <DocumentUploadPage auth={auth} />;
      case "how-it-works":
        return <HowItWorksPage anchor={howItWorksAnchor} />;
      default:
        return page === landingPage ? null : renderPage(landingPage);
    }
  }

  return (
    <div className="app-layout">
      <Sidebar
        activePage={activePage}
        onNavigate={handleNavigate}
        auth={auth}
        onLogout={handleLogout}
      />
      <div className="app-content">
        <main className="app-main">
          <ErrorBoundary key={activePage}>{renderPage(activePage)}</ErrorBoundary>
        </main>
      </div>
    </div>
  );
}

export default App;
