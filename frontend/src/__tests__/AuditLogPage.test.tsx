import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AuditLogPage from "../pages/AuditLogPage";
import { mockFetch } from "../test-utils/mockFetch";

const entry = (id: number, action: string) => ({
  id, ts: "2026-12-08T10:00:00", actor: "api", action, detail: "{}",
  prev_hash: "a".repeat(64), hash: "b".repeat(64),
});

test("Verify chain reports a broken chain and highlights the tampered row", async () => {
  mockFetch({
    "GET /audit-log": [entry(1, "create_user"), entry(2, "access_check")],
    "GET /audit-log/verify": { ok: false, broken_at: 2 },
  });
  render(<AuditLogPage />);

  expect(await screen.findByText("create_user")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Verify chain" }));

  expect(await screen.findByRole("status")).toHaveTextContent("Chain broken at entry #2");
  expect(screen.getByText("access_check").closest("tr")).toHaveClass("broken");
  expect(screen.getByText("create_user").closest("tr")).not.toHaveClass("broken");
});
