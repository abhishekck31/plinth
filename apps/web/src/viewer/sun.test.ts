import { describe, expect, it } from "vitest";
import { sunDirection } from "./model";

describe("sunDirection", () => {
  it("points at the sun in glTF space (x right, y up, z towards plan-down)", () => {
    const north = sunDirection({ azimuth: 0, elevation: 0 });
    expect(north.z).toBeCloseTo(-1); // plan-up is -z
    const east = sunDirection({ azimuth: 90, elevation: 0 });
    expect(east.x).toBeCloseTo(1);
    const high = sunDirection({ azimuth: 235, elevation: 40 });
    expect(high.length()).toBeCloseTo(1);
    expect(high.y).toBeCloseTo(Math.sin((40 * Math.PI) / 180));
    expect(high.x).toBeLessThan(0); // south-west: left of the plan
    expect(high.z).toBeGreaterThan(0); // and towards its bottom
  });
});
