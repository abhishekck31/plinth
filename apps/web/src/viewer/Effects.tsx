/**
 * Screen effects for the live view, the last step between the render and the screen:
 *
 * - N8AO: soft contact shadows where things meet (a sofa on a rug, a vase on a
 *   shelf). The baked light holds the large shadows; its texels are too coarse
 *   for the small ones, and their absence is what makes furniture look pasted in.
 * - Bloom: only very bright pixels glow (lit downlights, sun on glass), as a
 *   camera lens does. Normal walls stay crisp.
 * - AgX tone mapping, as the renderer did before, so exposure keeps working.
 * - SMAA: clean edges. The composer's own multisampling is off because N8AO
 *   reads depth that multisampling would blur.
 *
 * The effects cost GPU time, so phones get a lighter set (half-resolution AO, no
 * bloom), and photo mode turns this off: the path tracer draws the picture there.
 */
import { Bloom, EffectComposer, N8AO, SMAA, ToneMapping } from "@react-three/postprocessing";
import { ToneMappingMode, type EffectComposer as Composer } from "postprocessing";
import type { Ref } from "react";

export function Effects({ light, composer }: { light: boolean; composer?: Ref<Composer> }) {
  return (
    <EffectComposer ref={composer} multisampling={0} enableNormalPass={false}>
      <N8AO
        aoRadius={0.55}
        distanceFalloff={1.2}
        intensity={light ? 1.6 : 2.2}
        quality={light ? "performance" : "medium"}
        halfRes={light}
      />
      {light ? <></> : <Bloom intensity={0.35} luminanceThreshold={1.2} luminanceSmoothing={0.35} mipmapBlur />}
      <ToneMapping mode={ToneMappingMode.AGX} />
      <SMAA />
    </EffectComposer>
  );
}
