// Prints, as JSON, the cases of WPT's cookie tests that use `httpCookieTest` and `domCookieTest`
// (cookies/resources/cookie-test.js): each is a cookie string or list of them, set over HTTP or by
// `document.cookie`, and the `document.cookie` a browser should then show.
//
// Usage: node tests/cookie_cases.js WPT_CHECKOUT > cases.json
//
// The output is `{now, cases}`: some cases build dates from the clock, so `now` is when they were
// made, in seconds since 1970.
//
// Each test file's inline scripts run in a sandbox where those two functions record their
// arguments instead of running a test. `.sub` files have their WPT template substitutions made
// first, for the host web-platform.test.

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const root = path.join(process.argv[2], "cookies");
const helper = fs.readFileSync(path.join(root, "resources", "cookie-test.js"), "utf8");

function substitute(text) {
  return text
    .replace(/\{\{host\}\}/g, "web-platform.test")
    .replace(/\{\{domains\[www\]\}\}/g, "www.web-platform.test")
    .replace(/\{\{ports\[http\]\[0\]\}\}/g, "8000")
    .replace(/\{\{ports\[https\]\[0\]\}\}/g, "8443");
}

function files(dir) {
  let out = [];
  for (const name of fs.readdirSync(dir).sort()) {
    const p = path.join(dir, name);
    if (fs.statSync(p).isDirectory()) {
      if (name !== "resources") out = out.concat(files(p));
    } else if (name.endsWith(".html")) {
      out.push(p);
    }
  }
  return out;
}

const cases = [];
for (const file of files(root)) {
  let text = fs.readFileSync(file, "utf8");
  if (!/httpCookieTest|domCookieTest/.test(text)) continue;
  if (file.includes(".sub.")) text = substitute(text);
  const rel = path.relative(process.argv[2], file).split(path.sep).join("/");
  const secure = rel.includes(".https.");
  const scripts = [...text.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
  const record = (kind) => (cookie, expected, name, defaultPath = true) =>
    cases.push({ file: rel, secure, kind, cookie, expected, name, defaultPath: kind === "http" ? defaultPath : false });
  const sandbox = {
    console,
    document: { location: { hostname: "web-platform.test" } },
    location: { hostname: "web-platform.test" },
    window: {},
    promise_test() {},
    test() {},
    async_test() {},
    setup() {},
    test_driver: {},
  };
  vm.createContext(sandbox);
  vm.runInContext(helper, sandbox);
  sandbox.httpCookieTest = record("http");
  sandbox.domCookieTest = record("dom");
  for (const s of scripts) {
    try {
      vm.runInContext(s, sandbox);
    } catch (e) {
      console.error(`${rel}: ${e.message}`);
    }
  }
}
process.stdout.write(JSON.stringify({ now: Math.floor(Date.now() / 1000), cases }, null, 1));
