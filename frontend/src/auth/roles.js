// Role cards at sign-up. Each line describes only what the code actually opens for that role:
// - pages: App.jsx renderPage / handleNavigate (Search and Upload: lawyer, judge; Compare: judge;
//   Counter-arguments: lawyer, judge) and Sidebar.jsx navGroupsFor; backend require_role in search.py
//   and documents.py (compare, theme-stats, citation-excerpt: judge; client summary, case file export,
//   counter-arguments, upload: lawyer, judge; explain-image: student, public).
// - Ask: open to every role (POST /ask); qa.py PERSONA_INSTRUCTIONS adds "Why this matters" for
//   students and plain English for the public; QuestionPage.jsx gives students a multi-turn chat.
// - IPC <-> BNS: open to every role (/mapping/* has no role check).
export const ROLE_CARDS = [
  {
    value: "lawyer",
    label: "Lawyer",
    meaning: "Search judgments and build a case file, with client summaries and counter-arguments.",
    opens: ["Search", "Ask", "IPC ↔ BNS", "Upload"],
  },
  {
    value: "judge",
    label: "Judge",
    meaning: "Everything a lawyer has, plus comparing judgments side by side.",
    opens: ["Search", "Ask", "IPC ↔ BNS", "Upload", "Compare"],
  },
  {
    value: "student",
    label: "Student",
    meaning: "Ask as a conversation; each answer adds why the principle matters.",
    opens: ["Ask", "IPC ↔ BNS"],
  },
  {
    value: "public",
    label: "Public",
    meaning: "Ask in plain English, or have a photo of a legal document explained.",
    opens: ["Ask", "IPC ↔ BNS"],
  },
];
