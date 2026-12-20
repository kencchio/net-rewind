# NetRewind ⏪

> **Ctrl+Z for your network.**

**NetRewind** is our *Automated Network Change Rollback Tool* - IT26210 (DEVASC) capstone project.

A Python tool that uses **NETCONF** to back up a Cisco IOS XE router's running-config
**before** a change, applies **three proposed configuration changes**, verifies them,
and - if any change fails or causes an error - **automatically rolls the device back
to its original state** and **logs the incident to a Webex Teams room**.

[![Jenkins](https://img.shields.io/badge/CI-Jenkins-D24939?logo=jenkins&logoColor=white)](Jenkinsfile)
![Python](https://img.shields.io/badge/python-3.8%2B-3776AB?logo=python&logoColor=white)
![NETCONF](https://img.shields.io/badge/NETCONF-RFC%206241-0A7BBB)

| Proponent | Scrum role | Technical ownership |
|-----------|-----------|---------------------|
| **Ken** | Scrum Leader | Project scaffold, Webex Teams integration, Rich CLI, documentation |
| **Christian** | Recorder / Lead Developer | NETCONF client, backups, change models, rollback engine |
| **Miko** | QA / Testing Engineer | Jenkins CI/CD pipeline, mock IOS XE device, unit + integration tests |

---

## What it does

```text
$ netrewind apply changes/demo_fail_device_reject.yaml
  • Connected (session 31), edits go to running, rollback-on-error supported
  • Locked the configuration (no other session can change it)
  • Backed up running-config to backups/devnetsandboxiosxec8k.cisco.com_20261217T060000Z_CR-1002.xml
  ✔ Change 1 applied and read back OK          (Loopback8102)
  ✔ Change 2 applied and read back OK          (MOTD banner)
  ✖ Device rejected change 3: inconsistent value: Device refused one or more commands
  ⚠ Failure detected - rolling back
  ✔ Rolled back change 3 (remove new)
  ✔ Rolled back change 2 (restore original)
  ✔ Rolled back change 1 (remove new)
  ⚠ 3 section(s) restored and verified against backup; full running-config identical to backup
  ✔ Posted result to Webex Teams
```

### Rollback strategy - "hybrid snapshot"

IOS XE edits the **running** datastore directly (the candidate datastore is off by
default), so the tool builds its own transaction around standard NETCONF operations.
If someone has switched the shared sandbox to candidate mode, NetRewind detects it and
edits `candidate` + `<commit>` instead; the steps stay the same.

1. **Lock** the configuration - no other session can change the device mid-change
   (a lock briefly held by another sandbox user is retried).
2. **Backup** the running-config (`<get-config>`), saved to disk with a SHA-256 checksum.
3. **Apply** each change with `<edit-config>` and `error-option rollback-on-error`
   (the device undoes a half-applied edit itself), then **read back** the section.
4. **Health checks** from operational state (`<get>`): interface is up, route is in the RIB.
5. On any failure, **restore only the touched sections**, newest first - `replace` with
   the backed-up copy, or `remove` if the section did not exist before.
6. **Verify** every restored section matches the backup exactly, **unlock**, log locally
   and post the incident to **Webex**.

Restoring sections (instead of replacing the whole config) means the tool never touches
configuration it did not change - including the management interface you are connected
through.  See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for diagrams.

## Architecture

```mermaid
flowchart LR
    Eng[Network engineer] -->|netrewind apply| CLI[Rich CLI]
    CLI --> Engine[Change engine]
    Engine --> YAML[(YAML change file)]
    Engine --> NC[NETCONF client<br/>ncclient]
    NC <-->|SSH :830<br/>NETCONF / YANG| R[Cisco IOS XE<br/>DevNet Cat8000V sandbox]
    Engine --> Bk[(backups/*.xml<br/>SHA-256)]
    Engine --> Hist[(logs/change_history.jsonl)]
    Engine --> WX[Webex notifier]
    WX -->|HTTPS REST<br/>POST /v1/messages| Webex[Webex Teams room]
    Dev[Developers] -->|git push / PR| GH[GitHub]
    GH -->|webhook| J[Jenkins]
    J -->|lint · tests · mock smoke run| J
    J -->|build status| Webex
```

## Quick start

```bash
git clone https://github.com/kencchio/net-rewind.git
cd net-rewind
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt && pip install -e .
cp .env.example .env            # then edit: sandbox username/password, Webex bot token + room ID

netrewind --mock apply changes/demo_success.yaml   # try it without a router
netrewind check                                    # test the real router + Webex
```

Sandbox setup: [docs/LAB_SETUP.md](docs/LAB_SETUP.md) · Webex bot: [docs/WEBEX_SETUP.md](docs/WEBEX_SETUP.md) ·
Jenkins: [docs/JENKINS_SETUP.md](docs/JENKINS_SETUP.md)

## Commands

| Command | Purpose |
|---------|---------|
| `netrewind check` | Open a NETCONF session, show key capabilities, test Webex access |
| `netrewind backup [--label X]` | Save the running-config to `backups/` |
| `netrewind plan FILE [--xml]` | Validate a change file and show the NETCONF payloads (offline) |
| `netrewind apply FILE [-y] [--no-notify]` | Backup → apply → verify → rollback on failure → log |
| `netrewind history [-n 10]` | Recent runs from the local change log |
| `netrewind notify-test` | Send a test message to the Webex room |

Global options: `--mock` (built-in fake IOS XE device), `--env-file PATH`, `-v`, `--version`.
`apply` exit codes: **0** success · **1** error/aborted · **2** rolled back · **3** rollback failed.

## Change files

```yaml
change_request:
  id: CR-1001
  title: Branch onboarding - loopback, banner and static route
  requested_by: Ken
changes:                       # at most three
  - type: loopback
    number: 8101
    ip: 10.81.1.1
    mask: 255.255.255.255
    description: NetRewind demo (CR-1001)
  - type: banner_motd
    text: "Authorized access only - changes tracked by NetRewind under CR-1001"
  - type: static_route
    prefix: 10.81.100.0
    mask: 255.255.255.0
    next_hop: Null0            # an IPv4 address, or Null0 / LoopbackN / GigabitEthernetN
verify:                        # optional post-change health checks
  - type: interface_up
    interface: Loopback8101
  - type: route_installed
    prefix: 10.81.100.0/24
```

| Demo file | What happens |
|-----------|--------------|
| `changes/demo_success.yaml` | All three changes applied and verified → kept |
| `changes/demo_fail_device_reject.yaml` | Route next hop is the loopback created by change 1, i.e. the router itself → **device rejects** change 3 → rollback |
| `changes/demo_fail_verification.yaml` | Route accepted but next hop unreachable → **health check fails** → rollback |

## Testing & CI/CD

```bash
flake8 netrewind tests scripts
pytest --cov=netrewind          # 122 tests, ~95 % coverage, no router needed
```

Tests run against `netrewind/mock_device.py`, an in-memory IOS XE fake that speaks the
ncclient API, enforces real device rules (overlapping IPs, next hop = self) and derives
operational state (interface status, RIB) from its config.  Jenkins runs
**Install → Lint → Unit Tests → Integration Tests (≥ 85 % coverage gate) → Mock Smoke Run**
on every push and posts the result to Webex.

## Project management

* Branching: GitHub Flow with a `dev` integration branch - see [CONTRIBUTING.md](CONTRIBUTING.md)
* Backlog, sprints and Definition of Done: [docs/BACKLOG.md](docs/BACKLOG.md)
* Stand-up minutes (Recorder): [docs/MEETING_NOTES.md](docs/MEETING_NOTES.md)

## Scope and limitations

* Targets Cisco IOS XE via the `Cisco-IOS-XE-native` model; demonstrated on the shared Cisco DevNet
  *Catalyst 8000V Always-On* sandbox.  Because that router is shared, demo objects use
  team-unique names (Loopback81xx, 10.81.x.x) and other users' changes may appear in backups.
* IPv4 only; three change types (loopback, MOTD banner, static route); one device per run.
* Credentials are read from a local `.env` file - suitable for a lab, not a production secrets vault.
* SSH host-key checking is off by default for the lab (`NETCONF_HOSTKEY_VERIFY`).

## License

MIT - see [LICENSE](LICENSE).
