// The entry VS Code loads for the integration suite. It runs every *.test.cjs here with a small BDD
// runner (describe, it, before, afterEach), because mocha 12 needs a newer Node than the extension host
// of the lowest VS Code the manifest allows.
const { readdirSync } = require("node:fs");
const { join } = require("node:path");

const TEST_TIMEOUT_MS = 60_000;

/** Runs `body`, failing it after TEST_TIMEOUT_MS. */
async function withTimeout(name, body) {
  let timer;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(
      () => reject(new Error(`${name} timed out after ${TEST_TIMEOUT_MS} ms`)),
      TEST_TIMEOUT_MS,
    );
  });
  try {
    await Promise.race([body(), timeout]);
  } finally {
    clearTimeout(timer);
  }
}

/** Collects the suites the test files declare, through globals named as mocha names them. */
function declare(files) {
  const suites = [];
  let current;
  globalThis.describe = (name, body) => {
    current = { name, tests: [], before: [], afterEach: [] };
    suites.push(current);
    body();
    current = undefined;
  };
  globalThis.it = (name, body) => current.tests.push({ name, body });
  globalThis.before = (body) => current.before.push(body);
  globalThis.afterEach = (body) => current.afterEach.push(body);
  for (const file of files) {
    require(file);
  }
  return suites;
}

async function runSuite(suite) {
  console.log(suite.name);
  let failures = 0;
  try {
    for (const hook of suite.before) {
      await withTimeout(`${suite.name}: before`, hook);
    }
  } catch (error) {
    console.log(`  ✗ before all: ${error.stack ?? error}`);
    return suite.tests.length;
  }
  for (const test of suite.tests) {
    try {
      await withTimeout(test.name, test.body);
      console.log(`  ✓ ${test.name}`);
    } catch (error) {
      failures += 1;
      console.log(`  ✗ ${test.name}\n${error.stack ?? error}`);
    }
    for (const hook of suite.afterEach) {
      try {
        await withTimeout(`${test.name}: after`, hook);
      } catch (error) {
        failures += 1;
        console.log(`  ✗ after ${test.name}\n${error.stack ?? error}`);
      }
    }
  }
  return failures;
}

exports.run = async function run() {
  const files = readdirSync(__dirname)
    .filter((name) => name.endsWith(".test.cjs"))
    .map((name) => join(__dirname, name));
  let failures = 0;
  let count = 0;
  for (const suite of declare(files)) {
    count += suite.tests.length;
    failures += await runSuite(suite);
  }
  console.log(`${count - failures} passing, ${failures} failing`);
  if (failures > 0 || count === 0) {
    throw new Error(count === 0 ? "no integration tests were found" : `${failures} integration tests failed`);
  }
};
