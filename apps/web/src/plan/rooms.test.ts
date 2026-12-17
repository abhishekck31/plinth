import { describe, expect, it } from "vitest";
import { area } from "./geometry";
import { detectFaces, newRoomFaces, syncRooms } from "./rooms";
import type { Level } from "./types";

const w = (id: string, start: [number, number], end: [number, number]) => ({ id, start, end, thickness: 0.2 });

describe("detectFaces", () => {
  it("finds one room in a box", () => {
    const lv: Level = {
      id: "L",
      name: "L",
      rooms: [],
      walls: [w("a", [0, 0], [4, 0]), w("b", [4, 0], [4, 3]), w("c", [4, 3], [0, 3]), w("d", [0, 3], [0, 0])],
    };
    const faces = detectFaces(lv);
    expect(faces).toHaveLength(1);
    expect(area(faces[0]!)).toBeCloseTo(12);
  });

  it("splits a box with a T-junction partition and ignores stubs", () => {
    const lv: Level = {
      id: "L",
      name: "L",
      rooms: [],
      walls: [
        w("a", [0, 0], [6, 0]),
        w("b", [6, 0], [6, 3]),
        w("c", [6, 3], [0, 3]),
        w("d", [0, 3], [0, 0]),
        w("p", [2, 0], [2, 3]),
        w("stub", [4, 0], [4, 1]),
      ],
    };
    const areas = detectFaces(lv)
      .map(area)
      .sort((x, y) => x - y);
    expect(areas).toEqual([6, 12]);
  });

  it("handles walls that cross", () => {
    const lv: Level = {
      id: "L",
      name: "L",
      rooms: [],
      walls: [
        w("a", [0, 0], [4, 0]),
        w("b", [4, 0], [4, 4]),
        w("c", [4, 4], [0, 4]),
        w("d", [0, 4], [0, 0]),
        w("x", [2, -1], [2, 5]),
        w("y", [-1, 2], [5, 2]),
      ],
    };
    expect(detectFaces(lv).map(area)).toEqual([4, 4, 4, 4]);
  });

  it("skips faces that already have a room", () => {
    const lv: Level = {
      id: "L",
      name: "L",
      walls: [
        w("a", [0, 0], [6, 0]),
        w("b", [6, 0], [6, 3]),
        w("c", [6, 3], [0, 3]),
        w("d", [0, 3], [0, 0]),
        w("p", [2, 0], [2, 3]),
      ],
      rooms: [
        {
          id: "r",
          name: "Kept",
          polygon: [
            [0, 0],
            [2, 0],
            [2, 3],
            [0, 3],
          ],
        },
      ],
    };
    expect(newRoomFaces(lv, 1).map(area)).toEqual([12]);
  });
});

describe("syncRooms", () => {
  const box = (extra: ReturnType<typeof w>[] = []): Level => ({
    id: "L",
    name: "L",
    rooms: [],
    walls: [w("a", [0, 0], [6, 0]), w("b", [6, 0], [6, 3]), w("c", [6, 3], [0, 3]), w("d", [0, 3], [0, 0]), ...extra],
  });
  let i = 0;
  const id = () => `r${++i}`;

  it("adds a room for a new enclosure and keeps its name when a partition goes in", () => {
    const lv = box();
    lv.rooms = syncRooms(lv, 0.5, 1, id);
    expect(lv.rooms).toHaveLength(1);
    lv.rooms[0]!.name = "Hall";
    lv.walls.push(w("p", [2, 0], [2, 3]));
    const rooms = syncRooms(lv, 0.5, 1, id);
    expect(rooms).toHaveLength(2);
    expect(rooms[0]!.name).toBe("Hall");
  });

  it("merges rooms when the wall between them goes and keeps hand-drawn rooms", () => {
    const lv = box([w("p", [3, 0], [3, 3])]);
    lv.rooms = syncRooms(lv, 0.5, 1, id);
    lv.rooms.push({
      id: "bal",
      name: "Balcony",
      polygon: [
        [0, 3],
        [6, 3],
        [6, 5],
        [0, 5],
      ],
    });
    lv.walls = lv.walls.filter((x) => x.id !== "p");
    const rooms = syncRooms(lv, 0.5, 1, id);
    expect(rooms.map((r) => r.name).filter((n) => n === "Balcony")).toHaveLength(1);
    expect(rooms).toHaveLength(2);
    expect(area(rooms.find((r) => r.id !== "bal")!.polygon)).toBeCloseTo(18);
  });
});
