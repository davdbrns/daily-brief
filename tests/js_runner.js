// Calls one function of site/js/configtools.js for the Python tests.
// Usage: node js_runner.js < {"fn": "validate", "args": [...]}
const path = require("path");
const tools = require(path.join(__dirname, "..", "site", "js", "configtools.js"));

let input = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", (chunk) => { input += chunk; });
process.stdin.on("end", () => {
  const { fn, args } = JSON.parse(input);
  const value = typeof tools[fn] === "function" ? tools[fn](...args) : tools[fn];
  process.stdout.write(JSON.stringify(value === undefined ? null : value));
});
