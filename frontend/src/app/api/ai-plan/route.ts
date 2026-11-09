/**
 * POST /api/ai-plan — "Import plan with AI" (multipart form: file, width).
 *
 * A drawing package with upper floors sends `file` and `width` once per floor, ground floor
 * first, in the same order (an upper floor's width may be empty). The pipeline then builds ONE
 * house with all the floors; stairs only where the drawings settle them.
 *
 * Runs the local AI pipeline on this computer: `python -m ghai plan-to-house` from the repo's
 * ai/ folder, with the Python environment set up by "Run Checks.cmd" / "Train AI.cmd"
 * (backend/.venv; override with GHAI_PYTHON). The image is written to a private temporary
 * folder and deleted afterwards. Prepared source images return to the browser for review
 * and can be saved privately with a cloud project. Arguments are passed
 * without a shell; the width is checked first (checkWidth).
 *
 * The answer is the pipeline's JSON plus the overlay picture as a data: URL. A HouseModel is
 * only a proposal: the dialog shows it for review and the workspace's validated edit path
 * decides whether it can be applied.
 *
 * The Docker deployment packages the same Python runtime. Hosted imports require accounts
 * with GHAI_REQUIRE_AUTH=on and use a pinned model plus bounded inference admission.
 */
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { AI_PLAN_LIMITS, checkWidth, floorName, sniffImage } from "@/lib/aiPlan";
import { type ReviewSheet, validateRecognitionTrace, validateReviewStore } from "@/lib/aiReview";
import { authenticatedCloud } from "@/lib/cloudServer";
import { AiAdmission } from "@/lib/aiAdmission";
import { desktopEnabled } from '@/lib/desktopSecurity';
import { desktopStorage } from '@/lib/desktopStorage';
import { reviewAssetId } from '@/lib/reviewAssets';

const admission = new AiAdmission();

function fail(status: number, problem: string) {
  return Response.json({ ok: false, house: null, problems: [problem] }, { status });
}

function repoRoot(): string {
  if (process.env.GHAI_AI_ROOT) return process.env.GHAI_AI_ROOT;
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
  let userId = "local";
  if (!desktopEnabled() && process.env.GHAI_REQUIRE_AUTH === "on") {
    const origin = request.headers.get("origin");
    if (!origin || origin !== (process.env.APP_ORIGIN || new URL(request.url).origin)) return fail(403, "Request origin is not allowed.");
    const auth = await authenticatedCloud();
    if (!auth) return fail(401, "Sign in from Settings to import a plan with AI.");
    userId = auth.user.id;
  }
  let form: FormData;
  try {
    form = await request.formData();
  } catch {
    return fail(400, "Send the plan as a file upload.");
  }
  const files = form.getAll("file");
  const widthsRaw = form.getAll("width").map((w) => String(w ?? ""));
  if (!files.length || !files.every((f): f is File => f instanceof File)) return fail(400, "Choose an image of the plan first.");
  if (files.length > AI_PLAN_LIMITS.maxFloors) return fail(400, `At most ${AI_PLAN_LIMITS.maxFloors} floor plans at a time.`);
  const plans: { bytes: Uint8Array; kind: string; width: string }[] = [];
  for (const [i, file] of (files as File[]).entries()) {
    const floor = floorName(i);
    if (file.size > AI_PLAN_LIMITS.maxBytes) return fail(413, `${floor}: that image is ${(file.size / 1024 / 1024).toFixed(1)} MB; the limit is ${AI_PLAN_LIMITS.maxBytes / 1024 / 1024} MB.`);
    const bytes = new Uint8Array(await file.arrayBuffer());
    const kind = sniffImage(bytes);
    if (!kind) return fail(415, `${floor}: that file is not a PNG, JPEG or WebP image. (PDF plans: take a screenshot or export the page as an image.)`);
    const width = checkWidth(widthsRaw[i] ?? "");
    if (!width.ok) return fail(400, `${floor}: ${width.error}`);
    plans.push({ bytes, kind, width: width.value });
  }

  const root = repoRoot();
  const python = pythonPath(root);
  if (!existsSync(path.join(root, "ai", "ghai")) || !existsSync(/* turbopackIgnore: true */ python)) {
    return fail(503, "The AI isn't set up on this computer yet. Run 'Run Checks.cmd' once, then 'Train AI.cmd' option 1.");
  }
  const slot = admission.acquire(userId);
  if (!slot.ok) return fail(slot.status, slot.message);
  let dir: string | undefined;
  try {
    dir = await mkdtemp(path.join(os.tmpdir(), "ghai-plan-"));
    const out = path.join(dir, "out");
    const args = ["-m", "ghai", "plan-to-house", "--out", out];
    for (const [i, p] of plans.entries()) {
      const input = path.join(dir, `plan-${i}.${p.kind}`);
      await writeFile(input, p.bytes);
      args.push("--input", input);
      // one --width per --input so they stay paired; "" = not given (upper floors may leave it out)
      if (plans.length > 1 || p.width) args.push("--width", p.width);
    }
    const timeoutSeconds = AI_PLAN_LIMITS.timeoutSeconds * plans.length;
    const r = await run(python, args, path.join(root, "ai"), timeoutSeconds * 1000);
    if (r.timedOut) return fail(504, `The AI took longer than ${timeoutSeconds} s and was stopped. Try smaller images.`);
    let reply: Record<string, unknown>;
    try {
      reply = JSON.parse(await readFile(path.join(out, "ai-plan.json"), "utf8"));
    } catch {
      const last = r.stderr.trim().split(/\r?\n/).slice(-1)[0] ?? "";
      return fail(500, `The AI did not answer${last ? `: ${last}` : ""}. If PyTorch is missing, run 'Train AI.cmd' option 2.`);
    }
    const picture = async (file: unknown): Promise<string | null> => {
      if (typeof file !== "string" || !file) return null;
      try {
        return `data:image/png;base64,${(await readFile(file)).toString("base64")}`;
      } catch {
        return null;
      }
    };
    const overlay = await picture(reply.overlay);
    const sheets: ReviewSheet[] = [];
    if (Array.isArray(reply.reviewSheets)) {
      for (const [i, raw] of reply.reviewSheets.entries()) {
        if (!raw?.annotation) continue;
        const a = raw.annotation;
        const diagnosticErrors=raw.recognitionTrace===undefined?[]:validateRecognitionTrace(raw.recognitionTrace,{width:a.image.width,height:a.image.height});
        if(diagnosticErrors.length)reply.warnings=[...(Array.isArray(reply.warnings)?reply.warnings:[]),`${floorName(i)}: processing diagnostics were unavailable because their data failed validation. The proposed house is unchanged.`];
        sheets.push({documentId: a.documentId, sourceDocument: (files[i] as File).name,
          sourceHash: a.image.sha256, sourcePage: 1, sourceView: a.level ?? `L${i}`, coordinateFrame: 'prepared-sheet-pixels',
          width: a.image.width, height: a.image.height, modelVersion: String(a.producedBy.runId ?? (reply.model as {run?:string})?.run ?? 'unknown'),
          pipelineVersion: raw.pipelineVersion, objects: a.objects, image: await picture(raw.image),
          recognitionTrace:diagnosticErrors.length?undefined:raw.recognitionTrace,
          originalImage: `data:image/${plans[i].kind==='jpg'?'jpeg':plans[i].kind};base64,${Buffer.from(plans[i].bytes).toString('base64')}`,
          reconstruction: raw.reconstruction??(plans.length===1&&Number(a.metresPerPixel)>0?{documentId:a.documentId,floorId:'ground',metresPerPixel:a.metresPerPixel,originM:[0,0],scaleStatus:'estimated',scaleBasis:'supplied scale, prepared-sheet origin; confirm alignment for recovery',bindings:{}}:null)});
      }
    }
    const reviewStore = {schemaVersion: 1 as const, sheets, examples: []};
    if (validateReviewStore(reviewStore).length) return fail(500, 'The AI returned invalid review geometry or provenance.');
    if (desktopEnabled()) {
      for (const sheet of sheets) {
        if (sheet.image) await desktopStorage().saveImage(reviewAssetId(sheet), sheet.image);
        if (sheet.originalImage) await desktopStorage().saveImage(reviewAssetId(sheet)+':original', sheet.originalImage);
      }
    }
    delete reply.reviewSheets;
    if (Array.isArray(reply.floors)) {
      reply.floors = await Promise.all(
        (reply.floors as unknown[]).map(async (f) => {
          const floor = (f && typeof f === "object" ? f : {}) as Record<string, unknown>;
          delete floor.review;
          return { ...floor, overlay: await picture(floor.overlay) };
        }),
      );
    }
    return Response.json({ ...reply, overlay, reviewStore });
  } finally {
    if (dir) await rm(dir, { recursive: true, force: true }).catch(() => {});
    slot.release();
  }
}
