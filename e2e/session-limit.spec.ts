import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";

test.use({ channel: "chrome" });
const examples = JSON.parse(readFileSync(new URL("../src/lib/demo/examples.json", import.meta.url), "utf8"));
const answer = (over: object) => ({ id: 2, role: "assistant", text: "130 đến dưới 140 mmHg. [1]", created_at: "2026-12-24T03:00:00Z", state: "answered",
  format: "text", citations: [], notice: null, trace_summary: null, clarify_options: [], searched: [], nearest_chapter: null, suggestions: [],
  helpful: null, understood: null, trace: [], ...over });

test("a long conversation suggests a new one; a question that is too long asks to shorten it", async ({ page }, testInfo) => {
  await page.route("**/api/health", route => route.fulfill({ json: { ok: true, mode: "real", service: "chat", model_provider: "scripted", demo_content: true } }));
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1", ""), method = route.request().method();
    if (path === "/me") return route.fulfill({ json: { ...examples.Me, diagnostic_prompt_dismissed: true } });
    if (path === "/home") return route.fulfill({ json: examples.Home });
    if (path === "/chat/sessions" && method === "POST") return route.fulfill({ json: { id: 43 } });
    if (path === "/chat/sessions/42/messages") return route.fulfill({ json: { next_cursor: null, items: [
      { ...answer({}), id: 1, role: "user", text: "Huyết áp mục tiêu là bao nhiêu?" }, answer({ session_limit: "history_trimmed" })] } });
    if (path === "/chat/sessions/43/messages" && method === "POST") return route.fulfill({ contentType: "text/event-stream", body:
      `event: final\ndata: ${JSON.stringify({ state: null, message_id: null, turn_status: "failed", error: { code: "context_budget_exceeded", message_vi: "Câu hỏi quá dài nên mình chưa xử lý được. Hãy rút gọn hoặc tách thành nhiều câu ngắn rồi gửi lại." } })}\n\n` });
    if (path === "/chat/turns/active") return route.fulfill({ json: { item: null } });
    return route.fulfill({ json: { items: [], next_cursor: null } });
  });
  await page.addInitScript(() => {
    localStorage.setItem("yhdp.actor.v1", JSON.stringify({ role: "learner", mode: "live", name: "Test", id: "limit-browser" }));
    localStorage.setItem("yhdp.session", JSON.stringify({ access_token: "local-browser-test", refresh_token: "local-browser-refresh" }));
  });
  await page.goto("/hoi-dap?s=42");
  const notice = page.getByRole("status").filter({ hasText: "Cuộc trò chuyện đã dài" });
  await expect(notice).toContainText("chuyển sang cuộc trò chuyện mới");
  await page.screenshot({ path: testInfo.outputPath("notice.png") });
  await notice.getByRole("button", { name: "Mở cuộc trò chuyện mới" }).click();
  await expect(page.getByText("Bạn muốn hiểu rõ điều gì hôm nay?")).toBeVisible();
  await expect(notice).toHaveCount(0);

  await page.getByRole("textbox", { name: "Câu hỏi của bạn" }).fill("Câu hỏi rất dài");
  await page.getByRole("button", { name: "Gửi câu hỏi" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "rút gọn" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Thử lại" })).toHaveCount(0); // it would fail the same way
  await expect(notice).toHaveCount(0);
});
