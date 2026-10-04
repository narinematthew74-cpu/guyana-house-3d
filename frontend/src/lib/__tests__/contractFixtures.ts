/**
 * Contract fixtures: saved project documents that use EVERY field of the
 * project model at least once (see docs/CONTRACT.md).
 *
 * They are type-checked here against the TypeScript model (`satisfies` with
 * excess-property checks, so a field the TS types don't know is a compile
 * error) and committed as JSON in /contract. The backend test
 * (backend/tests/test_contract.py) loads the same JSON with the Pydantic
 * models and fails if Pydantic drops, renames or rejects any field — and if
 * the Pydantic JSON schema has a property no fixture exercises.
 *
 * If you change the model: update this file, then the JSON copies (the
 * frontend contract test prints the expected JSON), then the Pydantic models
 * and `python -m app.schema` (regenerates contract/project.schema.json).
 */
import type { ProjectModel } from "../projectModel";
import type { HouseModel } from "../houseModel";

type Doc = { kind: "guyana-house-3d/project"; projectSchemaVersion: 2; savedAt: string; project: ProjectModel };

const house = {
  schemaVersion: 1,
  id: "contract-house",
  name: "Contract test house",
  units: "meters",
  defaults: { wallHeight: 2.7, wallThickness: 0.2 },
  walls: [
    { id: "w-front", start: [0, 0], end: [8, 0], exterior: true },
    { id: "w-right", start: [8, 0], end: [8, 6], exterior: true, thickness: 0.25, height: 2.8 },
    { id: "w-back", start: [8, 6], end: [0, 6], exterior: true },
    { id: "w-left", start: [0, 6], end: [0, 0], exterior: true },
  ],
  openings: [
    { id: "d-front", wallId: "w-front", type: "door", offset: 4, width: 0.9, height: 2.1, swing: -1 },
    { id: "win-right", wallId: "w-right", type: "window", offset: 3, width: 1.2, height: 1.2, sillHeight: 0.9 },
  ],
  rooms: [{ id: "r-main", name: "Main", polygon: [[0, 0], [8, 0], [8, 6], [0, 6]] }],
  roof: { type: "gable", pitchDeg: 25, overhang: 0.6, ridgeAxis: "auto" },
  spawn: { position: [4, 3], yawDeg: 0 },
} satisfies HouseModel;

/** The same house as imported from an SVG (HouseModel.source, Milestone 8), with an upper floor, a stair and a column. */
const importedHouse = {
  ...house,
  upperFloors: [
    {
      id: "first",
      name: "First floor",
      elevation: 3.0,
      wallHeight: 2.6,
      walls: [
        { id: "u-front", start: [0, 0], end: [8, 0], exterior: true },
        { id: "u-right", start: [8, 0], end: [8, 6], exterior: true, thickness: 0.2, height: 2.6 },
        { id: "u-back", start: [8, 6], end: [0, 6], exterior: true },
        { id: "u-left", start: [0, 6], end: [0, 0], exterior: true },
      ],
      openings: [{ id: "u-win-front", wallId: "u-front", type: "window", offset: 4, width: 1.2, height: 1.2, sillHeight: 0.9 }],
      rooms: [{ id: "u-main", name: "Upstairs", polygon: [[0, 0], [8, 0], [8, 6], [0, 6]] }],
    },
  ],
  stairs: [{ id: "s-main", from: "ground", to: "first", start: [1, 1], end: [1, 5.2], width: 0.9, risers: 17 }],
  columns: [{ id: "c-main", floor: "ground", position: [5, 3], size: 0.3, height: 3.0 }],
  source: {
    kind: "svg-import",
    fileName: "plan.svg",
    contentHash: "0123abcd",
    importedAt: "2026-09-25T12:00:00.000Z",
    metresPerUnit: 0.001,
    scaleBasis: "declared",
    assumptions: ["Wall height 2.7 m (not in a floor plan)"],
  },
} satisfies HouseModel;

const provenance = {
  provider: "test-geojson",
  dataset: "Contract test parcel",
  sourceId: "T-1",
  retrievedAt: "2026-09-01T00:00:00.000Z",
  version: "1",
  licence: "CC0-1.0",
  attribution: "Test data",
  authoritative: false,
  url: "https://example.invalid/parcels",
};

/** Every optional field, DEM terrain, Polygon parcel geometry. */
export const fullProjectDocument = {
  kind: "guyana-house-3d/project",
  projectSchemaVersion: 2,
  savedAt: "2026-09-01T12:00:00.000Z",
  project: {
    schemaVersion: 1,
    id: "contract-full",
    name: "Contract (full)",
    house: importedHouse,
    finishes: { materials: { walls: "acrylic-white", floor: "porcelain-beige-60", roof: "galv-corrugated" } },
    brief: { projectType: "two-storey" },
    drawings: {
      sheets: [
        {
          id: "sheet-floor-ground",
          category: "floor-plan",
          level: "ground",
          fileName: "plan.svg",
          format: "svg",
          addedAt: "2026-09-27T12:00:00.000Z",
          contentHash: "0123abcd",
          usedFor: "house",
        },
      ],
    },
    yard: {
      lot: "sample",
      frontFence: "block-grill",
      boundaryFence: "chain-link",
      wallColor: "#e8e2d6",
      gate: "grill-sliding",
      steelColor: "#2b2b2b",
      drain: "concrete",
      driveway: "pavers-brick-grey",
      paths: "concrete",
      fenceHeight: "6ft",
      yardSlab: "front-back",
      pathWidth: "0.9",
      sidePath: "left",
    },
    site: {
      lot: {
        polygon: [[-6, -8], [14, -8], [14, 20], [-6, 20]],
        holes: [[[10, 12], [12, 12], [12, 14], [10, 14]]],
        otherParts: [[[20, -8], [24, -8], [24, -4], [20, -4]]],
      },
      ground: { finish: "grass" },
      apron: { width: 0.6 },
      walkways: [{ id: "walk-1", points: [[4, 0], [4, -8]], width: 1.2, finish: "concrete" }],
      groundLevel: -0.15,
      pavements: [{ id: "pave-1", polygon: [[9, -8], [12, -8], [12, -2], [9, -2]], finish: "pavers-slab-grey" }],
      fences: [
        { id: "fence-front", style: "block-grill", points: [[-6, -8], [14, -8]], height: 1.5, color: "#e8e2d6", accentColor: "#2b2b2b" },
        { id: "fence-boundary", style: "chain-link-concrete", points: [[14, -8], [14, 20], [-6, 20], [-6, -8]], height: 1.9, color: "#2b2b2b" },
      ],
      gates: [{ id: "gate-1", style: "grill-sliding", fenceId: "fence-front", offset: 16, width: 3, color: "#2b2b2b" }],
      drain: { kind: "concrete", line: [[-6, -8.6], [14, -8.6]], width: 0.6, depth: 0.5, bridges: [{ id: "b-1", offset: 16, width: 3.2 }] },
      street: { width: 6 },
      location: { crs: "EPSG:4326", origin: { lat: 6.8013, lon: -58.1553 }, elevation: 1.2 },
      orientation: { frontBearing: 14.5, source: "user" },
      housePlacement: { position: [0.5, 0.25], rotation: 0 },
      terrain: {
        provider: "dem",
        source: "terrain-tiles",
        zoom: 15,
        resolution: 20,
        grid: { minX: -40, minZ: -40, maxX: 40, maxZ: 40, cols: 2, rows: 2, heights: [1.1, 1.2, 1.3, 1.4] },
        referenceElevation: 1.2,
        basis: { origin: { lat: 6.8013, lon: -58.1553 }, frontBearing: 14.5 },
        provenance: {
          provider: "terrain-tiles",
          dataset: "Terrain Tiles (Terrarium)",
          retrievedAt: "2026-09-01T12:00:00.000Z",
          licence: "Various open licences",
          attribution: "Terrain Tiles contributors",
          authoritative: false,
          accuracy: "Approximate (SRTM-class, metres)",
        },
      },
      parcel: {
        id: "T-1",
        status: "test",
        label: "Contract test parcel",
        source: { name: "Contract test data", url: "https://example.invalid/parcels", licence: "CC0-1.0", retrievedAt: "2026-09-01" },
        frontage: 20,
        depth: 28,
        notes: "Test data, not a real parcel.",
        provenance,
        geometry: {
          type: "Polygon",
          coordinates: [
            [[-58.1554, 6.8012], [-58.1552, 6.8012], [-58.1552, 6.8014], [-58.1554, 6.8014], [-58.1554, 6.8012]],
            [[-58.15535, 6.80125], [-58.15533, 6.80125], [-58.15533, 6.80127], [-58.15535, 6.80127], [-58.15535, 6.80125]],
          ],
        },
        calculated: {
          areaM2: 490.5,
          perimeterM: 88.6,
          centroid: { lat: 6.8013, lon: -58.1553 },
          bbox: { south: 6.8012, west: -58.1554, north: 6.8014, east: -58.1552 },
          approxWidthM: 22.1,
          approxDepthM: 22.2,
          parts: 1,
          holes: 1,
        },
        supplied: { parcelNumber: "T-1", areaM2: 490, frontageM: 20, depthM: 28 },
        part: 0,
        frontEdge: 0,
      },
      yardNotes: ["Gate moved to fit the frontage."],
      surroundings: {
        source: "openstreetmap",
        licence: "ODbL-1.0",
        attribution: "© OpenStreetMap contributors",
        retrievedAt: "2026-09-01T12:00:00.000Z",
        radius: 150,
        basis: { origin: { lat: 6.8013, lon: -58.1553 }, frontBearing: 14.5 },
        buildings: [{ id: "way/1", footprint: [[30, 0], [40, 0], [40, 10], [30, 10]], height: 6, heightSource: "levels-tag" }],
        roads: [{ id: "way/2", kind: "residential", name: "Test Street", width: 6, points: [[-50, -12], [50, -12]] }],
        hiddenInLot: 0,
      },
    },
  },
} satisfies Doc;

/** The other variants: flat terrain, MultiPolygon geometry, explicit nulls, minimal parcel. */
export const altProjectDocument = {
  kind: "guyana-house-3d/project",
  projectSchemaVersion: 2,
  savedAt: "2026-09-02T08:30:00.000Z",
  project: {
    schemaVersion: 1,
    id: "contract-alt",
    name: "Contract (alternatives)",
    house,
    finishes: null,
    yard: null,
    brief: null,
    drawings: null,
    site: {
      lot: { polygon: [[-6, -8], [14, -8], [14, 20], [-6, 20]] },
      ground: { finish: "white-sand" },
      apron: { width: 0 },
      walkways: [],
      groundLevel: 0,
      drain: null,
      street: null,
      location: { crs: "EPSG:4326", origin: { lat: 6.8, lon: -58.15 }, elevation: null },
      orientation: null,
      housePlacement: null,
      terrain: { provider: "flat" },
      parcel: {
        id: "U-1",
        status: "user",
        label: "User file parcel",
        source: { name: "My survey file" },
        provenance: { provider: "user-file", dataset: "my-lot.geojson", sourceId: null, retrievedAt: null, version: null, licence: null, attribution: null, authoritative: false, url: null },
        geometry: {
          type: "MultiPolygon",
          coordinates: [
            [[[-58.1504, 6.8], [-58.1502, 6.8], [-58.1502, 6.8002], [-58.1504, 6.8002], [-58.1504, 6.8]]],
            [[[-58.1500, 6.8], [-58.1499, 6.8], [-58.1499, 6.8001], [-58.1500, 6.8001], [-58.1500, 6.8]]],
          ],
        },
        calculated: {
          areaM2: 610,
          perimeterM: 100,
          centroid: { lat: 6.8001, lon: -58.1503 },
          bbox: { south: 6.8, west: -58.1504, north: 6.8002, east: -58.1499 },
          approxWidthM: 22,
          approxDepthM: 22,
          parts: 2,
          holes: 0,
        },
        supplied: {},
        part: 0,
        frontEdge: 2,
      },
      surroundings: null,
    },
  },
} satisfies Doc;

export const contractFixtures = { "project-full.json": fullProjectDocument, "project-alt.json": altProjectDocument } as const;
