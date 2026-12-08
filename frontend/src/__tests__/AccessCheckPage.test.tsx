import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AccessCheckPage from "../pages/AccessCheckPage";
import { listRoutes, mockFetch } from "../test-utils/mockFetch";

test("submits the form and shows ALLOWED with the decision trace", async () => {
  const fetchMock = mockFetch({
    ...listRoutes,
    "POST /access-check": {
      allowed: true,
      reason: "allow",
      matches: [{ policy_id: 1, subject_type: "GROUP", subject_id: 1, depth: 1, effect: "ALLOW" }],
    },
  });
  render(<AccessCheckPage />);

  await screen.findByRole("option", { name: "alice" }); // dropdowns loaded
  await userEvent.click(screen.getByRole("button", { name: "Check access" }));

  // Correct request body: first user/resource preselected, default action, no device.
  const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST")!;
  expect(JSON.parse(post[1]!.body as string)).toEqual({ user_id: 1, resource_id: 1, action: "read", device_id: null });

  expect(await screen.findByRole("status")).toHaveTextContent("ALLOWED");
  const trace = screen.getByRole("table", { name: "decision trace" });
  const row = within(trace).getAllByRole("row")[1];
  expect(row).toHaveTextContent("group All-Employees");
  expect(row).toHaveTextContent("1 hop up");
  expect(row).toHaveTextContent("ALLOW");
});

test("shows DENIED with the reason when the device gate blocks access", async () => {
  const fetchMock = mockFetch({
    ...listRoutes,
    "POST /access-check": { allowed: false, reason: "device_not_compliant (state=ENROLLED)", matches: [] },
  });
  render(<AccessCheckPage />);

  await screen.findByRole("option", { name: "alice" });
  await userEvent.selectOptions(screen.getByLabelText("Resource"), "2");
  await userEvent.type(screen.getByLabelText("Device ID (optional)"), "7");
  await userEvent.click(screen.getByRole("button", { name: "Check access" }));

  const status = await screen.findByRole("status");
  expect(status).toHaveTextContent("DENIED");
  expect(status).toHaveTextContent("device_not_compliant (state=ENROLLED)");
  expect(screen.getByText(/No policies matched/)).toBeInTheDocument();

  const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST")!;
  expect(JSON.parse(post[1]!.body as string)).toMatchObject({ resource_id: 2, device_id: 7 });
});
