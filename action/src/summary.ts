/** The job summary: the code hash, the count of clauses by status, and every clause that is not verified. */

import { type ClauseEntry, type Report, VERIFIED_STATUSES } from "./report.js";

// Enough of a hash to find the commit's code, as the text report shows it.
const SHORT_HASH_LENGTH = 12;

/**
 * Returns the job summary as Markdown. Each status names the code hash it was checked against, so no row
 * reads as a bare pass.
 *
 * @param problems - Lines that explain a non-zero report exit without a failing clause.
 */
export function summarize(report: Report, problems: readonly string[]): string {
  const own = report.clauses.map((clause) => clause.codeHash);
  const hashes = [...new Set([report.codeHash, ...own])].filter((hash) => hash !== undefined);
  const shown = hashes.map((hash) => `\`${hash.slice(0, SHORT_HASH_LENGTH)}\``).join(", ");
  const hash = shown || "none: no run copy of the source could be made";
  const lines = ["## spec-ledger", "", `Statuses checked against code hash ${hash}.`, ""];
  lines.push("| Status | Clauses |", "| --- | --- |");
  for (const [status, count] of report.counts) {
    lines.push(`| ${status} | ${String(count)} |`);
  }

  const notVerified = report.clauses.filter((clause) => !VERIFIED_STATUSES.has(clause.status));
  if (notVerified.length > 0) {
    lines.push("", "### Clauses not verified", "");
    lines.push("| Spec | Line | Clause | Status | Reason |", "| --- | --- | --- | --- | --- |");
    lines.push(...notVerified.map(clauseRow));
  }

  if (problems.length > 0) {
    lines.push("", "### Why the report failed", "");
    lines.push(...problems.map((problem) => `- ${escapeCell(problem)}`));
  }
  return `${lines.join("\n")}\n`;
}

function clauseRow(clause: ClauseEntry): string {
  const cells = [clause.spec, String(clause.line ?? "-"), clause.clause, clause.status, clause.reason];
  return `| ${cells.map(escapeCell).join(" | ")} |`;
}

/** Keeps a value inside one Markdown table cell. */
function escapeCell(text: string): string {
  return text.replaceAll("|", "\\|").replaceAll("\n", " ");
}
