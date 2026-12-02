import Icon from "./Icon.jsx";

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
          <Icon name="back" />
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
