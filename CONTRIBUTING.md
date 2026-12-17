# Contributing

How the three of us work on this repo.  Read this before opening your first pull request.

## Branching strategy - GitHub Flow + `dev`

```mermaid
gitGraph
    commit id: "initial"
    branch dev
    checkout dev
    branch chore/project-scaffold
    commit id: "scaffold"
    checkout dev
    merge chore/project-scaffold id: "PR #1"
    branch feature/netconf-client-backup
    commit id: "netconf"
    checkout dev
    branch feature/webex-notifier
    commit id: "webex"
    checkout dev
    merge feature/netconf-client-backup id: "PR #3"
    merge feature/webex-notifier id: "PR #5"
    checkout main
    merge dev id: "release v1.0.0" tag: "v1.0.0"
```

| Branch | Purpose | Rules |
|--------|---------|-------|
| `main` | Demo-ready, released code | Protected. Only `dev` is merged in, at the end of a sprint. Tagged `vX.Y.Z`. |
| `dev` | Integration branch | Protected. Changes arrive only through reviewed pull requests with a green Jenkins build. |
| `feature/<topic>` | New functionality | Branch from `dev`, one user story per branch. |
| `test/<topic>`, `ci/<topic>`, `docs/<topic>`, `chore/<topic>`, `fix/<topic>` | Tests, pipeline, docs, housekeeping, bug fixes | Same as feature branches. |

### Branch protection (Settings → Branches → Add rule)

For **both** `main` and `dev`:

* ☑ Require a pull request before merging → **Require approvals: 1**
* ☑ Dismiss stale pull request approvals when new commits are pushed
* ☑ Require conversation resolution before merging
* ☑ Do not allow bypassing the above settings

## Daily workflow

```bash
git switch dev && git pull                     # 1. start from the latest dev
git switch -c feature/webex-notifier               # 2. one branch per user story
# ... code + tests ...
pytest && flake8 netrewind tests scripts       # 3. must pass locally first
git add -A && git commit -m "feat(webex): add WebexNotifier with retry on 429"
git push -u origin feature/webex-notifier          # 4. push, then open a PR into dev
```

Keep your branch up to date while the PR is open:

```bash
git fetch origin
git merge origin/dev          # resolve conflicts locally, re-run tests, push
```

### Resolving a merge conflict

1. `git merge origin/dev` - Git lists the conflicted files.
2. Open each file, keep **both** sides where both are needed, delete the `<<<<<<<`,
   `=======`, `>>>>>>>` markers.
3. `pytest` - a conflict resolution is code, so it must be tested.
4. `git add <file> && git commit` (Git pre-fills the message: *Merge branch 'dev' ...*).
5. Push, and mention the conflict and how you resolved it in the PR conversation
   (the Recorder copies it into the meeting notes for the final report).

## Commit messages - Conventional Commits

`<type>(<scope>): <summary in the imperative, max ~72 chars>`

| type | use for |
|------|---------|
| `feat` | new functionality |
| `fix` | bug fix |
| `test` | adding or changing tests only |
| `ci` | Jenkinsfile / pipeline |
| `docs` | documentation only |
| `refactor` | code change that neither fixes a bug nor adds a feature |
| `chore` | tooling, dependencies, repo housekeeping |

Examples: `feat(engine): roll back touched sections in reverse order`,
`fix(netconf): translate TimeoutExpiredError`, `test(cli): cover apply exit codes`.
Reference the backlog item in the body: `Refs US-07`.

## Pull requests

* Target **`dev`** (never `main`, except the end-of-sprint release PR).
* Fill in the PR template, link the user story, assign **one reviewer**.
* Jenkins must be green before merge.
* Use **"Create a merge commit"** so the history shows each PR.
* Delete the branch after merging.

### Who reviews whom

| Author | Reviewer |
|--------|----------|
| Ken | Christian |
| Christian | Miko |
| Miko | Ken |

The QA engineer (Miko) may also be added to any PR that changes behaviour.

### Review checklist

* Does the code do what the user story's acceptance criteria say?
* Are there tests for the new behaviour, including the failure path?
* Is anything secret (password, token, room ID) in the diff?  **Block the PR if so.**
* Are errors caught and turned into clear messages?
* Would a teammate understand this code in a month?  Leave at least one comment,
  even if it is only a question - reviews are part of the grade.

## Code style

* Python 3.8 compatible (the DEVASC VM ships 3.8): no `list[str]` in runtime annotations,
  no `match`, no walrus inside comprehensions.
* `flake8` with `max-line-length = 100` (see `setup.cfg`).
* Every module starts with a docstring explaining *why* it exists.
