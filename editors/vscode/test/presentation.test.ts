import { describe, expect, it } from "vitest";

import {
  gutterMarks,
  iconFor,
  parseSpecStatuses,
  statusBarView,
  type ClauseStatus,
  type SpecStatuses,
} from "../src/presentation.js";

const URI = "file:///work/project/pricing.md";
const CODE_HASH = "a".repeat(64);
const VERIFIED: ClauseStatus = {
  clause: "c1",
  line: 3,
  headline: "example_verified",
  label: "example-verified",
  summary: "example-verified: 2 of 2 examples at aaaaaaaaaaaa",
};

// Lines in the open document; a clause past them is from a longer saved file.
const LINE_COUNT = 5;

function spec(statuses: readonly ClauseStatus[], codeHash: string | null = CODE_HASH): SpecStatuses {
  return { uri: URI, codeHash, statuses };
}

function status(headline: string, clause = "c1", line: number | null = 3): ClauseStatus {
  return { clause, line, headline, label: `label of ${headline}`, summary: "something" };
}

describe("parseSpecStatuses", () => {
  it("returns the notification the server sends", () => {
    const sent = {
      uri: URI,
      codeHash: CODE_HASH,
      statuses: [VERIFIED, { ...VERIFIED, clause: "c2", line: null }],
    };

    const parsed = parseSpecStatuses(sent);

    expect(parsed).toEqual(sent);
  });

  it("accepts a clause on line 1", () => {
    const sent = { uri: URI, codeHash: CODE_HASH, statuses: [{ ...VERIFIED, line: 1 }] };

    const parsed = parseSpecStatuses(sent);

    expect(parsed).toEqual(sent);
  });

  it.each([
    ["not an object", "statuses"],
    ["no uri", { codeHash: null, statuses: [] }],
    ["a code hash that is not text", { uri: URI, codeHash: 1, statuses: [] }],
    ["statuses that are not a list", { uri: URI, codeHash: null, statuses: {} }],
    ["a line below 1", { uri: URI, codeHash: null, statuses: [{ ...VERIFIED, line: 0 }] }],
    [
      "a line that is not a whole number",
      { uri: URI, codeHash: null, statuses: [{ ...VERIFIED, line: 2.5 }] },
    ],
    ["a status without a label", { uri: URI, codeHash: null, statuses: [{ ...VERIFIED, label: undefined }] }],
    [
      "a status without a summary",
      { uri: URI, codeHash: null, statuses: [{ ...VERIFIED, summary: undefined }] },
    ],
  ])("returns undefined for %s", (_case, sent) => {
    const parsed = parseSpecStatuses(sent);

    expect(parsed).toBeUndefined();
  });
});

describe("iconFor", () => {
  it.each([
    ["example_verified", "verified"],
    ["property_checked", "property"],
    ["human_confirmed", "confirmed"],
    ["unchecked", "unchecked"],
    ["failing", "failing"],
    ["source_changed", "changed"],
    ["orphaned", "changed"],
    ["ambiguous", "ambiguous"],
    ["a_status_added_later", "unchecked"],
  ])("returns the %s icon as %s", (headline, icon) => {
    expect(iconFor(headline)).toBe(icon);
  });
});

describe("gutterMarks", () => {
  it("marks each clause's line from 0 with a hover naming the clause and its summary", () => {
    const marks = gutterMarks(spec([VERIFIED]), LINE_COUNT);

    expect(marks).toEqual([
      { line: 2, icon: "verified", hover: "c1 · example-verified: 2 of 2 examples at aaaaaaaaaaaa" },
    ]);
  });

  it("leaves out a clause with no line", () => {
    const marks = gutterMarks(spec([status("orphaned", "c2", null)]), LINE_COUNT);

    expect(marks).toEqual([]);
  });

  it.each([
    ["before the last line", LINE_COUNT - 1, [LINE_COUNT - 2]],
    ["on the last line", LINE_COUNT, [LINE_COUNT - 1]],
    ["past the end of the document", LINE_COUNT + 1, []],
  ])("keeps a clause %s only while the document has that line", (_case, line, expected) => {
    const marks = gutterMarks(spec([status("failing", "c1", line)]), LINE_COUNT);

    expect(marks.map((mark) => mark.line)).toEqual(expected);
  });
});

describe("statusBarView", () => {
  it("counts clauses by status, those needing attention first", () => {
    const statuses = [
      status("example_verified", "c1"),
      status("failing", "c2"),
      status("example_verified", "c3"),
      status("source_changed", "c4"),
    ];

    const view = statusBarView(spec(statuses));

    expect(view.text).toBe(
      "spec-ledger: 1 label of failing · 1 label of source_changed · 2 label of example_verified (code aaaaaaaaaaaa)",
    );
  });

  it("names the short code hash in the tooltip", () => {
    const view = statusBarView(spec([VERIFIED]));

    expect(view.tooltip).toBe("Statuses checked against code aaaaaaaaaaaa. Click to open the review page.");
  });

  it("says so in the text and the tooltip when there is no single code hash", () => {
    const view = statusBarView(spec([VERIFIED], null));

    expect(view.text).toBe("spec-ledger: 1 example-verified (no single code hash)");
    expect(view.tooltip).toContain("the clauses are in several languages, or the code could not be copied");
  });

  it("says so when the spec has no clauses", () => {
    const view = statusBarView(spec([]));

    expect(view.text).toBe("spec-ledger: no clauses");
  });

  it("puts a status the client does not know after the known ones", () => {
    const view = statusBarView(spec([status("a_status_added_later", "c1"), status("failing", "c2")]));

    expect(view.text).toBe(
      "spec-ledger: 1 label of failing · 1 label of a_status_added_later (code aaaaaaaaaaaa)",
    );
  });
});
