/**
 * The Material & Product Library, as categories for browsing. Phase 1 shows
 * the catalogue the app already has (materials.ts, the site surfaces and the
 * yard choices); categories with no products yet are listed as empty so the
 * structure is in place for the full Guyanese library later.
 */
import { MATERIAL_PRESETS, SITE_PRESETS, SITE_SURFACE_PRESETS } from "./materials";
import { YARD_CHOICES } from "./yardPresets";

export interface LibraryItem {
  id: string;
  name: string;
  /** Sub-group, e.g. "Corrugated" or "Paint — Harris". */
  group: string;
  /** Swatch colour (sRGB hex), when the item is a finish. */
  color?: string;
  source?: string;
  /** Where it can be used in the app today. */
  usedFor: string;
}

export interface LibraryCategory {
  id: "roofing" | "walls" | "floors" | "windows" | "doors" | "outdoor";
  name: string;
  description: string;
  items: LibraryItem[];
  /** For empty categories: what's planned. */
  planned?: string;
}

export function libraryCategories(): LibraryCategory[] {
  const fin = (surface: "roof" | "walls" | "floor", usedFor: string): LibraryItem[] =>
    MATERIAL_PRESETS[surface].map((p) => ({ id: p.id, name: p.label, group: p.group, color: p.color, source: p.source, usedFor }));
  return [
    { id: "roofing", name: "Roofing", description: "Zinc, Aluzinc and pre-painted sheets.", items: fin("roof", "Roof") },
    { id: "walls", name: "Walls", description: "Paints and textured finishes.", items: fin("walls", "All walls") },
    { id: "floors", name: "Floors", description: "Tiles, concrete, vinyl and hardwood.", items: fin("floor", "All floors") },
    { id: "windows", name: "Windows", description: "Aluminium, UPVC, sliding, awning, louvre, casement.", items: [], planned: "Window products are not in the library yet." },
    { id: "doors", name: "Doors", description: "Hardwood, steel, aluminium, glass, security, sliding.", items: [], planned: "Door products are not in the library yet." },
    {
      id: "outdoor",
      name: "Outdoor & site",
      description: "Paving, ground, fences and gates.",
      items: [
        ...Object.entries(SITE_SURFACE_PRESETS).map(([id, p]) => ({ id: `surface-${id}`, name: p.label, group: "Paving", color: p.color, source: p.source, usedFor: "Driveway, paths" })),
        { id: "ground-grass", name: SITE_PRESETS.grass.label, group: "Ground", color: SITE_PRESETS.grass.color, usedFor: "Lot ground" },
        { id: "ground-sand", name: SITE_PRESETS.sand.label, group: "Ground", color: SITE_PRESETS.sand.color, usedFor: "Lot ground" },
        ...YARD_CHOICES.fence.filter((f) => f.id !== "none").map((f) => ({ id: `fence-${f.id}`, name: f.label, group: "Fences", usedFor: "Front / side & back fence" })),
        ...YARD_CHOICES.gate.filter((g) => g.id !== "none").map((g) => ({ id: `gate-${g.id}`, name: g.label, group: "Gates", usedFor: "Driveway gate" })),
      ],
    },
  ];
}
