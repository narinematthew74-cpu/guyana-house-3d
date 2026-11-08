/**
 * "Import plan with AI": a photo, scan or screenshot of a floor plan → editable HouseModel.
 *
 * The browser sends the image and the house's overall width to /api/ai-plan, which runs the
 * local AI pipeline (ai/ghai: input preparation → segmentation → walls/doors/windows/rooms →
 * NormalizedPlan → HouseModel). The result is only a proposal: the user reviews it and applies
 * it through the same validated edit path as the SVG importer (projectWithImportedHouse).
 *
 * Everything here is pure and shared by the route and the dialog, so it is unit-tested.
 */
import { type HouseModel, type Opening, type Room, type Wall, validateHouseModel } from "./houseModel";
import { type ReviewStore, validateReviewStore } from "./aiReview";

export const AI_PLAN_LIMITS = {
  maxBytes: 15 * 1024 * 1024,
  /** Seconds the server waits for the AI before giving up. */
  timeoutSeconds: 180,
  /** Floor plans per import: ground, first and second floor. */
  maxFloors: 3,
} as const;

/** Floor plans are sent ground floor first; these are their names and HouseModel floor ids. */
export const FLOOR_NAMES = ["Ground floor", "First floor", "Second floor"] as const;
const FLOOR_IDS = ["ground", "first", "second"] as const;

export function floorName(index: number): string {
  return FLOOR_NAMES[index] ?? `Floor ${index}`;
}

export type ImageKind = "png" | "jpg" | "webp";

/** Recognise PNG / JPEG / WebP by their first bytes (never by the file name). */
export function sniffImage(bytes: Uint8Array): ImageKind | null {
  if (bytes.length >= 8 && bytes[0] === 0x89 && bytes[1] === 0x50 && bytes[2] === 0x4e && bytes[3] === 0x47) return "png";
  if (bytes.length >= 3 && bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) return "jpg";
  if (
    bytes.length >= 12 &&
    String.fromCharCode(bytes[0], bytes[1], bytes[2], bytes[3]) === "RIFF" &&
    String.fromCharCode(bytes[8], bytes[9], bytes[10], bytes[11]) === "WEBP"
  )
    return "webp";
  return null;
}

const UNIT = /(ft|feet|foot|'|’|′|in|inch|inches|"|”|″|m|metres?|meters?|mm|cm)\s*$/i;

/**
 * The overall width as typed by a person ("40ft", "40 ft 6 in", "40'-6\"", "12.2m").
 * Returns a cleaned string to pass on, "" when left empty, or an error message. The number is
 * parsed by the Python pipeline (ghai.dimensions), which refuses lengths without a unit.
 */
export function checkWidth(text: string): { ok: true; value: string } | { ok: false; error: string } {
  const t = text.trim().replace(/\s+/g, " ");
  if (!t) return { ok: true, value: "" };
  if (t.length > 30 || !/^[0-9][0-9 .,'’′"”″a-zA-Z-]*$/.test(t)) return { ok: false, error: "Type the width like 40ft, 40ft 6in or 12.2m." };
  if (!UNIT.test(t)) return { ok: false, error: "Add a unit: ft or m (for example 40ft or 12.2m)." };
  return { ok: true, value: t };
}

/** One floor of a multi-floor reply: what the AI read from that plan. */
export interface AiPlanFloor {
  name: string;
  image: string | null;
  objects: Record<string, number>;
  overlay: string | null;
}

/** What /api/ai-plan answers. */
export interface AiPlanReply {
  reviewStore?: ReviewStore;
  ok: boolean;
  house: HouseModel | null;
  objects?: Record<string, number>;
  scale?: { metresPerPixel: number | null; basis: string | null } | null;
  warnings?: string[];
  problems?: string[];
  /** data: URL of the overlay picture (original | what the AI saw | result). */
  overlay?: string | null;
  model?: { run?: string; licenceClass?: string; datasets?: string[] } | null;
  /** Several floor plans: one entry per plan sent, ground floor first. */
  floors?: AiPlanFloor[];
}

/**
 * Check a reply before showing it: a house is only offered when it passes the app's own
 * HouseModel validation (the Python side mirrors it, but the app has the final word).
 */
const pngDataUrl = (v: unknown): string | null => (typeof v === "string" && v.startsWith("data:image/png;base64,") ? v : null);

export function readReply(raw: unknown): AiPlanReply {
  if (!raw || typeof raw !== "object") return { ok: false, house: null, problems: ["The AI service sent an unreadable answer."] };
  const r = raw as Partial<AiPlanReply>;
  const problems = Array.isArray(r.problems) ? r.problems.map(String) : [];
  let house: HouseModel | null = null;
  if (r.ok && r.house && typeof r.house === "object") {
    const errors = validateHouseModel(r.house as HouseModel);
    if (errors.length) problems.push(...errors.map((e) => `The proposed house is not valid: ${e}`));
    else house = r.house as HouseModel;
  }
  return {
    ok: house !== null,
    house,
    reviewStore: r.reviewStore && !validateReviewStore(r.reviewStore).length ? r.reviewStore : undefined,
    objects: r.objects && typeof r.objects === "object" ? r.objects : {},
    scale: r.scale ?? null,
    warnings: Array.isArray(r.warnings) ? r.warnings.map(String) : [],
    problems,
    overlay: pngDataUrl(r.overlay),
    model: r.model ?? null,
    floors: Array.isArray(r.floors)
      ? r.floors.map((f, i) => {
          const o = (f && typeof f === "object" ? f : {}) as Partial<AiPlanFloor>;
          return {
            name: floorName(i),
            image: typeof o.image === "string" ? o.image : null,
            objects: o.objects && typeof o.objects === "object" ? o.objects : {},
            overlay: pngDataUrl(o.overlay),
          };
        })
      : [],
  };
}

/** Plain-language summary of a house for the review step. */
export function houseSummary(house: { walls: Wall[]; openings: Opening[]; rooms: Room[] }): { walls: number; exterior: number; doors: number; windows: number; rooms: number; widthM: number; depthM: number } {
  const xs = house.walls.flatMap((w) => [w.start[0], w.end[0]]);
  const zs = house.walls.flatMap((w) => [w.start[1], w.end[1]]);
  const span = (v: number[]) => (v.length ? Math.max(...v) - Math.min(...v) : 0);
  return {
    walls: house.walls.length,
    exterior: house.walls.filter((w) => w.exterior).length,
    doors: house.openings.filter((o) => o.type === "door").length,
    windows: house.openings.filter((o) => o.type === "window").length,
    rooms: house.rooms.length,
    widthM: Math.round(span(xs) * 100) / 100,
    depthM: Math.round(span(zs) * 100) / 100,
  };
}

/**
 * Floor by floor, what came back from a multi-floor import and what the person must review:
 * a floor that could not be placed over the ground floor, and any upper floor no stair reaches.
 * Stairs are never guessed by the AI, so a missing one is a review item, not an error.
 */
export interface FloorReview {
  name: string;
  /** null when this floor's plan was sent but the floor is not in the house. */
  summary: ReturnType<typeof houseSummary> | null;
  elevation: number;
}

export function floorsReview(house: HouseModel, floorsSent: number): { floors: FloorReview[]; review: string[]; stairs: number } {
  const floors: FloorReview[] = [{ name: floorName(0), summary: houseSummary(house), elevation: 0 }];
  const review: string[] = [];
  for (let i = 1; i < floorsSent; i++) {
    const f = house.upperFloors?.find((u) => u.id === FLOOR_IDS[i]);
    floors.push({ name: floorName(i), summary: f ? houseSummary(f) : null, elevation: f?.elevation ?? 0 });
    if (!f) review.push(`${floorName(i)} could not be placed over the ground floor, so it is not in the house. Review required.`);
  }
  for (const f of house.upperFloors ?? []) {
    if (!(house.stairs ?? []).some((s) => s.to === f.id)) {
      review.push(`Stair connection to the ${f.name.toLowerCase()} could not be confirmed. Review required.`);
    }
  }
  return { floors, review, stairs: house.stairs?.length ?? 0 };
}

/** One plan to send: the image and its overall width ("" = not given). */
export interface AiPlanInput {
  file: File;
  width: string;
}

/** Browser side: send the plan(s), ground floor first, get a checked reply. */
export async function readPlansWithAi(plans: AiPlanInput[], fetcher: typeof fetch = fetch): Promise<AiPlanReply> {
  const body = new FormData();
  for (const p of plans) {
    body.append("file", p.file);
    body.append("width", p.width);
  }
  try {
    const res = await fetcher("/api/ai-plan", { method: "POST", body });
    const json = await res.json().catch(() => null);
    return readReply(json);
  } catch (e) {
    return { ok: false, house: null, problems: [`Could not reach the AI service (${e instanceof Error ? e.message : "network error"}).`] };
  }
}

/** One plan (the ground floor). */
export function readPlanWithAi(file: File, width: string, fetcher: typeof fetch = fetch): Promise<AiPlanReply> {
  return readPlansWithAi([{ file, width }], fetcher);
}
