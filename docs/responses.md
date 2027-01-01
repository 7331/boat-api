# What every method returns

Each JSON block is an example of Boat's reply, with made-up IDs and numbers. Real replies hold more fields. The library drops the ones that aren't on its models, and the examples leave them out.

In Python the names are in snake_case: `memoryGB` is `memory_gb`. Money and percentages are `Decimal`. Times are `datetime`, or `str` if Boat sends something that isn't a time. A field Boat left out is `None`, or `False` for some yes/no fields. States and statuses are plain strings, and [enums.py](../boat_api/enums.py) has the known values to compare them with.

A test sends every example through its method, so this page can't get out of step with the code.

## Sandboxes

### `list_sandboxes`

`GET /sandboxes` returns `SandboxPage`: the whole reply. Read `page.sandboxes`, and pass `page.page_info.next_cursor` as the next `cursor` while `has_more` is true.

```json
{
  "ok": true,
  "type": "sandbox.list",
  "sandboxes": [
    {"id": "bx_23456789", "name": "web-1", "state": "ready", "type": "default", "ip": "203.0.113.10"}
  ],
  "pageInfo": {"nextCursor": "cur_2", "hasMore": true, "limit": 1}
}
```

### `fetch_sandbox`

`GET /sandboxes/{sandbox_id}` returns `Sandbox`: the `sandbox` part.

```json
{
  "ok": true,
  "type": "sandbox.info",
  "sandbox": {
    "id": "bx_23456789",
    "name": "web-1",
    "state": "ready",
    "type": "default",
    "vcpu": 4,
    "memoryGB": 8,
    "billingMultiplier": 1,
    "ip": "203.0.113.10",
    "url": "https://web-1.example.com",
    "error": null,
    "health": "ok",
    "setupStatus": "done",
    "labels": {"team": "web"},
    "ttlSeconds": 3600,
    "snapshots": true,
    "monitoring": true,
    "createdAt": "2026-12-01T12:00:00Z",
    "updatedAt": "2026-12-01T12:01:00Z",
    "archiveAfter": "2026-12-01T13:00:00Z"
  }
}
```

### `create_sandbox`

`POST /sandboxes` returns `CreateSandboxReply`: the whole reply. Keep `reply.sandbox.id`. The sandbox isn't ready yet and has no `ip`.

```json
{
  "ok": true,
  "type": "sandbox.created",
  "status": "provisioning",
  "ttlSeconds": 3600,
  "sandbox": {"id": "bx_23456789", "name": "web-1", "state": "provisioning", "type": "default", "ip": null}
}
```

### `update_sandbox`

`PATCH /sandboxes/{sandbox_id}` returns `Sandbox`: the `sandbox` part, with the change in it.

```json
{
  "ok": true,
  "type": "sandbox.info",
  "sandbox": {"id": "bx_23456789", "name": "web-1", "state": "ready", "ttlSeconds": 7200}
}
```

### `stop_sandbox`

`POST /sandboxes/{sandbox_id}/stop` returns `SandboxActionReply`: the whole reply. The stop is still running: call `fetch_sandbox` until the state is `archived`.

```json
{
  "ok": true,
  "type": "sandbox.stopping",
  "id": "bx_23456789",
  "status": "archiving",
  "sandbox": {"id": "bx_23456789", "name": "web-1", "state": "archiving"}
}
```

### `resume_sandbox`

`POST /sandboxes/{sandbox_id}/resume` returns `SandboxActionReply`: the whole reply. Wait until the sandbox is ready, as after a create.

```json
{
  "ok": true,
  "type": "sandbox.resuming",
  "id": "bx_23456789",
  "status": "resuming",
  "sandbox": {"id": "bx_23456789", "name": "web-1", "state": "provisioning"}
}
```

### `recover_sandbox`

`POST /sandboxes/{sandbox_id}/recover` returns `RecoverSandboxReply`: the whole reply. The work goes on in the background.

```json
{
  "ok": true,
  "type": "sandbox.recovering",
  "status": "recovering",
  "message": "The sandbox is being recovered."
}
```

### `delete_sandbox`

`DELETE /sandboxes/{sandbox_id}` returns `DeletionOperation | None`: the `operation` part. It is `None` when Boat accepted the delete without saying more. Keep `operation.id` if you want to know when it is done.

```json
{
  "ok": true,
  "type": "sandbox.deleting",
  "operation": {
    "id": "bdop_00000001",
    "kind": "sandbox",
    "targetId": "bx_23456789",
    "reason": "explicit",
    "status": "pending",
    "attemptCount": 0,
    "requestedAt": "2026-12-01T12:30:00Z",
    "completedAt": null
  }
}
```

### `fetch_deletion_operation`

`GET /deletion-operations/{operation_id}` returns `DeletionOperation`: the `operation` part. The deletion is done when `status` is `completed`.

```json
{
  "ok": true,
  "type": "deletion.operation",
  "operation": {
    "id": "bdop_00000001",
    "kind": "sandbox",
    "targetId": "bx_23456789",
    "reason": "explicit",
    "status": "completed",
    "stage": "completed",
    "attemptCount": 1,
    "requestedAt": "2026-12-01T12:30:00Z",
    "completedAt": "2026-12-01T12:35:00Z"
  }
}
```

### `fetch_network_policy`

`GET /sandboxes/{sandbox_id}/network` returns `SandboxNetwork`: the `network` part. Boat sends `inboundAllow` and `httpsAllow` only when you pass `include="inboundAllow,httpsAllow"`.

```json
{
  "ok": true,
  "type": "network.info",
  "network": {
    "mode": "allow",
    "allow": ["github.com", "registry.npmjs.org"],
    "inbound": "boat-only",
    "inboundAllow": ["192.0.2.7"],
    "httpsAllow": [],
    "status": "enforced",
    "updatedAt": "2026-12-01T12:00:00Z"
  }
}
```

### `update_network_policy`

`PUT /sandboxes/{sandbox_id}/network` returns `SandboxNetwork`: the `network` part. While `status` is `pending`, Boat is still applying the change.

```json
{
  "ok": true,
  "type": "network.updated",
  "network": {
    "mode": "deny",
    "allow": [],
    "inbound": "boat-only",
    "status": "pending",
    "pendingReason": "host",
    "updatedAt": "2026-12-01T12:05:00Z"
  }
}
```

## Commands

### `run_command`

`POST /sandboxes/{sandbox_id}/commands` returns `CommandResult`: the whole reply. Look at `exit_code` and `timed_out`: a command that failed doesn't raise.

```json
{
  "ok": true,
  "success": true,
  "commandId": "cmd_00000001",
  "exitCode": 0,
  "signal": null,
  "oomKilled": false,
  "stdout": "hello\n",
  "stderr": "",
  "stdoutTruncated": false,
  "stderrTruncated": false,
  "timedOut": false,
  "cwd": "/home/user"
}
```

## Snapshots

### `list_saved_snapshots`

`GET /saved-snapshots` returns `SavedSnapshotListReply`: the whole reply. `allowance` says how many snapshots the plan includes and what the extra ones cost. Boat sends `starts` only when you pass `include="starts"`.

```json
{
  "ok": true,
  "snapshots": [
    {
      "name": "web-base",
      "status": "ready",
      "sourceSandboxId": "bx_23456789",
      "snapshotId": "snap_00000001",
      "type": "default",
      "sizeBytes": 1073741824,
      "createdAt": "2026-12-01T12:20:00Z",
      "starts": 3
    }
  ],
  "allowance": {
    "org": null,
    "orgName": null,
    "included": 10,
    "used": 1,
    "extra": 0,
    "extraMonthlyDollars": 0,
    "extraDailyDollars": 0
  }
}
```

### `fetch_saved_snapshot`

`GET /saved-snapshots/{name}` returns `SavedSnapshot`: the `snapshot` part.

```json
{
  "ok": true,
  "snapshot": {
    "name": "web-base",
    "status": "ready",
    "sourceSandboxId": "bx_23456789",
    "snapshotId": "snap_00000001",
    "type": "default",
    "sizeBytes": 1073741824,
    "createdAt": "2026-12-01T12:20:00Z"
  }
}
```

### `save_snapshot`

`POST /saved-snapshots` returns `SavedSnapshot`: the `snapshot` part. The save is still running: call `fetch_saved_snapshot` until the status is `ready` or `failed`.

```json
{
  "ok": true,
  "status": "saving",
  "snapshot": {
    "name": "web-base",
    "status": "saving",
    "sourceSandboxId": "bx_23456789",
    "type": "default",
    "createdAt": "2026-12-01T12:20:00Z"
  }
}
```

### `delete_saved_snapshot`

`DELETE /saved-snapshots/{name}` returns `DeleteSavedSnapshotReply`: the whole reply.

```json
{
  "ok": true,
  "name": "web-base",
  "status": "deleted"
}
```

## Billing

### `fetch_limits`

`GET /limits` returns `Limits`: the whole reply. When `can_start` is false, `start_blocked_reason` can say why.

```json
{
  "ok": true,
  "type": "limits.info",
  "canStart": true,
  "activeSandboxes": 1,
  "maxActiveSandboxes": 100,
  "maxCreationRequestsPerMinute": 10,
  "maxCreationRequestsPerDay": null,
  "sandboxPlanKey": "box_20",
  "sandboxPlanDollars": 20,
  "billingStatus": "active",
  "wallet": {"balanceDollars": 52.4},
  "planIncluded": {"vmHours": 555.56, "vmHoursRemaining": 312.7, "periodEnd": "2027-01-01T00:00:00Z"},
  "overagePrices": {"vmHourDollars": 0.036, "savedSnapshotDayDollars": 0.0448},
  "machineTypes": [
    {"type": "default", "available": true, "reason": null},
    {"type": "xlarge", "available": false, "reason": "needs the $250/month plan or higher"}
  ]
}
```

### `fetch_sandbox_usage`

`GET /sandboxes/{sandbox_id}/usage` returns `SandboxUsage`: the whole reply. Boat sends the fields from `labels` down only when you name them in `include`.

```json
{
  "ok": true,
  "type": "sandbox.usage",
  "sandboxId": "bx_23456789",
  "sandboxType": "default",
  "billingMultiplier": 1,
  "since": "2026-12-01T00:00:00Z",
  "until": "2026-12-14T09:30:00Z",
  "seconds": 4980,
  "dollars": 0.0498,
  "secondsPerDollar": 100000,
  "running": false,
  "labels": {"team": "web"},
  "deletedAt": null,
  "peakMemoryBytes": 3221225472,
  "peakCpu": 97.4,
  "oomKills": 0
}
```

### `fetch_usage_by_label`

`GET /usage` returns `UsageByLabel`: the whole reply. Pass `group_by="label:team"` to group by the label `team`. The group with `value` `None` holds the sandboxes without that label.

```json
{
  "ok": true,
  "type": "usage.by_label",
  "groupBy": "label:team",
  "since": "2026-12-01T00:00:00Z",
  "until": "2026-12-06T12:00:00Z",
  "secondsPerDollar": 100000,
  "groups": [
    {"value": "web", "sandboxes": 120, "seconds": 691200, "dollars": 6.912, "hours": 192},
    {"value": null, "sandboxes": 2, "seconds": 7200, "dollars": 0.072, "hours": 2}
  ],
  "total": {"sandboxes": 122, "seconds": 698400, "dollars": 6.984, "hours": 194},
  "hasMore": false
}
```

### `fetch_sandbox_costs`

`GET /sandboxes/costs` returns `SandboxCosts`: the whole reply, for this calendar month in UTC. `sandboxes` holds the 100 most expensive ones, `others` the rest together and `deleted` the deleted ones. Snapshots aren't in these numbers.

```json
{
  "ok": true,
  "type": "sandbox.costs",
  "since": "2026-12-01T00:00:00Z",
  "until": "2026-12-05T09:30:00Z",
  "seconds": 2520000,
  "dollars": 25.2,
  "sandboxes": [
    {
      "id": "bx_23456789",
      "name": "web-1",
      "state": "ready",
      "type": "default",
      "cost": {"since": "2026-12-01T00:00:00Z", "seconds": 360000, "dollars": 3.6}
    }
  ],
  "others": {"count": 0, "seconds": 0, "dollars": 0},
  "deleted": {"count": 37, "seconds": 2160000, "dollars": 21.6}
}
```

### `fetch_sandbox_metrics`

`GET /sandboxes/{sandbox_id}/metrics` returns `SandboxMetrics`: the whole reply. `window` is `"1h"`, `"24h"` (Boat's default) or `"1w"`. `ts` is in milliseconds since 1970.

```json
{
  "ok": true,
  "type": "sandbox.metrics",
  "range": "1h",
  "series": [
    {
      "ts": 1796558400000,
      "cpuPct": 12.5,
      "memPct": 31.2,
      "diskPct": 18.4,
      "ioPct": 0,
      "memUsedMB": 2496,
      "memTotalMB": 7940,
      "diskUsedGB": 9.2,
      "diskTotalGB": 50
    }
  ],
  "current": {"ts": 1796558400000, "cpuPct": 12.5, "memPct": 31.2, "ioPct": 0}
}
```

## Errors

### `parse_error_envelope`

Every method raises `httpx2.HTTPStatusError` when Boat answers with an error. `parse_error_envelope(response=error.response)` returns `ErrorEnvelope | None`: the whole body, or `None` when it isn't Boat's JSON.

```json
{
  "ok": false,
  "type": "sandbox.error",
  "status": 404,
  "code": "not_found",
  "message": "Sandbox not found.",
  "requestId": "req_00000001"
}
```
