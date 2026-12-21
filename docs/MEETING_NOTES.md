# Meeting Notes (kept by the Recorder - Christian)

Add a new entry at the **top** after every stand-up, review or retrospective.
These notes feed the *Team Dynamics & Agile Process* section of the report and the
*Overcoming Obstacles* part of the video, so record problems and how they were solved.

---

### 2026-12-21 - Sprint 3 - Review / Retro (release v1.0.0 and first CI run)
**Attendees:** Ken, Christian, Miko · **Channel:** GitHub pull requests and team messages
(Times are UTC, as GitHub shows them.)

| Member | Done since last meeting | Doing next | Blockers |
|--------|------------------------|------------|----------|
| Ken | Repo setup (default branch, branch protection, the 10 issues and the board); opened #1, #13, #18 and #20 (scaffold, Webex notifier, CLI, README and runbook), then #21 (pre-release fixes) and #22 (release, dev to main); pushed #14, #15 and #17 on Christian's behalf (see his row); resolved the #13 merge conflict in 8ce4db2; approved #12, #16 and #19; merged #1, #12, #16 and #19 | Webex bot token and room ID for Christian | - |
| Christian | #14 (NETCONF client and backups), #15 (change files) and #17 (change engine with rollback) are Christian's work, committed and opened by Ken on his behalf (the commit author is Christian); approved and merged #21 and #22; published release v1.0.0; set up Jenkins on the DEVASC VM; first green build (dev #3, 146 tests passed); answered Miko's review questions on #13, #17 and #18; opened #23 (Jenkins guide fixes) | Real Webex credentials in Jenkins; a green and a deliberately red build with their Webex messages; screenshots; video segments | Ken's bot token and room ID |
| Miko | Opened #12 (Jenkins pipeline), #16 (in-memory IOS XE device) and #19 (integration stage, 85% coverage gate, smoke run); merged #13, #14, #15, #17, #18 and #20; approved #13, #17 and #18 with written comments | Sandbox rehearsal of `netrewind check` and the three demo files (not yet recorded in these notes) | Jenkins was offline on 2026-12-20, so his reviews had no CI result |

**Decisions:**
- Release order: #21 into dev, then #22 from dev into main, then tag v1.0.0 on main (merge commit e4864a5).
- A health check that returns UNKNOWN (the router gives no operational data) only warns and keeps the change; the read-back after each edit still verifies the config. Confirmed in the review of #17 and already documented in `verify.py` and `LAB_SETUP.md`.
- CI uses the mock device only; Jenkins gets no `NETCONF_*` credentials.

**Problems & resolutions** (bugs, merge conflicts, team issues):
- **Merged with review points open.** #1 was merged on 2026-12-17 at 18:31 while its review still requested changes. The open points (the host-key flag silently turned checking off on a typo, and no range check on the port) were fixed in #21 before the release, with tests.
- **Merge conflict in `exceptions.py` (#13).** This was the conflict planned in the sprint guide: #13 and #14 both added a block at the end of `exceptions.py`, and #14 merged first. Ken resolved it in the merge commit 8ce4db2 by keeping both the NETCONF errors and `WebexError`; Miko checked the resolution in his review.
- **Reviewer swaps.** Miko reviewed #13, #18 and #20 instead of Christian while Christian was away.
- **No CI during the merge window.** #12 to #20 were merged between 17:58 and 19:37 on 2026-12-20 while Jenkins was offline, so none of them had a CI result. Miko asked on #13, #17 and #18 for a green build on dev. Jenkins first ran on 2026-12-21, and dev at 549492f is green (build #3).
- **Credential IDs did not match.** `WEBEX_SETUP.md` used different IDs from the Jenkinsfile; corrected in #21.
- **Second Jenkins guide.** An updated Jenkins guide had been added at the repository root; moved back into `docs/JENKINS_SETUP.md` in #21.
- **First Jenkins run, 2026-12-21.** Four setup problems, documented in #23:
  1. The VM's Docker 19.03.8 could not start containers (EPERM, seccomp `clone3`); `docker.io`, `runc` and `containerd` were upgraded.
  2. The Jenkins image had no `docker` command (exit code 127); fixed by installing `docker-cli`.
  3. Anonymous GitHub access hit its limit of 60 requests an hour and builds stalled; fixed with a read-only token.
  4. The VM's browser could not draw Jenkins's buttons; Jenkins is now opened from the host through a port forward.

**Action items:**
- [ ] (Ken) send the Webex bot token and room ID to Christian, privately
- [ ] (Christian) put the real values into Jenkins and rebuild `dev`; keep the Webex SUCCESS message
- [ ] (Christian) run a deliberately red build on a throw-away branch; keep the FAILURE message and screenshots; delete the branch
- [ ] (Christian) Insights screenshots (Network, Contributors) and the video segments
- [ ] (Miko) rehearse `netrewind check` and the three demo files on the sandbox at least twice
- [x] (Ken) review and merge #23 and #24

---

## Template

### YYYY-MM-DD - Sprint N - Stand-up / Planning / Review / Retro
**Attendees:** Ken, Christian, Miko · **Channel:** Webex space "<name>"

| Member | Done since last meeting | Doing next | Blockers |
|--------|------------------------|------------|----------|
| Ken | | | |
| Christian | | | |
| Miko | | | |

**Decisions:**
-

**Problems & resolutions** (bugs, merge conflicts, team issues):
-

**Action items:**
- [ ] (owner) task - due

---

## Sprint 1 - Planning (example entry - replace with your own)
**Attendees:** Ken, Christian, Miko

**Decisions:**
- Target device: Cisco DevNet *Catalyst 8000V Always-On* sandbox (no CSR1kv licence available;
  no install or VPN needed). Backup: reservable Catalyst 8000V sandbox.
- Rollback strategy: hybrid snapshot (lock → backup → edit with rollback-on-error →
  verify → restore touched sections).
- Demo changes: Loopback interface, MOTD banner, static route.
- Branching: GitHub Flow + `dev`, 1 required review.
- CI: Jenkins (Docker agent `python:3.8`), lint + tests + Webex build status.

**Action items:**
- [ ] (Ken) create repo, `dev` branch, branch protection - PR #1
- [ ] (Miko) Jenkinsfile - PR #2; (Christian) host Jenkins on his DEVASC VM + Webex credentials
- [ ] (Miko) launch the sandbox and confirm `ssh -p 830 ... -s netconf` shows a `<hello>`
