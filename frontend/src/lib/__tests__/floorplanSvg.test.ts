/**
 * M8 floor-plan import — SVG parsing layer: safe XML, transforms, path data,
 * normalization into drawing-unit primitives, units and declared scale.
 */
import { describe, expect, it } from "vitest";
import { XmlError, parseXml } from "../floorplan/xml";
import { apply, isSimilarity, multiply, parseTransform } from "../floorplan/svgTransform";
import { parsePathData } from "../floorplan/svgPath";
import { SvgImportError, parseSvg } from "../floorplan/svgDocument";
import { normalizeSvgGeometry, roleFromNames } from "../floorplan/svgNormalize";
import { planToMetres } from "../floorplan/normalizedPlan";

const LIMITS = { maxBytes: 1e6, maxElements: 1000, maxDepth: 20 };
const close = (a: number[], b: number[], d = 6) => a.forEach((v, i) => expect(v).toBeCloseTo(b[i], d));
const plan = (svg: string) => normalizeSvgGeometry(parseSvg(svg, "t.svg"));

describe("safe XML parser", () => {
  it("parses elements, attributes, text, CDATA and predefined/numeric entities", () => {
    const root = parseXml(`<?xml version="1.0"?><!-- c --><svg a="1 &amp; 2"><text>A &lt; B &#65;&#x42;<![CDATA[<raw>]]></text><g/></svg>`, LIMITS);
    expect(root.name).toBe("svg");
    expect(root.attrs.a).toBe("1 & 2");
    const text = root.children[0] as { children: string[] };
    expect(text.children.join("")).toBe("A < B AB<raw>");
  });

  it("refuses custom entities and DTD internal subsets (no entity expansion)", () => {
    expect(() => parseXml(`<!DOCTYPE svg [<!ENTITY x "boom">]><svg>&x;</svg>`, LIMITS)).toThrow(XmlError);
    expect(() => parseXml(`<svg>&x;</svg>`, LIMITS)).toThrow(/Unknown entity/);
    // A plain public DOCTYPE is harmless and ignored.
    expect(parseXml(`<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd"><svg/>`, LIMITS).name).toBe("svg");
  });

  it("reports malformed XML with a message instead of crashing", () => {
    for (const bad of ["<svg>", "<svg></g>", "<svg a=1/>", "", "just text", "<svg/><svg/>", '<svg a="1" a="2"/>']) {
      expect(() => parseXml(bad, LIMITS)).toThrow(XmlError);
    }
  });

  it("enforces element-count and depth limits", () => {
    expect(() => parseXml(`<svg>${"<g/>".repeat(1001)}</svg>`, LIMITS)).toThrow(/more than 1000 elements/);
    expect(() => parseXml(`${"<g>".repeat(25)}${"</g>".repeat(25)}`, LIMITS)).toThrow(/nested more than 20/);
  });
});

describe("SVG transforms", () => {
  it("parses translate, scale, rotate (with centre), matrix and skew", () => {
    close(apply(parseTransform("translate(10, 5)"), [1, 1]), [11, 6]);
    close(apply(parseTransform("scale(2)"), [1, 3]), [2, 6]);
    close(apply(parseTransform("scale(2 3)"), [1, 1]), [2, 3]);
    close(apply(parseTransform("rotate(90)"), [1, 0]), [0, 1]); // y-down: +x turns to +y
    close(apply(parseTransform("rotate(90 5 5)"), [6, 5]), [5, 6]);
    close(apply(parseTransform("matrix(1 0 0 1 3 4)"), [0, 0]), [3, 4]);
    close(apply(parseTransform("skewX(45)"), [0, 1]), [1, 1]);
  });

  it("applies a transform list right-to-left, like SVG", () => {
    // translate then scale: scale is applied to the point first.
    close(apply(parseTransform("translate(10,0) scale(2)"), [1, 0]), [12, 0]);
    close(apply(parseTransform("scale(2) translate(10,0)"), [1, 0]), [22, 0]);
  });

  it("composes nested group transforms parent · child", () => {
    const outer = parseTransform("translate(100 0)");
    const inner = parseTransform("rotate(90)");
    close(apply(multiply(outer, inner), [10, 0]), [100, 10]);
  });

  it("rejects unsupported transform syntax", () => {
    expect(() => parseTransform("perspective(3)")).toThrow();
    expect(() => parseTransform("rotate(1 2)")).toThrow();
  });

  it("recognises similarity transforms", () => {
    expect(isSimilarity(parseTransform("rotate(30) scale(2) translate(4 5)"))).toBe(true);
    expect(isSimilarity(parseTransform("scale(2 1)"))).toBe(false);
  });
});

describe("SVG path data", () => {
  it("handles absolute/relative commands, implicit lineto and close", () => {
    const [sp] = parsePathData("m10 10 20 0 v 5 H 10 z", 100);
    expect(sp.closed).toBe(true);
    expect(sp.pieces.map((p) => p.to)).toEqual([[30, 10], [30, 15], [10, 15], [10, 10]]);
  });

  it("parses compact number syntax and arc flags", () => {
    const [sp] = parsePathData("M0,0L1.5.5a1 1 0 01-1-1", 100);
    expect(sp.pieces[0].to).toEqual([1.5, 0.5]);
    expect(sp.pieces[1].type).toBe("arc");
    expect(sp.pieces[1].to).toEqual([0.5, -0.5]);
  });

  it("splits subpaths and enforces the command limit", () => {
    expect(parsePathData("M0 0 L1 0 M5 5 L6 5", 100)).toHaveLength(2);
    expect(() => parsePathData("M0 0 L1 0 L2 0 L3 0", 2)).toThrow(/more than 2 commands/);
    expect(() => parsePathData("M0 0 X 3", 10)).toThrow();
  });
});

describe("normalization (SVG → NormalizedPlan)", () => {
  it("reads line, polyline, polygon, rect, circle, ellipse, path and text", () => {
    const p = plan(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
      <line x1="0" y1="0" x2="10" y2="0" stroke="#000"/>
      <polyline points="0,0 5,5 10,0" fill="none" stroke="#000"/>
      <polygon points="0,0 5,0 5,5"/>
      <rect x="1" y="2" width="3" height="4"/>
      <circle cx="50" cy="50" r="5"/>
      <ellipse cx="20" cy="20" rx="4" ry="2"/>
      <path d="M0 0 H10 V10"/>
      <text x="7" y="8">Kitchen <tspan>Area</tspan></text>
    </svg>`);
    expect(p.paths.length).toBe(6); // line, polyline, polygon, rect, flattened ellipse, path
    expect(p.paths[3].points).toEqual([[1, 2], [4, 2], [4, 6], [1, 6]]);
    expect(p.paths[3].closed).toBe(true);
    expect(p.circles[0].radius).toBe(5);
    expect(p.texts[0].text).toBe("Kitchen Area");
    expect(p.texts[0].at).toEqual([7, 8]);
    expect(p.unsupported).toEqual([]);
  });

  it("applies nested group transforms (translate → rotate → scale) to final coordinates", () => {
    const p = plan(`<svg viewBox="0 0 100 100">
      <g transform="translate(50 20)"><g transform="rotate(90)"><g transform="scale(2)">
        <line x1="0" y1="0" x2="5" y2="0" stroke="black" stroke-width="0.5"/>
        <text x="5" y="0">A</text>
      </g></g></g></svg>`);
    close(p.paths[0].points[0], [50, 20]);
    close(p.paths[0].points[1], [50, 30]); // 5 → 10 (scale) → rotated to +y → translated
    expect(p.paths[0].stroke).toBeCloseTo(1, 9); // stroke width scales with the transform
    close(p.texts[0].at, [50, 30]);
  });

  it("resolves stroke/fill from attributes, inherited group style, CSS classes and inline style", () => {
    const p = plan(`<svg><style>.thick { stroke: #000; stroke-width: 3 } .a, .b { fill: none }</style>
      <g stroke="#111" stroke-width="2"><line x1="0" y1="0" x2="1" y2="0"/></g>
      <line class="thick" x1="0" y1="0" x2="1" y2="0"/>
      <line class="thick" style="stroke-width: 4" x1="0" y1="0" x2="1" y2="0"/>
      <line x1="0" y1="0" x2="1" y2="0"/>
      <rect class="b" width="1" height="1"/>
    </svg>`);
    expect(p.paths.map((x) => x.stroke)).toEqual([2, 3, 4, null, null]);
    expect(p.paths[4].filled).toBe(false);
  });

  it("recognises circular arcs from arc commands and from Bézier quarter circles", () => {
    const k = 0.5522847498 * 10;
    const p = plan(`<svg>
      <path d="M 10 0 A 10 10 0 0 1 0 10"/>
      <path d="M 10 0 C 10 ${k} ${k} 10 0 10"/>
      <path d="M 0 0 C 5 20 10 -20 15 0"/>
    </svg>`);
    expect(p.arcs).toHaveLength(2);
    for (const a of p.arcs) {
      close(a.center, [0, 0], 2);
      expect(a.radius).toBeCloseTo(10, 1);
      expect(a.sweepDeg).toBeCloseTo(90, 0);
    }
  });

  it("reports unsupported elements, skips hidden ones, and never reads scripts or external resources", () => {
    const p = plan(`<svg xmlns:xlink="http://www.w3.org/1999/xlink">
      <script>alert(1)</script>
      <image href="http://example.com/x.png" width="10" height="10"/>
      <use xlink:href="#a"/>
      <foreignObject><div>hi</div></foreignObject>
      <line x1="0" y1="0" x2="1" y2="0" display="none"/>
      <line x1="0" y1="0" x2="1" y2="0"/>
      <blink/>
    </svg>`);
    expect(p.unsupported.map((u) => u.element)).toEqual(["blink", "foreignObject", "image", "script", "use"]);
    expect(p.paths).toHaveLength(1);
    expect(p.warnings.join(" ")).toMatch(/1 hidden element/);
  });

  it("skips malformed elements with a report but keeps the rest", () => {
    const p = plan(`<svg><line x1="a" y1="0" x2="1" y2="0"/><rect width="-1" height="2"/><path d="M0 0 Q"/><line x1="0" y1="0" x2="2" y2="0"/></svg>`);
    expect(p.paths).toHaveLength(1);
    expect(p.unsupported.map((u) => `${u.element}:${u.count}`)).toEqual(["line:1", "path:1", "rect:1"]);
  });

  it("gives primitives the role named by their own or an ancestor's id/class/layer", () => {
    expect(roleFromNames({ id: "A-WALL-EXTR" })).toBe("wall");
    expect(roleFromNames({ class: "door2 thin" })).toBe("door");
    expect(roleFromNames({ "inkscape:label": "Windows" })).toBe("window");
    expect(roleFromNames({ id: "wallpaper" })).toBeNull(); // whole words only
    expect(roleFromNames({ id: "wall", class: "door" })).toBe("ambiguous");
    const p = plan(`<svg><g id="walls"><line x1="0" y1="0" x2="1" y2="0"/><g><line x1="0" y1="0" x2="1" y2="0"/></g></g>
      <g id="doors"><g><path d="M0 0 L1 0"/><path d="M0 0 L0 1"/></g></g><line id="dim-1" x1="0" y1="0" x2="1" y2="0"/></svg>`);
    expect(p.paths.map((x) => x.role)).toEqual(["wall", "wall", "door", "door", "dimension"]);
    // The two door parts share a symbol (their innermost group); the dimension line is its own symbol.
    expect(p.paths[2].symbol).toBe(p.paths[3].symbol);
    expect(p.paths[4].symbol).not.toBe(p.paths[2].symbol);
  });
});

describe("units and declared scale", () => {
  it("paper size alone is never a real-world scale", () => {
    const p = plan(`<svg width="420mm" height="297mm" viewBox="0 0 420 297"><line x1="0" y1="0" x2="1" y2="0"/></svg>`);
    expect(p.units.paperMetresPerUnit).toBeCloseTo(0.001, 9);
    expect(p.units.declaredMetresPerUnit).toBeNull();
  });

  it("data-plan-units declares a 1:1 model-space unit", () => {
    const p = plan(`<svg data-plan-units="mm" viewBox="0 0 10000 8000"/>`);
    expect(p.units.declaredMetresPerUnit).toBe(0.001);
  });

  it("data-plan-scale combines with the physical paper size", () => {
    const p = plan(`<svg width="420mm" height="297mm" viewBox="0 0 420 297" data-plan-scale="1:100"/>`);
    expect(p.units.declaredMetresPerUnit).toBeCloseTo(0.1, 9);
    const noPaper = plan(`<svg viewBox="0 0 420 297" data-plan-scale="1:100"/>`);
    expect(noPaper.units.declaredMetresPerUnit).toBeNull();
    expect(noPaper.units.declarationError).toMatch(/needs the drawing's width/);
    const conflict = plan(`<svg width="420mm" viewBox="0 0 420 297" data-plan-scale="1:100" data-plan-units="m"/>`);
    expect(conflict.units.declarationError).toMatch(/disagree/);
    expect(plan(`<svg data-plan-units="furlongs"/>`).units.declarationError).toMatch(/not one of/);
  });

  it("planToMetres is a pure scale (no axis flip): drawing y-down becomes plan +z", () => {
    const p = planToMetres(plan(`<svg><line x1="0" y1="0" x2="100" y2="200" stroke="#000" stroke-width="10"/></svg>`), 0.01);
    expect(p.paths[0].points).toEqual([[0, 0], [1, 2]]);
    expect(p.paths[0].stroke).toBeCloseTo(0.1, 9);
  });
});

describe("document-level failures", () => {
  it("rejects non-SVG, broken and oversized input with a clear message", () => {
    expect(() => parseSvg("<html></html>")).toThrow(/not an SVG file/);
    expect(() => parseSvg("<svg><g></svg>")).toThrow(SvgImportError);
    expect(() => parseSvg("not xml at all")).toThrow(/not a readable SVG/);
    expect(() => parseSvg(`<svg>${" ".repeat(6 * 1024 * 1024)}</svg>`)).toThrow(/limit is 5 MB/);
  });
});
