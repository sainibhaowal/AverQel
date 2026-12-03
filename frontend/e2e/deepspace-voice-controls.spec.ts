import { expect, test } from "./fixtures";

test("DeepSpace exposes one dictation mic and no legacy voice conversation control", async ({
  authenticatedPage,
}) => {
  await authenticatedPage.goto("/dashboard/deepspace");

  const voiceControls = authenticatedPage.getByTestId("deepspace-voice-controls");
  await expect(voiceControls).toBeVisible();
  await expect(voiceControls.getByRole("button", { name: "Dictate to composer" })).toBeVisible();
  await expect(voiceControls.getByRole("button")).toHaveCount(1);
  await expect(
    authenticatedPage.getByRole("button", { name: "Voice conversation" }),
  ).toHaveCount(0);
});
