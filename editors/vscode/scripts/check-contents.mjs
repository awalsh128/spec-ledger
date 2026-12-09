// Fails unless the packaged .vsix holds exactly the allowed files, so tests, sources and maps never ship.
import { execFileSync } from "node:child_process";

const ALLOWED = new Set([
  "dist/extension.cjs",
  "package.json",
  "README.md",
  "LICENSE",
  "NOTICE",
  "CHANGELOG.md",
  "images/icon.png",
  ...["verified", "property", "confirmed", "unchecked", "failing", "changed", "ambiguous"].map(
    (icon) => `images/gutter/${icon}.svg`,
  ),
]);

const listed = execFileSync("npx", ["vsce", "ls", "--no-dependencies"], { encoding: "utf8" })
  .split("\n")
  .map((line) => line.trim())
  .filter((line) => line !== "");
const unexpected = listed.filter((path) => !ALLOWED.has(path));
if (unexpected.length > 0) {
  console.error(`Files outside the allowlist would ship:\n${unexpected.join("\n")}`);
  process.exit(1);
}
console.log(`The package holds only allowed files:\n${listed.join("\n")}`);
