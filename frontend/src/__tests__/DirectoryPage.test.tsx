import { render, screen, within } from "@testing-library/react";
import DirectoryPage from "../pages/DirectoryPage";
import { listRoutes, mockFetch } from "../test-utils/mockFetch";

test("lists users, groups and resources with IDs resolved to group names", async () => {
  mockFetch(listRoutes);
  render(<DirectoryPage />);

  const usersTable = await screen.findByRole("table", { name: "users" });
  const aliceRow = within(usersTable).getByText("alice").closest("tr")!;
  expect(aliceRow).toHaveTextContent("Engineering"); // group_ids [2] -> name

  const groupsTable = screen.getByRole("table", { name: "groups" });
  expect(within(groupsTable).getByText("Engineering").closest("tr")).toHaveTextContent("All-Employees"); // parent

  const resourcesTable = screen.getByRole("table", { name: "resources" });
  expect(within(resourcesTable).getByText("prod-db").closest("tr")).toHaveTextContent("high");
});
