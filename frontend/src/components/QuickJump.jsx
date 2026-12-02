import { useEffect, useId, useMemo, useRef, useState } from "react";
import { useMappingAll } from "../mappingData.js";
import { buildOptions } from "../quickJump.js";
import Icon from "./Icon.jsx";

/**
 * Ctrl+K quick jump (shape-plan 4.6.2, D11). A modal dialog with a combobox: ↑/↓ move, Enter opens,
 * Esc (or a click outside) closes and returns focus to whatever had it. Focus stays on the input
 * while open; the options are chosen with the arrows or the pointer. Only destinations the role
 * can open are listed (quickJump.js).
 */
export default function QuickJump({ role, onClose, onGo }) {
  const mapping = useMappingAll();
  const [text, setText] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef(null);
  const returnTo = useRef(typeof document !== "undefined" ? document.activeElement : null);
  const listId = useId();
  const titleId = useId();

  const options = useMemo(() => buildOptions(text, role, mapping.data), [text, role, mapping.data]);
  const active = Math.min(activeIndex, Math.max(0, options.length - 1));

  useEffect(() => {
    inputRef.current?.focus();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const target = returnTo.current;
    return () => {
      document.body.style.overflow = previousOverflow;
      if (target && typeof target.focus === "function" && document.contains(target)) target.focus();
    };
  }, []);

  function choose(option) {
    if (!option) return;
    onClose({ restoreFocus: false });
    onGo(option.action);
  }

  function onKeyDown(event) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((active + 1) % Math.max(1, options.length));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((active - 1 + options.length) % Math.max(1, options.length));
    } else if (event.key === "Home" && options.length) {
      event.preventDefault();
      setActiveIndex(0);
    } else if (event.key === "End" && options.length) {
      event.preventDefault();
      setActiveIndex(options.length - 1);
    } else if (event.key === "Enter") {
      event.preventDefault();
      choose(options[active]);
    } else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      onClose({ restoreFocus: true });
    } else if (event.key === "Tab") {
      // The dialog has one control; Tab stays in it.
      event.preventDefault();
    }
  }

  const optionId = (index) => `${listId}-opt-${index}`;

  return (
    <div className="qj-backdrop" onMouseDown={() => onClose({ restoreFocus: true })}>
      <div
        className="qj-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        onMouseDown={(event) => event.stopPropagation()}
      >
        <h2 id={titleId} className="visually-hidden">
          Jump to
        </h2>
        <div className="qj-field">
          <Icon name="search" />
          <input
            ref={inputRef}
            className="qj-input"
            type="text"
            role="combobox"
            aria-expanded={options.length > 0}
            aria-controls={listId}
            aria-autocomplete="list"
            aria-activedescendant={options.length ? optionId(active) : undefined}
            aria-label="Jump to a page, a section number, a case name or a question"
            placeholder="A page, IPC 302, a case name or a question…"
            autoComplete="off"
            spellCheck={false}
            value={text}
            onChange={(event) => {
              setText(event.target.value);
              setActiveIndex(0);
            }}
            onKeyDown={onKeyDown}
          />
          <kbd className="qj-esc">Esc</kbd>
        </div>
        <ul id={listId} className="qj-list" role="listbox" aria-label="Destinations">
          {options.map((option, index) => (
            <li
              key={option.id}
              id={optionId(index)}
              role="option"
              aria-selected={index === active}
              className={`qj-option qj-${option.kind}${index === active ? " is-active" : ""}`}
              onMouseMove={() => index !== active && setActiveIndex(index)}
              onClick={() => choose(option)}
            >
              <span className="qj-label">
                {option.label}
                {option.collision && (
                  <span className="qj-collision">
                    <span className="status-mark status-mark-caution" aria-hidden="true">
                      !
                    </span>
                    collision
                  </span>
                )}
              </span>
              {option.hint && <span className="qj-hint">{option.hint}</span>}
            </li>
          ))}
        </ul>
        {options.length === 0 && (
          <p className="qj-empty" role="status">
            Nothing to open for that. Try a section number, a page name or a question.
          </p>
        )}
        <p className="qj-foot" aria-hidden="true">
          <span>
            <kbd>↑</kbd> <kbd>↓</kbd> move
          </span>
          <span>
            <kbd>Enter</kbd> open
          </span>
          <span>
            <kbd>Esc</kbd> close
          </span>
        </p>
      </div>
    </div>
  );
}
