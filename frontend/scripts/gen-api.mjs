// Generate src/api/schema.d.ts from openapi.json (the FastAPI contract).
// Uses the library API instead of the CLI so that paths containing "#" resolve correctly.
import { readFile, writeFile, mkdir } from "node:fs/promises";
import openapiTS, { astToString } from "openapi-typescript";

const spec = JSON.parse(await readFile(new URL("../openapi.json", import.meta.url), "utf8"));
const ast = await openapiTS(spec);
const header = "// Generated from openapi.json by scripts/gen-api.mjs. Do not edit by hand.\n";
await mkdir(new URL("../src/api/", import.meta.url), { recursive: true });
await writeFile(new URL("../src/api/schema.d.ts", import.meta.url), header + astToString(ast));
console.log("wrote src/api/schema.d.ts");
