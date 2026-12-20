# Demo Runbook (video, 5-10 minutes)

Rehearse with this list at least twice on the DevNet Catalyst 8000V sandbox.  The rubric gives the live demo
**25 %** and asks for undeniable proof, so every step below shows something on screen.

## Before recording

- [ ] Sandbox launched less than 30 min ago, fresh credentials in `.env`, `netrewind check` all green (both Webex lines ✔)
- [ ] Loopback8101-8103 and 10.81.x.x free; original banner text noted - see LAB_SETUP §3-5
- [ ] Backup sandbox reserved (or at least known to launch) in case the Always-On lab misbehaves
- [ ] Windows arranged: **terminal (tool)** · **SSH to router** · **Webex room** · browser (GitHub/Jenkins)
- [ ] Terminal font ≥ 16 pt, dark theme, window ≥ 120 columns
- [ ] `rm -rf logs/* backups/*` (keep `.gitkeep`) so `history` is clean

## Suggested running order

| # | Segment (speaker) | Time | On screen |
|---|-------------------|------|-----------|
| 1 | Intro, value proposition, roles (Ken) | 0:45 | Title slide / README |
| 2 | Agile journey: backlog board, sprints, stand-ups in Webex (Ken) | 1:00 | GitHub Projects board, `docs/BACKLOG.md`, meeting notes |
| 3 | GitHub collaboration: branches, a reviewed PR, the merge conflict we solved (Christian) | 1:00 | Network graph, PR conversation |
| 4 | Code glimpse - NETCONF client + rollback (Christian) | 1:00 | `engine.py::_rollback`, `changes.py::restore_xml` |
| 5 | Code glimpse - Webex notifier, CLI (Ken) | 0:45 | `webex.py::_request` retry logic |
| 6 | Code glimpse - mock device + tests + Jenkinsfile (Miko) | 1:00 | `mock_device.py`, `test_engine.py` |
| 7 | **Live demo** (all) | 3:00 | see below |
| 8 | Obstacle we overcame + wrap-up (Miko) | 0:45 | |

## Live demo script

1. **Baseline** - router: `show running-config | section Loopback81|banner motd` and
   `show running-config | include ip route 10.81`
2. **Plan** - `netrewind plan changes/demo_success.yaml --xml` (show the YANG payload)
3. **Success** - `netrewind apply changes/demo_success.yaml`
   → router: Loopback8101, the new banner and the Null0 route appear; `show ip route static`
   → Webex: ✅ *Change applied successfully*
4. **Device rejects a change** - `netrewind apply changes/demo_fail_device_reject.yaml`
   → watch changes 1-2 apply, change 3 rejected, rollback ✔ ✔ ✔
   → router: Loopback8102 is **gone**, banner is **back** to step 3's text
   → Webex: ⚠️ *INCIDENT … rolled back* with the device error and backup file name
5. **Health check fails** - `netrewind apply changes/demo_fail_verification.yaml`
   → all three changes accepted, `route_installed` FAIL, rollback
   → router: `show ip route 10.81.250.0` → *not in table*, Loopback8103 gone
6. **Audit trail** - `netrewind history` and open one `logs/reports/*.json`
7. **CI/CD** - push a one-line change, Jenkins builds (stages green), Webex shows the build message

## If something goes wrong while recording

* Device-reject file is **accepted** by your IOS XE version → replace change 3 with a
  second loopback that reuses change 1's address - IOS XE always refuses overlapping
  interface addresses:
  ```yaml
  - type: loopback
    number: 8104
    ip: 10.81.2.1           # same as Loopback8102 → "overlaps with Loopback8102"
  ```
  Test this during rehearsal (Sprint 3), not on recording day.
* Webex message missing → `netrewind notify-test`; check the bot is in the room.
* Lock error → another sandbox user is changing the router; wait a minute and rerun.
* Sandbox unusable → switch `.env` to the backup sandbox; the demo files work unchanged.
