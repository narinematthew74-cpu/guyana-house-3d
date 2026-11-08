"use client";
import { useState } from 'react';
import { EMPTY_SYMBOL_LIBRARY, SYMBOL_CATEGORIES, SYMBOL_PACKS, saveSymbol, type SymbolLibrary, type SymbolRecord } from '@/lib/symbolLibrary';
export function SymbolLibraryEditor({library=EMPTY_SYMBOL_LIBRARY,onChange}: {library?:SymbolLibrary;onChange:(s:SymbolLibrary)=>void}) {
  const [pack,setPack]=useState<typeof SYMBOL_PACKS[number]>('Generic Architectural');
  const [draft,setDraft]=useState('');
  const [error,setError]=useState('');
  return <details><summary>Versioned symbol library ({library.symbols.length} versions)</summary>
    <p>Regional packs start empty. Add verified examples with source provenance; no regional conventions are assumed.</p>
    <label>Symbol pack <select value={pack} onChange={e=>setPack(e.target.value as typeof pack)}>{SYMBOL_PACKS.map(p=><option key={p}>{p}</option>)}</select></label>
    <ul>{library.symbols.filter(s=>s.pack===pack).map(s=><li key={`${s.symbolId}-${s.version}`}><button type="button" onClick={()=>setDraft(JSON.stringify({...s,version:s.version+1},null,2))}>{s.name} · v{s.version}</button> · {s.visualExamples.length} visual examples</li>)}</ul>
    <button type="button" onClick={()=>setDraft(JSON.stringify({symbolId:crypto.randomUUID(),name:'',category:SYMBOL_CATEGORIES[0],pack,subtype:'',aliases:[],visualExamples:[],geometryPatterns:[],contextHints:[],negativeExamples:[],provenance:{reviewer:'Local reviewer',source:'',verified:false},version:1},null,2))}>Add symbol</button>
    {draft&&<><label>Symbol record (JSON, with visual crop references and provenance)<textarea rows={12} value={draft} onChange={e=>setDraft(e.target.value)} style={{width:'100%'}}/></label><button type="button" onClick={()=>{try{onChange(saveSymbol(library,JSON.parse(draft) as SymbolRecord));setDraft('');setError('');}catch(e){setError(e instanceof Error?e.message:'Invalid symbol');}}}>Save symbol version</button></>}
    {error&&<p role="alert">{error}</p>}
  </details>;
}
