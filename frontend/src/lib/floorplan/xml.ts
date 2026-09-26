/**
 * A small, safe XML parser for untrusted SVG files.
 *
 * Why not DOMParser: it isn't available in the Node test environment, and an
 * own parser guarantees the file can never execute script, fetch a URL or
 * touch the application DOM. It returns plain data only.
 *
 * Safety rules (see docs/FLOOR_PLAN_IMPORT.md, "Security"):
 *  - No DTDs: a DOCTYPE with an internal subset (`[...]`, where entities are
 *    declared) is refused; a plain `<!DOCTYPE svg PUBLIC ...>` is ignored.
 *  - Only the five predefined entities and numeric character references are
 *    decoded; any other `&name;` is an error (no entity expansion attacks).
 *  - Processing instructions and comments are skipped; CDATA is text.
 *  - Hard limits on size, element count and nesting depth.
 */

export interface XmlElement {
  name: string;
  attrs: Record<string, string>;
  children: XmlNode[];
}
export type XmlNode = XmlElement | string;

export interface XmlLimits {
  maxBytes: number;
  maxElements: number;
  maxDepth: number;
}

export class XmlError extends Error {
  constructor(
    message: string,
    readonly offset: number,
  ) {
    super(message);
    this.name = "XmlError";
  }
}

const NAME = /[A-Za-z_:][\w:.-]*/y;
const PREDEFINED: Record<string, string> = { lt: "<", gt: ">", amp: "&", quot: '"', apos: "'" };

export function decodeEntities(s: string, offset = 0): string {
  if (!s.includes("&")) return s;
  return s.replace(/&([^;\s&]*);?/g, (m, name: string) => {
    if (!m.endsWith(";")) throw new XmlError("Unterminated character reference", offset);
    if (name.startsWith("#x") || name.startsWith("#X")) return codePoint(parseInt(name.slice(2), 16), offset);
    if (name.startsWith("#")) return codePoint(parseInt(name.slice(1), 10), offset);
    const v = PREDEFINED[name];
    if (v === undefined) throw new XmlError(`Unknown entity "&${name};" (custom entities are not supported)`, offset);
    return v;
  });
}

function codePoint(n: number, offset: number): string {
  if (!Number.isInteger(n) || n < 1 || n > 0x10ffff) throw new XmlError("Invalid character reference", offset);
  return String.fromCodePoint(n);
}

/** Parse an XML document and return its root element. Throws XmlError. */
export function parseXml(text: string, limits: XmlLimits): XmlElement {
  if (text.length > limits.maxBytes) {
    throw new XmlError(`The file is larger than ${Math.round(limits.maxBytes / 1024 / 1024)} MB`, 0);
  }
  let i = 0;
  let elements = 0;
  const stack: XmlElement[] = [];
  let root: XmlElement | null = null;
  const n = text.length;

  const fail = (msg: string): never => {
    throw new XmlError(msg, i);
  };
  const skipSpace = () => {
    while (i < n && /\s/.test(text[i])) i++;
  };
  const readName = (): string => {
    NAME.lastIndex = i;
    const m = NAME.exec(text);
    if (!m) fail("Expected a name");
    i += m![0].length;
    return m![0];
  };

  while (i < n) {
    const lt = text.indexOf("<", i);
    const chunkEnd = lt === -1 ? n : lt;
    if (chunkEnd > i) {
      const raw = text.slice(i, chunkEnd);
      if (stack.length) stack[stack.length - 1].children.push(decodeEntities(raw, i));
      else if (raw.trim()) fail("Text outside the root element");
      i = chunkEnd;
      continue;
    }
    // At "<"
    if (text.startsWith("<!--", i)) {
      const end = text.indexOf("-->", i + 4);
      if (end === -1) fail("Unterminated comment");
      i = end + 3;
    } else if (text.startsWith("<![CDATA[", i)) {
      const end = text.indexOf("]]>", i + 9);
      if (end === -1) fail("Unterminated CDATA section");
      if (stack.length) stack[stack.length - 1].children.push(text.slice(i + 9, end));
      i = end + 3;
    } else if (text.startsWith("<?", i)) {
      const end = text.indexOf("?>", i + 2);
      if (end === -1) fail("Unterminated processing instruction");
      i = end + 2;
    } else if (text.startsWith("<!DOCTYPE", i) || text.startsWith("<!doctype", i)) {
      const end = text.indexOf(">", i);
      if (end === -1) fail("Unterminated DOCTYPE");
      if (text.slice(i, end).includes("[")) fail("DOCTYPE declarations with an internal subset (entities) are not supported");
      i = end + 1;
    } else if (text.startsWith("</", i)) {
      i += 2;
      const name = readName();
      skipSpace();
      if (text[i] !== ">") fail(`Expected ">" to close </${name}`);
      i++;
      const open = stack.pop();
      if (!open || open.name !== name) fail(`Mismatched closing tag </${name}>`);
    } else if (text.startsWith("<!", i)) {
      fail("Unsupported markup declaration");
    } else {
      i++;
      const name = readName();
      const attrs: Record<string, string> = {};
      for (;;) {
        skipSpace();
        if (text[i] === ">" || text.startsWith("/>", i)) break;
        if (i >= n) fail(`Unterminated tag <${name}>`);
        const an = readName();
        skipSpace();
        if (text[i] !== "=") fail(`Attribute "${an}" has no value`);
        i++;
        skipSpace();
        const q = text[i];
        if (q !== '"' && q !== "'") fail(`Attribute "${an}" value must be quoted`);
        const end = text.indexOf(q, i + 1);
        if (end === -1) fail(`Unterminated attribute "${an}"`);
        const rawVal = text.slice(i + 1, end);
        if (rawVal.includes("<")) fail(`"<" is not allowed in attribute "${an}"`);
        if (Object.prototype.hasOwnProperty.call(attrs, an)) fail(`Duplicate attribute "${an}"`);
        attrs[an] = decodeEntities(rawVal, i);
        i = end + 1;
      }
      const selfClosing = text.startsWith("/>", i);
      i += selfClosing ? 2 : 1;
      if (++elements > limits.maxElements) fail(`The file has more than ${limits.maxElements} elements`);
      const el: XmlElement = { name, attrs, children: [] };
      if (stack.length) stack[stack.length - 1].children.push(el);
      else if (root) fail("More than one root element");
      else root = el;
      if (!selfClosing) {
        stack.push(el);
        if (stack.length > limits.maxDepth) fail(`Elements are nested more than ${limits.maxDepth} deep`);
      }
    }
  }
  if (stack.length) throw new XmlError(`Unclosed element <${stack[stack.length - 1].name}>`, n);
  if (!root) throw new XmlError("The file contains no XML element", 0);
  return root;
}

/** All text content of an element (descendants, in order). */
export function textContent(el: XmlElement): string {
  return el.children.map((c) => (typeof c === "string" ? c : textContent(c))).join("");
}
