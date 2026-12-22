// The TypeScript kit's adapter. It runs inside the container under Node's type stripping, so it and the user's
// code use only erasable syntax: no enums, namespaces or parameter properties.
//
// It speaks the same JSON-lines protocol as the Python adapter (runners/container_runner.py): the settings come
// from the first argument, the first line written is {"started": true}, then one reply per request line. Each
// case runs in a worker thread, so a case that never returns can be stopped at its limit and the next case
// starts in a fresh worker.

import { createInterface } from "node:readline";
import { existsSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { isMainThread, type MessagePort, parentPort, Worker } from "node:worker_threads";

/** A value the wire format cannot carry, or a message that does not fit the protocol. */
class WireError extends Error {}

/** A declared output type, as the judge sends it: its wire type name and the parts it is made of. */
interface Descriptor {
  type: string;
  items?: Descriptor;
  of?: Descriptor;
  fields?: Record<string, Descriptor>;
  values?: string[];
}

/** One case as the worker receives it, after the main thread has checked the request. */
interface Job {
  file: string;
  call: string;
  inputs: Record<string, unknown>;
  outputs: Record<string, Descriptor> | undefined;
}

/** What the worker answers for one case, before the main thread adds the id and the modules. */
type Answer =
  | { outcome: "value"; value: unknown }
  | { outcome: "error"; error: string }
  | { outcome: "timeout" }
  | { outcome: "unserializable"; detail: string }
  | { outcome: "crash"; detail: string }
  | { cannot_start: string };

interface Settings {
  roots: string[];
  case_seconds: number;
  source_modules: string[];
}

const DECIMAL = /^-?\d+(\.\d+)?$/;
const DATE = /^\d{4}-\d{2}-\d{2}$/;
const DATETIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$/;

function send(message: object): void {
  process.stdout.write(`${JSON.stringify(message)}\n`);
}

function describe(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    return false;
  }

  const prototype = Object.getPrototypeOf(value);
  return prototype === Object.prototype || prototype === null;
}

// --- values on the wire -----------------------------------------------------------------------------------

/** Turns a tagged input value into the plain JavaScript value the function receives. */
function decodeValue(tagged: unknown): unknown {
  if (!isPlainObject(tagged) || typeof tagged.type !== "string") {
    throw new WireError("an input is not a tagged value");
  }

  const { type } = tagged;
  if (type === "none") {
    requireOnlyKeys(tagged, ["type"], "none");
    return undefined;
  }

  requireOnlyKeys(tagged, ["type", "value"], type);
  const value = tagged.value;
  switch (type) {
    case "str":
    case "decimal":
    case "datetime":
    case "date":
      return requireText(value, type);
    case "bool":
      if (typeof value !== "boolean") {
        throw new WireError("bool value is not a boolean");
      }

      return value;
    case "int":
      return decodeInt(value);
    case "float":
      return decodeFloat(value);
    case "list":
      if (!Array.isArray(value)) {
        throw new WireError("list value is not an array");
      }

      return value.map(decodeValue);
    case "dict":
      if (!isPlainObject(value)) {
        throw new WireError("dict value is not an object");
      }

      return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, decodeValue(item)]));
    default:
      throw new WireError(`unknown value type ${type}`);
  }
}

function requireOnlyKeys(object: Record<string, unknown>, allowed: string[], type: string): void {
  const extra = Object.keys(object).filter((key) => !allowed.includes(key));
  if (extra.length > 0) {
    throw new WireError(`${type} value has unknown field ${extra.join(", ")}`);
  }
}

function requireText(value: unknown, type: string): string {
  if (typeof value !== "string") {
    throw new WireError(`${type} value is not a string`);
  }

  if (type === "decimal" && !DECIMAL.test(value)) {
    throw new WireError(`decimal value is not a decimal number: ${value}`);
  }

  if (type === "date" && !DATE.test(value)) {
    throw new WireError(`date value is not a date: ${value}`);
  }

  if (type === "datetime" && !DATETIME.test(value)) {
    throw new WireError(`datetime value is not a date-time with an offset: ${value}`);
  }

  return value;
}

function decodeInt(value: unknown): number {
  if (typeof value !== "string" || !/^-?\d+$/.test(value)) {
    throw new WireError("int value is not a whole number in text");
  }

  const number = Number(value);
  if (!Number.isSafeInteger(number)) {
    throw new WireError(`int value is outside the safe JavaScript range: ${value}`);
  }

  return number;
}

function decodeFloat(value: unknown): number {
  if (typeof value !== "string" || !Number.isFinite(Number(value)) || value.trim() === "") {
    throw new WireError("float value is not a finite number in text");
  }

  return Number(value);
}

/** Tags a returned value with the type the binding declares, one part at a time. */
function encodeDeclared(value: unknown, descriptor: Descriptor): unknown {
  if (descriptor.type === "optional") {
    if (value === undefined || value === null) {
      return { type: "none" };
    }

    return encodeDeclared(value, requireDescriptor(descriptor.of));
  }

  if (value === undefined || value === null) {
    throw new WireError(`expected ${descriptor.type}, got nothing`);
  }

  switch (descriptor.type) {
    case "str":
    case "enum":
      return tagText("str", value, descriptor.values);
    case "decimal":
      return tagText("decimal", value);
    case "date":
      return tagText("date", value);
    case "datetime":
      return tagText("datetime", value);
    case "bool":
      if (typeof value !== "boolean") {
        throw new WireError("expected a boolean");
      }

      return { type: "bool", value };
    case "int":
      if (typeof value !== "number" || !Number.isSafeInteger(value)) {
        throw new WireError("expected a safe integer");
      }

      return { type: "int", value: String(value) };
    case "float":
      if (typeof value !== "number" || !Number.isFinite(value)) {
        throw new WireError("expected a finite number");
      }

      return { type: "float", value: String(value) };
    case "list":
      if (!Array.isArray(value)) {
        throw new WireError("expected an array");
      }

      return {
        type: "list",
        value: value.map((item) => encodeDeclared(item, requireDescriptor(descriptor.items))),
      };
    case "record":
      return encodeRecord(value, descriptor.fields ?? {});
    default:
      throw new WireError(`unknown declared type ${descriptor.type}`);
  }
}

function requireDescriptor(descriptor: Descriptor | undefined): Descriptor {
  if (descriptor === undefined) {
    throw new WireError("a declared type is missing a part");
  }

  return descriptor;
}

function tagText(type: string, value: unknown, allowed?: string[]): unknown {
  if (typeof value !== "string") {
    throw new WireError(`expected text for ${type}`);
  }

  if (allowed !== undefined && !allowed.includes(value)) {
    throw new WireError(`${value} is not one of ${allowed.join(", ")}`);
  }

  if (type === "decimal" && !DECIMAL.test(value)) {
    throw new WireError(`not a decimal number: ${value}`);
  }

  if (type === "date" && !DATE.test(value)) {
    throw new WireError(`not a date: ${value}`);
  }

  if (type === "datetime" && !DATETIME.test(value)) {
    throw new WireError(`not a date-time with an offset: ${value}`);
  }

  return { type, value };
}

function encodeRecord(value: unknown, fields: Record<string, Descriptor>): unknown {
  if (!isPlainObject(value)) {
    throw new WireError("expected an object for a record");
  }

  const names = Object.keys(fields).sort();
  if (JSON.stringify(Object.keys(value).sort()) !== JSON.stringify(names)) {
    throw new WireError(`expected the fields ${names.join(", ")}`);
  }

  const parts = Object.fromEntries(names.map((name) => [name, encodeDeclared(value[name], fields[name])]));
  return { type: "dict", value: parts };
}

/** Tags a returned value by what it is at run time, for a binding that declares no output types. */
function encodeInferred(value: unknown): unknown {
  if (value === undefined || value === null) {
    return { type: "none" };
  }

  if (typeof value === "boolean") {
    return { type: "bool", value };
  }

  if (typeof value === "string") {
    return { type: "str", value };
  }

  if (typeof value === "bigint") {
    return { type: "int", value: value.toString() };
  }

  if (typeof value === "number") {
    if (!Number.isFinite(value)) {
      throw new WireError(`not a finite number: ${value}`);
    }

    return Number.isSafeInteger(value)
      ? { type: "int", value: String(value) }
      : { type: "float", value: String(value) };
  }

  if (Array.isArray(value)) {
    return { type: "list", value: value.map(encodeInferred) };
  }

  if (isPlainObject(value)) {
    return {
      type: "dict",
      value: Object.fromEntries(Object.entries(value).map(([key, item]) => [key, encodeInferred(item)])),
    };
  }

  throw new WireError(`a ${typeof value} cannot be sent`);
}

/** The wire value for what the function returned: bare for one declared output, a mapping for several. */
function encodeReturn(returned: unknown, outputs: Record<string, Descriptor> | undefined): unknown {
  if (outputs === undefined) {
    return encodeInferred(returned);
  }

  const names = Object.keys(outputs);
  if (names.length === 1) {
    return encodeDeclared(returned, requireDescriptor(outputs[names[0]]));
  }

  return encodeRecord(returned, outputs);
}

// --- running a case ---------------------------------------------------------------------------------------

/** The parameter names of a function, read from its source. The stripped source keeps the parameter list, with
 * the types blanked out. Destructured or rest parameters are not supported. */
function parameterNames(fn: (...args: unknown[]) => unknown): string[] {
  const source = Function.prototype.toString.call(fn);
  const open = source.indexOf("(");
  const close = source.indexOf(")", open);
  if (open < 0 || close < 0) {
    throw new WireError("cannot read the parameters of the function");
  }

  const list = source.slice(open + 1, close).trim();
  if (list === "") {
    return [];
  }

  return list.split(",").map((part) => {
    const match = /^\s*([A-Za-z_$][\w$]*)/.exec(part);
    if (match === null || part.includes("...") || part.includes("{") || part.includes("[")) {
      throw new WireError("the function has a parameter that cannot be passed by name");
    }

    return match[1];
  });
}

/** The arguments in parameter order, refusing an input the function has no parameter for. */
function bindArguments(fn: (...args: unknown[]) => unknown, inputs: Record<string, unknown>): unknown[] {
  const names = parameterNames(fn);
  const unknown = Object.keys(inputs).filter((name) => !names.includes(name));
  if (unknown.length > 0) {
    throw new WireError(`the inputs do not fit the function: no parameter ${unknown.join(", ")}`);
  }

  return names.map((name) => inputs[name]);
}

async function answer(job: Job): Promise<Answer> {
  let module: Record<string, unknown>;
  try {
    module = (await import(pathToFileURL(job.file).href)) as Record<string, unknown>;
  } catch (error) {
    return { outcome: "crash", detail: describe(error) };
  }

  const name = job.call.slice(job.call.indexOf(":") + 1);
  const fn = module[name];
  if (typeof fn !== "function") {
    return { cannot_start: `function not found: ${job.call}` };
  }

  let args: unknown[];
  try {
    args = bindArguments(fn as (...args: unknown[]) => unknown, job.inputs);
  } catch (error) {
    return { outcome: "crash", detail: describe(error) };
  }

  let returned: unknown;
  try {
    returned = await (fn as (...args: unknown[]) => unknown)(...args);
  } catch (error) {
    return { outcome: "error", error: error instanceof Error ? error.name : "unknown" };
  }

  try {
    return { outcome: "value", value: encodeReturn(returned, job.outputs) };
  } catch (error) {
    return { outcome: "unserializable", detail: describe(error) };
  }
}

/** The worker side: answers each job it is sent until the main thread stops it. */
function serveWorker(port: MessagePort): void {
  port.on("message", (job: Job) => {
    void answer(job).then((result) => port.postMessage(result));
  });
}

/** Runs cases one at a time. A case past its limit ends its worker; the next case gets a fresh one. */
class CaseRunner {
  private worker: Worker | undefined;
  private readonly caseSeconds: number;

  constructor(caseSeconds: number) {
    this.caseSeconds = caseSeconds;
  }

  run(job: Job): Promise<Answer> {
    const worker = this.worker ?? this.start();
    return new Promise((resolve) => {
      let settled = false;
      const settle = (result: Answer): void => {
        if (settled) {
          return;
        }

        settled = true;
        clearTimeout(timer);
        worker.off("message", onMessage);
        worker.off("error", onError);
        worker.off("exit", onExit);
        resolve(result);
      };

      const onMessage = (result: Answer): void => settle(result);
      const onError = (error: Error): void => {
        this.worker = undefined;
        settle({ outcome: "crash", detail: describe(error) });
      };

      const onExit = (): void => {
        this.worker = undefined;
        settle({ outcome: "crash", detail: "the case ended without an answer" });
      };

      const timer = setTimeout(() => {
        this.worker = undefined;
        void worker.terminate();
        settle({ outcome: "timeout" });
      }, this.caseSeconds * 1000);
      worker.on("message", onMessage);
      worker.on("error", onError);
      worker.on("exit", onExit);
      worker.postMessage(job);
    });
  }

  close(): void {
    void this.worker?.terminate();
    this.worker = undefined;
  }

  private start(): Worker {
    // The worker runs this same file: Node's type stripping applies to it because the flag is inherited.
    this.worker = new Worker(process.argv[1], { execArgv: process.execArgv });
    return this.worker;
  }
}

// --- the protocol -----------------------------------------------------------------------------------------

function readSettings(text: string | undefined): Settings {
  const parsed: unknown = text === undefined ? undefined : JSON.parse(text);
  if (!isPlainObject(parsed) || !Array.isArray(parsed.roots) || typeof parsed.case_seconds !== "number") {
    throw new WireError("the settings are missing roots or case_seconds");
  }

  const sourceModules = Array.isArray(parsed.source_modules) ? parsed.source_modules.map(String) : [];
  return {
    roots: parsed.roots.map(String),
    case_seconds: parsed.case_seconds,
    source_modules: sourceModules,
  };
}

/** The file that holds a dotted module name, looked for in each root in order. */
function moduleFile(entry: string, roots: string[]): string | undefined {
  const relative = `${entry.split(".").join("/")}.ts`;
  return roots.map((root) => join(root, relative)).find((candidate) => existsSync(candidate));
}

interface Request {
  id: string;
  call: string;
  inputs: Record<string, unknown>;
  outputs: Record<string, Descriptor> | undefined;
}

/** Checks one request line: exactly the known fields, each of the right shape. Throws WireError otherwise. */
function parseRequest(line: string): Request {
  const request: unknown = JSON.parse(line);
  if (!isPlainObject(request)) {
    throw new WireError("the request is not an object");
  }

  const allowed = ["id", "call", "inputs", "outputs"];
  const extra = Object.keys(request).filter((key) => !allowed.includes(key));
  if (extra.length > 0) {
    throw new WireError(`the request has unknown field ${extra.join(", ")}`);
  }

  if (typeof request.id !== "string" || typeof request.call !== "string" || !isPlainObject(request.inputs)) {
    throw new WireError("the request needs a text id and call and an object of inputs");
  }

  if (!/^[^:]+:[^:]+$/.test(request.call)) {
    throw new WireError(`the call is not module:function: ${request.call}`);
  }

  const inputs = Object.fromEntries(
    Object.entries(request.inputs).map(([name, value]) => [name, decodeValue(value)])
  );
  return {
    id: request.id,
    call: request.call,
    inputs,
    outputs: request.outputs === undefined ? undefined : readDescriptors(request.outputs),
  };
}

function readDescriptors(value: unknown): Record<string, Descriptor> {
  if (!isPlainObject(value)) {
    throw new WireError("outputs is not an object of declared types");
  }

  return Object.fromEntries(
    Object.entries(value).map(([name, descriptor]) => [name, readDescriptor(descriptor)])
  );
}

function readDescriptor(value: unknown): Descriptor {
  if (!isPlainObject(value) || typeof value.type !== "string") {
    throw new WireError("a declared type has no type name");
  }

  const descriptor: Descriptor = { type: value.type };
  if (value.items !== undefined) {
    descriptor.items = readDescriptor(value.items);
  }

  if (value.of !== undefined) {
    descriptor.of = readDescriptor(value.of);
  }

  if (value.fields !== undefined) {
    descriptor.fields = readDescriptors(value.fields);
  }

  if (Array.isArray(value.values)) {
    descriptor.values = value.values.map(String);
  }

  return descriptor;
}

async function main(): Promise<void> {
  const settings = readSettings(process.argv[2]);
  const runner = new CaseRunner(settings.case_seconds);
  // The runner matches this line byte for byte, as it does the Python adapter's.
  process.stdout.write('{"started": true}\n');
  const lines = createInterface({ input: process.stdin });
  for await (const line of lines) {
    if (line.trim() === "") {
      continue;
    }

    const outcome = await handle(line, settings, runner);
    if (outcome === "stop") {
      lines.close();
      break;
    }
  }

  runner.close();
}

/** Answers one request line. Returns "stop" when the function cannot be found and the run should end. */
async function handle(line: string, settings: Settings, runner: CaseRunner): Promise<"next" | "stop"> {
  let request: Request;
  try {
    request = parseRequest(line);
  } catch (error) {
    send({ outcome: "crash", detail: describe(error) });
    return "next";
  }

  const entry = request.call.slice(0, request.call.indexOf(":"));
  const file = moduleFile(entry, settings.roots);
  if (file === undefined) {
    send({ cannot_start: `function not found: no module ${entry}` });
    return "stop";
  }

  const result = await runner.run({
    file,
    call: request.call,
    inputs: request.inputs,
    outputs: request.outputs,
  });
  if ("cannot_start" in result) {
    send(result);
    return "stop";
  }

  const modules = settings.source_modules.includes(entry) ? { [entry]: file } : {};
  send({ id: request.id, modules, ...result });
  return "next";
}

if (isMainThread) {
  main().catch((error: unknown) => {
    send({ outcome: "crash", detail: describe(error) });
    process.exitCode = 1;
  });
} else {
  serveWorker(parentPort as MessagePort);
}
