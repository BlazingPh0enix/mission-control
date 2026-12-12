import { useEffect, useMemo, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Canvas } from "@react-three/fiber";
import { Grid, Html, OrbitControls } from "@react-three/drei";
import * as THREE from "three";
import { api } from "../lib/api";
import { useBuildStore } from "../lib/store";
import { useIsDark } from "../lib/theme";

type PartGeo = {
  name: string; title: string; role: string; diameter_m: number; length_m: number;
  qty: number; fuel_l: number;
};
type StageGeo = { label: string; stack: PartGeo[]; radial: PartGeo[] };
type Geometry = { name: string; mission: string; stages: StageGeo[] };

const ROLE_COLOR: Record<string, string> = {
  tank: "#10b981", engine: "#f97316", command: "#6366f1", decoupler: "#a855f7",
  parachute: "#eab308", power: "#38bdf8", science: "#38bdf8", other: "#94a3b8",
};

/** One part drawn as a parametric primitive (cylinder/cone) at a fixed position. */
function Part({ part, position, onHover, selected }: {
  part: PartGeo; position: [number, number, number];
  onHover: (p: PartGeo | null) => void; selected: boolean;
}) {
  const color = ROLE_COLOR[part.role] ?? ROLE_COLOR.other;
  const radius = part.diameter_m / 2;
  return (
    <group
      position={position}
      onPointerOver={(e) => { e.stopPropagation(); onHover(part); }}
      onPointerOut={() => onHover(null)}
    >
      {part.role === "engine" ? (
        <mesh>
          <cylinderGeometry args={[radius * 0.55, radius, part.length_m, 24]} />
          <meshStandardMaterial color={color} emissive={color}
                                emissiveIntensity={selected ? 0.6 : 0.15} />
        </mesh>
      ) : part.role === "command" ? (
        <mesh>
          <coneGeometry args={[radius, part.length_m, 24]} />
          <meshStandardMaterial color={color} emissive={color}
                                emissiveIntensity={selected ? 0.6 : 0.15} />
        </mesh>
      ) : (
        <mesh>
          <cylinderGeometry args={[radius, radius, part.length_m, 24]} />
          <meshStandardMaterial color={color} transparent opacity={0.85}
                                emissive={color}
                                emissiveIntensity={selected ? 0.6 : 0.1} />
        </mesh>
      )}
    </group>
  );
}

/** The 3D viewer: stacks the build bottom-up with an exploded-view slider. */
export default function ShipViewer() {
  const { build, report } = useBuildStore();
  const dark = useIsDark();
  const [geometry, setGeometry] = useState<Geometry | null>(null);
  const [explode, setExplode] = useState(0.4);
  const [hovered, setHovered] = useState<PartGeo | null>(null);

  const renderMutation = useMutation({
    mutationFn: (buildJson: Record<string, unknown>) =>
      api.post<typeof geometry & { stages: StageGeo[] }>("/api/render/",
        { build: buildJson }),
    onSuccess: (geo) => setGeometry(geo),
  });

  useEffect(() => {
    if (build) renderMutation.mutate(build);
    else setGeometry(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [build]);

  // Visual layout: the payload is the topmost stage and the stack grows DOWN
  // (geometry.stages is already ordered payload-first, bottom stage last).
  const layout = useMemo(() => {
    if (!geometry) return null;
    const G = 0.35 * explode; // gap between stages
    const items: { part: PartGeo; position: [number, number, number] }[] = [];
    let y = 0;
    let first = true;
    for (const stage of geometry.stages) {
      if (!first) y -= G;
      first = false;
      const coreDia = Math.max(...stage.stack.map((p) => p.diameter_m), 0.6);
      for (const part of stage.stack) {
        y -= part.length_m;
        const count = Math.min(part.qty, 4); // draw up to 4 copies of each part
        const spread = part.diameter_m;
        for (let i = 0; i < count; i++) {
          const dx = count === 1 ? 0
            : (i - (count - 1) / 2) * Math.min(spread, coreDia * 0.9);
          items.push({ part, position: [dx, y + part.length_m / 2, 0] });
        }
      }
      y -= 0.06; // decoupler gap
      for (const part of stage.radial) {
        const angle = Math.PI / 4;
        const offset = coreDia / 2 + part.diameter_m / 2 + 0.05;
        const cy = y + part.length_m * 0.6;
        for (let i = 0; i < Math.min(part.qty, 4); i++) {
          const theta = angle + (i * 2 * Math.PI) / 4;
          items.push({ part, position: [
            Math.cos(theta) * offset, cy, Math.sin(theta) * offset] });
        }
      }
    }
    return { items, height: -y, top: y };
  }, [geometry, explode]);

  if (!geometry) {
    return (
      <p className="p-3 text-xs text-zinc-400">
        No build yet — send a design in the chat and it will render here in 3D.
      </p>
    );
  }

  const cameraY = (layout?.height ?? 4) / 2;
  const centerY = -(cameraY); // the rocket grows downward from y=0

  return (
    <div className="relative h-[420px] overflow-hidden rounded-xl border
                    border-zinc-200 dark:border-zinc-800">
      <Canvas camera={{ position: [4.5, centerY + cameraY * 0.8, 4.5], fov: 45 }}>
        {/* re-skins with the theme: the canvas is part of the page, not a slab */}
        <color attach="background" args={[dark ? "#0f1115" : "#f4f4f5"]} />
        <ambientLight intensity={dark ? 0.5 : 0.75} />
        <directionalLight position={[4, 6, 3]} intensity={dark ? 1.2 : 1.0} />
        <Grid infiniteGrid cellSize={0.5} sectionSize={2.5} fadeDistance={22}
              cellColor={dark ? "#27272a" : "#e4e4e7"}
              sectionColor={dark ? "#3f3f46" : "#d4d4d8"}
              position={[0, -cameraY - 0.02, 0]} />
        {layout && (
          <group position={[-0, 0, 0]}>
            {layout.items.map((item, i) => (
              <Part key={i} part={item.part} position={item.position}
                    onHover={setHovered}
                    selected={hovered === item.part} />
            ))}
          </group>
        )}
        <OrbitControls target={[0, centerY, 0]} />
      </Canvas>
      <div className="pointer-events-none absolute left-3 top-3 text-xs">
        <p className={"font-semibold " + (dark ? "text-white" : "text-zinc-800")}>
          {geometry.name}
        </p>
        <p className={dark ? "text-zinc-400" : "text-zinc-500"}>{geometry.mission}</p>
      </div>
      <div className="pointer-events-none absolute left-3 bottom-16 flex flex-wrap gap-2
                      text-[10px]">
        {Object.entries(ROLE_COLOR).filter(([role]) => role !== "other").map(([role, color]) => (
          <span key={role} className="flex items-center gap-1 rounded bg-black/40 px-1.5 py-0.5
                                     text-zinc-100">
            <span className="h-2 w-2 rounded-full" style={{ background: color }} />
            {role}
          </span>
        ))}
      </div>
      <label className="absolute bottom-3 right-3 flex items-center gap-2 rounded-lg
                        bg-black/60 px-2 py-1 text-xs text-white">
        Explode
        <input type="range" min={0} max={3} step={0.1} value={explode}
               onChange={(e) => setExplode(Number(e.target.value))} />
      </label>
      {hovered && (
        <div className="absolute left-3 bottom-3 rounded-lg bg-black/70 px-3 py-2
                        text-xs text-white">
          <p className="font-semibold">{hovered.title}</p>
          <p className="text-zinc-400">
            {hovered.name} · {hovered.diameter_m} m ⌀ · {hovered.length_m} m
            {hovered.qty > 1 ? ` · ×${hovered.qty}` : ""}
          </p>
        </div>
      )}
    </div>
  );
}
