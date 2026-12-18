/*
 * Playwright smoke test for the built SENTINEL UI (desktop + emulated mobile).
 *
 * This is a SMOKE test with explicit assertions. It is not a full QA pass:
 * it does not test keyboard-only use, screen readers, zoom, real touch devices,
 * session expiry timing, or visual correctness. See docs/MANUAL_QA.md.
 *
 * Needs: a running SENTINEL server on a DISPOSABLE database with
 *   ENVIRONMENT=development, DEMO_ENABLED=true, TRUSTED_ORIGINS including BASE_URL,
 *   one admin and one analyst account, and a built frontend (frontend/dist).
 * Install Playwright separately (it is not a project dependency):
 *   npm i --no-save playwright && npx playwright install chromium
 *
 * Usage:
 *   BASE_URL=http://127.0.0.1:8767 ADMIN_USER=admin ADMIN_PASSWORD=... \
 *   ANALYST_USER=ana ANALYST_PASSWORD=... node scripts/qa/playwright_smoke.js
 *
 * Log ingestion checks create a throw-away source (name "smoke-src-...") and push synthetic
 * events, then revoke it. The API key is kept in memory only and never printed.
 *
 * Exit code 0 = every check passed, 1 = at least one failed.
 * Never point this at real data: it logs in, seeds demo data and exports reports.
 */
const { chromium, devices, request: pwRequest } = require("playwright");

const BASE = process.env.BASE_URL || "http://127.0.0.1:8000";
const need = (k) => {
  if (!process.env[k]) throw new Error(`Set ${k}`);
  return process.env[k];
};
const ADMIN = [need("ADMIN_USER"), need("ADMIN_PASSWORD")];
const ANALYST = [need("ANALYST_USER"), need("ANALYST_PASSWORD")];

const results = [];
async function check(name, fn) {
  try {
    await fn();
    results.push([name, true, ""]);
    console.log(`PASS  ${name}`);
  } catch (e) {
    const msg = String(e.message || e).split("\n")[0];
    results.push([name, false, msg]);
    console.log(`FAIL  ${name}  -> ${msg}`);
  }
}
function assert(cond, msg) {
  if (!cond) throw new Error(msg);
}

const PAGES = [
  ["overview", "Overview"],
  ["events", "Security events"],
  ["alerts", "Threat alerts"],
  ["analytics", "Analytics"],
  ["reports", "Reports"],
  ["settings", "Settings"],
];

async function noOverflow(page) {
  const [sw, iw] = await page.evaluate(() => [
    document.documentElement.scrollWidth,
    window.innerWidth,
  ]);
  assert(sw <= iw + 1, `horizontal overflow: scrollWidth ${sw} > viewport ${iw}`);
}

async function login(page, [user, pass]) {
  await page.goto(BASE + "/login");
  await page.locator("form input").first().fill(user);
  await page.fill('input[type="password"]', pass);
  await page.click("form button.primary");
}

function watch(page, bag) {
  page.on("pageerror", (e) => bag.push("pageerror: " + e.message));
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    // Chromium logs every 4xx/5xx fetch as a generic console error with no URL.
    // API failures are judged by the response listener below (which knows the URL
    // and which ones are expected), so this generic line is skipped.
    if (/^Failed to load resource: the server responded with a status of \d+/.test(m.text())) return;
    bag.push("console: " + m.text());
  });
  page.on("response", (r) => {
    const u = r.url();
    if (!u.startsWith(BASE + "/api/") || r.status() < 400) return;
    // Expected failures: probing /auth/me before sign-in, the deliberate bad login,
    // and the deliberate analyst PATCH. Everything else is a problem.
    const expected =
      (u.endsWith("/api/auth/me") && r.status() === 401) ||
      (u.endsWith("/api/auth/login") && r.status() === 401) ||
      (/\/api\/alerts\/\d+$/.test(u) && r.request().method() === "PATCH" && r.status() === 403) ||
      (u.includes("/api/overview") && r.status() === 401) ||
      (u.includes("/api/auth/logout") && r.status() === 401);
    if (!expected) bag.push(`api ${r.status()} ${r.request().method()} ${u}`);
  });
}

(async () => {
  const browser = await chromium.launch();
  const problems = [];

  // ---------- Desktop, admin ----------
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
  const page = await ctx.newPage();
  watch(page, problems);

  await check("desktop: wrong password shows a generic error and stays on /login", async () => {
    await login(page, [ADMIN[0], "definitely-wrong-password"]);
    await page.getByText("Invalid username or password").waitFor({ timeout: 8000 });
    assert(page.url().endsWith("/login"), "left /login after failed sign-in");
  });

  await check("desktop: admin can sign in and lands on /overview", async () => {
    await login(page, ADMIN);
    await page.waitForURL("**/overview", { timeout: 10000 });
  });

  await check("desktop: demo data can be seeded through the API as admin", async () => {
    const me = await (await page.request.get(BASE + "/api/auth/me")).json();
    const r = await page.request.post(BASE + "/api/demo/seed", {
      headers: { Origin: BASE, "X-CSRF-Token": me.csrf_token },
    });
    assert(r.ok(), "seed returned " + r.status());
  });

  await check("desktop: switching to the Demo dataset shows the demo banner", async () => {
    await page.reload();
    await page.selectOption('select[aria-label="Data source"]', "demo");
    await page.getByText("Synthetic events for an authorized local lab").waitFor({ timeout: 8000 });
  });

  for (const [path, title] of PAGES) {
    await check(`desktop: /${path} renders heading "${title}" without horizontal overflow`, async () => {
      await page.click(`nav a[href="/${path}"]`);
      await page.waitForURL("**/" + path, { timeout: 8000 });
      await page.locator("main h1").filter({ hasText: title }).first().waitFor({ timeout: 8000 });
      await page.waitForTimeout(600);
      await noOverflow(page);
    });
  }

  let firstAlertHref = "";
  await check("desktop: alert list opens an alert with evidence and history", async () => {
    await page.click('nav a[href="/alerts"]');
    const link = page.locator('a[href^="/alerts/"]').first();
    await link.waitFor({ timeout: 8000 });
    firstAlertHref = await link.getAttribute("href");
    await link.click();
    await page.getByText("Related evidence").waitFor({ timeout: 8000 });
    await page.getByText("Investigation history").waitFor({ timeout: 8000 });
  });

  await check("desktop: admin sees the investigation form on an alert", async () => {
    await page.getByRole("button", { name: /Save investigation/ }).waitFor({ timeout: 5000 });
  });

  await check("desktop: Reports page downloads a non-empty CSV", async () => {
    await page.click('nav a[href="/reports"]');
    const [dl] = await Promise.all([
      page.waitForEvent("download", { timeout: 15000 }),
      page.getByRole("button", { name: /Export CSV/ }).click(),
    ]);
    assert(/\.csv$/.test(dl.suggestedFilename()), "unexpected filename " + dl.suggestedFilename());
    const p = await dl.path();
    assert(require("fs").statSync(p).size > 100, "CSV is empty");
  });

  await check("desktop: Reports page downloads a PDF", async () => {
    const [dl] = await Promise.all([
      page.waitForEvent("download", { timeout: 15000 }),
      page.getByRole("button", { name: /Export PDF/ }).click(),
    ]);
    assert(/\.pdf$/.test(dl.suggestedFilename()), "unexpected filename " + dl.suggestedFilename());
    const head = require("fs").readFileSync(await dl.path()).subarray(0, 5).toString();
    assert(head === "%PDF-", "file does not start with %PDF-");
  });

  // ---------- Log ingestion: admin creates a source, an external system pushes events ----------
  // The key is held only in this variable. It is never printed.
  const SRC = "smoke-src-" + Date.now().toString(36);
  let ingestKey = "";
  const extId = "smoke-" + Date.now();
  const ingestBody = {
    events: [
      {
        external_id: extId,
        event_type: "login_failed",
        source_ip: "203.0.113.77",
        occurred_at: new Date().toISOString(),
        account: "smoke.user",
        reason: "smoke_test",
      },
    ],
  };
  // A clean client: Bearer header only, no browser cookies and no Origin header.
  const ext = await pwRequest.newContext({ baseURL: BASE });
  const push = (key, body = ingestBody) =>
    ext.post("/api/ingest/events", {
      headers: { Authorization: "Bearer " + key, "Content-Type": "application/json" },
      data: body,
    });

  await check("ingest: admin creates a log source in Settings and the API key is shown", async () => {
    await page.click('nav a[href="/settings"]');
    await page.getByText("Log sources", { exact: true }).first().waitFor({ timeout: 8000 });
    await page.locator("form", { hasText: "Source name" }).locator('input[name="name"]').fill(SRC);
    await page.getByRole("button", { name: /Create log source/ }).click();
    const code = page.locator(".key-reveal code");
    await code.waitFor({ timeout: 8000 });
    ingestKey = (await code.innerText()).trim();
    assert(ingestKey.startsWith("snt_") && ingestKey.length > 30, "key has an unexpected shape");
  });

  await check("ingest: an external client can push an event with that key (no cookie, no Origin)", async () => {
    assert(ingestKey, "no key from the previous step");
    const r = await push(ingestKey);
    assert(r.status() === 200, "expected 200, got " + r.status());
    const j = await r.json();
    assert(j.accepted === 1 && j.rejected === 0, "unexpected result " + JSON.stringify({ a: j.accepted, r: j.rejected }));
  });

  await check("ingest: sending the same event again is reported as a duplicate", async () => {
    const j = await (await push(ingestKey)).json();
    assert(j.accepted === 0 && j.duplicates === 1, "unexpected result " + JSON.stringify({ a: j.accepted, d: j.duplicates }));
  });

  await check("ingest: a malformed event is rejected on its own without echoing its value", async () => {
    const bad = { events: [{ ...ingestBody.events[0], external_id: extId + "-bad", source_ip: "999.9.9.9" }] };
    const r = await push(ingestKey, bad);
    const text = await r.text();
    assert(r.status() === 200, "expected 200, got " + r.status());
    assert(JSON.parse(text).rejected === 1, "event was not rejected");
    assert(!text.includes("999.9.9.9"), "response echoed the invalid value");
  });

  await check("ingest: a wrong key gets 401 and a browser-style call without Bearer is refused", async () => {
    const wrong = await push("snt_" + "x".repeat(43));
    assert(wrong.status() === 401, "wrong key returned " + wrong.status());
    const noAuth = await ext.post("/api/ingest/events", { data: ingestBody });
    assert([401, 403].includes(noAuth.status()), "no-auth call returned " + noAuth.status());
  });

  await check("ingest: the pushed event appears in Live events, labelled with its source", async () => {
    await page.selectOption('select[aria-label="Data source"]', "live");
    await page.click('nav a[href="/events"]');
    await page.getByText("via " + SRC).first().waitFor({ timeout: 10000 });
  });

  await check("ingest: after \"I saved it\" the key is gone from the page, even after a reload", async () => {
    await page.click('nav a[href="/settings"]');
    await page.getByText("Log sources", { exact: true }).first().waitFor({ timeout: 8000 });
    const btn = page.getByRole("button", { name: "I saved it" });
    if (await btn.count()) await btn.click();
    assert((await page.locator(".key-reveal").count()) === 0, "key box still visible");
    await page.reload();
    await page.getByText("Log sources", { exact: true }).first().waitFor({ timeout: 8000 });
    assert(!(await page.content()).includes(ingestKey), "full key is present in the page after reload");
    await page.getByText(SRC).first().waitFor({ timeout: 5000 });
  });

  await check("ingest: revoking the source makes its key stop working immediately", async () => {
    page.once("dialog", (d) => d.accept());
    await page.getByRole("button", { name: "Revoke " + SRC }).click();
    await page.getByText("Revoked").first().waitFor({ timeout: 8000 });
    const r = await push(ingestKey, { events: [{ ...ingestBody.events[0], external_id: extId + "-after" }] });
    assert(r.status() === 401, "revoked key returned " + r.status());
  });
  await ext.dispose();

  await check("desktop: sign out returns to /login and the API rejects the old session", async () => {
    await page.getByRole("button", { name: "Sign out" }).click();
    await page.waitForURL("**/login", { timeout: 8000 });
    const r = await page.request.get(BASE + "/api/overview");
    assert(r.status() === 401, "overview returned " + r.status() + " after logout");
  });

  await check("desktop: browser Back after sign out does not reveal a protected page", async () => {
    await page.goBack();
    await page.waitForTimeout(1200);
    assert(page.url().includes("/login"), "ended on " + page.url());
  });
  await ctx.close();

  // ---------- Desktop, analyst (read-only) ----------
  const actx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const apage = await actx.newPage();
  watch(apage, problems);
  await check("analyst: signs in", async () => {
    await login(apage, ANALYST);
    await apage.waitForURL("**/overview", { timeout: 10000 });
  });
  await check("analyst: alert page has no investigation form", async () => {
    assert(firstAlertHref, "no alert href captured earlier");
    await apage.selectOption('select[aria-label="Data source"]', "demo");
    await apage.goto(BASE + firstAlertHref);
    await apage.getByText("Related evidence").waitFor({ timeout: 8000 });
    const n = await apage.getByRole("button", { name: /Save investigation/ }).count();
    assert(n === 0, "Save investigation button is visible to an analyst");
  });
  await check("analyst: direct API call to change an alert is denied (403)", async () => {
    const me = await (await apage.request.get(BASE + "/api/auth/me")).json();
    const id = firstAlertHref.split("/").pop();
    const r = await apage.request.patch(BASE + "/api/alerts/" + id, {
      headers: { Origin: BASE, "X-CSRF-Token": me.csrf_token },
      data: { status: "resolved", note: "analyst attempt", expected_updated_at: "2020-01-01T00:00:00Z" },
    });
    assert(r.status() === 403, "expected 403, got " + r.status());
  });
  await check("analyst: Settings has no Log sources panel and the API denies source management (403)", async () => {
    await apage.goto(BASE + "/settings");
    await apage.locator("main h1").filter({ hasText: "Settings" }).first().waitFor({ timeout: 8000 });
    await apage.waitForTimeout(600);
    // exact: true matches the panel heading only; the info paragraph below mentions "log sources" for every role.
    assert((await apage.getByText("Log sources", { exact: true }).count()) === 0, "Log sources panel heading is visible to an analyst");
    assert((await apage.getByRole("button", { name: /Create log source/ }).count()) === 0, "Create log source button is visible to an analyst");
    const r = await apage.request.get(BASE + "/api/settings/ingest-sources");
    assert(r.status() === 403, "expected 403, got " + r.status());
  });
  await actx.close();

  // ---------- Emulated mobile, admin ----------
  const mctx = await browser.newContext({ ...devices["iPhone 13"] });
  const mpage = await mctx.newPage();
  watch(mpage, problems);
  await check("mobile (emulated iPhone 13): sign in and Overview has no horizontal overflow", async () => {
    await login(mpage, ADMIN);
    await mpage.waitForURL("**/overview", { timeout: 10000 });
    await mpage.selectOption('select[aria-label="Data source"]', "demo");
    await mpage.waitForTimeout(1000);
    await noOverflow(mpage);
  });
  await check("mobile: tapping the menu opens the drawer, choosing a link navigates and closes it", async () => {
    await mpage.getByRole("button", { name: "Open navigation" }).tap();
    await mpage.locator("aside.sidebar.show").waitFor({ timeout: 5000 });
    await mpage.locator('aside.sidebar nav a[href="/alerts"]').tap();
    await mpage.waitForURL("**/alerts", { timeout: 8000 });
    await mpage.waitForTimeout(500);
    assert((await mpage.locator("aside.sidebar.show").count()) === 0, "drawer stayed open");
  });
  await check("mobile: tapping the overlay closes the drawer", async () => {
    await mpage.getByRole("button", { name: "Open navigation" }).tap();
    await mpage.locator("aside.sidebar.show").waitFor({ timeout: 5000 });
    await mpage.getByRole("button", { name: "Close navigation" }).tap({ position: { x: 360, y: 400 } });
    await mpage.waitForTimeout(500);
    assert((await mpage.locator("aside.sidebar.show").count()) === 0, "drawer stayed open");
  });
  for (const [path] of PAGES) {
    await check(`mobile: /${path} has no horizontal overflow`, async () => {
      await mpage.goto(BASE + "/" + path);
      await mpage.waitForTimeout(1200);
      await noOverflow(mpage);
    });
  }
  await mctx.close();

  await check("no unexpected console errors, page errors or failed API calls during the run", async () => {
    assert(problems.length === 0, problems.slice(0, 3).join(" | "));
  });

  await browser.close();
  const failed = results.filter((r) => !r[1]);
  console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
  process.exit(failed.length ? 1 : 0);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
