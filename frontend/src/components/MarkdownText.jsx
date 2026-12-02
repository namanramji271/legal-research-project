import Markdown from "react-markdown";

/**
 * Renders model-generated text (Gemini answers, client summaries) as markdown, safely:
 * - raw HTML in the text is never rendered as HTML (no rehype-raw; skipHtml drops it),
 * - react-markdown's default urlTransform removes javascript:, data: and similar links,
 * - links open in a new tab without access to this page (noopener noreferrer nofollow),
 * - images are not loaded; their alt text is shown instead.
 * Headings are demoted so an answer's "# Title" does not outrank the page heading.
 */
const COMPONENTS = {
  // An unsafe URL arrives here as href="" (removed by urlTransform): show its text, not a link.
  a: ({ node: _node, href, children, ...rest }) =>
    href ? (
      <a {...rest} href={href} target="_blank" rel="noopener noreferrer nofollow">
        {children}
      </a>
    ) : (
      <span>{children}</span>
    ),
  img: ({ alt }) => (alt ? <span>{alt}</span> : null),
  h1: ({ node: _node, ...rest }) => <h3 {...rest} />,
  h2: ({ node: _node, ...rest }) => <h4 {...rest} />,
  h3: ({ node: _node, ...rest }) => <h5 {...rest} />,
  h4: ({ node: _node, ...rest }) => <h6 {...rest} />,
  h5: ({ node: _node, ...rest }) => <h6 {...rest} />,
};

/**
 * `remarkPlugins` and `components` add to the defaults (the Ask page marks citations with them);
 * the safety settings above always apply.
 */
export default function MarkdownText({ text, className = "", remarkPlugins, components, id }) {
  if (!text) return null;
  return (
    <div id={id} className={`markdown-text${className ? ` ${className}` : ""}`}>
      <Markdown skipHtml remarkPlugins={remarkPlugins} components={components ? { ...COMPONENTS, ...components } : COMPONENTS}>
        {String(text)}
      </Markdown>
    </div>
  );
}
