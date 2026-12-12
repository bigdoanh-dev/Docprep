import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";

test.use({ channel: "chrome" });
const examples = JSON.parse(readFileSync(new URL("../src/lib/demo/examples.json", import.meta.url), "utf8"));

test("original chatbot uses server-owned profiles and automatic routing with topic clarification", async ({ page }, testInfo) => {
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  let profileRequests = 0;
  const messages: Record<string, unknown>[] = [];
  await page.route("**/api/health", route => route.fulfill({ json: { ok: true, mode: "real", service: "chat", model_provider: "scripted", demo_content: true } }));
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
    const method = route.request().method();
    if (path === "/me") return route.fulfill({ json: { ...examples.Me, diagnostic_prompt_dismissed: true } });
    if (path === "/home") return route.fulfill({ json: examples.Home });
    if (path === "/me/teaching-profile") {
      profileRequests++;
      return route.fulfill({ status: 500, json: { error: "Chat must not manage profiles" } });
    }
    if (path === "/exams") return route.fulfill({ json: { items: [] } });
    if (path.startsWith("/chat/sessions") && method === "GET") return route.fulfill({ json: { items: [], next_cursor: null } });
    if (path === "/chat/sessions" && method === "POST") return route.fulfill({ json: { id: 42 } });
    if (path === "/chat/sessions/42/messages" && method === "POST") {
      const body = route.request().postDataJSON(); messages.push(body);
      expect(body.profiles).toBeUndefined();
      const clarify = !body.clarifies_message_id;
      const text = clarify ? "Bạn muốn dùng chủ đề nào?" : "Câu trả lời theo Test B2 từ tài liệu. [1]";
      const final = { ...examples.FinalEvent, state: clarify ? "needs_clarification" : "answered", message_id: clarify ? 81 : 82,
        suggestions: [], clarify_options: clarify ? [{ term: "sang-loc", label_vi: "Sàng lọc", query: body.text, topic_id: "sang-loc" }] : [] };
      return route.fulfill({ contentType: "text/event-stream", body:
        `event: answer\ndata: ${JSON.stringify({ text, citations: [], notice: clarify ? null : "Ưu tiên hồ sơ Test B2 vì thấp hơn trong chủ đề này." })}\n\nevent: final\ndata: ${JSON.stringify(final)}\n\n` });
    }
    if (path === "/chat/turns/active") return route.fulfill({ json: { item: null } });
    return route.fulfill({ json: {} });
  });
  await page.addInitScript(() => {
    localStorage.setItem("yhdp.actor.v1", JSON.stringify({ role: "learner", mode: "live", name: "Test", id: "adaptive-browser" }));
    localStorage.setItem("yhdp.session", JSON.stringify({ access_token: "local-browser-test", refresh_token: "local-browser-refresh" }));
  });
  await page.goto("/hoi-dap");
  await expect(page.locator(".teaching-profile")).toHaveCount(0);
  await expect(page.getByLabel("Nạp hồ sơ năng lực JSON")).toHaveCount(0);
  await expect(page.getByLabel("Hồ sơ dùng để giảng")).toHaveCount(0);
  const input = page.locator(".conversation-panel textarea");
  await input.fill("Độ nhạy và lịch tiêm chủng?"); await page.getByRole('button', { name: 'Gửi câu hỏi', exact: true }).click();
  await page.getByRole("button", { name: "Sàng lọc", exact: true }).click();
  await page.getByText('Lưu ý về câu trả lời', { exact: true }).click();
  await expect(page.getByText("Ưu tiên hồ sơ Test B2 vì thấp hơn", { exact: false })).toBeVisible();
  expect(messages).toHaveLength(2);
  expect(messages[0].topic_id).toBeUndefined();
  expect(messages[1]).toMatchObject({ topic_id: "sang-loc", clarifies_message_id: 81 });
  for (const message of messages) expect(message.profile_kind).toBeUndefined();
  expect(profileRequests).toBe(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect(errors).toEqual([]);
  await page.screenshot({ path: testInfo.outputPath("adaptive-profile.png") });
});
