import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";

test.use({ channel: "chrome" });
const examples = JSON.parse(readFileSync(new URL("../src/lib/demo/examples.json", import.meta.url), "utf8"));
const profiles = JSON.parse(readFileSync(new URL("../backend/seed/teaching-profile-demo.json", import.meta.url), "utf8"));

test("account profile attaches two snapshots and chat stays automatic", async ({ page }) => {
  let attached: unknown = null, uploads = 0;
  const errors: string[] = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/api/health", r => r.fulfill({ json: { ok: true, mode: "real", service: "chat", model_provider: "disabled" } }));
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
    if (path === "/me") return route.fulfill({ json: { ...examples.Me, diagnostic_prompt_dismissed: true } });
    if (path === "/me/teaching-profile") {
      if (route.request().method() === "PUT") {
        expect(route.request().postDataJSON()).toEqual({ profiles });
        attached = profiles; uploads++;
      }
      return route.fulfill({ json: { profiles: attached, source: attached ? "imported_demo" : null,
        updated_at: attached ? "2026-12-13T00:00:00Z" : null, imports_allowed: true, personalization_enabled: false } });
    }
    if (path === "/home") return route.fulfill({ json: examples.Home });
    if (path === "/chat/turns/active") return route.fulfill({ json: { item: null } });
    if (path.startsWith("/chat/sessions")) return route.fulfill({ json: { items: [], next_cursor: null } });
    return route.fulfill({ json: {} });
  });
  await page.addInitScript(() => {
    localStorage.setItem("yhdp.actor.v1", JSON.stringify({ role: "learner", mode: "live", name: "Demo Bloom", id: "profile-browser" }));
    localStorage.setItem("yhdp.session", JSON.stringify({ access_token: "test-account", refresh_token: "test-refresh" }));
  });
  await page.goto("/tai-khoan");
  const panel = page.getByRole("region", { name: "Hồ sơ năng lực", exact: true });
  await expect(panel).toContainText("Chưa có hồ sơ năng lực");
  await panel.locator("summary").click();
  await panel.getByLabel("Gắn hồ sơ năng lực JSON vào tài khoản").setInputFiles({ name: "profiles.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(profiles)) });
  await expect(panel.getByRole("status")).toContainText("Đã gắn hồ sơ");
  expect(uploads).toBe(1);
  const screening = panel.getByRole("row", { name: /Sàng lọc/ });
  await expect(screening.getByRole("cell")).toHaveText(["B4", "B2", "B2"]);
  await expect(panel).toContainText("Cá nhân hóa đang tắt");
  await page.reload();
  await expect(screening.getByRole("cell")).toHaveText(["B4", "B2", "B2"]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBeTruthy();
  await page.goto("/hoi-dap");
  await expect(page.getByRole("textbox", { name: "Câu hỏi của bạn" })).toBeVisible();
  await expect(page.getByLabel("Gắn hồ sơ năng lực JSON vào tài khoản")).toHaveCount(0);
  await expect(page.locator(".teaching-profile")).toHaveCount(0);
  expect(errors).toEqual([]);
});
