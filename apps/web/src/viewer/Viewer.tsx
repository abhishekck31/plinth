import { Html, MapControls, OrbitControls, OrthographicCamera, PerspectiveCamera, useGLTF } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Aperture, Box, Camera, Download, Footprints, Layers, Maximize2, Minimize2, Square, X } from "lucide-react";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";
import { Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  ACESFilmicToneMapping,
  AgXToneMapping,
  Color,
  DirectionalLight,
  MathUtils,
  PMREMGenerator,
  Vector3,
  type OrthographicCamera as OrthoCam,
  type PerspectiveCamera as PerspCam,
} from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import type { EffectComposer as Composer } from "postprocessing";
import type { OrbitControls as OrbitImpl } from "three-stdlib";
import type { Manifest, ManifestLighting, ManifestRoom } from "../api/types";
import { applyLightmaps, applyVisibility, sunDirection, indexModel, sortedLevels, type ModelIndex } from "./model";
import { Effects } from "./Effects";
import { PhotoMode, type PhotoProgress } from "./PhotoMode";
import { SectionStack } from "./SectionStack";
import { EYE, stepWalker } from "./walk";

export type ViewMode = "orbit" | "top" | "walk";

interface Props {
  modelUrl: string;
  manifest: Manifest;
  /** extra controls for the toolbar's right end */
  actions?: ReactNode;
  initialMode?: ViewMode;
  className?: string;
}

/* ---------- scene pieces ---------- */

function Lighting({
  index,
  lighting,
  sky,
  effects,
}: {
  index: ModelIndex | null;
  lighting?: ManifestLighting;
  /** show the photographed sky behind the model (not in the flat top view) */
  sky: boolean;
  /** the screen effects tone-map the background too, so it is dimmed to match */
  effects: boolean;
}) {
  const { gl, scene, invalidate } = useThree();
  const sun = useRef<DirectionalLight>(null);
  // Baked models carry their own light; live lights would light them twice.
  const baked = !!index && index.baked > 0;
  useEffect(() => {
    const pmrem = new PMREMGenerator(gl);
    const env = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    scene.environment = env;
    // With baked light the environment only feeds reflections on glossy floors and glass.
    scene.environmentIntensity = baked ? 0.18 : 0.75;
    const exposure = baked ? (lighting?.exposure ?? 0.5) : 1;
    const panorama = sky ? index?.sky : null;
    if (panorama) {
      // An sRGB background is shown as stored unless the effects tone-map it with the
      // model; then undo the exposure so the view outside keeps its brightness.
      scene.background = panorama.texture;
      scene.backgroundRotation.set(0, MathUtils.degToRad(panorama.rotation), 0);
      scene.backgroundIntensity = effects ? 1 / exposure : 1;
    } else {
      scene.background = new Color(baked ? "#e3e9ee" : "#dfe5e8");
      scene.backgroundIntensity = 1;
    }
    gl.toneMappingExposure = exposure;
    invalidate();
    return () => {
      env.dispose();
      pmrem.dispose();
    };
  }, [gl, scene, baked, lighting?.exposure, invalidate, sky, effects, index]);
  useEffect(() => {
    const s = sun.current;
    if (!s || !index) return;
    const c = index.box.getCenter(new Vector3());
    const size = index.box.getSize(new Vector3()).length();
    // Live light comes from the same side as the baked sun would, so both modes agree.
    const dir = sunDirection(lighting?.sun ?? { azimuth: 235, elevation: 40 });
    s.position.copy(c).addScaledVector(dir, size);
    s.target.position.copy(c);
    s.target.updateMatrixWorld();
    const cam = s.shadow.camera;
    cam.left = cam.bottom = -size * 0.6;
    cam.right = cam.top = size * 0.6;
    cam.near = 0.5;
    cam.far = size * 2.5;
    cam.updateProjectionMatrix();
  }, [index, lighting?.sun]);
  if (baked) return null;
  return (
    <>
      <hemisphereLight args={["#f4f7f9", "#8a8f86", 0.35]} />
      <directionalLight
        ref={sun}
        castShadow
        intensity={1.9}
        color="#fff6e8"
        shadow-mapSize={[2048, 2048]}
        shadow-bias={-0.0004}
        shadow-normalBias={0.03}
      />
    </>
  );
}

/** three's own meshopt decoder: the builder writes meshopt's newer vertex format, which the
 * older decoder bundled with drei can't read. No Draco decoder is set, so nothing is fetched. */
function withMeshopt(loader: { setMeshoptDecoder: (d: unknown) => unknown }) {
  loader.setMeshoptDecoder(MeshoptDecoder);
}

function Model({ url, onIndex }: { url: string; onIndex: (i: ModelIndex) => void }) {
  const gltf = useGLTF(url, false, false, withMeshopt);
  const [index, setIndex] = useState<ModelIndex | null>(null);
  useEffect(() => {
    let live = true;
    const load = (i: number) => gltf.parser.getDependency("texture", i);
    applyLightmaps(gltf.scene, load)
      .catch(() => 0) // a model without usable lightmaps still shows, with live light
      .then(() => live && setIndex(indexModel(gltf.scene)));
    return () => {
      live = false;
    };
  }, [gltf]);
  useEffect(() => {
    if (index) onIndex(index);
  }, [index, onIndex]);
  return index ? <primitive object={gltf.scene} /> : null;
}

function Visibility({
  index,
  manifest,
  level,
  ceilings,
}: {
  index: ModelIndex | null;
  manifest: Manifest;
  level: string;
  ceilings: boolean;
}) {
  const invalidate = useThree((s) => s.invalidate);
  useEffect(() => {
    if (!index) return;
    applyVisibility(index, manifest, level, ceilings);
    invalidate();
  }, [index, manifest, level, ceilings, invalidate]);
  return null;
}

/** Orbit around the current floor; re-aims when the floor or focus changes. */
function OrbitRig({
  index,
  target,
  focus,
}: {
  index: ModelIndex;
  target: Vector3;
  focus: { at: Vector3; key: number } | null;
}) {
  const ctl = useRef<OrbitImpl>(null);
  const cam = useRef<PerspCam>(null);
  const size = index.box.getSize(new Vector3());
  const span = Math.max(size.x, size.z, 6);
  const goal = useRef<{ t: Vector3; p: Vector3 } | null>(null);
  const placed = useRef(false);
  useEffect(() => {
    const c = cam.current;
    const o = ctl.current;
    if (!c || !o) return;
    if (!placed.current) {
      c.position.set(target.x + span * 0.85, target.y + span * 0.75, target.z + span * 1.05);
      o.target.copy(target);
      placed.current = true;
      o.update();
      return;
    }
    const offset = c.position.clone().sub(o.target);
    goal.current = { t: target.clone(), p: target.clone().add(offset) };
  }, [target, span]);
  useEffect(() => {
    const c = cam.current;
    const o = ctl.current;
    if (!c || !o || !focus) return;
    const dir = c.position.clone().sub(o.target).normalize();
    goal.current = { t: focus.at.clone(), p: focus.at.clone().add(dir.multiplyScalar(Math.max(6, span * 0.45))) };
  }, [focus, span]);
  useFrame((_, dt) => {
    const g = goal.current;
    const c = cam.current;
    const o = ctl.current;
    if (!g || !c || !o) return;
    const k = 1 - Math.exp(-dt * 6);
    o.target.lerp(g.t, k);
    c.position.lerp(g.p, k);
    o.update();
    if (o.target.distanceTo(g.t) < 0.01 && c.position.distanceTo(g.p) < 0.01) goal.current = null;
  });
  return (
    <>
      <PerspectiveCamera ref={cam} makeDefault fov={45} near={0.1} far={span * 20} />
      <OrbitControls
        ref={ctl}
        makeDefault
        enableDamping
        dampingFactor={0.12}
        maxPolarAngle={Math.PI * 0.49}
        minDistance={2}
        maxDistance={span * 4}
        onStart={() => (goal.current = null)}
      />
    </>
  );
}

function TopRig({
  index,
  target,
  focus,
}: {
  index: ModelIndex;
  target: Vector3;
  focus: { at: Vector3; key: number } | null;
}) {
  const cam = useRef<OrthoCam>(null);
  const ctl = useRef<OrbitImpl>(null);
  const { size } = useThree();
  const box = index.box.getSize(new Vector3());
  useEffect(() => {
    const c = cam.current;
    const o = ctl.current;
    if (!c || !o) return;
    c.position.set(target.x, target.y + 60, target.z + 0.001);
    o.target.set(target.x, target.y, target.z);
    c.zoom = Math.min(size.width / (box.x * 1.25), size.height / (box.z * 1.25));
    c.updateProjectionMatrix();
    o.update();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [target]);
  useEffect(() => {
    const c = cam.current;
    const o = ctl.current;
    if (!c || !o || !focus) return;
    c.position.set(focus.at.x, c.position.y, focus.at.z + 0.001);
    o.target.set(focus.at.x, o.target.y, focus.at.z);
    o.update();
  }, [focus]);
  return (
    <>
      <OrthographicCamera ref={cam} makeDefault near={0.1} far={200} />
      <MapControls ref={ctl} makeDefault enableRotate={false} screenSpacePanning minZoom={2} maxZoom={400} />
    </>
  );
}

/** How much of looking up or down (radians) is done by shifting the lens instead of tilting. */
const LENS_SHIFT = 0.42;

interface WalkInput {
  keys: Set<string>;
  stick: { x: number; y: number };
  look: { dx: number; dy: number };
}

function WalkRig({
  index,
  start,
  input,
  onLevel,
  manifest,
}: {
  index: ModelIndex;
  start: { pos: Vector3; yaw: number; key: number };
  input: React.MutableRefObject<WalkInput>;
  onLevel: (id: string) => void;
  manifest: Manifest;
}) {
  const cam = useRef<PerspCam>(null);
  const yaw = useRef(start.yaw);
  const pitch = useRef(0);
  const vy = useRef({ vy: 0 });
  const levels = useMemo(() => sortedLevels(manifest), [manifest]);
  const lastLevel = useRef<string | null>(null);
  const size = useThree((st) => st.size);
  useEffect(() => {
    const c = cam.current;
    return () => c?.clearViewOffset();
  }, []);
  useEffect(() => {
    const c = cam.current;
    if (!c) return;
    c.position.copy(start.pos);
    yaw.current = start.yaw;
    pitch.current = -0.05;
    vy.current.vy = 0;
  }, [start]);
  useFrame((_, rawDt) => {
    const c = cam.current;
    if (!c) return;
    const dt = Math.min(rawDt, 0.05);
    const inp = input.current;
    yaw.current -= inp.look.dx * 0.0042;
    pitch.current = MathUtils.clamp(pitch.current - inp.look.dy * 0.0036, -1.35, 1.35);
    inp.look.dx = inp.look.dy = 0;
    const k = inp.keys;
    let f = (k.has("w") || k.has("arrowup") ? 1 : 0) - (k.has("s") || k.has("arrowdown") ? 1 : 0) + inp.stick.y;
    let s = (k.has("d") ? 1 : 0) - (k.has("a") ? 1 : 0) + inp.stick.x;
    if (k.has("arrowleft")) yaw.current += 1.8 * dt;
    if (k.has("arrowright")) yaw.current -= 1.8 * dt;
    const mag = Math.hypot(f, s);
    if (mag > 1) {
      f /= mag;
      s /= mag;
    }
    const speed = (k.has("shift") ? 3.2 : 1.7) * dt;
    const fwd = new Vector3(-Math.sin(yaw.current), 0, -Math.cos(yaw.current));
    const right = new Vector3(-fwd.z, 0, fwd.x);
    const move = fwd.multiplyScalar(f * speed).add(right.multiplyScalar(s * speed));
    stepWalker(c.position, move, vy.current, index.colliders, index.ground, dt);
    // Interior photographers keep the camera level and shift the lens, so walls stay
    // upright. Up to LENS_SHIFT of the look up or down is a shift; only beyond that
    // does the camera tilt.
    const lens = MathUtils.clamp(pitch.current, -LENS_SHIFT, LENS_SHIFT);
    c.rotation.set(pitch.current - lens, yaw.current, 0, "YXZ");
    const shift = (Math.tan(lens) / (2 * Math.tan(MathUtils.degToRad(c.fov / 2)))) * size.height;
    if (Math.abs(shift) > 0.5) c.setViewOffset(size.width, size.height, 0, -shift, size.width, size.height);
    else if (c.view) c.clearViewOffset();
    // which floor are we standing on?
    const feet = c.position.y - EYE;
    let cur = levels[0]?.id ?? "";
    for (const l of levels) if (feet >= l.elevation - 0.3) cur = l.id;
    if (cur !== lastLevel.current) {
      lastLevel.current = cur;
      onLevel(cur);
    }
  });
  return <PerspectiveCamera ref={cam} makeDefault fov={70} near={0.05} far={300} />;
}

function Screenshot({
  trigger,
  name,
  composer,
}: {
  trigger: number;
  name: string;
  composer: React.RefObject<Composer | null>;
}) {
  const { gl, scene, camera } = useThree();
  useEffect(() => {
    if (!trigger) return;
    // with screen effects on, the picture is what the composer draws, tone mapping included
    if (composer.current) composer.current.render();
    else gl.render(scene, camera);
    const a = document.createElement("a");
    a.href = gl.domElement.toDataURL("image/png");
    a.download = `${name.replace(/[^\w-]+/g, "-").toLowerCase() || "plinth"}.png`;
    a.click();
  }, [trigger, gl, scene, camera, name, composer]);
  return null;
}

/* ---------- labels ---------- */

function RoomLabels({
  rooms,
  onPick,
  compact,
}: {
  rooms: ManifestRoom[];
  onPick: (r: ManifestRoom) => void;
  compact: boolean;
}) {
  return (
    <>
      {rooms.map((r) => (
        <Html
          key={r.id}
          position={[r.label[0], r.label[1] + 0.9, r.label[2]]}
          center
          zIndexRange={[20, 0]}
          className="room-tag-anchor"
        >
          <button type="button" className={compact ? "room-tag room-tag-sm" : "room-tag"} onClick={() => onPick(r)}>
            {r.name}
          </button>
        </Html>
      ))}
    </>
  );
}

/* ---------- touch joystick ---------- */

function Joystick({ input }: { input: React.MutableRefObject<WalkInput> }) {
  const [knob, setKnob] = useState({ x: 0, y: 0 });
  const origin = useRef<{ x: number; y: number; id: number } | null>(null);
  const R = 44;
  const end = () => {
    origin.current = null;
    input.current.stick = { x: 0, y: 0 };
    setKnob({ x: 0, y: 0 });
  };
  return (
    <div
      className="joystick"
      aria-hidden="true"
      onPointerDown={(e) => {
        const r = e.currentTarget.getBoundingClientRect();
        origin.current = { x: r.left + r.width / 2, y: r.top + r.height / 2, id: e.pointerId };
        e.currentTarget.setPointerCapture(e.pointerId);
      }}
      onPointerMove={(e) => {
        const o = origin.current;
        if (!o || o.id !== e.pointerId) return;
        let dx = e.clientX - o.x;
        let dy = e.clientY - o.y;
        const m = Math.hypot(dx, dy);
        if (m > R) {
          dx = (dx / m) * R;
          dy = (dy / m) * R;
        }
        setKnob({ x: dx, y: dy });
        input.current.stick = { x: dx / R, y: -dy / R };
      }}
      onPointerUp={end}
      onPointerCancel={end}
    >
      <span style={{ transform: `translate(${knob.x}px, ${knob.y}px)` }} />
    </div>
  );
}

/* ---------- the viewer ---------- */

export function Viewer({ modelUrl, manifest, actions, initialMode = "orbit", className }: Props) {
  const levels = useMemo(() => sortedLevels(manifest), [manifest]);
  const [mode, setMode] = useState<ViewMode>(initialMode);
  const [level, setLevel] = useState(manifest.spawn.level ?? levels[0]?.id ?? "");
  const [index, setIndex] = useState<ModelIndex | null>(null);
  const [labels, setLabels] = useState(true);
  const [focus, setFocus] = useState<{ at: Vector3; key: number } | null>(null);
  const [shot, setShot] = useState(0);
  const [full, setFull] = useState(false);
  // photo mode path-traces the current view; it is off for the top view and while walking
  const [photo, setPhoto] = useState(false);
  const [photoSave, setPhotoSave] = useState(0);
  const [photoProgress, setPhotoProgress] = useState<PhotoProgress | null>(null);
  // the denoised picture, laid over the canvas until the view moves
  const [photoClean, setPhotoClean] = useState<string | null>(null);
  const [coarse] = useState(() => typeof matchMedia !== "undefined" && matchMedia("(pointer: coarse)").matches);
  // screen effects for the live view; photo mode draws its own picture
  const effects = !!index && !photo;
  const composer = useRef<Composer | null>(null);
  const wrap = useRef<HTMLDivElement>(null);
  const input = useRef<WalkInput>({ keys: new Set(), stick: { x: 0, y: 0 }, look: { dx: 0, dy: 0 } });
  const drag = useRef<{ x: number; y: number; id: number } | null>(null);

  const spawnYaw = MathUtils.degToRad(manifest.spawn.yaw ?? 0) + Math.PI;
  const [walkStart, setWalkStart] = useState(() => ({
    pos: new Vector3(...manifest.spawn.position),
    yaw: spawnYaw,
    key: 0,
  }));

  const levelInfo = levels.find((l) => l.id === level) ?? levels[0];
  const target = useMemo(() => {
    const [minx, , minz] = manifest.bounds.min;
    const [maxx, , maxz] = manifest.bounds.max;
    return new Vector3((minx + maxx) / 2, (levelInfo?.elevation ?? 0) + 0.6, (minz + maxz) / 2);
  }, [manifest, levelInfo]);
  const rooms = useMemo(() => manifest.rooms.filter((r) => r.level === level), [manifest, level]);

  const onIndex = useCallback((i: ModelIndex) => setIndex(i), []);

  const pickRoom = (r: ManifestRoom) => {
    const at = new Vector3(r.label[0], r.label[1] + 0.8, r.label[2]);
    if (mode === "walk")
      setWalkStart((s) => ({ pos: new Vector3(r.label[0], r.label[1] + EYE, r.label[2]), yaw: s.yaw, key: s.key + 1 }));
    else setFocus({ at, key: Date.now() });
  };

  const changeLevel = (id: string) => {
    setLevel(id);
    if (mode === "walk") {
      const l = levels.find((x) => x.id === id);
      const room = manifest.rooms.filter((r) => r.level === id).sort((a, b) => b.area_m2 - a.area_m2)[0];
      if (l && room)
        setWalkStart((s) => ({
          pos: new Vector3(room.label[0], l.elevation + EYE, room.label[2]),
          yaw: s.yaw,
          key: s.key + 1,
        }));
    }
  };

  // keyboard for walk mode; shortcuts for modes
  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const typing = (e: KeyboardEvent) =>
      e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement;
    const down = (e: KeyboardEvent) => {
      if (typing(e)) return;
      const k = e.key.toLowerCase();
      if (
        mode === "walk" &&
        ["w", "a", "s", "d", "arrowup", "arrowdown", "arrowleft", "arrowright", "shift"].includes(k)
      ) {
        input.current.keys.add(k);
        e.preventDefault();
      }
    };
    const up = (e: KeyboardEvent) => input.current.keys.delete(e.key.toLowerCase());
    const blur = () => input.current.keys.clear();
    el.addEventListener("keydown", down);
    el.addEventListener("keyup", up);
    window.addEventListener("blur", blur);
    return () => {
      el.removeEventListener("keydown", down);
      el.removeEventListener("keyup", up);
      window.removeEventListener("blur", blur);
    };
  }, [mode]);

  useEffect(() => {
    const onFs = () => setFull(document.fullscreenElement === wrap.current);
    document.addEventListener("fullscreenchange", onFs);
    return () => document.removeEventListener("fullscreenchange", onFs);
  }, []);

  const toggleFull = () => {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void wrap.current?.requestFullscreen?.();
  };

  const modes: { id: ViewMode; label: string; icon: ReactNode; hint: string }[] = [
    { id: "orbit", label: "Orbit", icon: <Box />, hint: "Drag to turn, scroll to zoom, right-drag to move" },
    { id: "top", label: "Top", icon: <Square />, hint: "Looking straight down at this floor" },
    {
      id: "walk",
      label: "Walk",
      icon: <Footprints />,
      hint: coarse
        ? "Drag to look, use the pad to walk"
        : "Drag to look, W A S D or arrow keys to walk, Shift to hurry",
    },
  ];

  return (
    <div ref={wrap} className={`viewer ${className ?? ""}`} data-mode={mode} tabIndex={-1}>
      <Canvas
        shadows
        dpr={[1, 2]}
        gl={{
          antialias: true,
          preserveDrawingBuffer: false,
          toneMapping: typeof AgXToneMapping === "number" ? AgXToneMapping : ACESFilmicToneMapping,
        }}
        onPointerDown={(e) => {
          wrap.current?.focus({ preventScroll: true });
          if (mode !== "walk") return;
          drag.current = { x: e.clientX, y: e.clientY, id: e.pointerId };
          (e.target as Element).setPointerCapture?.(e.pointerId);
        }}
        onPointerMove={(e) => {
          const d = drag.current;
          if (mode !== "walk" || !d || d.id !== e.pointerId) return;
          input.current.look.dx += e.clientX - d.x;
          input.current.look.dy += e.clientY - d.y;
          d.x = e.clientX;
          d.y = e.clientY;
        }}
        onPointerUp={() => (drag.current = null)}
        onPointerCancel={() => (drag.current = null)}
      >
        <Lighting index={index} lighting={manifest.lighting} sky={mode !== "top"} effects={effects} />
        <Suspense fallback={null}>
          <Model url={modelUrl} onIndex={onIndex} />
        </Suspense>
        <Visibility index={index} manifest={manifest} level={level} ceilings={mode === "walk"} />
        {index && mode === "orbit" && <OrbitRig index={index} target={target} focus={focus} />}
        {index && mode === "top" && <TopRig index={index} target={target} focus={focus} />}
        {index && mode === "walk" && (
          <WalkRig index={index} start={walkStart} input={input} onLevel={setLevel} manifest={manifest} />
        )}
        {index && photo && (
          <PhotoMode
            manifest={manifest}
            visibleUpTo={levelInfo?.elevation ?? 0}
            save={photoSave}
            name={manifest.name}
            onProgress={setPhotoProgress}
            onDenoised={setPhotoClean}
          />
        )}
        {index && labels && !photo && mode !== "walk" && (
          <RoomLabels rooms={rooms} onPick={pickRoom} compact={mode === "top"} />
        )}
        <Screenshot trigger={shot} name={manifest.name} composer={composer} />
        {effects && <Effects light={coarse} composer={composer} />}
      </Canvas>
      {photo && photoClean && <img className="photo-clean" src={photoClean} alt="" aria-hidden="true" />}

      {!index && (
        <div className="viewer-loading">
          <span className="spinner" />
          <span>Loading the model</span>
        </div>
      )}

      <div className="viewer-bar">
        <div className="seg" role="group" aria-label="View">
          {modes.map((m) => (
            <button
              key={m.id}
              type="button"
              aria-pressed={mode === m.id}
              onClick={() => {
                setMode(m.id);
                if (m.id === "top") setPhoto(false);
              }}
              title={m.hint}
            >
              {m.icon}
              <span>{m.label}</span>
            </button>
          ))}
        </div>
        <div className="viewer-tools">
          {mode !== "walk" && (
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              aria-pressed={labels}
              onClick={() => setLabels(!labels)}
              title="Room names"
            >
              <Layers /> <span className="hide-sm">Rooms</span>
            </button>
          )}
          {mode !== "top" && (
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              aria-pressed={photo}
              onClick={() => {
                setPhotoProgress(null);
                setPhoto(!photo);
              }}
              title="Render a photo-quality still of this view"
            >
              <Aperture /> <span className="hide-sm">Photo</span>
            </button>
          )}
          <button
            type="button"
            className="btn btn-sm btn-ghost btn-icon"
            onClick={() => setShot((n) => n + 1)}
            title="Save a picture of this view"
            aria-label="Save a picture of this view"
          >
            <Camera />
          </button>
          <button
            type="button"
            className="btn btn-sm btn-ghost btn-icon"
            onClick={toggleFull}
            title={full ? "Exit full screen" : "Full screen"}
            aria-label={full ? "Exit full screen" : "Full screen"}
          >
            {full ? <Minimize2 /> : <Maximize2 />}
          </button>
          {actions}
        </div>
      </div>

      {photo && (
        <div className="photo-bar" role="status">
          <span className="photo-meter" aria-hidden="true">
            <span style={{ width: `${photoProgress ? (100 * photoProgress.samples) / photoProgress.target : 0}%` }} />
          </span>
          <span className="photo-label">
            {!photoProgress?.ready
              ? "Preparing the scene"
              : photoProgress.samples >= photoProgress.target
                ? "Photo ready"
                : `Rendering, ${Math.round((100 * photoProgress.samples) / photoProgress.target)}%`}
          </span>
          <button type="button" className="btn btn-sm" onClick={() => setPhotoSave((n) => n + 1)}>
            <Download /> Save
          </button>
          <button
            type="button"
            className="btn btn-sm btn-ghost btn-icon"
            onClick={() => setPhoto(false)}
            aria-label="Close photo mode"
            title="Close photo mode"
          >
            <X />
          </button>
        </div>
      )}

      <SectionStack levels={levels} current={level} onChange={changeLevel} units={manifest.display_units ?? "m"} />

      {mode === "walk" && (
        <>
          <p className="viewer-hint">{modes[2]!.hint}</p>
          {rooms.length > 0 && (
            <nav className="walk-rooms" aria-label="Go to room">
              {rooms.map((r) => (
                <button key={r.id} type="button" onClick={() => pickRoom(r)}>
                  {r.name}
                </button>
              ))}
            </nav>
          )}
          {coarse && <Joystick input={input} />}
        </>
      )}
    </div>
  );
}

export default Viewer;
