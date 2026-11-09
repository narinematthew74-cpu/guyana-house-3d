/** Independent authored-plan workflow attacks against actual component callbacks. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ReactElement } from 'react';
import type { HouseModel } from '../houseModel';
import type { ReviewStore } from '../aiReview';
import { independentHouse, independentReview } from './independentPlanFactory';
import { LocalProjectRepository, MemoryStore, ViewStateStore } from '../projectRepository';
import { defaultSite, type ProjectModel } from '../projectModel';
import { createProjectDocument, serializeProjectDocument } from '../projectDocument';

const runtime=vi.hoisted(()=>{
  type Cell={value?:unknown;deps?:unknown[];cleanup?:()=>void};
  const memory=new Map<number,Cell>();let at=0;let pending:(()=>void)[]=[];
  const unequal=(a?:unknown[],b?:unknown[])=>!a||!b||a.length!==b.length||a.some((x,i)=>!Object.is(x,b[i]));
  return {
    reset(){memory.clear();at=0;pending=[];},
    begin(){at=0;},
    commit(){const batch=pending;pending=[];for(const effect of batch)effect();},
    useState(init:unknown){const n=at++;if(!memory.has(n))memory.set(n,{value:typeof init==='function'?init():init});return [memory.get(n)!.value,(v:unknown)=>{const c=memory.get(n)!;c.value=typeof v==='function'?v(c.value):v;}];},
    useRef(value:unknown){const n=at++;if(!memory.has(n))memory.set(n,{value:{current:value}});return memory.get(n)!.value;},
    useMemo(compute:()=>unknown,deps:unknown[]){const n=at++,c=memory.get(n);if(!c||unequal(c.deps,deps))memory.set(n,{value:compute(),deps});return memory.get(n)!.value;},
    useEffect(effect:()=>void|(()=>void),deps?:unknown[]){const n=at++,c=memory.get(n);if(!c||unequal(c.deps,deps)){const next:Cell={deps};memory.set(n,next);pending.push(()=>{c?.cleanup?.();next.cleanup=effect()||undefined;});}},
  };
});
vi.mock('react',async original=>({...await original<typeof import('react')>(),...runtime,useLayoutEffect:runtime.useEffect,useCallback:(fn:unknown,deps:unknown[])=>runtime.useMemo(()=>fn,deps)}));
vi.mock('next/dynamic',()=>({default:()=>()=>null}));
vi.mock('@/components/HouseViewer',()=>({HouseViewer:()=>null}));
vi.mock('@/components/MapView',()=>({MapView:()=>null}));
vi.mock('@/components/ProjectMenu',()=>({ProjectMenu:()=>null}));
vi.mock('@/components/FloorPlanImport',()=>({FloorPlanImport:()=>null}));
vi.mock('@/components/AiPlanImport',()=>({AiPlanImport:()=>null}));
vi.mock('@/components/FeedbackContribution',()=>({FeedbackContribution:()=>null}));
vi.mock('@/components/SymbolLibraryEditor',()=>({SymbolLibraryEditor:()=>null}));
vi.mock('@/lib/reviewAssets',async original=>({...await original<typeof import('../reviewAssets')>(),reviewImage:async()=>null}));
import { ProjectWorkspace } from '@/components/ProjectWorkspace';
import { ProjectMenu } from '@/components/ProjectMenu';
import { HouseViewer } from '@/components/HouseViewer';
import { AiPlanImport } from '@/components/AiPlanImport';
import { AiDetectionReview } from '@/components/AiDetectionReview';

type Element=ReactElement<Record<string,unknown>>;
function* elements(node:unknown):Generator<Element>{
  if(Array.isArray(node)){for(const child of node)yield* elements(child);}
  else if(node&&typeof node==='object'&&'props' in node){const e=node as Element;yield e;yield* elements(e.props.children);}
}
function one(tree:unknown,type:unknown):Element{const result=[...elements(tree)].find(e=>e.type===type);if(!result)throw new Error('Expected component missing');return result;}
function words(value:unknown):string{if(Array.isArray(value))return value.map(words).join('');if(value&&typeof value==='object'&&'props'in value)return words((value as Element).props.children);return typeof value==='string'?value:'';}
function button(tree:unknown,title:string):Element{const result=[...elements(tree)].find(e=>e.type==='button'&&words(e.props.children)===title);if(!result)throw new Error(`Button missing: ${title}`);return result;}
const settle=async()=>{for(let turn=0;turn<12;turn++)await Promise.resolve();};
const project=(id:string,revised=false):ProjectModel=>{const house=independentHouse(revised);return {schemaVersion:1,id,name:id,house,site:defaultSite(house)};};

beforeEach(()=>{runtime.reset();vi.useFakeTimers();vi.stubGlobal('window',{setTimeout,clearTimeout,addEventListener:vi.fn(),removeEventListener:vi.fn()});});
afterEach(()=>{vi.useRealTimers();vi.unstubAllGlobals();vi.restoreAllMocks();});

describe('old/new original plans survive save failures',()=>{
  it.each(['open','new','import'] as const)('retains original plan and its unsaved opening edit when %s save fails',async action=>{
    const a=project('independent-owner-original'),b=project('independent-owner-revision',true),storage=new MemoryStore(),repo=new LocalProjectRepository(storage),views=new ViewStateStore(storage);
    await repo.save(a);await repo.save(b);views.setLastProjectId(a.id);
    const services={repo,views,persistent:true};let tree:ReactElement;
    const render=()=>{runtime.begin();tree=ProjectWorkspace({template:a,services});runtime.commit();};
    render();await settle();render();
    const menu=()=>one(tree,ProjectMenu).props as unknown as Parameters<typeof ProjectMenu>[0];
    const edited=structuredClone(menu().current);edited.house.openings[0].width=1.4;edited.house.rooms[0].name='Unsaved owner room';
    (one(tree!,HouseViewer).props.onProjectChange as (p:ProjectModel)=>void)(edited);render();
    const save=vi.spyOn(repo,'save').mockRejectedValue(new Error('Independent simulated quota failure'));
    if(action==='open')menu().onOpen(b.id);
    else if(action==='new')menu().onNew();
    else await menu().onImport(serializeProjectDocument(createProjectDocument(b)),'replace');
    await settle();render();
    expect(menu().current).toEqual(edited);
    expect((await repo.load(a.id)).project.house.openings[0].width).toBe(.9);
    expect(await repo.list()).toHaveLength(2);
    expect(save).toHaveBeenCalledTimes(1);
    expect(JSON.stringify(tree!)).toContain('Independent simulated quota failure');
  });
});

describe('C2 preview belongs to the exact reviewed snapshot',()=>{
  it.each(['other-project','identical-house-other-project','same-house-edit','same-review-edit'] as const)('refuses cached preview after %s',async change=>{
    let house=independentHouse(),store=independentReview(house),contextKey='independent-project-A';const applied=vi.fn<(h:HouseModel,s:ReviewStore)=>string|null>(()=>null);
    let tree:ReactElement;
    const render=()=>{runtime.begin();tree=AiDetectionReview({house,store,contextKey,onChange:next=>{store=next;},onApplyCorrection:applied});runtime.commit();};
    render();(button(tree!,'Preview corrected 3D').props.onClick as ()=>void)();render();
    expect(button(tree!,'Apply 3D update').props.disabled).toBe(false);
    const staleApply=button(tree!,'Apply 3D update').props.onClick as ()=>void;
    if(change==='other-project'){house=independentHouse(true);store=independentReview(house);}
    else if(change==='identical-house-other-project'){contextKey='independent-project-B';}
    else if(change==='same-house-edit'){house=structuredClone(house);house.openings[0].width=1.4;}
    else {store=structuredClone(store);store.sheets[0].reconstruction!.originM=[.25,0];}
    render();
    const apply=button(tree!,'Apply 3D update');
    // A disabled control plus a stale-handler guard are both acceptable; never call the owner with old geometry.
    if(!apply.props.disabled)(apply.props.onClick as ()=>void)();
    staleApply();
    expect(applied).not.toHaveBeenCalled();
  });
  it('applies a newly generated unchanged preview',()=>{
    const house=independentHouse(),store=independentReview(house),applied=vi.fn<(h:HouseModel,s:ReviewStore)=>string|null>(()=>null);let tree:ReactElement;
    const render=()=>{runtime.begin();tree=AiDetectionReview({house,store,onChange:()=>{},onApplyCorrection:applied});runtime.commit();};
    render();(button(tree!,'Preview corrected 3D').props.onClick as ()=>void)();render();
    (button(tree!,'Apply 3D update').props.onClick as ()=>void)();
    expect(applied).toHaveBeenCalledOnce();expect(applied.mock.calls[0][0]).toEqual(house);
  });
});


it('C2 modal: late original-project draft and Apply callbacks cannot change a copied project',async()=>{
  const a=project('independent-original-context'),b=project('independent-copied-context'),storage=new MemoryStore(),repo=new LocalProjectRepository(storage),views=new ViewStateStore(storage);
  await repo.save(a);await repo.save(b);views.setLastProjectId(a.id);const services={repo,views,persistent:true};let tree:ReactElement;
  const render=()=>{runtime.begin();tree=ProjectWorkspace({template:a,services});runtime.commit();};
  const menu=()=>one(tree,ProjectMenu).props as unknown as Parameters<typeof ProjectMenu>[0];
  render();await settle();render();
  const opener=[...elements(tree!)].find(e=>e.props['data-testid']==='aiplan-open')!;
  (opener.props.onClick as ()=>void)();render();
  const stale=one(tree!,AiPlanImport).props as unknown as Parameters<typeof AiPlanImport>[0];
  menu().onOpen(b.id);await settle();render();expect(menu().current.id).toBe(b.id);
  const revised=independentHouse(true),review=independentReview(revised);
  stale.onDraftChange!({house:revised,review,files:['independent-revision.svg']});
  const result=stale.onApply(revised,['independent-revision.svg'],review);render();
  expect(result).toEqual(expect.any(String));
  expect(menu().current).toEqual(b);
  expect((await repo.load(b.id)).project).toEqual(b);
});
