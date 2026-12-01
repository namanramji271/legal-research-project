/**
 * Plain text for read-aloud: removes markdown syntax so speech never says "asterisk".
 * Not a full parser; covers what Gemini answers use (emphasis, headings, bullets, numbered
 * lists, links, inline code, block quotes, rules, tables).
 */
export function stripMarkdown(text) {
  if (!text) return "";
  return String(text)
    .replace(/```[^\n]*\n?([\s\S]*?)```/g, "$1") // fenced code: keep the content
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, "$1") // images -> alt text
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1") // links -> link text
    .replace(/<[^>\n]+>/g, "") // inline HTML tags
    .replace(/^\s{0,3}#{1,6}\s+/gm, "") // headings
    .replace(/^\s{0,3}>\s?/gm, "") // block quotes
    .replace(/^\s*(?:[-*_]\s*){3,}$/gm, "") // horizontal rules
    .replace(/^\s*[-*+]\s+/gm, "") // bullets
    .replace(/^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-*:?\s*$/gm, "") // table separator rows
    .replace(/\|/g, " ") // table cell bars
    .replace(/(\*\*|__)(.+?)\1/g, "$2") // bold
    .replace(/(^|[^\w*])\*(?!\s)([^*\n]+?)\*(?!\w)/g, "$1$2") // italic *x*
    .replace(/(^|[^\w_])_(?!\s)([^_\n]+?)_(?!\w)/g, "$1$2") // italic _x_
    .replace(/`([^`]+)`/g, "$1") // inline code
    .replace(/[ \t]+/g, " ")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}
