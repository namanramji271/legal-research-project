/**
 * The one page header (shape-plan 1.3): title, a one-line purpose, and an optional slot on the
 * right (the service chip, or a page action such as "Clear conversation"). Flows launched from
 * Search (Compare, Counter-arguments) pass `back` to show "← Back to results".
 */
export default function PageHeader({ title, purpose, titleExtra, back, aside }) {
  return (
    <header className="page-header">
      {back && (
        <button type="button" className="page-header-back" onClick={back.onClick}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
            <path d="M15 6l-6 6 6 6" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          {back.label || "Back to results"}
        </button>
      )}
      <div className="page-header-row">
        <div className="page-header-text">
          <h1 className="page-header-title">
            {title}
            {titleExtra}
          </h1>
          {purpose && <p className="page-header-purpose">{purpose}</p>}
        </div>
        {aside && <div className="page-header-aside">{aside}</div>}
      </div>
    </header>
  );
}
