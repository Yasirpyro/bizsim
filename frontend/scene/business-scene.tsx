"use client";

import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Component, type ReactNode, useLayoutEffect, useRef, useState } from "react";
import type { Group, OrthographicCamera } from "three";
import { eventRoom, type SceneEvent } from "./stream-events";

type Vector = [number, number, number];
type Room = "Business Floor" | "Ledger Room" | "Market Room" | "Mentor Office";

const walnut = "#966747";
const timber = "#c79562";
const paper = "#eee6d2";
const steel = "#536579";
const navy = "#486577";
const locations: Record<Room, Vector> = {
  "Business Floor": [2.55, 0, 1.9],
  "Ledger Room": [-2.55, 0, 1.9],
  "Market Room": [2.55, 0, -1.9],
  "Mentor Office": [-2.55, 0, -1.9],
};

function Block({ at, size, color, rotation = 0, glow }: {
  at: Vector; size: Vector; color: string; rotation?: number; glow?: string;
}) {
  return <mesh position={at} rotation={[0, 0, rotation]} castShadow receiveShadow>
    <boxGeometry args={size} />
    <meshStandardMaterial color={color} roughness={0.86} emissive={glow} emissiveIntensity={0.4} />
  </mesh>;
}

function Round({ at, radius, height, color, top = radius }: {
  at: Vector; radius: number; height: number; color: string; top?: number;
}) {
  return <mesh position={at} castShadow receiveShadow>
    <cylinderGeometry args={[top, radius, height, 12]} />
    <meshStandardMaterial color={color} roughness={0.85} />
  </mesh>;
}

function Plant({ at }: { at: Vector }) {
  return <group position={at}>
    <Round at={[0, 0.18, 0]} radius={0.16} top={0.23} height={0.34} color="#b06e50" />
    <Round at={[0, 0.53, 0]} radius={0.025} height={0.54} color="#524c2e" />
    {[[-0.12, 0.57, 0.08], [0.11, 0.71, -0.04], [-0.02, 0.87, 0.04]].map(([x, y, z]) =>
      <mesh key={y} position={[x, y, z]} rotation={[0, x, x * 6]} scale={[0.17, 0.33, 0.12]} castShadow>
        <sphereGeometry args={[1, 10, 8]} /><meshStandardMaterial color="#a27054" />
      </mesh>)}
  </group>;
}

function Desk({ at, width, color = timber }: { at: Vector; width: number; color?: string }) {
  return <group position={at}>
    <Block at={[0, 0.8, 0]} size={[width, 0.12, 0.91]} color={color} />
    {[-1, 1].flatMap((x) => [-1, 1].map((z) =>
      <Block key={`${x},${z}`} at={[x * (width / 2 - 0.12), 0.39, z * 0.35]} size={[0.12, 0.78, 0.12]} color={walnut} />))}
    <Block at={[0, 0.54, -0.31]} size={[width - 0.13, 0.13, 0.1]} color={walnut} />
  </group>;
}

function Parcel({ at, color = "#b77c46", size = 0.39 }: { at: Vector; color?: string; size?: number }) {
  return <group position={at}>
    <Block at={[0, size / 2, 0]} size={[size * 1.12, size, size]} color={color} />
    <Block at={[0, size + 0.005, 0]} size={[size * 0.22, 0.012, size + 0.01]} color="#e8c193" />
    <Block at={[size * 0.23, size * 0.6, size / 2 + 0.008]} size={[size * 0.27, size * 0.18, 0.012]} color="#f0e1bb" />
  </group>;
}

function Person({ at, shirt, skin, writing = false }: { at: Vector; shirt: string; skin: string; writing?: boolean }) {
  const arm = useRef<Group>(null);
  useFrame(({ clock }) => {
    if (arm.current) arm.current.rotation.x = Math.sin(clock.elapsedTime * (writing ? 7 : 2.4) + at[0] * 3) * (writing ? 0.5 : 0.24);
  });
  return <group position={at}>
    <Block at={[-0.102, 0.22, 0]} size={[0.17, 0.44, 0.18]} color="#29363b" />
    <Block at={[0.102, 0.22, 0]} size={[0.17, 0.44, 0.18]} color="#29363b" />
    <Block at={[0, 0.64, 0]} size={[0.38, 0.44, 0.24]} color={shirt} />
    <Block at={[-0.22, 0.61, 0]} size={[0.13, 0.36, 0.13]} color={shirt} rotation={-0.11} />
    <group ref={arm} position={[0.22, 0.78, 0]}>
      <Block at={[0, -0.17, 0]} size={[0.13, 0.36, 0.13]} color={shirt} rotation={0.11} />
    </group>
    <mesh position={[0, 1.01, 0]} castShadow><sphereGeometry args={[0.16, 12, 10]} /><meshStandardMaterial color={skin} /></mesh>
    <mesh position={[0, 1.085, -0.024]} scale={[1, 0.71, 0.93]} castShadow><sphereGeometry args={[0.167, 12, 10]} /><meshStandardMaterial color="#33271f" /></mesh>
  </group>;
}

function Dispatch({ units, day }: { units: number; day: number }) {
  const parcel = useRef<Group>(null);
  const previous = useRef({ day, units });
  const elapsed = useRef(2);
  useFrame((_, delta) => {
    const model = parcel.current;
    if (!model) return;
    if (day > previous.current.day && units < previous.current.units) elapsed.current = 0;
    previous.current = { day, units };
    elapsed.current += delta;
    const fraction = Math.min(elapsed.current / 1.15, 1);
    model.visible = fraction < 1;
    model.position.set(-0.24 + fraction * 1.9, 0.87 - fraction * 0.74, 0.65 + fraction * 0.46);
  });
  return <group ref={parcel} visible={false}><Parcel at={[0, 0, 0]} size={0.25} /></group>;
}

function Studio({ units, day, service }: { units: number; day: number; service: boolean }) {
  const visibleStock = Math.min(13, Math.ceil(units / 9));
  if (service) return <group position={locations["Business Floor"]}>
    <Block at={[0, 0.012, 0]} size={[4.55, 0.025, 3.32]} color="#bd905f" />
    {[-1, 1].map((side) => <group key={side} position={[side * 1.05, 0, 0.05]}>
      <Desk at={[0, 0, 0.17]} width={1.65} />
      <Block at={[0, 1.13, -0.02]} size={[0.7, 0.44, 0.05]} color="#27394b" />
      <Block at={[0, 1.13, 0.014]} size={[0.62, 0.35, 0.015]} color="#aec3d1" />
      <Block at={[0, 0.88, 0.27]} size={[0.48, 0.03, 0.21]} color="#ece1ca" />
      <Person at={[0.44, 0, -0.7]} shirt="#8aa7b9" skin="#a37555" />
    </group>)}
    <Plant at={[1.75, 0, 1.05]} />
  </group>;
  return <group position={locations["Business Floor"]}>
    <Block at={[0, 0.012, 0]} size={[4.55, 0.025, 3.32]} color="#bd905f" />
    {[-1.7, 1.7].map((x) => [-1.24, -0.67].map((z) =>
      <Block key={`${x}${z}`} at={[x, 0.92, z]} size={[0.08, 1.84, 0.08]} color="#3b4b5b" />))}
    {[0.21, 0.73, 1.23, 1.8].map((y) =>
      <Block key={y} at={[0, y, -0.95]} size={[3.56, 0.09, 0.66]} color={steel} />)}
    {Array.from({ length: visibleStock }, (_, index) => {
      const shelf = Math.floor(index / 5);
      return <Parcel key={index} at={[-1.32 + (index % 5) * 0.65, 0.26 + shelf * 0.51, -0.95]} size={0.31 + (index % 3) * 0.052} color={index % 2 === 0 ? "#c29461" : "#d2a576"} />;
    })}
    <Desk at={[0.14, 0, 0.62]} width={2.07} />
    <Parcel at={[-0.36, 0.87, 0.65]} size={0.33} />
    <Block at={[0.5, 0.88, 0.54]} size={[0.59, 0.04, 0.35]} color="#e7d7ae" />
    <Round at={[0.75, 0.95, 0.81]} radius={0.087} height={0.18} color="#eedf96" />
    <Parcel at={[1.61, 0, 1.12]} size={0.53} />
    <Parcel at={[1.73, 0.54, 1.11]} size={0.36} />
    <Person at={[-1.27, 0, 0.44]} shirt="#dbb28c" skin="#9e6a49" />
    <Dispatch units={units} day={day} />
  </group>;
}

function LedgerRoom({ event }: { event?: SceneEvent }) {
  const writing = event?.type === "engine_applied" || event?.type === "decision_applied";
  return <group position={locations["Ledger Room"]}>
    <Block at={[0, 0.014, 0]} size={[4.55, 0.026, 3.32]} color="#8b9bb0" />
    <Desk at={[-0.15, 0, -0.08]} width={2.16} />
    <Block at={[-0.4, 0.88, 0.02]} size={[0.58, 0.05, 0.39]} color="#944f39" />
    <Block at={[-0.4, 0.91, 0.04]} size={[0.52, 0.012, 0.35]} color={paper} />
    {[0, 1, 2].map((i) => <Block key={i} at={[-0.28, 0.919, -0.03 + i * 0.075]} size={[0.16, 0.008, 0.014]} color="#ac9782" />)}
    <Block at={[0.49, 1.04, -0.26]} size={[0.66, 0.34, 0.41]} color="#45566c" />
    <Block at={[0.49, 1.08, -0.049]} size={[0.49, 0.14, 0.016]} color="#e8bc87" />
    <Person at={[0.63, 0, -0.79]} shirt="#887ba5" skin="#b98762" writing={writing} />
    <Block at={[-1.5, 0.45, -0.9]} size={[0.82, 0.9, 0.52]} color={walnut} />
    {[0.31, 0.58, 0.84].map((y) => <Block key={y} at={[-1.5, y, -0.63]} size={[0.66, 0.043, 0.024]} color="#d9b98a" />)}
    <Plant at={[-1.82, 0, 1.06]} />
  </group>;
}

function MarketRoom({ event }: { event?: SceneEvent }) {
  const visitor = useRef<Group>(null);
  const elapsed = useRef(0);
  const last = useRef(0);
  useFrame((_, delta) => {
    if (!visitor.current) return;
    if (event?.id !== last.current) {
      last.current = event?.id ?? 0;
      elapsed.current = 0;
    }
    elapsed.current += delta;
    const progress = event?.type === "decision_required" ? Math.min(elapsed.current / 0.8, 1) : 0;
    visitor.current.position.z = progress * (locations["Business Floor"][2] - locations["Market Room"][2]);
  });
  return <group position={locations["Market Room"]}>
    <Block at={[0, 0.014, 0]} size={[4.55, 0.026, 3.32]} color="#8299b6" />
    <Block at={[0.1, 1.76, -1.47]} size={[2.86, 1.37, 0.095]} color={navy} />
    <Block at={[0.1, 1.76, -1.41]} size={[2.65, 1.19, 0.025]} color="#e1d6c8" />
    {[-0.82, -0.25, 0.22, 0.68, 1.05].map((x, i) =>
      <Block key={x} at={[x, 1.5 + (i % 3) * 0.26, -1.38]} size={[0.25, 0.23, 0.021]} color={["#8e91b0", "#d0a46e", "#88a1c3"][i % 3]} rotation={(i - 2) * 0.09} />)}
    <Desk at={[0.08, 0, 0.04]} width={1.86} color="#bdab91" />
    <Block at={[-0.45, 0.91, 0.08]} size={[0.27, 0.1, 0.46]} color="#3b4d63" />
    <Block at={[0.28, 0.91, -0.02]} size={[0.47, 0.09, 0.33]} color="#ded8b9" />
    <group ref={visitor}>
      <Person at={[0.52, 0, -0.77]} shirt="#7e9fbe" skin="#a27051" />
      {event?.type === "decision_required" && <Block at={[0.75, 0.82, -0.5]} size={[0.23, 0.3, 0.03]} color={paper} />}
    </group>
    <Plant at={[1.68, 0, -0.94]} />
  </group>;
}

function MentorOffice({ event }: { event?: SceneEvent }) {
  const progress = event?.type === "report_progress" ? event.percent / 100 : 0;
  return <group position={locations["Mentor Office"]}>
    <Block at={[0, 0.014, 0]} size={[4.55, 0.026, 3.32]} color="#a399af" />
    <Block at={[0.5, 1.69, -1.51]} size={[2.17, 1.18, 0.11]} color="#635a70" />
    <Block at={[0.5, 1.69, -1.44]} size={[2.02, 1.02, 0.04]} color="#e0d9cf" />
    {progress > 0 && [0, 1, 2].map((row) => <Block key={row}
      at={[-0.3 + progress * 0.65, 1.92 - row * 0.24, -1.40]}
      size={[Math.max(0.02, progress * 1.3), 0.055, 0.02]} color="#776f88" />)}
    <Block at={[1.14, 1.93, -1.40]} size={[0.32, 0.29, 0.025]} color="#bd9972" rotation={0.11} />
    <Block at={[1.13, 1.52, -1.40]} size={[0.29, 0.3, 0.025]} color="#ad9eaf" rotation={-0.10} />
    <Block at={[-1.53, 0.83, -1.12]} size={[0.79, 1.65, 0.49]} color={walnut} />
    {[0.46, 0.96, 1.47].map((y) => <Block key={y} at={[-1.53, y, -0.85]} size={[0.69, 0.07, 0.07]} color={timber} />)}
    {["#a78077", "#936e56", "#7f8eab", "#d1b891"].map((color, index) =>
      <Block key={color} at={[-1.76 + index * 0.15, 1.15, -0.84]} size={[0.12, 0.34, 0.11]} color={color} />)}
    <Desk at={[0.14, 0, 0.35]} width={1.81} />
    <Round at={[0.62, 0.94, 0.36]} radius={0.08} top={0.12} height={0.14} color="#e5d5bc" />
    <Block at={[-0.29, 0.887, 0.26]} size={[0.53, 0.045, 0.38]} color="#766683" />
    <Person at={[0.08, 0, -0.65]} shirt="#ad92a9" skin="#ad7858" />
  </group>;
}

function EventPacket({ event }: { event?: SceneEvent }) {
  const object = useRef<Group>(null);
  const last = useRef<number>(0);
  const elapsed = useRef(1);
  useFrame((_, delta) => {
    if (!object.current) return;
    if (!event) {
      object.current.visible = false;
      return;
    }
    if (last.current !== event.id) {
      last.current = event.id;
      elapsed.current = 0;
    }
    elapsed.current += delta;
    const progress = Math.min(elapsed.current / 0.9, 1);
    const destination = locations[eventRoom(event)];
    object.current.visible = progress < 1;
    object.current.position.set(destination[0] * progress, 1.45 + Math.sin(Math.PI * progress) * 0.3, destination[2] * progress);
    object.current.rotation.y += delta * 4;
  });
  return <group ref={object} visible={false}>
    <Block at={[0, 0, 0]} size={[0.25, 0.25, 0.25]} color="#efc496" glow="#efac6e" />
  </group>;
}

function Cutaway({ units, day, service, event, onRoom }: {
  units: number; day: number; service: boolean; event?: SceneEvent; onRoom: (room: Room) => void;
}) {
  return <group>
    <Block at={[0, -0.51, 0]} size={[10.95, 0.22, 8.64]} color="#29394c" />
    <Block at={[0, -0.26, 0]} size={[10.45, 0.34, 8.14]} color="#c29c75" />
    <Block at={[0, -0.07, 0]} size={[10.52, 0.13, 8.16]} color="#debf8c" />
    <Block at={[0, 1.22, -4.05]} size={[10.48, 2.44, 0.22]} color="#ded3b5" />
    <Block at={[-5.16, 1.22, -0.8]} size={[0.22, 2.44, 6.52]} color="#d8c1a0" />
    <Block at={[0, 0.19, 0]} size={[10.3, 0.38, 0.11]} color="#e3cda8" />
    <Block at={[0, 0.19, 0]} size={[0.13, 0.38, 8.12]} color="#e3cda8" />
    <Block at={[0, 0.16, 4.01]} size={[10.38, 0.32, 0.14]} color="#d6b68f" />
    <Block at={[5.16, 0.16, 0]} size={[0.14, 0.32, 8.08]} color="#d6b68f" />
    <Block at={[0, 2.45, -4.05]} size={[10.51, 0.085, 0.32]} color="#b49576" />
    <Block at={[-5.16, 2.45, -0.8]} size={[0.31, 0.085, 6.58]} color="#b49576" />
    {[-3.56, -2.22, 2.87].map((x) => <group key={x}>
      <Block at={[x, 1.67, -3.92]} size={[0.97, 0.98, 0.075]} color="#806e53" />
      <Block at={[x, 1.67, -3.87]} size={[0.81, 0.81, 0.032]} color="#edd6a5" glow="#f5ca79" />
      <Block at={[x, 1.67, -3.84]} size={[0.046, 0.84, 0.025]} color="#ad916b" />
      <Block at={[x, 1.67, -3.84]} size={[0.83, 0.043, 0.025]} color="#ad916b" />
    </group>)}
    <group onClick={(click) => { click.stopPropagation(); onRoom("Mentor Office"); }}><MentorOffice event={event} /></group>
    <group onClick={(click) => { click.stopPropagation(); onRoom("Market Room"); }}><MarketRoom event={event} /></group>
    <group onClick={(click) => { click.stopPropagation(); onRoom("Ledger Room"); }}><LedgerRoom event={event} /></group>
    <group onClick={(event) => { event.stopPropagation(); onRoom("Business Floor"); }}><Studio units={units} day={day} service={service} /></group>
    <EventPacket event={event} />
  </group>;
}

const route: Vector[] = [[0, 0, 0], locations["Ledger Room"], locations["Market Room"], locations["Mentor Office"], locations["Business Floor"], [0, 0, 0]];

function View({ room, tour }: { room?: Room; tour: boolean }) {
  const { size, set, invalidate } = useThree();
  const camera = useRef<OrthographicCamera>(null);
  const phase = useRef(0);
  const target = room ? locations[room] : [0, 0, 0];
  const [x, , z] = target;
  const zoom = Math.min(size.width / 13.9, size.height / 11.35) * (room ? 1.6 : 1);
  const halfWidth = size.width / 2;
  const halfHeight = size.height / 2;
  useLayoutEffect(() => {
    const view = camera.current;
    if (!view) return;
    view.lookAt(x, 0.62, z);
    view.updateProjectionMatrix();
    set({ camera: view });
    phase.current = 0;
    invalidate();
  }, [zoom, halfWidth, halfHeight, x, z, tour, set, invalidate]);
  useFrame((_, delta) => {
    const view = camera.current;
    if (!view || !tour || room) return;
    phase.current = (phase.current + Math.min(delta, 0.08)) % 40;
    const segment = phase.current / 8;
    const index = Math.floor(segment);
    const raw = segment - index;
    const t = raw * raw * (3 - 2 * raw);
    const left = route[index];
    const right = route[index + 1];
    const focusX = left[0] + (right[0] - left[0]) * t;
    const focusZ = left[2] + (right[2] - left[2]) * t;
    const scale = 1 + Math.min(1, Math.hypot(focusX, focusZ) / 3) * 0.34;
    view.position.set(focusX + 11, 12.4, focusZ + 13.3);
    view.lookAt(focusX, 0.62, focusZ);
    view.zoom = zoom * scale;
    view.updateProjectionMatrix();
  });
  return <orthographicCamera ref={camera} args={[-halfWidth, halfWidth, halfHeight, -halfHeight, 0.1, 100]}
    position={[x + 11, 12.4, z + 13.3]} zoom={zoom} />;
}

class SceneBoundary extends Component<{ children: ReactNode; fallback: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}

export default function BusinessScene({ units, room, day, tour, service, event, onRoom, fallback }: {
  units: number; room?: Room; day: number; tour: boolean; service: boolean;
  event?: SceneEvent; onRoom: (room: Room) => void; fallback: ReactNode;
}) {
  const [reduced] = useState(() => window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  return <SceneBoundary fallback={fallback}>
    <Canvas shadows="percentage" orthographic frameloop={reduced ? "demand" : "always"} dpr={[1, 1.4]} fallback={fallback} aria-hidden="true">
      <View room={room} tour={tour && !reduced} />
      <hemisphereLight color="#fff3db" groundColor="#6b798f" intensity={2.2} />
      <directionalLight position={[-3, 8, 5]} color="#ffe4bc" intensity={2.8} castShadow
        shadow-mapSize={[1024, 1024]} shadow-camera-left={-8} shadow-camera-right={8}
        shadow-camera-top={8} shadow-camera-bottom={-8} shadow-normalBias={0.026} />
      <directionalLight position={[6, 4, -4]} color="#9eb6e1" intensity={0.8} />
      <Cutaway units={units} day={day} service={service} event={event} onRoom={onRoom} />
    </Canvas>
  </SceneBoundary>;
}
