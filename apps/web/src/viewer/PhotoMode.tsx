/**
 * Photo mode: path-trace the current view in the browser, on the visitor's own
 * GPU. The model is lit by the same sun and sky the builder baked with, plus a
 * soft ceiling light in every indoor room, so a still matches the live view but
 * with true reflections, soft shadows and bounced light. Once it reaches its
 * sample count, Open Image Denoise cleans the last grain where WebGPU allows
 * (see `denoise.ts`). Nothing leaves the page.
 */
import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import { Matrix4, type Texture } from "three";
import { GradientEquirectTexture, WebGLPathTracer } from "three-gpu-pathtracer";
import type { Manifest } from "../api/types";
import { denoise } from "./denoise";
import { photoLights } from "./photoLights";

export interface PhotoProgress {
  samples: number;
  target: number;
  ready: boolean;
}

const PHOTO_BACKDROP = "#e3e9ee";

function sky(): Texture {
  const t = new GradientEquirectTexture(256);
  t.topColor.set("#8fb2dc");
  t.bottomColor.set("#7a7468");
  t.exponent = 2;
  t.update();
  return t;
}

/**
 * Renders inside the Canvas while active. `save` counts presses of Save: each one
 * downloads the picture as it stands.
 */
export function PhotoMode({
  manifest,
  visibleUpTo,
  target = 384,
  save,
  name,
  onProgress,
  onDenoised,
}: {
  manifest: Manifest;
  visibleUpTo: number;
  target?: number;
  save: number;
  name: string;
  onProgress: (p: PhotoProgress) => void;
  /** a denoised copy of the finished picture (a data URL), or null when the view moved */
  onDenoised?: (url: string | null) => void;
}) {
  const { gl, scene, camera } = useThree();
  const tracer = useRef<WebGLPathTracer | null>(null);
  const lastCam = useRef(new Matrix4());
  const lastReport = useRef(-1);
  const wantSave = useRef(0);
  // which view the denoiser last started on; bumped whenever the view moves
  const view = useRef(0);
  const denoisedView = useRef(-1);
  const clean = useRef<string | null>(null);

  useEffect(() => {
    const before = {
      env: scene.environment,
      envIntensity: scene.environmentIntensity,
      bg: scene.background,
      exposure: gl.toneMappingExposure,
    };
    const rig = photoLights(manifest, visibleUpTo);
    scene.add(rig);
    const env = sky();
    scene.environment = env;
    scene.environmentIntensity = 0.9;
    // no background in the trace: the page shows through, and a saved photo gets the same colour behind it
    scene.background = null;
    gl.toneMappingExposure = 0.85;
    const pt = new WebGLPathTracer(gl);
    pt.tiles.set(2, 2);
    pt.bounces = 6;
    pt.transmissiveBounces = 4;
    pt.filterGlossyFactor = 0.5;
    pt.minSamples = 1;
    pt.renderDelay = 0;
    pt.fadeDuration = 300;
    pt.dynamicLowRes = true;
    pt.setScene(scene, camera);
    lastCam.current.copy(camera.matrixWorld);
    tracer.current = pt;
    return () => {
      pt.dispose();
      tracer.current = null;
      scene.remove(rig);
      env.dispose();
      scene.environment = before.env;
      scene.environmentIntensity = before.envIntensity;
      scene.background = before.bg;
      gl.toneMappingExposure = before.exposure;
    };
  }, [gl, scene, camera, manifest, visibleUpTo]);

  useEffect(() => {
    if (save) wantSave.current = save;
  }, [save]);

  // leaving photo mode drops the denoised picture with it
  const tellDenoised = useRef(onDenoised);
  useEffect(() => {
    tellDenoised.current = onDenoised;
  }, [onDenoised]);
  useEffect(() => () => tellDenoised.current?.(null), []);

  // priority 1: this frame loop owns rendering while photo mode is on
  useFrame(() => {
    const pt = tracer.current;
    if (!pt) return;
    if (!camera.matrixWorld.equals(lastCam.current)) {
      lastCam.current.copy(camera.matrixWorld);
      pt.updateCamera();
      view.current += 1;
      if (clean.current) {
        clean.current = null;
        onDenoised?.(null);
      }
    }
    pt.pausePathTracing = pt.samples >= target;
    pt.renderSample();
    const s = Math.floor(pt.samples);
    if (s !== lastReport.current) {
      lastReport.current = s;
      onProgress({
        samples: Math.min(s, target),
        target,
        ready: !(pt as unknown as { isCompiling?: boolean }).isCompiling,
      });
    }
    if (pt.samples >= target && denoisedView.current !== view.current) {
      const started = (denoisedView.current = view.current);
      const pic = grab(gl.domElement);
      if (pic) {
        void denoise(pic.ctx.getImageData(0, 0, pic.canvas.width, pic.canvas.height)).then((out) => {
          // only if the view has not moved while the denoiser ran
          if (!out || started !== view.current) return;
          pic.ctx.putImageData(out, 0, 0);
          clean.current = pic.canvas.toDataURL("image/png");
          onDenoised?.(clean.current);
        });
      }
    }
    if (wantSave.current) {
      wantSave.current = 0;
      const a = document.createElement("a");
      a.href = clean.current ?? grab(gl.domElement)?.canvas.toDataURL("image/png") ?? "";
      a.download = `${name.replace(/[^\w-]+/g, "-").toLowerCase() || "plinth"}-photo.png`;
      if (a.href) a.click();
    }
  }, 1);

  return null;
}

/** The picture on the WebGL canvas, over the page colour (the trace has no background). */
function grab(src: HTMLCanvasElement): { canvas: HTMLCanvasElement; ctx: CanvasRenderingContext2D } | null {
  const canvas = document.createElement("canvas");
  canvas.width = src.width;
  canvas.height = src.height;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) return null;
  ctx.fillStyle = PHOTO_BACKDROP;
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(src, 0, 0);
  return { canvas, ctx };
}
