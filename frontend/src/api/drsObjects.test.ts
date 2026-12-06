import { describe, expect, it } from "vitest";
import { drsObjectList } from "./drsObjects";

const row = { id: "01ABC", name: "tiny.bam", size: 281 };

describe("drsObjectList", () => {
  it("reads a JSON array", () => {
    expect(drsObjectList([row])).toEqual([row]);
  });

  it("reads an objects field", () => {
    expect(drsObjectList({ objects: [row] })).toEqual([row]);
  });

  it("reads a drs_objects field", () => {
    expect(drsObjectList({ drs_objects: [row] })).toEqual([row]);
  });

  it("returns an empty list when the payload has no rows", () => {
    expect(drsObjectList(null)).toEqual([]);
    expect(drsObjectList({})).toEqual([]);
    expect(drsObjectList({ objects: null })).toEqual([]);
  });
});
