import MarkdownText from "./MarkdownText.jsx";

/**
 * Free-form Gemini summary text that uses **Label:** section headers (uploaded-document
 * summaries, and judgment summaries generated before the fixed-section prompt). Each
 * "**Label:**" token starts a block; each block's text is rendered as safe markdown.
 */
export function SummaryBody({ text }) {
  if (!text) return null;
  const parts = text.split(/(\*\*[^*]+:\*\*)/);
  const blocks = [];
  let i = 0;

  while (i < parts.length) {
    const part = parts[i];
    const headerMatch = part.match(/^\*\*(.+):\*\*$/);
    if (headerMatch) {
      blocks.push({ label: headerMatch[1], body: (parts[i + 1] ?? "").trim() });
      i += 2;
    } else {
      const trimmed = part.trim();
      if (trimmed) blocks.push({ label: null, body: trimmed });
      i += 1;
    }
  }

  if (blocks.length === 0) {
    return <MarkdownText className="summary-body-text" text={text} />;
  }

  return (
    <div className="summary-body">
      {blocks.map((block, idx) =>
        block.label ? (
          <div key={idx} className="summary-section">
            <span className="summary-section-label">{block.label}:</span>
            <MarkdownText className="summary-section-body" text={block.body} />
          </div>
        ) : (
          <MarkdownText key={idx} className="summary-body-text" text={block.body} />
        ),
      )}
    </div>
  );
}

/**
 * A corpus judgment summary from /judgments/compare or /judgments/{case}/summary: the fixed
 * sections (Facts, Issue, Held, Sections applied, Outcome) with bold labels and plain bodies,
 * the same for every case. Falls back to SummaryBody when the backend found no sections.
 */
export default function CaseSummary({ data }) {
  const sections = Array.isArray(data?.summary_sections) ? data.summary_sections : [];
  if (sections.length === 0) {
    return <SummaryBody text={data?.summary || ""} />;
  }
  return (
    <div className="summary-body">
      {sections.map((section) => (
        <div key={section.label} className="summary-section">
          <span className="summary-section-label">{section.label}</span>
          <p className="summary-section-body case-summary-body">{section.body}</p>
        </div>
      ))}
      {data.source_truncated && (
        <p className="case-summary-truncated">
          Summary based on the first 20,000 characters of the judgment.
        </p>
      )}
    </div>
  );
}
