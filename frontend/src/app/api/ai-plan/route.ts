/**
 * POST /api/ai-plan — "Import plan with AI" (multipart form: file, width).
 *
 * Runs the local AI pipeline on this computer: `python -m ghai plan-to-house` from the repo's
 * ai/ folder, with the Python environment set up by "Run Checks.cmd" / "Train AI.cmd"
 * (backend/.venv; override with GHAI_PYTHON). The image is written to a private temporary
 * folder, deleted afterwards, and never stored or sent anywhere else. Arguments are passed
 * without a shell; the width is checked first (checkWidth).
 *
 * The answer is the pipeline's JSON plus the overlay picture as a data: URL. A HouseModel is
 * only a proposal: the dialog shows it for review and the workspace's validated edit path
 * decides whether it can be applied.
 *
 * This runs the model on the machine serving the site (local use). A hosted deployment needs a
 * proper inference service instead; set GHAI_AI_IMPORT=off to disable the route.
 */
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { AI_PLAN_LIMITS, checkWidth, sniffImage } from "@/lib/aiPlan";

function fail(status: number, problem: string) {
  return Response.json({ ok: false, house: null, problems: [problem] }, { status });
}

function repoRoot(): string {
  // `next dev` / `next start` run in frontend/; the AI package is ../ai.
  const here = process.cwd();
  return existsSync(path.join(here, "ai", "ghai")) ? here : path.resolve(here, "..");
}

function pythonPath(root: string): string {
  if (process.env.GHAI_PYTHON) return process.env.GHAI_PYTHON;
  return process.platform === "win32" ? path.join(root, "backend", ".venv", "Scripts", "python.exe") : path.join(root, "backend", ".venv", "bin", "python");
}

function run(python: string, args: string[], cwd: string, timeoutMs: number): Promise<{ code: number | null; stderr: string; timedOut: boolean }> {
  return new Promise((resolve) => {
    const child = spawn(python, args, { cwd, windowsHide: true, env: { ...process.env, PYTHONIOENCODING: "utf-8" } });
    let stderr = "";
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      child.kill();
    }, timeoutMs);
    child.stderr.on("data", (d: Buffer) => {
      stderr = (stderr + d.toString()).slice(-4000);
    });
    child.stdout.on("data", () => {});
    child.on("error", (e: Error) => {
      clearTimeout(timer);
      resolve({ code: -1, stderr: String(e), timedOut });
    });
    child.on("close", (code: number | null) => {
      clearTimeout(timer);
      resolve({ code, stderr, timedOut });
    });
  });
}

export async function POST(request: Request) {
  if (process.env.GHAI_AI_IMPORT === "off") return fail(404, "AI import is turned off on this server.");
  let form: FormData;
  try {
    form = await request.formData();
  } catch {
    return fail(400, "Send the plan as a file upload.");
  }
  const file = form.get("file");
  if (!(file instanceof File)) return fail(400, "Choose an image of the plan first.");
  if (file.size > AI_PLAN_LIMITS.maxBytes) return fail(413, `That image is ${(file.size / 1024 / 1024).toFixed(1)} MB; the limit is ${AI_PLAN_LIMITS.maxBytes / 1024 / 1024} MB.`);
  const bytes = new Uint8Array(await file.arrayBuffer());
  const kind = sniffImage(bytes);
  if (!kind) return fail(415, "That file is not a PNG, JPEG or WebP image. (PDF plans: take a screenshot or export the page as an image.)");
  const width = checkWidth(String(form.get("width") ?? ""));
  if (!width.ok) return fail(400, width.error);

  const root = repoRoot();
  const python = pythonPath(root);
  if (!existsSync(path.join(root, "ai", "ghai")) || !existsSync(python)) {
    return fail(503, "The AI isn't set up on this computer yet. Run 'Run Checks.cmd' once, then 'Train AI.cmd' option 1.");
  }
  const dir = await mkdtemp(path.join(os.tmpdir(), "ghai-plan-"));
  try {
    const input = path.join(dir, `plan.${kind}`);
    await writeFile(input, bytes);
    const out = path.join(dir, "out");
    const args = ["-m", "ghai", "plan-to-house", "--input", input, "--out", out];
    if (width.value) args.push("--width", width.value);
    const r = await run(python, args, path.join(root, "ai"), AI_PLAN_LIMITS.timeoutSeconds * 1000);
    if (r.timedOut) return fail(504, `The AI took longer than ${AI_PLAN_LIMITS.timeoutSeconds} s and was stopped. Try a smaller image.`);
    let reply: Record<string, unknown>;
    try {
      reply = JSON.parse(await readFile(path.join(out, "ai-plan.json"), "utf8"));
    } catch {
      const last = r.stderr.trim().split(/\r?\n/).slice(-1)[0] ?? "";
      return fail(500, `The AI did not answer${last ? `: ${last}` : ""}. If PyTorch is missing, run 'Train AI.cmd' option 2.`);
    }
    let overlay: string | null = null;
    if (typeof reply.overlay === "string" && reply.overlay) {
      try {
        overlay = `data:image/png;base64,${(await readFile(reply.overlay)).toString("base64")}`;
      } catch {
        overlay = null;
      }
    }
    return Response.json({ ...reply, overlay });
  } finally {
    await rm(dir, { recursive: true, force: true }).catch(() => {});
  }
}
