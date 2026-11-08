import {planPolygonGeometry} from '../../../frontend/src/components/meshUtils';
import {signedRingArea,pointInRing,pointSegmentDistance} from '../../../frontend/src/lib/polygon';
export function audit(document:any){
 let triangles=0,errors=0,expectedArea=0,meshArea=0;const c=document.context;const owners=new Set(document.entities.filter((e:any)=>!['review','rejected'].includes(e.status)).map((e:any)=>e.id));
 const records=[];
 for(const s of document.surfaces){
  if(!owners.has(s.owner_id))throw Error('Dangling surface owner');
  const polygons=s.geometry.type==='Polygon'?[s.geometry.coordinates]:s.geometry.coordinates;
  for(const polygon of polygons){
   const rings=polygon.map((r:any)=>r.map(([x,y]:number[])=>[x*c.mpp-c.origin[0],y*c.mpp-c.origin[1]]));
   const expected=Math.abs(signedRingArea(rings[0]))-rings.slice(1).reduce((n:number,r:any)=>n+Math.abs(signedRingArea(r)),0);
   const geometry=planPolygonGeometry(rings[0],rings.slice(1));const positions=geometry.getAttribute('position');const index=geometry.index;let area=0,outside=0;
   const boundary=(p:any,r:any)=>r.some((a:any,i:number)=>pointSegmentDistance(p,a,r[(i+1)%r.length])<1e-5);
   for(let i=0;i<(index?.count??positions.count);i+=3){
    const ps=[0,1,2].map(j=>{const k=index?index.getX(i+j):i+j;return [positions.getX(k),positions.getZ(k)] as [number,number];});
    const triangleArea=Math.abs(signedRingArea(ps));area+=triangleArea;triangles++;
    if(triangleArea<1e-10)continue;
    const mid:[number,number]=[ps.reduce((n,p)=>n+p[0],0)/3,ps.reduce((n,p)=>n+p[1],0)/3];
    if((!pointInRing(mid,rings[0])&&!boundary(mid,rings[0]))||rings.slice(1).some((r:any)=>pointInRing(mid,r)&&!boundary(mid,r)))outside++;
   }
   const passed=Math.abs(expected-area)<=Math.max(1e-5,expected*1e-5)&&outside===0;if(!passed)errors++;
   records.push({surfaceId:s.id,ownerId:s.owner_id,expectedArea:expected,meshArea:area,outsideCentroids:outside,passed});expectedArea+=expected;meshArea+=area;geometry.dispose();
  }
 }
 return {passed:errors===0,semanticEntities:owners.size,surfaces:document.surfaces.length,triangles,expectedArea,meshArea,errors,records};
}
