/**
 * Clean up a finished photo-mode picture with Open Image Denoise (the denoiser
 * Blender uses), running on the visitor's GPU through WebGPU via `oidn-web`.
 * The path tracer stops at a few hundred samples, which leaves fine grain in
 * dim corners; the denoiser removes it while keeping edges and textures.
 *
 * The weights (`public/oidn/rt_ldr.tza`, Apache-2.0, from RenderKit/oidn-weights)
 * load on first use only. Browsers without WebGPU keep the plain picture.
 */

type Unet = Awaited<ReturnType<typeof import("oidn-web").initUNetFromURL>>;

let unet: Promise<Unet | null> | null = null;

export function canDenoise(): boolean {
  return typeof navigator !== "undefined" && "gpu" in navigator;
}

function load(): Promise<Unet | null> {
  if (!unet) {
    const url = `${import.meta.env.BASE_URL}oidn/rt_ldr.tza`;
    unet = import("oidn-web").then((m) => m.initUNetFromURL(url)).catch(() => null);
  }
  return unet;
}

/** Denoise a picture; resolves to the clean pixels, or null when that is not possible here. */
export async function denoise(picture: ImageData): Promise<ImageData | null> {
  if (!canDenoise()) return null;
  const net = await load();
  if (!net) return null;
  return new Promise((resolve) => {
    net.tileExecute<ImageData>({
      color: picture,
      done: (out) => resolve(out as unknown as ImageData),
      error: () => resolve(null),
    });
  });
}
