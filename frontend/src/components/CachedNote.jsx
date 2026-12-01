/**
 * "Answer from cache (generated 30 Nov 2026)" when a response carries answer_source="cache"
 * (the backend served saved Gemini text); renders nothing otherwise.
 * `what` names the text: "Answer", "Summary", "Excerpt", "Search query", "Explanation".
 */
export default function CachedNote({ response, what = "Answer" }) {
  if (response?.answer_source !== "cache") return null;
  const generated = response.cached_at ? new Date(response.cached_at) : null;
  const dateText =
    generated && !Number.isNaN(generated.getTime())
      ? generated.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })
      : null;
  return (
    <p className="qa-cached-note">
      {dateText ? `${what} from cache (generated ${dateText})` : `${what} from cache`}
    </p>
  );
}
