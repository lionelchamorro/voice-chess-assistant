import path from "node:path";
import { fileURLToPath } from "node:url";

import { expect, test } from "@playwright/test";

const currentDir = path.dirname(fileURLToPath(import.meta.url));
const STUDY_PGN = path.resolve(currentDir, "../fixtures/gulko-study.pgn");
const DEMO2_URL = process.env.DEMO2_BASE_URL || "http://127.0.0.1:9002";

test("demo 2 uploads a study, reviews a chapter, and steps back inside a sideline", async ({
  page,
}) => {
  await page.goto(DEMO2_URL);

  await expect(page.getByRole("heading", { name: "Voice Chess Study Room" })).toBeVisible();
  await page.getByRole("button", { name: "Connect session", exact: true }).click();
  await expect(page.getByTestId("connection-status")).toHaveText("connected");

  // Upload the 14-chapter Lichess study and pick an annotated game chapter.
  await page.getByTestId("study-upload").setInputFiles(STUDY_PGN);
  await expect(page.getByTestId("study-chapter-count")).toHaveText("14");
  const chapters = page.getByTestId("study-chapter-item");
  await expect(chapters.first()).toContainText("benoni");

  await chapters.filter({ hasText: "Kozul, Zdenko - Yilmaz, Mustafa Enes" }).click();
  await expect(page.getByTestId("board-view")).toHaveText("reviewing ply 0");
  await expect(page.locator(".sheet-move").first()).toHaveText("d4");

  // The study's own sidelines appear interleaved in the score sheet,
  // Lichess-style: indented blocks after the move they branch from.
  const sheetVariations = page.getByTestId("sheet-variation");
  await expect(sheetVariations.first()).toHaveText("4.e3");
  await expect(sheetVariations.nth(1)).toHaveText("7...Bg4 8.Qa4+ (8.Qb3) 8...Nbd7 9.Nd2");

  const promptBox = page.getByLabel("Assistant prompt");
  const send = async (text: string) => {
    await promptBox.fill(text);
    await page.getByRole("button", { name: "Send prompt", exact: true }).click();
  };

  // Walk the chapter move by move.
  await send("Next move");
  await expect(page.getByTestId("board-view")).toHaveText("reviewing ply 1");
  await send("Next move");
  await expect(page.getByTestId("board-view")).toHaveText("reviewing ply 2");
  await expect(page.getByTestId("tool-call-list")).toContainText("show_next_move");

  // Open a sideline on the reviewed position.
  await send("Variation e4");
  await expect(page.getByTestId("board-variation")).toHaveText("sideline: e4");
  await send("Variation Nxe4");
  await expect(page.getByTestId("board-variation")).toHaveText("sideline: e4 Nxe4");

  // Step back INSIDE the sideline without closing it.
  await send("Variation back");
  await expect(page.getByTestId("board-variation")).toHaveText("sideline: e4");
  await expect(page.getByTestId("tool-call-list")).toContainText("undo_variation_move");
  await expect(page.getByTestId("conversation-messages")).toContainText(
    "I took back Nxe4 inside the sideline.",
  );

  // Close the sideline: back on the reviewed game, same ply.
  await send("End variation");
  await expect(page.getByTestId("board-variation")).toBeHidden();
  await expect(page.getByTestId("board-view")).toHaveText("reviewing ply 2");
  await expect(page.getByTestId("tool-call-list")).toContainText("end_variation");

  // And the review can keep going after the detour.
  await send("Next move");
  await expect(page.getByTestId("board-view")).toHaveText("reviewing ply 3");
});
