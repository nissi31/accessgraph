// Test helper: replace global fetch with a fake that answers by
// "METHOD /path". Returns the jest mock so tests can inspect calls.
type Routes = Record<string, unknown>;

export function mockFetch(routes: Routes) {
  const fn = jest.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace("http://api.test", "");
    const key = `${init?.method ?? "GET"} ${path}`;
    if (!(key in routes)) throw new Error(`unexpected request: ${key}`);
    return { ok: true, status: 200, json: async () => routes[key], text: async () => "" } as Response;
  });
  global.fetch = fn as unknown as typeof fetch;
  return fn;
}

// Shared sample org (mirrors app/seed.py).
export const users = [
  { id: 1, username: "alice", email: "alice@example.com", group_ids: [2] },
  { id: 2, username: "bob", email: "bob@example.com", group_ids: [2] },
];
export const groups = [
  { id: 1, name: "All-Employees", description: "", parent_ids: [] },
  { id: 2, name: "Engineering", description: "", parent_ids: [1] },
];
export const resources = [
  { id: 1, name: "wiki", sensitivity: "low" },
  { id: 2, name: "prod-db", sensitivity: "high" },
];
export const listRoutes = { "GET /users": users, "GET /groups": groups, "GET /resources": resources };
