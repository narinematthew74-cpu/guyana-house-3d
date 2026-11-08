import { authenticatedCloud } from "@/lib/cloudServer";
import { createProjectDocument, parseProjectText } from "@/lib/projectDocument";
import { reviewAssetId } from "@/lib/reviewAssets";

export const dynamic = "force-dynamic";
const MAX_BYTES = 16 * 1024 * 1024;
const fail = (status: number, error: string) => Response.json({ error }, { status, headers: { "Cache-Control": "private, no-store" } });
const answer = (data: unknown) => Response.json(data, { headers: { "Cache-Control": "private, no-store" } });
const idValid = (id: unknown): id is string => typeof id === "string" && /^[a-zA-Z0-9_-]{1,128}$/.test(id);

export async function GET(request: Request) {
  const auth = await authenticatedCloud();
  if (!auth) return fail(401, "Sign in to open your cloud projects.");
  const id = new URL(request.url).searchParams.get("id");
  if (id !== null && !idValid(id)) return fail(400, "Invalid project ID.");
  const query = auth.client.from("projects").select(id ? "*" : "id,name,created_at,updated_at,revision,parcel_id,parcel_status").eq("owner_id", auth.user.id);
  const { data, error } = id ? await query.eq("id", id).maybeSingle() : await query.order("updated_at", { ascending: false });
  if (error) return fail(503, "Cloud storage is unavailable. Try again shortly.");
  if (id && !data) return fail(404, "That cloud project was not found.");
  return answer(data);
}

async function mutation(request: Request, remove: boolean) {
  const origin = request.headers.get("origin");
  if (!origin || origin !== (process.env.APP_ORIGIN || new URL(request.url).origin)) return fail(403, "Request origin is not allowed.");
  const auth = await authenticatedCloud();
  if (!auth) return fail(401, "Sign in before saving a cloud project.");
  if (Number(request.headers.get("content-length")) > MAX_BYTES) return fail(413, "Project and source drawings exceed 16 MB.");
  let body: { id?: string; revision?: number; document?: unknown; assets?: Record<string, string> };
  try {
    const reader = request.body?.getReader();
    if (!reader) return fail(400, "Send a project document.");
    const chunks: Uint8Array[] = [];
    let total = 0;
    while (true) {
      const next = await reader.read();
      if (next.done) break;
      total += next.value.byteLength;
      if (total > MAX_BYTES) { await reader.cancel(); return fail(413, "Project and source drawings exceed 16 MB."); }
      chunks.push(next.value);
    }
    const bytes = new Uint8Array(total);
    let offset = 0;
    for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
    body = JSON.parse(new TextDecoder().decode(bytes));
  } catch { return fail(400, "Invalid JSON."); }
  if (!body || !idValid(body.id) || !Number.isSafeInteger(body.revision) || body.revision! < 0) return fail(400, "Invalid project ID or revision.");
  if (remove) {
    const { data, error } = await auth.client.from("projects").delete().eq("owner_id", auth.user.id).eq("id", body.id).eq("revision", body.revision).select("id");
    if (error) return fail(503, "Cloud deletion failed.");
    if (!data?.length) return fail(409, "The project changed on another device. Reopen it before deleting.");
    return answer({ ok: true });
  }
  let loaded;
  try { loaded = parseProjectText(JSON.stringify(body.document)); } catch { return fail(400, "The project failed validation."); }
  if (loaded.project.id !== body.id) return fail(400, "Project IDs do not match.");
  const assets = body.assets ?? {};
  const allowed = new Set(loaded.project.aiReview?.sheets.map(reviewAssetId) ?? []);
  if (typeof assets !== "object" || assets === null || Array.isArray(assets) || Object.entries(assets).some(([key, value]) => !allowed.has(key) || typeof value !== "string" || !/^data:image\/png;base64,[A-Za-z0-9+/]+=*$/.test(value))) return fail(400, "Invalid source drawings.");
  const row = { id: body.id, owner_id: auth.user.id, name: loaded.project.name, document: createProjectDocument(loaded.project), assets,
    parcel_id: loaded.project.site.parcel?.id ?? null, parcel_status: loaded.project.site.parcel?.status ?? null, revision: body.revision! + 1, updated_at: new Date().toISOString() };
  const query = body.revision === 0 ? auth.client.from("projects").insert(row) : auth.client.from("projects").update(row).eq("owner_id", auth.user.id).eq("id", body.id).eq("revision", body.revision);
  const { data, error } = await query.select("id,name,created_at,updated_at,revision,parcel_id,parcel_status").maybeSingle();
  if (error?.code === "23505" || (!error && !data)) return fail(409, "The project changed on another device. Your browser backup is safe; export it before reopening the cloud copy.");
  if (error) return fail(503, "Cloud save failed. Your browser backup is safe.");
  return answer(data);
}

export const PUT = (request: Request) => mutation(request, false);
export const DELETE = (request: Request) => mutation(request, true);
