"use client";
import {Canvas} from '@react-three/fiber';
import {OrbitControls} from '@react-three/drei';
import type {HouseModel} from '@/lib/houseModel';
import {DEFAULT_SELECTION, type MaterialSelection} from '@/lib/materials';
import {HouseScene} from './HouseScene';

/** The same scene/mesh builders as the main editor, with a roof-off review camera. */
export function AiCorrectionPreview({house,materials=DEFAULT_SELECTION}:{house:HouseModel;materials?:MaterialSelection}){
  const walls=[...house.walls,...(house.upperFloors??[]).flatMap(f=>f.walls)];
  const xs=walls.flatMap(w=>[w.start[0],w.end[0]]),zs=walls.flatMap(w=>[w.start[1],w.end[1]]);
  const x=(Math.min(...xs)+Math.max(...xs))/2,z=(Math.min(...zs)+Math.max(...zs))/2,size=Math.max(5,Math.max(...xs)-Math.min(...xs),Math.max(...zs)-Math.min(...zs));
  const top=Math.max(house.defaults.wallHeight,...(house.upperFloors??[]).map(f=>f.elevation+(f.wallHeight??house.defaults.wallHeight)));
  return <div style={{height:330,background:'#cddae2'}} data-testid="correction-3d-preview">
    <Canvas camera={{position:[x+size,top+size*.7,z+size],fov:48,near:.1,far:500}}>
      <ambientLight intensity={1.2}/><directionalLight position={[x+10,25,z+5]} intensity={2}/>
      <HouseScene model={house} materials={materials} showRoof={false} showLabels={false}/>
      <OrbitControls target={[x,top*.35,z]} makeDefault/>
    </Canvas>
  </div>;
}
