# Product Backlog & Sprint Plan

**Product goal:** network engineers can push up to three configuration changes to an IOS XE
router knowing that any failure is automatically undone and reported to the team in Webex.

**Team:** Ken (Scrum Leader) · Christian (Recorder / Lead Developer) · Miko (QA / Testing Engineer)
**Cadence:** 3 one-week sprints · stand-ups 3×/week in the Webex team space (15 min) ·
sprint review + retrospective at the end of each sprint.

> Mirror these stories as GitHub Issues (template: *User story*) and track them on a
> GitHub Projects board with columns **Backlog → Sprint → In progress → In review → Done**.
> Screenshot the board at the end of every sprint for the report and the video.

## Definition of Done

A story is *Done* when:

1. Code is on `dev` through a reviewed pull request (1 approval).
2. Unit tests cover the new behaviour **including the failure path**; Jenkins is green.
3. `flake8` passes; no secrets in the diff.
4. Acceptance criteria are demonstrated (mock device or DevNet sandbox) to the reviewer.
5. README / docs are updated if behaviour or setup changed.

## Sprint 1 - Foundation

| ID | User story | Owner | Pts | PR |
|----|-----------|-------|-----|----|
| US-01 | As the team, we want a repository skeleton, coding standards and branching rules so we can work in parallel without stepping on each other. | Ken | 3 | #1 |
| US-02 | As the team, we want Jenkins to lint and test every push and post the result to Webex so broken code never reaches `dev` unnoticed. | Miko | 5 | #2 |

**Sprint 1 goal:** a green pipeline on an empty-but-installable package.

## Sprint 2 - Core building blocks

| ID | User story | Owner | Pts | PR |
|----|-----------|-------|-----|----|
| US-03 | As an engineer, I want the tool to open a NETCONF session and save the running-config to a checksummed file before any change, so I always have a restore point. | Christian | 5 | #3 |
| US-04 | As an engineer, I want to describe my three changes in a YAML file that is validated before anything is sent, so typos are caught early. | Christian | 5 | #4 |
| US-05 | As an L1 support engineer, I want change results and incidents posted to our Webex room, so I know immediately when a change was rolled back. | Ken | 3 | #5 |
| US-06 | As QA, I want a fake IOS XE device that behaves like the real one, so the whole flow can be tested in Jenkins without a router. | Miko | 5 | #6 |

**Sprint 2 goal:** every component works and is tested on its own.

## Sprint 3 - Integration & demo

| ID | User story | Owner | Pts | PR |
|----|-----------|-------|-----|----|
| US-07 | As an engineer, I want a failed or unhealthy change to be rolled back automatically and the rollback verified against the backup, so the network returns to a known-good state. | Christian | 8 | #7 |
| US-08 | As an engineer, I want a clear, coloured CLI (`check`, `backup`, `plan`, `apply`, `history`) so I can follow every step of a change. | Ken | 5 | #8 |
| US-09 | As QA, I want end-to-end tests of the three demo scenarios, a coverage gate and a smoke run in Jenkins, so the live demo is proven before we record it. | Miko | 5 | #9 |
| US-10 | As the team, we want a final README and a demo runbook so anyone can set up and present the tool. | Ken | 2 | #10 |

**Sprint 3 goal:** demo-ready `v1.0.0` on `main`.

## Future backlog (not in scope - see "Recommendations" in the report)

| ID | Idea | Why it matters |
|----|------|----------------|
| FB-01 | Candidate datastore + `confirmed-commit` mode when the device supports it | Device-side automatic rollback if the tool itself loses connectivity |
| FB-02 | Multiple devices per change request (inventory file) | Real maintenance windows touch many routers |
| FB-03 | More change types (VLAN, ACL, OSPF, NTP) and IPv6 | Wider coverage |
| FB-04 | Webex bot commands (`/rollback status`, approve a change from the room) | ChatOps workflow |
| FB-05 | Secrets from HashiCorp Vault / Jenkins credentials instead of `.env` | Production-grade secret handling |
| FB-06 | Full-config `replace` restore from any saved backup file | Manual disaster recovery |
| FB-07 | Ticketing integration (ServiceNow / Jira) to open an incident automatically | ITSM process |
| FB-08 | RESTCONF transport option | Devices/environments where NETCONF is blocked |
