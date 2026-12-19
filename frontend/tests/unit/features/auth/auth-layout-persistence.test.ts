import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, it } from "vitest";

it("keeps AuthVideoBackground and AverQelExactBrand in the shared auth layout", () => {
  const layout = readFileSync(resolve(process.cwd(), "app/auth/layout.tsx"), "utf8");
  const loginPage = readFileSync(resolve(process.cwd(), "app/auth/login/page.tsx"), "utf8");
  const signupPage = readFileSync(resolve(process.cwd(), "app/auth/signup/page.tsx"), "utf8");

  expect(layout).toContain("<AuthVideoBackground />");
  expect(layout).toContain("<AverQelExactBrand />");
  expect(layout).toContain('prefetch={false}');
  expect(layout).toContain("{children}");

  expect(loginPage).not.toContain("AuthVideoBackground");
  expect(loginPage).not.toContain("AverQelExactBrand");
  expect(signupPage).not.toContain("AuthVideoBackground");
  expect(signupPage).not.toContain("AverQelExactBrand");
});
