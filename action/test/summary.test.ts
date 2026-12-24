import { describe, expect, it } from "vitest";
import type { Report } from "../src/report.js";
import { summarize } from "../src/summary.js";

function makeReport(overrides: Partial<Report> = {}): Report {
  return {
    codeHash: "abcdef0123456789",
    counts: new Map([
      ["failing", 1],
      ["example_verified", 1],
    ]),
    clauses: [
      { spec: "a.md", clause: "c1", line: 3, status: "failing", reason: "recorded fail | e1" },
      { spec: "a.md", clause: "c2", line: 5, status: "example_verified", reason: "1 of 1 examples" },
    ],
    removed: [],
    errors: [],
    ...overrides,
  };
}

describe("summarize", () => {
  it("names the short code hash the statuses were checked against", () => {
    expect(summarize(makeReport(), [])).toContain("checked against code hash `abcdef012345`.");
  });

  it("names each code hash once when the clauses are in several languages", () => {
    const clause = { spec: "a.md", line: 3, status: "example_verified", reason: "1 of 1 examples" };
    const clauses = [
      { ...clause, clause: "c1", codeHash: "a".repeat(64) },
      { ...clause, clause: "c2", codeHash: "b".repeat(64) },
      { ...clause, clause: "c3", codeHash: "b".repeat(64) },
    ];

    const summary = summarize(makeReport({ codeHash: undefined, clauses }), []);

    expect(summary).toContain("against code hash `aaaaaaaaaaaa`, `bbbbbbbbbbbb`.");
  });

  it("says so when there is no code hash", () => {
    expect(summarize(makeReport({ codeHash: undefined }), [])).toContain("code hash none:");
  });

  it("counts the clauses by status", () => {
    const summary = summarize(makeReport(), []);

    expect(summary).toContain("| failing | 1 |\n| example_verified | 1 |");
  });

  it("lists only the clauses that are not verified, with pipes escaped", () => {
    const summary = summarize(makeReport(), []);

    expect(summary).toContain("| a.md | 3 | c1 | failing | recorded fail \\| e1 |");
    expect(summary).not.toContain("| c2 |");
  });

  it("leaves out the clause table when every clause is verified", () => {
    const report = makeReport({ clauses: [] });

    expect(summarize(report, [])).not.toContain("Clauses not verified");
  });

  it("lists why the report failed", () => {
    expect(summarize(makeReport(), ["error: a.ledger.yaml: bad"])).toContain(
      "### Why the report failed\n\n- error: a.ledger.yaml: bad",
    );
  });
});
