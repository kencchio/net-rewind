# NetRewind ⏪

> **Ctrl+Z for your network.**

**NetRewind** is our *Automated Network Change Rollback Tool* - IT26210 (DEVASC) capstone project.

A Python tool that uses **NETCONF** to back up a Cisco IOS XE router's running-config
before a change, applies **three proposed configuration changes**, and - if any change
fails or causes an error - **automatically rolls the device back to its original state**
and **logs the incident to a Webex Teams room**.

> 🚧 Work in progress - Sprint 1.  See [docs/BACKLOG.md](docs/BACKLOG.md) for the plan.

| Proponent | Scrum role | Technical ownership |
|-----------|-----------|---------------------|
| **Ken** | Scrum Leader | Project scaffold, Webex Teams integration, CLI, documentation |
| **Christian** | Recorder / Lead Developer | NETCONF client, backups, change models, rollback engine |
| **Miko** | QA / Testing Engineer | Jenkins CI/CD pipeline, mock IOS XE device, tests |

## Planned stack

| Concern | Choice |
|---------|--------|
| Language | Python 3.8 (matches the DEVASC VM) |
| Device | Cisco Catalyst 8000V (IOS XE) - DevNet Always-On sandbox |
| Device API | NETCONF over SSH (port 830) with `ncclient`, `Cisco-IOS-XE-native` YANG |
| Notifications | Webex Teams REST API over HTTPS (bot token) |
| CLI | Typer + Rich |
| Tests | pytest, pytest-cov, responses |
| CI/CD | Jenkins (Docker agent), GitHub webhook |

## Getting started (developers)

```bash
git clone https://github.com/kencchio/net-rewind.git
cd net-rewind
git switch dev
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt && pip install -e .
cp .env.example .env        # fill in your own values - .env is git-ignored
pytest
```

Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

## License

MIT - see [LICENSE](LICENSE).
