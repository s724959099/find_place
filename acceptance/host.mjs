// The API on a port and a database of its own, with two accounts made up for one film.
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdtempSync, realpathSync, rmSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { setTimeout as rest } from "node:timers/promises";

const freePort = () => new Promise((done) => { const s = createServer().listen(0, "127.0.0.1", () => { const { port } = s.address(); s.close(() => done(port)); }); });

export async function open({ root }) {
  const dir = realpathSync(mkdtempSync(join(tmpdir(), "find-place-film-"))), port = await freePort(), url = `http://127.0.0.1:${port}`;
  const words = { alice: randomBytes(12).toString("hex"), bob: randomBytes(12).toString("hex") };
  const env = {
    ...process.env, PORT: String(port), PYTHONPATH: `${root}/src:${root}`, PYTHONDONTWRITEBYTECODE: "1", OPENROUTER_API_KEY: "", GOOGLE_MAPS_API_KEY: "",
    JWT_SECRET: randomBytes(32).toString("hex"), DEMO_USERS: Object.entries(words).map((pair) => pair.join(":")).join(","), DATABASE_URL: `sqlite:///${join(dir, "film.db")}`,
  };
  const api = spawn("uv", ["run", "--quiet", "--project", root, "python", join(root, "acceptance/app.py")], { cwd: dir, env, stdio: ["ignore", "ignore", "pipe"] });
  let said = "";
  api.stderr.on("data", (d) => { said = (said + d).slice(-2000); });
  const close = async () => {
    if (api.exitCode === null && api.signalCode === null) await new Promise((done) => { api.once("exit", done); api.kill(); });
    rmSync(dir, { recursive: true, force: true });
  };
  for (const end = Date.now() + 60_000; ;) {
    if (await fetch(`${url}/health`).then((r) => r.ok, () => false)) break;
    if (api.exitCode !== null || Date.now() > end) { await close(); throw new Error(`API 沒開起來：${said}`); }
    await rest(200);
  }
  const signedIn = async (username) => {
    const answer = await fetch(`${url}/auth/token`, { method: "POST", body: new URLSearchParams({ username, password: words[username] }) });
    return { authorization: `Bearer ${(await answer.json()).access_token}` };
  };
  return { url, as: { alice: await signedIn("alice"), bob: await signedIn("bob") }, close };
}
