/** The output of `spec-ledger report --json`, parsed into types. */

/** One clause's trust status, as `spec-ledger report --json` prints it. */
export interface ClauseEntry {
  /** The spec's path, relative to the project. */
  readonly spec: string;
  /** The clause id, or `-` for a spec with no accepted clause. */
  readonly clause: string;
  /** The 1-based line in the spec of the block the clause stands for; undefined when there is none. */
  readonly line: number | undefined;
  /** The headline status, such as `failing` or `example_verified`. */
  readonly status: string;
  /** The status line without its label. */
  readonly reason: string;
  /** The hash of its language's code; undefined without a binding, and in reports that do not give it. */
  readonly codeHash?: string | undefined;
}

/** The whole report. */
export interface Report {
  /**
   * The hash of the code the statuses were checked against; undefined when no run copy could be made, and when
   * the clauses are bound to code in several languages, each with its own.
   */
  readonly codeHash: string | undefined;
  /** The number of clauses with each status. */
  readonly counts: ReadonlyMap<string, number>;
  readonly clauses: readonly ClauseEntry[];
  /** Clauses that are gone but whose recorded failure awaits the person's confirmation. */
  readonly removed: readonly string[];
  /** Records and files that cannot be read, and why checks cannot run. */
  readonly errors: readonly string[];
}

/** The statuses that say the code was checked and passed. */
export const VERIFIED_STATUSES: ReadonlySet<string> = new Set(["example_verified", "property_checked"]);

/** The status of a clause whose recorded check failed. */
export const FAILING = "failing";
/** The status of a clause whose spec text changed since it was checked. */
export const SOURCE_CHANGED = "source_changed";
/** The status of a clause whose text is gone from the spec. */
export const ORPHANED = "orphaned";

/**
 * Parses the output of `spec-ledger report --json`.
 *
 * @throws Error naming the first field that is missing or of the wrong type.
 */
export function parseReport(text: string): Report {
  const parsed: unknown = JSON.parse(text);
  if (!isRecord(parsed)) {
    throw new Error("The report is not a JSON object.");
  }
  const counts = new Map<string, number>();
  for (const [status, count] of Object.entries(field(parsed, "counts", isRecord))) {
    if (typeof count !== "number") {
      throw new Error(`The report's count of "${status}" is not a number.`);
    }
    counts.set(status, count);
  }
  const clauses = field(parsed, "clauses", (v): v is unknown[] => Array.isArray(v)).map(parseClause);
  const removed = field(parsed, "removed", isStringArray);
  const errors = field(parsed, "errors", isStringArray);
  const codeHash = field(parsed, "code_hash", isStringOrNull) ?? undefined;
  return { codeHash, counts, clauses, removed, errors };
}

/**
 * Parses one entry of the report's `clauses`.
 *
 * @throws Error when the entry is not an object or a field is missing or of the wrong type.
 */
function parseClause(value: unknown, index: number): ClauseEntry {
  if (!isRecord(value)) {
    throw new Error(`The report's clause ${String(index)} is not an object.`);
  }
  const line = field(value, "line", (v): v is number | null => v === null || typeof v === "number");
  return {
    spec: field(value, "spec", isString),
    clause: field(value, "clause", isString),
    line: line ?? undefined,
    status: field(value, "status", isString),
    reason: field(value, "reason", isString),
    codeHash: isString(value["code_hash"]) ? value["code_hash"] : undefined,
  };
}

/**
 * Returns the named field when the guard accepts it.
 *
 * @throws Error naming the field when it is missing or the guard rejects it.
 */
function field<T>(record: Record<string, unknown>, name: string, guard: (value: unknown) => value is T): T {
  const value = record[name];
  if (!guard(value)) {
    throw new Error(`The report's "${name}" is missing or of the wrong type.`);
  }
  return value;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isString(value: unknown): value is string {
  return typeof value === "string";
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every(isString);
}

function isStringOrNull(value: unknown): value is string | null {
  return value === null || typeof value === "string";
}
