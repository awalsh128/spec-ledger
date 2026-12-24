/**
 * Turns the server's `specLedger/statuses` notification into gutter marks and status bar text. Free of the
 * VS Code API so it is tested alone. It decides no status: every mark and label shows the server's
 * headline and summary, which name the evidence tier and code hash.
 */

/** The notification the server sends for each open spec. */
export const STATUSES_NOTIFICATION = "specLedger/statuses";

/** One clause's status, as the server reports it. `line` is from 1, or null when no block is shown. */
export interface ClauseStatus {
  readonly clause: string;
  readonly line: number | null;
  readonly headline: string;
  /** The headline as the server prints it, such as `example-verified`. */
  readonly label: string;
  readonly summary: string;
}

/** The statuses of one spec. */
export interface SpecStatuses {
  readonly uri: string;
  readonly codeHash: string | null;
  readonly statuses: readonly ClauseStatus[];
}

/** The gutter icons, one per kind of status; none is a checkmark. */
export const ICONS = [
  "verified",
  "property",
  "confirmed",
  "unchecked",
  "failing",
  "changed",
  "ambiguous",
] as const;
export type Icon = (typeof ICONS)[number];

/** A gutter icon on one line (from 0), with the hover that names the status. */
export interface GutterMark {
  readonly line: number;
  readonly icon: Icon;
  readonly hover: string;
}

/** What the status bar item shows. */
export interface StatusBarView {
  readonly text: string;
  readonly tooltip: string;
}

const ICON_BY_HEADLINE: Readonly<Record<string, Icon>> = {
  example_verified: "verified",
  property_checked: "property",
  human_confirmed: "confirmed",
  unchecked: "unchecked",
  failing: "failing",
  source_changed: "changed",
  orphaned: "changed",
  ambiguous: "ambiguous",
};

// Status bar order: what needs the person first.
const HEADLINE_ORDER = [
  "failing",
  "source_changed",
  "orphaned",
  "ambiguous",
  "unchecked",
  "human_confirmed",
  "example_verified",
  "property_checked",
];

const SHORT_HASH = 12;

/** Returns the notification's statuses, or undefined when its shape is not the one the server sends. */
export function parseSpecStatuses(value: unknown): SpecStatuses | undefined {
  if (!isRecord(value) || typeof value["uri"] !== "string" || !Array.isArray(value["statuses"])) {
    return undefined;
  }
  const codeHash = value["codeHash"];
  if (codeHash !== null && typeof codeHash !== "string") {
    return undefined;
  }
  const statuses: ClauseStatus[] = [];
  for (const entry of value["statuses"] as unknown[]) {
    const status = parseClauseStatus(entry);
    if (status === undefined) {
      return undefined;
    }
    statuses.push(status);
  }
  return { uri: value["uri"], codeHash, statuses };
}

/** Returns the icon for a headline; one the client does not know shows as unchecked, with its own hover. */
export function iconFor(headline: string): Icon {
  return ICON_BY_HEADLINE[headline] ?? "unchecked";
}

/** Returns a gutter mark for each clause shown on a line. */
export function gutterMarks(spec: SpecStatuses, lineCount: number): GutterMark[] {
  const marks: GutterMark[] = [];
  for (const status of spec.statuses) {
    if (status.line === null || status.line > lineCount) {
      continue;
    }
    marks.push({
      line: status.line - 1,
      icon: iconFor(status.headline),
      hover: `${status.clause} · ${status.summary}`,
    });
  }
  return marks;
}

/** Returns the count of clauses by status, needing attention first, and the code hash in the tooltip. */
export function statusBarView(spec: SpecStatuses): StatusBarView {
  const labels = new Map(spec.statuses.map((status) => [status.headline, status.label]));
  const counts = new Map<string, number>();
  for (const status of spec.statuses) {
    counts.set(status.headline, (counts.get(status.headline) ?? 0) + 1);
  }
  const ordered = [...counts.keys()].toSorted((a, b) => rank(a) - rank(b) || a.localeCompare(b));
  const parts = ordered.map((headline) => `${String(counts.get(headline))} ${String(labels.get(headline))}`);
  const shortCode = spec.codeHash ? `code ${spec.codeHash.slice(0, SHORT_HASH)}` : "no single code hash";
  // The counts are statuses too, so the text names the code they were checked against.
  const text =
    parts.length > 0 ? `spec-ledger: ${parts.join(" · ")} (${shortCode})` : "spec-ledger: no clauses";
  const code = spec.codeHash
    ? shortCode
    : "no single code hash: the clauses are in several languages, or the code could not be copied";
  return { text, tooltip: `Statuses checked against ${code}. Click to open the review page.` };
}

function rank(headline: string): number {
  const index = HEADLINE_ORDER.indexOf(headline);
  return index === -1 ? HEADLINE_ORDER.length : index;
}

function parseClauseStatus(value: unknown): ClauseStatus | undefined {
  if (!isRecord(value)) {
    return undefined;
  }
  const { clause, line, headline, label, summary } = value;
  const lineIsValid = line === null || (typeof line === "number" && Number.isInteger(line) && line >= 1);
  if (
    typeof clause !== "string" ||
    typeof headline !== "string" ||
    typeof label !== "string" ||
    typeof summary !== "string" ||
    !lineIsValid
  ) {
    return undefined;
  }
  return { clause, line, headline, label, summary };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
