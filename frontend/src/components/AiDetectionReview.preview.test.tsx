import {beforeEach,describe,expect,it,vi} from 'vitest';
import type {ReactElement} from 'react';
import type {HouseModel} from '@/lib/houseModel';
import {correctObject,initializeCorrections} from '@/lib/aiCorrections';
import {persistentReview,type ReviewStore} from '@/lib/aiReview';

// Run real handlers with layout commits, without passive effects or a WebGL dependency.
const hooks=vi.hoisted(()=>{
  const slots:unknown[]=[];let index=0;
  return {reset(){slots.length=0;index=0;},begin(){index=0;},useEffect(){},useLayoutEffect(effect:()=>void){effect();},
    useState(initial:unknown){const key=index++;if(!(key in slots))slots[key]=initial;return [slots[key],(value:unknown)=>{slots[key]=typeof value==='function'?value(slots[key]):value;}];},
    useRef(initial:unknown){const key=index++;return slots[key]??=( {current:initial} );}};
});
vi.mock('react',async original=>({...await original<typeof import('react')>(),...hooks}));
vi.mock('next/dynamic',()=>({default:()=>()=>null}));
import {AiDetectionReview} from './AiDetectionReview';

const house=():HouseModel=>({schemaVersion:1,id:'house-a',name:'House A',units:'meters',defaults:{wallHeight:3,wallThickness:.2},
  walls:[{id:'w1',start:[1,1],end:[11,1],exterior:true},{id:'w2',start:[11,1],end:[11,11],exterior:true},{id:'w3',start:[11,11],end:[1,11],exterior:true},{id:'w4',start:[1,11],end:[1,1],exterior:true}],
  openings:[{id:'d1',type:'door',wallId:'w1',offset:4,width:1,height:2.1}],rooms:[{id:'r1',name:'Original room',polygon:[[1,1],[11,1],[11,11],[1,11]]}],roof:{type:'gable',pitchDeg:30,overhang:.5,ridgeAxis:'x'}});
const store=():ReviewStore=>({schemaVersion:1,examples:[],sheets:[{documentId:'drawing',sourceDocument:'synthetic.png',sourceHash:'a'.repeat(64),sourcePage:1,sourceView:'L0',coordinateFrame:'prepared-sheet-pixels',width:120,height:120,modelVersion:'test',pipelineVersion:'test',
  objects:[...house().walls.map((w,i)=>({id:`wall-${i+1}`,label:'wall',confidence:.9,geometry:{type:'polyline' as const,points:[w.start.map(n=>n*10),w.end.map(n=>n*10)] as [number,number][]},attributes:{exterior:true}})),
    {id:'door-1',label:'door',confidence:.9,geometry:{type:'box',points:[[45,9],[55,11]]},attributes:{}},
    {id:'room-1',label:'room',confidence:.9,geometry:{type:'polygon',points:[[10,10],[110,10],[110,110],[10,110]]},attributes:{name:'Original room'}}],
  reconstruction:{documentId:'drawing',floorId:'ground',metresPerPixel:.1,originM:[0,0],scaleStatus:'confirmed',scaleBasis:'test',bindings:Object.fromEntries([...house().walls.map((w,i)=>[`wall-${i+1}`,{walls:[w.id],openings:[],rooms:[]}]),['door-1',{walls:[],openings:['d1'],rooms:[]}],['room-1',{walls:[],openings:[],rooms:['r1']}]])}}]});

type Element=ReactElement<Record<string,unknown>>;
function find(tree:unknown,predicate:(e:Element)=>boolean):Element {
  if(Array.isArray(tree)){for(const child of tree){try{return find(child,predicate);}catch{}}}
  else if(tree&&typeof tree==='object'&&'props' in tree){const e=tree as Element;if(predicate(e))return e;return find(e.props.children,predicate);}
  throw new Error('Element not found');
}
const button=(tree:unknown,text:string)=>find(tree,e=>e.type==='button'&&e.props.children===text);
const click=(e:Element)=>(e.props.onClick as ()=>void)();

describe('correction preview input integrity',()=>{
  beforeEach(()=>hooks.reset());
  function setup(){
    let h:HouseModel|undefined=house(),s=initializeCorrections(store(),h),context='project-a';
    const onChange=vi.fn((next:ReviewStore)=>{s=persistentReview(next);}),onApply=vi.fn<(house:HouseModel,review:ReviewStore)=>string|null>(()=>null);
    const render=(nextHouse=h,nextStore=s,nextContext=context)=>{h=nextHouse;s=nextStore;context=nextContext;hooks.begin();return AiDetectionReview({house:h,store:s,contextKey:context,onChange,onApplyCorrection:onApply});};
    return {render,onChange,onApply,getHouse:()=>h!,getStore:()=>s};
  }
  it('applies a current preview normally',()=>{
    const app=setup();let tree=app.render();click(button(tree,'Preview corrected 3D'));tree=app.render();
    expect(button(tree,'Apply 3D update').props.disabled).toBe(false);click(button(tree,'Apply 3D update'));
    expect(app.onApply).toHaveBeenCalledOnce();expect(app.onApply.mock.calls[0][0]).toEqual(app.getHouse());
  });
  it('blocks another project snapshot and an old Apply handler after a project change',()=>{
    const app=setup();let tree=app.render();click(button(tree,'Preview corrected 3D'));tree=app.render();const oldApply=button(tree,'Apply 3D update');
    const other={...house(),id:'house-b',name:'House B'},otherStore=initializeCorrections(store(),other);
    tree=app.render(other,otherStore);expect(button(tree,'Apply 3D update').props.disabled).toBe(true);
    click(button(tree,'Apply 3D update'));click(oldApply);expect(app.onApply).not.toHaveBeenCalled();
    tree=app.render();click(button(tree,'Preview corrected 3D'));tree=app.render();click(button(tree,'Apply 3D update'));
    expect(app.onApply.mock.calls[0][0]).toEqual(other);
  });
  it('preserves same-project inspector changes made after preview',()=>{
    const app=setup();let tree=app.render();click(button(tree,'Preview corrected 3D'));tree=app.render();const oldApply=button(tree,'Apply 3D update');
    const edited=structuredClone(app.getHouse());edited.openings[0].width=2;edited.openings[0].height=2.4;
    tree=app.render(edited);expect(button(tree,'Apply 3D update').props.disabled).toBe(true);click(oldApply);expect(app.onApply).not.toHaveBeenCalled();
    tree=app.render();click(button(tree,'Preview corrected 3D'));tree=app.render();click(button(tree,'Apply 3D update'));
    expect(app.onApply.mock.calls[0][0].openings[0]).toMatchObject({width:2,height:2.4});
  });
  it('blocks stale previews between copied projects with identical house and review data',()=>{
    const app=setup();let tree=app.render();click(button(tree,'Preview corrected 3D'));tree=app.render();const oldApply=button(tree,'Apply 3D update');
    tree=app.render(app.getHouse(),app.getStore(),'project-copy');
    expect(button(tree,'Apply 3D update').props.disabled).toBe(true);click(oldApply);expect(app.onApply).not.toHaveBeenCalled();
    tree=app.render();click(button(tree,'Preview corrected 3D'));tree=app.render();click(button(tree,'Apply 3D update'));expect(app.onApply).toHaveBeenCalledOnce();
  });
  it('blocks a preview when correction history changes with the same house',()=>{
    const app=setup();let tree=app.render();click(button(tree,'Preview corrected 3D'));tree=app.render();
    const changed=correctObject(app.getStore(),app.getHouse(),app.getStore().sheets[0],'room-1','correct',{reviewer:'Test',requestId:'room-rename',attributes:{name:'Reviewed room'}});
    tree=app.render(app.getHouse(),changed);expect(button(tree,'Apply 3D update').props.disabled).toBe(true);click(button(tree,'Apply 3D update'));expect(app.onApply).not.toHaveBeenCalled();
    tree=app.render();click(button(tree,'Preview corrected 3D'));tree=app.render();click(button(tree,'Apply 3D update'));
    expect(app.onApply.mock.calls[0][0].rooms[0].name).toBe('Reviewed room');
  });
  it('retains a current preview through transient drawing image hydration',()=>{
    const app=setup();let tree=app.render();click(button(tree,'Preview corrected 3D'));tree=app.render();
    const hydrated=structuredClone(app.getStore());hydrated.sheets[0].image='data:image/png;base64,aA==';hydrated.sheets[0].originalImage='data:image/png;base64,bw==';
    tree=app.render(app.getHouse(),hydrated);expect(button(tree,'Apply 3D update').props.disabled).toBe(false);click(button(tree,'Apply 3D update'));expect(app.onApply).toHaveBeenCalledOnce();
  });
  it('retains recovery preview when its next store is saved without image bytes',()=>{
    let s=store();s.sheets[0].image='data:image/png;base64,aA==';const onChange=vi.fn((next:ReviewStore)=>{s=persistentReview(next);}),onApply=vi.fn<(house:HouseModel,review:ReviewStore)=>string|null>(()=>null);
    const render=()=>{hooks.begin();return AiDetectionReview({store:s,onChange,onApplyCorrection:onApply});};
    let tree=render();const label=find(tree,e=>e.type==='label'&&Array.isArray(e.props.children)&&e.props.children.some(child=>typeof child==='string'&&child.includes('Use display defaults')));
    const checkbox=find(label,e=>e.type==='input');(checkbox.props.onChange as (e:unknown)=>void)({target:{checked:true}});
    tree=render();click(button(tree,'Build from corrected geometry'));tree=render();
    expect(button(tree,'Apply 3D update').props.disabled).toBe(false);click(button(tree,'Apply 3D update'));
    expect(onApply).toHaveBeenCalledOnce();expect(onApply.mock.calls[0][0].walls).toHaveLength(4);
  });
});
