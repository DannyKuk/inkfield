import { AUTHOR_NAME, AUTHOR_URL, LEGAL_URL, PRIVACY_URL, REPO, BLOB } from "./config.ts";
import { evalCards, facts, misses, overviewUrl, reportUrl } from "./content.ts";

const escapeHtml = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

const evalCardsHtml = () =>
  evalCards
    .map(
      (c) => `<li><a class="card eval-card" href="${reportUrl(c.report)}" target="_blank" rel="noopener">
  <b class="figure">${escapeHtml(c.figure)}</b>
  <span>${escapeHtml(c.label)}</span>
  <span class="hint">Read the report</span>
</a></li>`,
    )
    .join("\n");

const tokens: Record<string, string> = {
  repo: REPO,
  docsShort: `${BLOB}/docs/README.md`,
  setup: `${BLOB}/docs/setup.md`,
  overview: overviewUrl,
  authorName: AUTHOR_NAME,
  authorUrl: AUTHOR_URL,
  legalUrl: LEGAL_URL,
  privacyUrl: PRIVACY_URL,
  misses: escapeHtml(misses.text),
  evalCards: evalCardsHtml(),
  ...Object.fromEntries(Object.entries(facts).map(([k, f]) => [k, f.text])),
};

// Fills {{name}} markers in the page template; an unknown marker is an error.
export function renderTemplate(html: string): string {
  return html.replace(/\{\{(\w+)\}\}/g, (_, name: string) => {
    const value = tokens[name];
    if (value === undefined) throw new Error(`landing: unknown template marker {{${name}}}`);
    return value;
  });
}
