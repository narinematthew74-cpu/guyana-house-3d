"use client";

import { useMemo } from "react";
import * as THREE from "three";
import { Line } from "@react-three/drei";
import type { HouseModel, Vec2 } from "@/lib/houseModel";
import type { SiteModel } from "@/lib/projectModel";
import { type HousePlacement, footprintInSite, lotClearances } from "@/lib/placement";
import { northInSite } from "@/lib/geo";
import { parcelBadge } from "@/lib/parcels";
import { RoomLabel } from "./HouseScene";

const FT = 0.3048;
const LINE_LIFT = 0.06; // m above the ground, clear of grass and paving

/** "15.24 m (50 ft)" — metres first, feet for Guyanese lot sizes. */
export function formatLength(m: number): string {
  const ft = m / FT;
  const ftText = Math.abs(ft - Math.round(ft)) < 0.05 ? `${Math.round(ft)}` : ft.toFixed(1);
  return `${m.toFixed(2)} m (${ftText} ft)`;
}

/**
 * Survey-style overlay on the ground: the lot boundary with its edge
 * lengths, the house footprint with its distance to each lot line, and a
 * north arrow. Everything is measured from the SiteModel — nothing is
 * inferred.
 */
export function SiteOverlay({
  site,
  house,
  placement,
  frontBearing,
  showLabels,
}: {
  site: SiteModel;
  house: HouseModel;
  placement: HousePlacement;
  frontBearing: number;
  showLabels: boolean;
}) {
  const y = site.groundLevel + LINE_LIFT;
  // Edge lengths of a boundary from GIS data are computed by this app, not official dimensions.
  const calculated = Boolean(site.parcel?.geometry);
  const lot = site.lot.polygon;

  const data = useMemo(() => {
    const centre: Vec2 = [avg(lot.map((p) => p[0])), avg(lot.map((p) => p[1]))];
    const edges = lot.map((a, i) => {
      const b = lot[(i + 1) % lot.length];
      const mid: Vec2 = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      // Put the length label just outside the lot.
      const out = normalize([mid[0] - centre[0], mid[1] - centre[1]]);
      return { length: Math.hypot(b[0] - a[0], b[1] - a[1]), label: [mid[0] + out[0] * 1.2, mid[1] + out[1] * 1.2] as Vec2 };
    });
    const footprint = footprintInSite(house, placement);
    const clearances = lotClearances(house, placement, lot);
    // Clearance labels halfway between the house and each lot line.
    const fpCentre: Vec2 = [avg(footprint.map((p) => p[0])), avg(footprint.map((p) => p[1]))];
    const clearanceLabels = clearances.map((c) => {
      const a = lot[c.edge];
      const b = lot[(c.edge + 1) % lot.length];
      const t = projectParam(fpCentre, a, b);
      const onEdge: Vec2 = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
      const dir = normalize([fpCentre[0] - onEdge[0], fpCentre[1] - onEdge[1]]);
      const d = Math.max(0, c.distance);
      return { ...c, position: [onEdge[0] + dir[0] * (d / 2), onEdge[1] + dir[1] * (d / 2)] as Vec2 };
    });
    // North arrow beside the front-left corner (seen from the street), outside the lot.
    const xs = lot.map((p) => p[0]);
    const zs = lot.map((p) => p[1]);
    const anchor: Vec2 = [Math.max(...xs) + 2.5, Math.min(...zs) + 2.5];
    return { edges, footprint, clearanceLabels, anchor, badgeAt: [centre[0], Math.min(...zs) + 1.5] as Vec2 };
  }, [lot, house, placement]);

  const north = northInSite(frontBearing);
  const arrowAngle = Math.atan2(-north[0], -north[1]); // rotation.y that turns −z to north

  return (
    <group name="site-overlay">
      <Line
        name="overlay:lot-boundary"
        points={[...lot, lot[0]].map(([x, z]) => [x, y, z] as [number, number, number])}
        color="#ffd23f"
        lineWidth={3}
        depthWrite={false}
      />
      <Line
        name="overlay:house-footprint"
        points={[...data.footprint, data.footprint[0]].map(([x, z]) => [x, y + 0.01, z] as [number, number, number])}
        color="#ffffff"
        lineWidth={1.5}
        dashed
        dashSize={0.4}
        gapSize={0.25}
        depthWrite={false}
      />
      {[...(site.lot.otherParts ?? []), ...(site.lot.holes ?? [])].map((ring, i) => (
        <Line
          key={`part-${i}`}
          name="overlay:parcel-part"
          points={[...ring, ring[0]].map(([x, z]) => [x, y, z] as [number, number, number])}
          color="#ffd23f"
          lineWidth={2}
          dashed
          dashSize={0.6}
          gapSize={0.4}
          depthWrite={false}
        />
      ))}
      <NorthArrow position={[data.anchor[0], y, data.anchor[1]]} rotationY={arrowAngle} />
      {showLabels && (
        <>
          {data.edges.map((e, i) => (
            <RoomLabel key={`edge-${i}`} text={calculated ? `${formatLength(e.length)} calc.` : formatLength(e.length)} position={[e.label[0], y + 0.3, e.label[1]]} height={0.45} background="rgba(120, 90, 0, 0.85)" />
          ))}
          {data.clearanceLabels.map((c) => (
            <RoomLabel
              key={`clear-${c.edge}`}
              text={`${c.label} ${c.distance >= 0 ? `${c.distance.toFixed(2)} m` : "over the line!"}`}
              position={[c.position[0], y + 0.3, c.position[1]]}
              height={0.38}
              background={c.distance >= 0 ? "rgba(20, 24, 28, 0.75)" : "rgba(180, 35, 24, 0.9)"}
            />
          ))}
          <RoomLabel text="N" position={[data.anchor[0] + north[0] * 2.1, y + 0.4, data.anchor[1] + north[1] * 2.1]} height={0.6} background="rgba(180, 35, 24, 0.9)" />
          {site.parcel && (
            <RoomLabel
              text={`${site.parcel.id} · ${parcelBadge(site.parcel.status)}`}
              position={[data.badgeAt[0], y + 0.6, data.badgeAt[1]]}
              height={0.5}
              background={site.parcel.status === "official" ? "rgba(21, 101, 52, 0.9)" : site.parcel.status === "drawn" ? "rgba(190, 24, 93, 0.92)" : "rgba(196, 92, 0, 0.92)"}
            />
          )}
        </>
      )}
    </group>
  );
}

function NorthArrow({ position, rotationY }: { position: [number, number, number]; rotationY: number }) {
  const shape = useMemo(() => {
    // Arrow pointing along −z in its own frame, drawn flat on the ground.
    const s = new THREE.Shape();
    s.moveTo(0, 1.6);
    s.lineTo(0.55, -0.6);
    s.lineTo(0, -0.2);
    s.lineTo(-0.55, -0.6);
    s.closePath();
    return new THREE.ShapeGeometry(s);
  }, []);
  return (
    <group name="overlay:north-arrow" position={position} rotation={[0, rotationY, 0]}>
      {/* Shape is in XY with +y forward; lay it flat so +y maps to −z. */}
      <mesh geometry={shape} rotation={[-Math.PI / 2, 0, 0]}>
        <meshBasicMaterial color="#b42318" toneMapped={false} side={THREE.DoubleSide} depthWrite={false} />
      </mesh>
    </group>
  );
}

function avg(v: number[]) {
  return v.reduce((s, x) => s + x, 0) / v.length;
}

function normalize([x, z]: Vec2): Vec2 {
  const l = Math.hypot(x, z) || 1;
  return [x / l, z / l];
}

/** Parameter (0..1) of the point on segment a→b closest to p. */
function projectParam(p: Vec2, a: Vec2, b: Vec2): number {
  const dx = b[0] - a[0];
  const dz = b[1] - a[1];
  const t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dz) / (dx * dx + dz * dz || 1);
  return Math.min(1, Math.max(0, t));
}
