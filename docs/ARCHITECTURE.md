# Architecture

## Components

```mermaid
flowchart TB
    subgraph tool["netrewind (Python 3.8)"]
        cli["cli.py<br/>Typer + Rich"]
        changes["changes.py<br/>YAML → validated changes → XML"]
        engine["engine.py<br/>transaction + rollback"]
        verify["verify.py<br/>health checks"]
        backup["backup.py<br/>snapshots + SHA-256"]
        client["netconf_client.py<br/>ncclient wrapper"]
        webex["webex.py<br/>REST client + retry"]
        history["history.py<br/>JSONL audit log"]
        mock["mock_device.py<br/>fake IOS XE (tests, --mock)"]
    end
    cli --> changes
    cli --> engine
    engine --> backup
    engine --> verify
    engine --> client
    engine --> webex
    engine --> history
    backup --> client
    verify --> client
    client -- "SSH :830 NETCONF" --> router[("Cisco IOS XE<br/>DevNet Cat8000V")]
    client -. "manager_factory" .-> mock
    webex -- "HTTPS POST /v1/messages" --> room[("Webex Teams room")]
```

| Module | Owner | Responsibility |
|--------|-------|----------------|
| `config.py` | Ken | Settings from `.env` / environment; secrets never in code |
| `netconf_client.py` | Christian | Session, capabilities, `get-config`, `get`, `edit-config`, `lock`; maps ncclient errors to tool errors |
| `backup.py` | Christian | Running-config snapshot → `backups/<host>_<UTC>_<CR>.xml` + checksum |
| `changes.py` | Christian | Change file parsing/validation; per-change payload, filter, removal and restore XML |
| `verify.py` | Christian | `interface_up` (ietf-interfaces) and `route_installed` (ietf-routing) checks |
| `engine.py` | Christian | The transaction and rollback logic below |
| `webex.py` | Ken | Webex REST client (429/5xx retry, clear 401/404 errors), incident formatting |
| `history.py` | Ken | `logs/change_history.jsonl`, per-run JSON report, log file |
| `cli.py` | Ken | Commands, progress output, exit codes |
| `mock_device.py` | Miko | ncclient-compatible fake IOS XE used by tests, Jenkins and `--mock` |
| `scripts/ci_notify.py` | Miko | Jenkins → Webex build status |

## Change transaction (sequence)

```mermaid
sequenceDiagram
    autonumber
    actor Eng as Engineer
    participant T as netrewind
    participant R as IOS XE (NETCONF)
    participant W as Webex Teams
    Eng->>T: apply change.yaml
    T->>T: validate YAML (IPs, masks, ≤ 3 changes)
    T->>R: <hello> - check :writable-running, :rollback-on-error
    T->>R: <lock target=running>
    T->>R: <get-config> native
    R-->>T: running-config
    T->>T: save backup + SHA-256
    loop each change (1..3)
        T->>R: <edit-config> merge, error-option=rollback-on-error
        alt rpc-error
            R-->>T: <rpc-error> "Device refused one or more commands"
            Note over T: failure → rollback
        else ok
            T->>R: <get-config> section filter (read-back)
        end
    end
    T->>R: <get> interfaces-state / routing-state (health checks)
    opt any failure
        loop touched sections, newest first
            T->>R: <edit-config> operation=replace (from backup) or remove
            T->>R: <get-config> section → compare with backup
        end
    end
    T->>R: <unlock>
    T->>T: append logs/change_history.jsonl
    T->>W: POST /v1/messages (success or incident)
    T-->>Eng: summary + exit code (0 / 2 / 3)
```

## Why the "hybrid snapshot" strategy

| Option | Pros | Cons | Decision |
|--------|------|------|----------|
| Candidate datastore + `confirmed-commit` | Device rolls back by itself if the client disappears | Disabled by default on IOS XE (`netconf-yang feature candidate-datastore`), changes how the whole device is managed; the *device*, not our script, performs the rollback | Future backlog FB-01 |
| Cisco `checkpoint` / `rollback` RPC (`cisco-ia`) | Full-config rollback in one call | IOS XE-specific, needs `archive` configured, not standard NETCONF | Rejected |
| Full `<copy-config>` / `replace` of the whole backup | Simple to explain | Can disrupt unrelated config, including the management session | Rejected |
| **Lock + backup + rollback-on-error + targeted section restore** | Standard RFC 6241 operations only; touches nothing it did not change; every restore verified | The tool must know each change's section (it does - each change type defines it) | **Chosen** |

## Failure handling

| Failure | Detected by | Result |
|---------|-------------|--------|
| Bad YAML / invalid IP / host bits set | `changes.py` before connecting | Exit 1, device untouched |
| Router unreachable / wrong password | `netconf_client.py` | Exit 1, device untouched |
| Datastore locked by someone else | `<lock>` rpc-error | `ABORTED`, device untouched |
| Device refuses a change | `<edit-config>` rpc-error | `ROLLED_BACK` (exit 2) |
| Change accepted but not stored as intended | read-back comparison | `ROLLED_BACK` (exit 2) |
| Change stored but network unhealthy | health check FAIL | `ROLLED_BACK` (exit 2) |
| Restore edit refused / section still differs | rollback verification | `ROLLBACK_FAILED` (exit 3), critical Webex alert, backup path in the message |
| Webex unreachable | `webex.py` | Run result unchanged; incident kept in `logs/` |

## Data models used

* `Cisco-IOS-XE-native` - `interface/Loopback`, `banner/motd`, `ip/route/ip-route-interface-forwarding-list`
* `ietf-interfaces` - `interfaces-state/interface/oper-status`
* `ietf-routing` - `routing-state/routing-instance/ribs/rib/routes/route/destination-prefix`
