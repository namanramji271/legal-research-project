import { OFFICIAL } from "../evidence.js";

/**
 * Where typed, uploaded or spoken text goes (fix/legal-trust, audit P1). Sources, checked 2026-12-03:
 * - Gemini API Additional Terms (ai.google.dev/gemini-api/terms): on unpaid services Google uses
 *   inputs and outputs to improve its products, human reviewers may read them, and "Do not submit
 *   sensitive, confidential, or personal information to the Unpaid Services". This project uses the
 *   free tier (AGENTS.md "Stack").
 * - Web Speech API (MDN, SpeechRecognition): in Chrome, recognition uses a server-based engine, so
 *   the audio is sent to Google.
 * Text extraction (pdfplumber, Tesseract) and judgment search run on the LexBridge server only.
 */
const NOTES = {
  upload: (
    <>
      The file is read on the LexBridge server. If you ask for a summary, its text is sent to Google’s Gemini
      service (free tier), where people at Google may read it.{" "}
      <strong>Don’t upload confidential client material.</strong>
    </>
  ),
  photo: (
    <>
      The text in your photo is sent to Google’s Gemini service to be explained, and people at Google may read it.
      Don’t upload anything private, such as ID numbers, addresses or medical details.
    </>
  ),
  voice: <>Voice input: in Chrome, your speech is sent to Google to be turned into text.</>,
};

export default function PrivacyNote({ kind, id }) {
  return (
    <p className="privacy-note" id={id}>
      {NOTES[kind]}{" "}
      {kind !== "voice" && (
        <a href={OFFICIAL.geminiTermsUrl} target="_blank" rel="noopener noreferrer">
          Gemini terms
        </a>
      )}
    </p>
  );
}
