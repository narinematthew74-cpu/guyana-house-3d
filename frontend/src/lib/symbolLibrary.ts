export const SYMBOL_CATEGORIES = ['Architectural','Doors','Windows','Stairs','Structural','Plumbing','Electrical','Site','Annotation','Furniture'] as const;
export const SYMBOL_PACKS = ['Generic Architectural','Guyana Residential','Caribbean Residential','Structural','Plumbing','Electrical'] as const;
export interface SymbolRecord {
  symbolId: string; name: string; category: typeof SYMBOL_CATEGORIES[number]; pack: typeof SYMBOL_PACKS[number]; subtype: string; aliases: string[];
  visualExamples: { sourceHash: string; sourceDocument: string; sourcePage: number; sourceView: string; crop: string; verified: boolean }[];
  geometryPatterns: string[]; contextHints: string[]; negativeExamples: string[];
  provenance: { reviewer: string; source: string; verified: boolean }; version: number;
}
export interface SymbolLibrary { schemaVersion: 1; packs: typeof SYMBOL_PACKS[number][]; symbols: SymbolRecord[] }
export const EMPTY_SYMBOL_LIBRARY: SymbolLibrary = {schemaVersion:1,packs:[...SYMBOL_PACKS],symbols:[]};
export function saveSymbol(library: SymbolLibrary, symbol: SymbolRecord): SymbolLibrary {
  if (!Number.isInteger(symbol.version) || !Array.isArray(symbol.aliases) || !symbol.aliases.every(a=>typeof a==='string') || !Array.isArray(symbol.visualExamples) || !Array.isArray(symbol.geometryPatterns) || !Array.isArray(symbol.contextHints) || !Array.isArray(symbol.negativeExamples)) throw new Error('Invalid symbol record.');
  if (symbol.visualExamples.some(e=>!e.sourceHash || !e.sourceDocument || !e.sourceView || !Number.isInteger(e.sourcePage) || e.sourcePage<1 || !e.crop || typeof e.verified!=='boolean')) throw new Error('Visual examples need source provenance.');
  if (!symbol.symbolId.trim() || !symbol.name.trim() || !SYMBOL_CATEGORIES.includes(symbol.category) || !SYMBOL_PACKS.includes(symbol.pack) || !symbol.provenance.source || !symbol.provenance.reviewer) throw new Error('Symbol needs a name, category, pack and provenance.');
  const previous = lookupSymbol(library,symbol.symbolId);
  if (symbol.version !== (previous?.version ?? 0)+1) throw new Error('Symbol versions must increase by one.');
  if (symbol.pack === 'Guyana Residential' && (!symbol.provenance.verified || !symbol.visualExamples.length || symbol.visualExamples.some(e=>!e.verified))) throw new Error('Guyana conventions require verified examples.');
  return {...library,symbols:[...library.symbols,structuredClone(symbol)]};
}
export function validateSymbolLibrary(library: SymbolLibrary): string[] {
  try {
    if (library.schemaVersion!==1 || !Array.isArray(library.packs) || library.packs.some(p=>!SYMBOL_PACKS.includes(p))) return ['Invalid symbol packs'];
    let checked:SymbolLibrary={schemaVersion:1,packs:library.packs,symbols:[]};
    for (const symbol of library.symbols) checked=saveSymbol(checked,symbol);
    return [];
  } catch {return ['Invalid symbol library'];}
}
export function lookupSymbol(library: SymbolLibrary, query: string, version?: number): SymbolRecord | undefined {
  return library.symbols.findLast(s=>(s.symbolId===query || s.name.toLowerCase()===query.toLowerCase() || s.aliases.some(a=>a.toLowerCase()===query.toLowerCase())) && (version===undefined || s.version===version));
}
