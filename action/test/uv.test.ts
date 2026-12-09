import { createHash } from "node:crypto";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { type ToolCache, type UvArchive, ensureUv, UV_VERSION } from "../src/uv.js";

const ARCHIVE_BYTES = "uv archive";
const TARGET = "x86_64-unknown-linux-gnu";

function sha256(text: string): string {
  return createHash("sha256").update(text).digest("hex");
}

/** A tool cache with nothing on the PATH or cached, whose downloads hold `ARCHIVE_BYTES`. */
function makeTools(overrides: Partial<ToolCache> = {}): ToolCache & { downloads: string[] } {
  const downloads: string[] = [];
  return {
    downloads,
    which: () => Promise.resolve(""),
    find: () => "",
    downloadTool: (url) => {
      downloads.push(url);
      const file = join(mkdtempSync(join(tmpdir(), "uv-test-")), "uv.tar.gz");
      writeFileSync(file, ARCHIVE_BYTES);
      return Promise.resolve(file);
    },
    extractTar: () => Promise.resolve("/extracted"),
    cacheDir: (directory) => Promise.resolve(`/cache${directory}`),
    ...overrides,
  };
}

function archives(sha: string): Map<string, UvArchive> {
  return new Map([["linux-x64", { target: TARGET, sha256: sha }]]);
}

describe("ensureUv", () => {
  it("uses the uv on the PATH", async () => {
    const tools = makeTools({ which: () => Promise.resolve("/usr/bin/uv") });

    expect(await ensureUv(tools, "linux", "x64")).toBe("/usr/bin/uv");
  });

  it("uses the cached release without downloading", async () => {
    const tools = makeTools({ find: () => "/cache/uv/0" });

    const uv = await ensureUv(tools, "linux", "x64", archives(sha256(ARCHIVE_BYTES)));

    expect(uv).toBe("/cache/uv/0/uv");
    expect(tools.downloads).toEqual([]);
  });

  it("downloads, verifies and caches the pinned release", async () => {
    const tools = makeTools();

    const uv = await ensureUv(tools, "linux", "x64", archives(sha256(ARCHIVE_BYTES)));

    expect(tools.downloads).toEqual([
      `https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/uv-${TARGET}.tar.gz`,
    ]);
    expect(uv).toBe(`/cache/extracted/uv-${TARGET}/uv`);
  });

  it("throws when the download's checksum does not match", async () => {
    await expect(ensureUv(makeTools(), "linux", "x64", archives(sha256("other")))).rejects.toThrow(
      "not the pinned",
    );
  });

  it("throws on a platform with no pinned release", async () => {
    await expect(ensureUv(makeTools(), "win32", "x64")).rejects.toThrow(
      "No uv release is pinned for win32-x64",
    );
  });
});
