import Icon from "./Icon.jsx";

/**
 * One status line, four levels plus OK (shape-plan 2.1, DESIGN.md "Status lines"). Every state has a
 * word (`word`, printed in bold), a shape (the mark) and a level; colour only confirms it.
 * Shared by the landing page now and the app pages in Phase 3.
 */
const MARKS = {
  caution: <span className="status-mark status-mark-caution" aria-hidden="true">!</span>,
  error: <span className="status-mark status-mark-error" aria-hidden="true">!</span>,
  ok: <Icon name="check" className="status-icon" />,
  notice: <Icon name="info" className="status-icon" />,
  info: null,
};

export default function StatusLine({ level = "info", word, children, as: Tag = "p", className = "", action = null, mark }) {
  return (
    <Tag className={`status-line status-${level}${className ? ` ${className}` : ""}`}>
      {mark === undefined ? MARKS[level] : mark}
      <span className="status-text">
        {word && <strong>{word}</strong>}
        {word && children ? " " : null}
        {children}
      </span>
      {action}
    </Tag>
  );
}
