import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { parseReport, problemLines } from "../src/report.js";

const REPORT = readFileSync(new URL("fixtures/report.json", import.meta.url), "utf8");

describe("parseReport", () => {
  it("reads the code hash, the counts and each clause", () => {
    const report = parseReport(REPORT);

    expect(report.codeHash).toBe("1".repeat(64));
    expect(report.counts.get("failing")).toBe(1);
    expect(report.clauses[0]).toEqual({
      spec: "pricing.md",
      clause: "c1",
      line: 3,
      status: "failing",
      reason: "recorded fail (e1) at 111111111111; search: not searched",
    });
  });

  it("reads a null line and a null code hash as undefined", () => {
    const text = JSON.stringify({
      code_hash: null,
      counts: { unchecked: 1 },
      clauses: [{ spec: "a.md", clause: "-", line: null, status: "unchecked", reason: "no ledger" }],
    });

    const report = parseReport(text);

    expect(report.codeHash).toBeUndefined();
    expect(report.clauses[0]?.line).toBeUndefined();
  });

  it.each([
    { name: "not an object", text: "[]", error: "not a JSON object" },
    { name: "no counts", text: '{"code_hash": null, "clauses": []}', error: '"counts"' },
    {
      name: "a count that is text",
      text: '{"code_hash": null, "counts": {"a": "1"}, "clauses": []}',
      error: '"a"',
    },
    {
      name: "clauses not a list",
      text: '{"code_hash": null, "counts": {}, "clauses": {}}',
      error: '"clauses"',
    },
    {
      name: "a clause not an object",
      text: '{"code_hash": null, "counts": {}, "clauses": [1]}',
      error: "clause 0",
    },
    {
      name: "a clause without a status",
      text: '{"code_hash": null, "counts": {}, "clauses": [{"spec": "a", "clause": "c", "line": 1, "reason": ""}]}',
      error: '"status"',
    },
    {
      name: "a code hash that is a number",
      text: '{"code_hash": 1, "counts": {}, "clauses": []}',
      error: '"code_hash"',
    },
  ])("throws when the report has $name", ({ text, error }) => {
    expect(() => parseReport(text)).toThrow(error);
  });
});

describe("problemLines", () => {
  it("keeps the error and removed-clause lines and drops the status lines", () => {
    const text = [
      "a.md c1: unchecked: not checked",
      "removed clause c9: recorded fail (e1), awaiting your confirmation",
      "error: a.ledger.yaml: cannot be read",
      "",
    ].join("\n");

    expect(problemLines(text)).toEqual([
      "removed clause c9: recorded fail (e1), awaiting your confirmation",
      "error: a.ledger.yaml: cannot be read",
    ]);
  });
});
