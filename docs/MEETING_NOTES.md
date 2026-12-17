# Meeting Notes (kept by the Recorder - Christian)

Add a new entry at the **top** after every stand-up, review or retrospective.
These notes feed the *Team Dynamics & Agile Process* section of the report and the
*Overcoming Obstacles* part of the video, so record problems and how they were solved.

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
