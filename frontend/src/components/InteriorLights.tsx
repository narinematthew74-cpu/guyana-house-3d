"use client";

import { useMemo } from "react";
import type { HouseModel } from "@/lib/houseModel";
import type { LightingPreset } from "@/lib/lighting";
import { doorLights, roomLights } from "@/lib/interiorLights";

/**
 * Lamps inside and at the doors of the house (night), in the house plan
 * frame (render inside the placed house group):
 *  - one ceiling light per room (largest rooms first, capped), which also
 *    spills out through the windows onto the yard;
 *  - a small wall lamp beside exterior doors (capped).
 * No shadows (cheap). Renders nothing when the preset has no lamps (day).
 * Nothing here is saved to the project.
 */
export function InteriorLights({ model, interior }: { model: HouseModel; interior: LightingPreset["interior"] }) {
  const rooms = useMemo(() => roomLights(model), [model]);
  const doors = useMemo(() => doorLights(model), [model]);
  if (interior.roomIntensity <= 0 && interior.doorIntensity <= 0) return null;
  return (
    <group name="night-lights">
      {interior.roomIntensity > 0 && rooms.map((r) => (
        <pointLight
          key={r.id}
          position={[r.at[0], r.y, r.at[1]]}
          color={interior.color}
          intensity={interior.roomIntensity * r.scale}
          distance={r.reach}
          decay={2}
        />
      ))}
      {interior.doorIntensity > 0 && doors.map((d) => (
        <group key={d.id} position={[d.at[0], d.y, d.at[1]]}>
          <pointLight color={interior.color} intensity={interior.doorIntensity} distance={7} decay={2} position={[d.out[0] * 0.15, 0, d.out[1] * 0.15]} />
          <mesh rotation={[0, d.yaw, 0]} castShadow={false}>
            <boxGeometry args={[0.14, 0.22, 0.09]} />
            <meshStandardMaterial color="#2a2622" emissive={interior.color} emissiveIntensity={2.2} roughness={0.6} />
          </mesh>
        </group>
      ))}
    </group>
  );
}
