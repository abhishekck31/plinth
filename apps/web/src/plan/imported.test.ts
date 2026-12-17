import { describe, expect, it } from "vitest";
import { placeImported } from "./imported";
import type { Level, Plan } from "./types";

const imported: Plan = {
  schema_version: "1.0",
  name: "x",
  units: "m",
  levels: [
    {
      id: "GF",
      name: "Ground floor",
      walls: [
        {
          id: "w1",
          start: [0, 0],
          end: [3.048, 0],
          thickness: 0.2286,
          openings: [{ id: "w1_d1", type: "door", offset: 0.3048, width: 0.9144 }],
        },
      ],
      rooms: [
        {
          id: "r1",
          name: "Kitchen",
          type: "kitchen",
          polygon: [
            [0, 0],
            [3.048, 0],
            [3.048, 3.048],
          ],
        },
      ],
    },
  ],
};

describe("placeImported", () => {
  it("converts to feet and keeps ids unique per floor", () => {
    const lv: Level = {
      id: "F1",
      name: "First",
      walls: [],
      rooms: [],
      stairs: [{ id: "s", start: [0, 0], end: [1, 0], width: 1, z_start: 0, z_end: 3 }],
    };
    placeImported(imported, lv, "ft");
    expect(lv.walls[0]!.id).toBe("F1_w1");
    expect(lv.walls[0]!.end).toEqual([10, 0]);
    expect(lv.walls[0]!.thickness).toBeCloseTo(0.75, 3);
    expect(lv.walls[0]!.openings![0]!.width).toBeCloseTo(3, 3);
    expect(lv.rooms[0]!.polygon[2]).toEqual([10, 10]);
    expect(lv.stairs).toHaveLength(1);
  });
});
