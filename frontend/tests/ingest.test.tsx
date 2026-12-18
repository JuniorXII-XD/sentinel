import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import * as client from "../src/api";
import { Auth, EventTable } from "../src/shared";
import SettingsPage from "../src/pages/SettingsPage";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const settings = {
  environment: "development",
  session_hours: 8,
  idle_minutes: 30,
  work_start: 7,
  work_end: 22,
  timezone: "Asia/Bangkok",
  demo_enabled: false,
  ingest: { max_batch: 100, max_age_days: 7, requests_per_minute: 60 },
  rules: [],
};
const source = {
  id: 3,
  name: "company-idp",
  key_prefix: "snt_AbCdEfGh",
  active: true,
  created_at: "2026-12-17T01:00:00Z",
  last_used_at: null,
  revoked_at: null,
  event_count: 42,
};

function renderSettings(role: "admin" | "analyst") {
  return render(
    <Auth.Provider
      value={{
        user: { id: 1, username: "u", role, is_active: true },
        setUser: () => {},
        demo: false,
        setDemo: () => {},
      }}
    >
      <SettingsPage />
    </Auth.Provider>,
  );
}

it("admins see log sources with the key prefix only, and the documented limits", async () => {
  vi.spyOn(client, "api").mockImplementation(async (path: string) => {
    if (path === "/settings/users") return [];
    if (path === "/settings/ingest-sources") return [source];
    return settings;
  });
  renderSettings("admin");
  expect(await screen.findByText("company-idp")).toBeTruthy();
  expect(screen.getByText("snt_AbCdEfGh…")).toBeTruthy();
  expect(screen.getByText("42")).toBeTruthy();
  expect(screen.getByText("Never")).toBeTruthy();
  expect(screen.getByText(/100 events per request/)).toBeTruthy();
});

it("analysts do not see log sources or ask for them", async () => {
  const mock = vi.spyOn(client, "api").mockResolvedValue(settings);
  renderSettings("analyst");
  await screen.findByText("Detection coverage");
  expect(screen.queryByText("Log sources")).toBeNull();
  expect(mock.mock.calls.some(([p]) => String(p).includes("ingest-sources"))).toBe(false);
});

it("creating a source shows the key once and dismissing removes it", async () => {
  const mock = vi.spyOn(client, "api").mockImplementation(async (path: string, opts?: RequestInit) => {
    if (path === "/settings/users") return [];
    if (path === "/settings/ingest-sources" && opts?.method === "POST")
      return { ...source, name: "new-src", api_key: "snt_SECRET_KEY_VALUE_123" };
    if (path === "/settings/ingest-sources") return [];
    return settings;
  });
  renderSettings("admin");
  await userEvent.type(await screen.findByLabelText("Source name"), "new-src");
  await userEvent.click(screen.getByRole("button", { name: /Create log source/ }));
  expect(await screen.findByText("snt_SECRET_KEY_VALUE_123")).toBeTruthy();
  const post = mock.mock.calls.find(([, o]) => o?.method === "POST");
  expect(JSON.parse(String(post?.[1]?.body))).toEqual({ name: "new-src" });
  await userEvent.click(screen.getByRole("button", { name: "I saved it" }));
  expect(screen.queryByText("snt_SECRET_KEY_VALUE_123")).toBeNull();
});

it("revoking asks for confirmation first", async () => {
  const mock = vi.spyOn(client, "api").mockImplementation(async (path: string) => {
    if (path === "/settings/users") return [];
    if (path === "/settings/ingest-sources") return [source];
    return settings;
  });
  const confirm = vi.spyOn(window, "confirm");
  renderSettings("admin");
  const button = await screen.findByRole("button", { name: "Revoke company-idp" });
  confirm.mockReturnValueOnce(false);
  await userEvent.click(button);
  expect(mock.mock.calls.some(([p]) => String(p).endsWith("/revoke"))).toBe(false);
  confirm.mockReturnValueOnce(true);
  await userEvent.click(button);
  await waitFor(() =>
    expect(mock.mock.calls.some(([p]) => p === "/settings/ingest-sources/3/revoke")).toBe(true),
  );
});

it("event rows name the log source that sent them", () => {
  render(
    <EventTable
      items={[
        {
          id: 9,
          event_type: "login_failed",
          source_ip: "203.0.113.7",
          user_id: null,
          occurred_at: "2026-12-17T01:00:00Z",
          metadata: { account: "somchai" },
          severity: "medium",
          is_demo: false,
          source: "company-idp",
        },
      ]}
    />,
  );
  expect(screen.getByText(/via company-idp/)).toBeTruthy();
});
