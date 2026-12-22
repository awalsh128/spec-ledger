import { createHash } from "node:crypto";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { ensureUv, type ToolCache, type UvArchive, type UvHost, UV_VERSION } from "../src/uv.js";

const ARCHIVE_BYTES = "uv archive";
const TARGET = "x86_64-unknown-linux-gnu";
const URL = `https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/uv-${TARGET}.tar.gz`;
const HTTP_NOT_FOUND = 404;
const SHORT_TIMEOUT_MS = 5;

function sha256(text: string): string {
  return createHash("sha256").update(text).digest("hex");
}

/** A Linux x64 host whose temp folder is removed when the test ends. */
function makeHost(overrides: Partial<UvHost> = {}): UvHost {
  const tempDirectory = mkdtempSync(join(tmpdir(), "uv-test-"));
  onTestFinished(() => {
    rmSync(tempDirectory, { recursive: true, force: true });
  });
  return { platform: "linux", arch: "x64", tempDirectory, ...overrides };
}

/** A tool cache with nothing on the PATH or cached; records the archive files it extracts. */
function makeTools(overrides: Partial<ToolCache> = {}): ToolCache & { extracted: string[] } {
  const extracted: string[] = [];
  return {
    extracted,
    which: () => Promise.resolve(""),
    find: () => "",
    extractTar: (file) => {
      extracted.push(readFileSync(file, "utf8"));
      return Promise.resolve("/extracted");
    },
    cacheDir: (directory) => Promise.resolve(`/cache${directory}`),
    ...overrides,
  };
}

function archives(sha: string): Map<string, UvArchive> {
  return new Map([["linux-x64", { target: TARGET, sha256: sha }]]);
}

/** Stubs `fetch` to answer with `body` and `status`; returns the URLs it was asked for. */
function stubFetch(body: string, status = 200): string[] {
  const urls: string[] = [];
  vi.stubGlobal("fetch", (url: string) => {
    urls.push(url);
    return Promise.resolve(new Response(body, { status }));
  });
  return urls;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("ensureUv", () => {
  it("uses the uv on the PATH", async () => {
    const tools = makeTools({ which: () => Promise.resolve("/usr/bin/uv") });

    const uv = await ensureUv(tools, makeHost());

    expect(uv).toBe("/usr/bin/uv");
  });

  it("uses the uv on the PATH even on a platform with no pinned release", async () => {
    const tools = makeTools({ which: () => Promise.resolve("/usr/bin/uv") });

    const uv = await ensureUv(tools, makeHost({ platform: "win32" }));

    expect(uv).toBe("/usr/bin/uv");
  });

  it("uses the cached release without downloading", async () => {
    const urls = stubFetch(ARCHIVE_BYTES);
    const tools = makeTools({ find: () => "/cache/uv/0" });

    const uv = await ensureUv(tools, makeHost(), archives(sha256(ARCHIVE_BYTES)));

    expect(uv).toBe("/cache/uv/0/uv");
    expect(urls).toEqual([]);
  });

  it("downloads, verifies, extracts and caches the pinned release", async () => {
    const urls = stubFetch(ARCHIVE_BYTES);
    const tools = makeTools();

    const uv = await ensureUv(tools, makeHost(), archives(sha256(ARCHIVE_BYTES)));

    expect(urls).toEqual([URL]);
    expect(tools.extracted).toEqual([ARCHIVE_BYTES]);
    expect(uv).toBe(`/cache/extracted/uv-${TARGET}/uv`);
  });

  it("throws when the download's checksum does not match", async () => {
    stubFetch(ARCHIVE_BYTES);

    const result = ensureUv(makeTools(), makeHost(), archives(sha256("other")));

    await expect(result).rejects.toThrow("not the pinned");
  });

  it("throws with the status when the download is refused", async () => {
    stubFetch("", HTTP_NOT_FOUND);

    const result = ensureUv(makeTools(), makeHost(), archives(sha256(ARCHIVE_BYTES)));

    await expect(result).rejects.toThrow(`failed with HTTP ${String(HTTP_NOT_FOUND)}`);
  });

  it("throws when the download takes longer than the timeout", async () => {
    // Never answers; only the timeout's abort ends the request.
    vi.stubGlobal(
      "fetch",
      (_url: string, init: RequestInit) =>
        new Promise((_resolve, reject) => {
          init.signal?.addEventListener("abort", () => {
            // Like fetch, rejects with the signal's reason: a TimeoutError DOMException.
            const reason: unknown = init.signal?.reason;
            reject(reason instanceof Error ? reason : new Error(String(reason)));
          });
        }),
    );

    const result = ensureUv(makeTools(), makeHost(), archives(sha256(ARCHIVE_BYTES)), SHORT_TIMEOUT_MS);

    await expect(result).rejects.toThrow(`timed out after ${String(SHORT_TIMEOUT_MS / 1000)} s`);
  });

  it("throws on a platform with no pinned release", async () => {
    const result = ensureUv(makeTools(), makeHost({ platform: "win32" }));

    await expect(result).rejects.toThrow("No uv release is pinned for win32-x64");
  });
});
