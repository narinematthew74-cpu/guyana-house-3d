import { beforeEach, describe, expect, it, vi } from "vitest";
import house from "../../data/sample-house.json";
import file from "../../data/sample-project.json";
import type { ProjectModel, SiteModel } from "../projectModel";
import type { HouseModel } from "../houseModel";
import { createProjectDocument } from "../projectDocument";

const mocks = vi.hoisted(() => ({ auth: vi.fn() }));
vi.mock("../cloudServer", () => ({ authenticatedCloud: mocks.auth }));
import { GET, PUT, DELETE } from "../../app/api/cloud/projects/route";

const project: ProjectModel = { schemaVersion: 1, id: "p-test", name: "Home", site: file.site as unknown as SiteModel, house: house as unknown as HouseModel };
const request = (body: unknown, origin = "http://localhost:3000") => new Request("http://localhost:3000/api/cloud/projects", { method: "PUT", headers: { Origin: origin, "Content-Type": "application/json" }, body: JSON.stringify(body) });
function signedIn(result: unknown = { id: "p-test", revision: 2 }) {
  const query = { select: vi.fn(), eq: vi.fn(), maybeSingle: vi.fn().mockResolvedValue({ data: result, error: null }), order: vi.fn().mockResolvedValue({ data: [], error: null }), insert: vi.fn(), update: vi.fn(), delete: vi.fn() };
  for (const key of ["select", "eq", "insert", "update", "delete"] as const) query[key].mockReturnValue(query);
  mocks.auth.mockResolvedValue({ user: { id: "owner-a" }, client: { from: vi.fn().mockReturnValue(query) } });
  return query;
}

beforeEach(() => { vi.clearAllMocks(); vi.stubEnv("APP_ORIGIN", "http://localhost:3000"); });

describe("cloud project API boundaries", () => {
  it("requires authentication for reads and writes", async () => {
    mocks.auth.mockResolvedValue(null);
    expect((await GET(new Request("http://localhost:3000/api/cloud/projects"))).status).toBe(401);
    expect((await PUT(request({}))).status).toBe(401);
  });
  it("rejects a cross-origin write before accessing the account", async () => {
    expect((await PUT(request({}, "https://attacker.invalid"))).status).toBe(403);
    expect(mocks.auth).not.toHaveBeenCalled();
  });
  it("scopes every read to the authenticated owner", async () => {
    const query = signedIn();
    expect((await GET(new Request("http://localhost:3000/api/cloud/projects?id=p-test"))).status).toBe(200);
    expect(query.eq).toHaveBeenCalledWith("owner_id", "owner-a");
    expect(query.eq).toHaveBeenCalledWith("id", "p-test");
  });
  it("validates the canonical project before storing it", async () => {
    const query = signedIn();
    expect((await PUT(request({ id: "p-test", revision: 1, document: {} }))).status).toBe(400);
    expect(query.update).not.toHaveBeenCalled();
    expect((await PUT(request({ id: "p-other", revision: 1, document: createProjectDocument(project) }))).status).toBe(400);
  });
  it("uses owner and revision conditions for an atomic update", async () => {
    const query = signedIn();
    expect((await PUT(request({ id: "p-test", revision: 1, document: createProjectDocument(project) }))).status).toBe(200);
    expect(query.eq).toHaveBeenCalledWith("revision", 1);
    expect(query.eq).toHaveBeenCalledWith("owner_id", "owner-a");
    expect(query.update.mock.calls[0][0]).toMatchObject({ owner_id: "owner-a", revision: 2 });
  });
  it("reports a conflict when another device wins the update", async () => {
    signedIn(null);
    expect((await PUT(request({ id: "p-test", revision: 1, document: createProjectDocument(project) }))).status).toBe(409);
  });
  it("rejects source assets unconnected to the project", async () => {
    const query = signedIn();
    expect((await PUT(request({ id: "p-test", revision: 1, document: createProjectDocument(project), assets: { injected: "data:image/png;base64,AAAA" } }))).status).toBe(400);
    expect(query.update).not.toHaveBeenCalled();
  });
  it("limits oversized streamed requests even without content-length", async () => {
    signedIn();
    const oversized = new Request("http://localhost:3000/api/cloud/projects", { method: "PUT", headers: { Origin: "http://localhost:3000" }, body: "x".repeat(16 * 1024 * 1024 + 1) });
    expect((await PUT(oversized)).status).toBe(413);
  });
  it("protects deletion with the same ownership and revision conditions", async () => {
    const query = signedIn([]);
    expect((await DELETE(request({ id: "p-test", revision: 2 }))).status).toBe(409);
    expect(query.eq).toHaveBeenCalledWith("owner_id", "owner-a");
    expect(query.eq).toHaveBeenCalledWith("revision", 2);
  });
});
