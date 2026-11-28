import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const pair = JSON.parse(readFileSync(new URL("turn-pair.json", import.meta.url), "utf8"));
const session = JSON.parse(readFileSync(new URL("session.json", import.meta.url), "utf8"));
const frontendApi = fileURLToPath(new URL("../../frontend/lib/api", import.meta.url));
const compiler = fileURLToPath(new URL("../../frontend/node_modules/typescript/bin/tsc", import.meta.url));
const scratch = mkdtempSync(join(tmpdir(), "vip-contract-"));

try {
  // The object literals preserve role and status discriminants from the JSON sample.
  // A constrained generic accepts additive wire fields the existing client ignores.
  const source = join(scratch, "fixtures.ts");
  writeFileSync(source, [
    `import type { api, Session } from ${JSON.stringify(frontendApi.replaceAll("\\", "/"))};`,
    "function accepts<T>() { return <Payload extends T>(payload: Payload) => payload; }",
    `accepts<Awaited<ReturnType<typeof api.exchange>>>()(${JSON.stringify(pair)});`,
    `accepts<Session>()(${JSON.stringify(session)});`,
  ].join("\n"));

  const check = spawnSync(process.execPath, [
    compiler, "--noEmit", "--strict", "--target", "ES2022",
    "--module", "ESNext", "--moduleResolution", "Bundler", source,
  ], { stdio: "inherit" });

  if (check.error) throw check.error;
  if (check.status !== 0) process.exitCode = check.status ?? 1;
  else console.log("Both VIP v1 response fixtures match the existing frontend API types.");
} finally {
  rmSync(scratch, { recursive: true, force: true });
}
