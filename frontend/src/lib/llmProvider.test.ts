import { describe, expect, it } from "vitest";
import { parseOutsideProvider, whereQuestionsGo } from "./llmProvider";

const say = (data: unknown) => whereQuestionsGo(parseOutsideProvider(data));

describe("where questions go", () => {
  it("names the provider from the health answer", () => {
    expect(say({ llm: { outside_provider: "Scaleway (Paris)" } })).toBe(
      "Fragen gehen an Scaleway (Paris)."
    );
  });

  it("does not show a host name it does not know", () => {
    expect(say({ llm: { outside_provider: "other" } })).toBe(
      "Fragen gehen an einen anderen Rechner."
    );
  });

  it("says that a local model keeps them here", () => {
    expect(say({ llm: { outside_provider: null } })).toBe(
      "Fragen bleiben auf diesem Rechner."
    );
  });

  it("claims nothing while the answer is missing or from an older backend", () => {
    for (const data of [undefined, null, {}, { llm: {} }]) expect(say(data)).toBe("");
  });
});
