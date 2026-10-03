/**
 * "Import plan with AI": request checks and reply validation (the Python pipeline itself is
 * tested in ai/tests; here the app's side of the contract).
 */
import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { readProjectDocument } from "../projectDocument";
import { checkWidth, houseSummary, readPlanWithAi, readReply, sniffImage } from "../aiPlan";

const fixture = fileURLToPath(new URL("../../../../ai/tests/fixtures/expected/demo-0001.project.json", import.meta.url));
const house = readProjectDocument(JSON.parse(readFileSync(fixture, "utf8"))).project.house;

describe("AI plan import — request checks", () => {
  it("recognises images by their bytes, not their names", () => {
    expect(sniffImage(new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]))).toBe("png");
    expect(sniffImage(new Uint8Array([0xff, 0xd8, 0xff, 0xe0]))).toBe("jpg");
    expect(sniffImage(new TextEncoder().encode("RIFF\u0000\u0000\u0000\u0000WEBPVP8 "))).toBe("webp");
    expect(sniffImage(new TextEncoder().encode("%PDF-1.7"))).toBeNull();
    expect(sniffImage(new TextEncoder().encode("<svg"))).toBeNull();
  });

  it("accepts widths the way people write them, and refuses numbers without a unit", () => {
    for (const w of ["40ft", "40 ft", "40ft 6in", "40'-6\"", "12.2m", "12.2 m", "12,2 m", "40'"]) expect(checkWidth(w)).toMatchObject({ ok: true });
    expect(checkWidth("")).toEqual({ ok: true, value: "" });
    expect(checkWidth("40").ok).toBe(false);
    expect(checkWidth("forty feet").ok).toBe(false);
    expect(checkWidth("40ft; rm -rf /").ok).toBe(false);
  });
});

describe("AI plan import — replies", () => {
  it("offers a house only when the app's own validation accepts it", () => {
    const good = readReply({ ok: true, house, objects: { wall: 5 }, warnings: ["x"], overlay: "data:image/png;base64,AAAA" });
    expect(good.ok).toBe(true);
    expect(good.house).toBe(house);
    expect(good.overlay).toBe("data:image/png;base64,AAAA");
    const broken = readReply({ ok: true, house: { ...house, walls: [] } });
    expect(broken.ok).toBe(false);
    expect(broken.house).toBeNull();
    expect(broken.problems!.join(" ")).toMatch(/not valid/);
  });

  it("passes on the pipeline's reasons and drops anything that is not a PNG data URL", () => {
    const r = readReply({ ok: false, house: null, problems: ["No overall width was given"], overlay: "javascript:alert(1)" });
    expect(r).toMatchObject({ ok: false, house: null, problems: ["No overall width was given"], overlay: null });
    expect(readReply("nonsense").problems![0]).toMatch(/unreadable/);
  });

  it("summarises the proposed house in plain numbers", () => {
    expect(houseSummary(house)).toMatchObject({ walls: 5, exterior: 4, doors: 2, windows: 1, widthM: 7.8, depthM: 5.8 });
  });

  it("sends the image and width, and turns network failures into a readable problem", async () => {
    let sent: FormData | null = null;
    const ok = await readPlanWithAi(new File([new Uint8Array([1])], "p.png"), "40ft", (async (_u: unknown, init?: RequestInit) => {
      sent = init?.body as FormData;
      return new Response(JSON.stringify({ ok: true, house }));
    }) as typeof fetch);
    expect(ok.ok).toBe(true);
    expect(sent!.get("width")).toBe("40ft");
    const down = await readPlanWithAi(new File([new Uint8Array([1])], "p.png"), "", (async () => {
      throw new Error("offline");
    }) as typeof fetch);
    expect(down).toMatchObject({ ok: false, house: null });
    expect(down.problems![0]).toMatch(/offline/);
  });
});
