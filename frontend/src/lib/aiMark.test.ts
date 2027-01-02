import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { AI_NOTICE, PAPERS_CSV_HEADER } from "./aiMark";

describe("AI mark", () => {
  it("says it in both languages", () => {
    expect(AI_NOTICE.de).toMatch(/^KI-erzeugt/);
    expect(AI_NOTICE.en).toMatch(/^AI-generated/);
  });

  it("names the AI column of the CSV and keeps the seven columns", () => {
    expect(PAPERS_CSV_HEADER.trim().split(",")).toHaveLength(7);
    expect(PAPERS_CSV_HEADER).toContain("Summary (AI-generated)");
  });

  it("stands beside every AI text on the pages", () => {
    const count = (page: string) =>
      readFileSync(`src/pages/${page}.tsx`, "utf8").split("<AiText").length - 1;
    expect(count("LibraryPage")).toBe(2); // paper summary, answer
    expect(count("LiteraturePage")).toBe(2); // paper card, detail view
    expect(count("NotebookPage")).toBe(2); // summary, next steps
  });
});
