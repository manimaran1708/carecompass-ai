// Runs the frontend's own validateData/validateResponse (from scripts/results.js)
// against a data document read from stdin. Prints {"data": [...], "response": [...]}.
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../../scripts/results.js", import.meta.url), "utf8");
const start = src.indexOf("const isStr");
const end = src.indexOf("Simulated intent routing");
const body = src.slice(start, src.lastIndexOf("/*", end));
const prelude = src.slice(src.indexOf("const PRESENTATIONS"), src.indexOf("const reduceMotion"));

const input = JSON.parse(readFileSync(0, "utf8"));
const factory = new Function("state", `${prelude}\n${body}\nreturn { validateData, validateResponse };`);
const d = input.data;
const state = { data: d, sources: new Map(d.sources.map((s) => [s.id, s])),
  providers: new Map(d.providers.map((p) => [p.id, p])), benefits: new Map(d.benefits.map((b) => [b.id, b])) };
const { validateData, validateResponse } = factory(state);
console.log(JSON.stringify({ data: validateData(d), response: validateResponse(d.responses[input.key]) }));
