# AccessGraph

A small, self-contained identity, access-control, and device-compliance
engine. You describe an org as users, nested groups, resources, and
allow/deny policies; AccessGraph answers "can this user do this action
on this resource, right now, from this device" and tells you exactly
which rule made that decision.

It's not affiliated with any commercial product. It's built to explore
a genuinely hard part of identity and access management -- policy
evaluation over inherited group membership, with device posture folded
in -- using real algorithms and data structures rather than a handful
of `if` statements.

## Why this exists

Access control looks simple until you add nested groups. The moment a
user's permissions can come from a group, which comes from a parent
group, which comes from a grandparent group, "can Alice read this
file" turns into a graph traversal problem: walk the membership graph,
collect every policy that could apply, and resolve conflicts when a
broad group grants something a narrower group or the user explicitly
had revoked. Real directory and IAM products (Okta, JumpCloud, AWS
IAM, Google Workspace) all have some version of this evaluator at
their core. I built a minimal version of one from scratch to actually
understand the mechanics: cycle-safe graph traversal, conflict
resolution rules, a compliance state machine, and a tamper-evident
audit trail -- the boring-sounding infrastructure that security
products live or die on.

## What it does

- **Nested group inheritance.** Groups can have parent groups. A
  user's effective permissions include everything granted to any
  ancestor group, computed with a cycle-safe BFS (`app/graph.py`).
- **Policy evaluation with a real precedence model.** Default deny;
  explicit `DENY` always beats `ALLOW`, no matter how deeply nested;
  every decision returns a full trace of which policies were
  considered and why (`app/policy.py`).
- **Device-compliance gating.** Resources can be marked `high`
  sensitivity, in which case access additionally requires the
  requesting device to be in a `COMPLIANT` state -- modeled as an
  explicit finite-state machine (`app/device_fsm.py`), the same shape
  MDM enrollment lifecycles use in practice.
- **Tamper-evident audit log.** Every policy change and every access
  check (allowed or denied) is written to an append-only, SHA-256
  hash-chained log. Editing or deleting a row breaks the chain, and
  `/audit-log/verify` proves it (`app/audit.py`). Stored in SQLite
  locally, or in **DynamoDB** when deployed.
- **A small REST API** (FastAPI) over all of the above, plus a
  zero-setup demo script that runs the interesting scenarios end to
  end without needing a server.
- **A React web UI** (`frontend/`): browse users, groups and resources;
  run an access check and see allow/deny with the full decision trace;
  view the audit log and verify the hash chain with one click.
- **Serverless deploy**: the same FastAPI app runs on AWS Lambda behind
  API Gateway via Mangum, defined in an AWS SAM template.

## Architecture

```
 Local development                          Deployed on AWS
 -----------------                          ---------------
 React (Vite :5173)                         React build (any static host: S3+CloudFront, Vercel, ...)
      |  fetch + CORS                            |  fetch + CORS
      v                                          v
 FastAPI under uvicorn (:8000)              API Gateway (HTTP API)  ->  Lambda: Mangum -> same FastAPI app
      |                                          |                         |
      +-- SQLite: users/groups/policies/...      |                         +-- SQLite in /tmp (seeded per cold start)
      +-- SQLite: audit log (hash chain)         +-------------------------+-- DynamoDB: audit log (hash chain)
```

The backend code is identical in both columns; environment variables
pick the storage (`AUDIT_BACKEND`, `AUDIT_TABLE`, `DATABASE_URL`) and
the allowed browser origins (`CORS_ORIGINS`).

```
app/
  models.py          SQLAlchemy schema: User, Group, Resource, Device, Policy, AuditLog
  graph.py           Cycle-safe BFS over the group-parent graph + a version-stamped cache
  policy.py          Access-decision engine: gathers matching policies, applies precedence
  device_fsm.py      Explicit state machine for device enrollment/compliance
  audit.py           Hash-chained append-only log + verification; SQLite or DynamoDB storage
  main.py            FastAPI routes (incl. GET /users, /groups, /resources) + CORS
  lambda_handler.py  Mangum adapter: the Lambda entry point
  seed.py            A small realistic org used by the demo and for manual testing
scripts/
  demo.py            Runs the seed data through five access checks end to end, no server needed
tests/               24 pytest tests: graph, policy engine, FSM, audit log (SQLite + DynamoDB via moto),
                     API, CORS, and the Lambda handler
frontend/            React + Vite + TypeScript UI
  src/api.ts         Typed fetch wrapper for every endpoint the UI uses
  src/pages/         DirectoryPage, AccessCheckPage, AuditLogPage
  src/__tests__/     4 Jest + React Testing Library tests (fetch is mocked)
template.yaml        AWS SAM: DynamoDB table + Lambda + HTTP API
Makefile             SAM build step: bundles app/ with Linux wheels only
deploy.sh            sam build + sam deploy
```

### API endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/users`, `/groups`, `/resources` | List entities (users include direct `group_ids`, groups include `parent_ids`) |
| POST | `/users`, `/groups`, `/resources`, `/devices`, `/policies` | Create entities |
| POST | `/users/{id}/groups/{gid}`, `/groups/{id}/parent/{pid}` | Membership and hierarchy edges |
| POST | `/devices/{id}/transition` | Drive the device state machine |
| POST | `/access-check` | Decide allow/deny and return the decision trace |
| GET | `/audit-log`, `/audit-log/verify` | Read the chain (with hashes) / verify it |

### Audit log on DynamoDB

The hash-chain logic (`_hash_entry` and the verify loop) is shared; only
the storage differs. In DynamoDB every entry lives in one partition
(`chain_id = "default"`) with a numeric sort key `seq` (1, 2, 3, ...),
so one `Query` returns the chain in order. Appends use a **conditional
put** (`attribute_not_exists(seq)`): if two Lambda invocations race for
the same `seq`, one write is rejected, re-reads the new tail and
retries, so the chain can never fork or overwrite an entry.

### The permission-resolution algorithm

Given `(user, resource, action, device?)`:

1. If the resource is `high` sensitivity, check the device's state
   first. No device, unknown device, or a non-`COMPLIANT` device is an
   immediate deny -- this check happens before any policy lookup, so a
   compromised device can't be argued around by a generous policy.
2. BFS the group-parent graph starting from the user's direct group
   memberships, recording each reachable group and its distance
   (depth) from the user. The BFS tracks the shortest known distance to
   each node and only re-queues a node when a strictly shorter path is
   found, so a cycle in the group graph (which nothing prevents you
   from creating) terminates instead of looping.
3. Collect every policy attached to the user directly (depth 0) or to
   any reachable group (depth = BFS distance), where the action
   matches (or the policy is a wildcard `*`).
4. If any matching policy is a `DENY`, deny -- regardless of depth.
   Otherwise, if any is an `ALLOW`, allow. Otherwise, default deny.
5. Return the full list of matching policies (with subject, depth, and
   effect) alongside the decision, so "why was this denied" is always
   answerable without re-deriving it by hand.

### Design decisions worth defending in an interview

- **Deny-always-wins vs. most-specific-wins.** Some IAM systems resolve
  conflicts by specificity (closest group wins, deny or allow). I
  chose "any deny wins" instead, because it fails safe: a distant,
  broad `ALLOW` can never silently override a narrow, deliberate
  `DENY` that someone added on purpose. The trade-off is that you
  can't grant a specific exception back with a nearer `ALLOW` -- if you
  need that, the model would need an explicit priority field instead
  of relying purely on effect + depth.
- **Cache invalidation by version bump, not by key.** `MembershipCache`
  bumps a single version counter on any membership or hierarchy
  change and treats every previously cached result as stale. That's
  O(1) to invalidate and trivially correct, at the cost of being
  coarser than necessary -- changing one user's groups invalidates
  everyone's cached lookups, not just theirs. For a real directory
  with a large org this would need to be scoped (e.g. invalidate only
  the affected subtree), which is exactly the kind of thing I'd bring
  up as a "here's what I'd change for scale" answer.
- **Hash-chained audit log instead of a plain table.** A plain audit
  table can be edited or have rows deleted without leaving a trace.
  Chaining each entry's hash to the previous one means tampering with
  any entry breaks every hash after it, which `verify_chain()` detects
  in O(n). It doesn't prevent tampering (an attacker with DB write
  access could still recompute the whole chain), but it does mean
  tampering leaves unavoidable evidence for anyone re-verifying from a
  point they trust.
- **Only the audit log moved to DynamoDB.** It's the one piece that
  must survive Lambda cold starts and be shared by every concurrent
  instance; an append-only, ordered key-value shape also fits DynamoDB
  naturally. Moving the relational data (users, nested groups, policies)
  would mean redesigning the graph queries, so it stays in SQLite for
  now -- see Limitations.
- **SQLite over Postgres.** Kept the project runnable with zero
  external services. The schema and queries don't rely on
  anything SQLite-specific, so swapping the `DATABASE_URL` in
  `app/db.py` for a Postgres connection string is close to a one-line
  change.

## Running it locally

Prereqs: Python 3.11+, Node 20+.

```bash
# --- backend ---
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Option A: zero-setup demo (no server) -- seeds sample data and runs
# five access checks that exercise inheritance, explicit deny, and the
# device-compliance gate.
python -m scripts.demo

# Option B: run the API (load the sample org first so the UI has data)
python -m app.seed
uvicorn app.main:app --reload            # http://localhost:8000, docs at /docs

# --- frontend (second terminal) ---
cd frontend
npm install
npm run dev                              # http://localhost:5173
```

The frontend calls `http://localhost:8000` by default. To point it at
another API, set `VITE_API_URL` (e.g. in `frontend/.env.local`).

### Tests

```bash
pytest                       # 24 backend tests (DynamoDB is faked with moto -- no AWS needed)
cd frontend && npm test      # 4 Jest + React Testing Library tests
```

### Environment variables (backend)

| Variable | Default | Meaning |
|---|---|---|
| `AUDIT_BACKEND` | `sqlite` | `sqlite` or `dynamodb` |
| `AUDIT_TABLE` | -- | DynamoDB table name (required when `AUDIT_BACKEND=dynamodb`) |
| `DYNAMODB_ENDPOINT` | -- | Optional, e.g. `http://localhost:8001` for DynamoDB Local |
| `DATABASE_URL` | `sqlite:///./accessgraph.db` | SQLAlchemy URL for users/groups/policies |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated browser origins allowed to call the API |
| `SEED_ON_STARTUP` | unset | `1` loads the sample org at startup (used on Lambda) |

## Deploying to AWS

Prereqs: [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html)
and AWS credentials (`aws configure`). Docker is **not** required: the
Makefile downloads Linux (`manylinux2014_x86_64`) wheels directly, so a
build on macOS still produces a bundle Lambda can run.

```bash
./deploy.sh        # first run: `sam deploy --guided` asks for stack name/region and saves samconfig.toml
```

This creates the DynamoDB table, the Lambda function (with read/write
access to that table only) and an HTTP API. The stack output `ApiUrl`
is the API's base URL. Then build the frontend against it and host the
static `frontend/dist/` anywhere (S3 + CloudFront, Vercel, Netlify...):

```bash
cd frontend
VITE_API_URL=https://<id>.execute-api.<region>.amazonaws.com npm run build

# allow that site's origin through CORS and redeploy the API:
cd .. && ./deploy.sh https://your-frontend.example.com
```

To remove everything: `sam delete`.

## Limitations (read before relying on the deployed version)

- **Users, groups, resources, devices and policies are not durable on
  Lambda.** They live in SQLite under `/tmp`, which is per-instance and
  wiped on cold start; with `SeedOnStartup=1` each new instance starts
  from the sample org. Anything created through the API on Lambda can
  disappear, and two concurrent instances can disagree. Only the audit
  log (DynamoDB) is durable and shared. The fix is to move the
  relational data to a real database (RDS/Aurora Postgres via
  `DATABASE_URL`), which the code already supports.
- **Audit IDs reference ephemeral rows.** Because of the above, an
  audit entry like `{"user_id": 3}` on Lambda may refer to a user that
  no longer exists after a cold start.
- **No authentication.** The API and UI are open to anyone who can
  reach them -- fine for a demo, not for real data. Add an API Gateway
  authorizer (e.g. Cognito/JWT) before exposing it.
- **The hash chain is tamper-evident, not tamper-proof** (see the design
  notes above). On AWS, point-in-time recovery is enabled on the table;
  restricting who can `UpdateItem`/`DeleteItem` via IAM is the next step.

## Sample output

Running `python -m scripts.demo` produces something like:

```
--- 2. Bob tries prod-db from a COMPLIANT device (Engineering allows it,
       but Bob has an explicit per-user DENY -- deny wins over the
       inherited allow) ---
{
  "allowed": false,
  "reason": "explicit_deny",
  "matches": [
    {"policy_id": 2, "subject_type": "GROUP", "subject_id": 2, "depth": 0, "effect": "ALLOW"},
    {"policy_id": 4, "subject_type": "USER",  "subject_id": 2, "depth": 0, "effect": "DENY"}
  ]
}
```

## What I'd add next

- Scope cache invalidation to the affected user/subtree instead of a
  global version bump.
- Session/token issuance (short-lived signed tokens with an explicit
  revocation list) to simulate SSO login rather than passing a raw
  `user_id` on every call.
- A `priority` field on policies so a narrow `ALLOW` could deliberately
  override a broader `DENY` when that's actually the intent, instead
  of deny always winning unconditionally.
- Swap SQLite for Postgres and add proper migrations (Alembic) instead
  of `create_all`.
- Move users/groups/policies to Postgres so the Lambda deployment is
  fully durable (see Limitations).
- Visualize the group graph in the UI and highlight the path an
  `ALLOW`/`DENY` decision came from.

## Tech stack

Backend: Python, FastAPI, SQLAlchemy 2.0, Pydantic, SQLite, boto3/DynamoDB, Mangum, pytest, moto.
Frontend: React 19, TypeScript, Vite, Jest, React Testing Library.
Infra: AWS Lambda, API Gateway (HTTP API), DynamoDB, AWS SAM.
