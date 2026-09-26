/**
 * Input limits for floor-plan import. They keep an oversized or hostile file
 * from freezing the browser; every limit is reported to the user by name when
 * it is hit. Documented in docs/FLOOR_PLAN_IMPORT.md ("Limits").
 */
export const FLOOR_PLAN_LIMITS = {
  /** Largest file accepted (same as a project file). */
  maxBytes: 5 * 1024 * 1024,
  /** Most XML elements in one file. */
  maxElements: 20_000,
  /** Deepest element nesting. */
  maxDepth: 64,
  /** Most commands in one <path>. */
  maxPathCommands: 20_000,
  /** Most points after flattening curves, over the whole file. */
  maxPoints: 200_000,
  /** Straight segments used to flatten one curve or arc. */
  curveSegments: 16,
  /** Most straight wall-layer edges considered for wall detection. */
  maxWallEdges: 5_000,
  /** Longest text kept from one <text> element (characters). */
  maxTextLength: 200,
} as const;
