"""Command-line interface (Typer + Rich).

    netrewind check                      # connectivity, capabilities, Webex access
    netrewind backup --label pre-maint   # save the running-config
    netrewind plan changes/demo_success.yaml --xml
    netrewind apply changes/demo_success.yaml
    netrewind history

Exit codes of ``apply``: 0 success, 1 error/aborted, 2 rolled back, 3 rollback failed.
"""

from dataclasses import dataclass
from pathlib import Path
import typer
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

from netrewind import __version__
from netrewind.backup import take_backup
from netrewind.changes import load_change_file
from netrewind.config import DeviceSettings, Settings, load_settings
from netrewind.engine import (ABORTED, ROLLBACK_FAILED, ROLLED_BACK, SUCCESS,
                              ChangeEngine)
from netrewind.exceptions import NetRewindError, WebexError
from netrewind.history import ChangeHistory, setup_logging
from netrewind.netconf_client import (CAP_CANDIDATE, CAP_ROLLBACK_ON_ERROR, CAP_VALIDATE,
                                      CAP_WRITABLE_RUNNING, NetconfClient)
from netrewind.verify import build_checks
from netrewind.webex import WebexNotifier

app = typer.Typer(add_completion=False, no_args_is_help=True,
                  help="NetRewind - back up, change and automatically roll back IOS XE config "
                       "over NETCONF.")
console = Console()

EXIT_CODES = {SUCCESS: 0, ABORTED: 1, ROLLED_BACK: 2, ROLLBACK_FAILED: 3}
OUTCOME_STYLE = {SUCCESS: "green", ROLLED_BACK: "yellow", ROLLBACK_FAILED: "bold red",
                 ABORTED: "red"}
LEVEL_ICON = {"success": "[green]✔[/]", "warning": "[yellow]⚠[/]", "error": "[red]✖[/]",
              "info": "[cyan]•[/]"}


@dataclass
class AppState:
    settings: Settings
    mock: bool = False
    mock_device: object = None

    @property
    def device(self) -> DeviceSettings:
        if self.settings.device is None:
            _fail("Missing device settings. Copy .env.example to .env and set NETCONF_HOST, "
                  "NETCONF_USERNAME and NETCONF_PASSWORD (or use --mock).")
        return self.settings.device

    def client(self) -> NetconfClient:
        if self.mock:
            return NetconfClient(self.device, manager_factory=self.mock_device.connect,
                                 sleep=lambda _: None)
        return NetconfClient(self.device)


def _fail(message: str, code: int = 1) -> None:
    console.print("[bold red]Error:[/] {}".format(message))
    raise typer.Exit(code)


def _version(value: bool) -> None:
    if value:
        console.print("NetRewind {} - Ctrl+Z for your network".format(__version__))
        raise typer.Exit()


@app.callback()
def main(ctx: typer.Context,
         env_file: str = typer.Option(".env", help="Settings file (see .env.example)."),
         mock: bool = typer.Option(False, "--mock", envvar="NETREWIND_MOCK",
                                   help="Use the built-in fake IOS XE device (no router needed)."),
         verbose: bool = typer.Option(False, "--verbose", "-v", help="Debug-level log file."),
         version: bool = typer.Option(False, "--version", callback=_version, is_eager=True,
                                      help="Show the version and exit.")) -> None:
    """NetRewind - Ctrl+Z for your network."""
    try:
        settings = load_settings(env_file, require_device=False)
    except NetRewindError as exc:
        _fail(str(exc))
    state = AppState(settings=settings, mock=mock)
    if mock:
        from netrewind.mock_device import MockDevice
        state.mock_device = MockDevice()
        settings.device = DeviceSettings(host="mock-cat8kv", username="cisco",
                                         password="cisco123!")
    setup_logging(settings.log_dir, verbose)
    ctx.obj = state


# --- check ------------------------------------------------------------------------
@app.command()
def check(ctx: typer.Context) -> None:
    """Test NETCONF connectivity, list key capabilities and test Webex access."""
    state: AppState = ctx.obj
    dev = state.device
    table = Table(title="NETCONF capabilities on {}:{}".format(dev.host, dev.port),
                  box=box.SIMPLE_HEAVY)
    table.add_column("Capability")
    table.add_column("Supported", justify="center")
    table.add_column("Used for")
    try:
        with console.status("Connecting to {}...".format(dev.host)), state.client() as client:
            rows = [
                (CAP_WRITABLE_RUNNING, "edit the running datastore directly (normal case)"),
                (CAP_ROLLBACK_ON_ERROR, "device-side undo of a half-applied edit"),
                (CAP_VALIDATE, "-"),
                (CAP_CANDIDATE, "fallback: edit candidate + commit if running is read-only"),
            ]
            for cap, use in rows:
                table.add_row(cap, "[green]yes[/]" if client.supports(cap) else "[red]no[/]", use)
            session = client.session_id
            total = len(client.capabilities)
            target = client.edit_target
    except NetRewindError as exc:
        _fail(str(exc))
    console.print("[green]✔[/] NETCONF session {} open ({} capabilities advertised); changes "
                  "will be written to the [bold]{}[/] datastore".format(session, total, target))
    console.print(table)

    webex = state.settings.webex
    if not webex.enabled:
        console.print("[yellow]⚠[/] Webex not configured (WEBEX_BOT_TOKEN / WEBEX_ROOM_ID)")
        return
    try:
        title = WebexNotifier(webex.token, webex.room_id).room_title()
        console.print('[green]✔[/] Webex bot can post to room "{}"'.format(title))
    except WebexError as exc:
        console.print("[red]✖[/] Webex: {}".format(exc))


# --- backup -----------------------------------------------------------------------
@app.command()
def backup(ctx: typer.Context,
           label: str = typer.Option("", help="Text added to the backup file name.")) -> None:
    """Save the device's running-config to the backups/ folder."""
    state: AppState = ctx.obj
    try:
        with console.status("Fetching running-config..."), state.client() as client:
            snap = take_backup(client, state.settings.backup_dir, label=label)
    except NetRewindError as exc:
        _fail(str(exc))
    console.print("[green]✔[/] Backup of {} saved to [bold]{}[/]".format(
        snap.hostname or snap.host, snap.path))
    console.print("  sha256 {}".format(snap.sha256))


# --- plan -------------------------------------------------------------------------
def _changes_table(change_set) -> Table:
    table = Table(box=box.ROUNDED, title="Change request {} - {}".format(change_set.id,
                                                                         change_set.title))
    table.add_column("#", justify="right")
    table.add_column("Type")
    table.add_column("Change")
    for i, change in enumerate(change_set.changes, 1):
        table.add_row(str(i), change.kind, change.summary())
    for spec in change_set.checks:
        target = spec.get("interface") or spec.get("prefix")
        table.add_row("✓", "verify", "{} {}".format(spec["type"], target))
    return table


@app.command()
def plan(change_file: Path = typer.Argument(..., help="YAML change file."),
         xml: bool = typer.Option(False, "--xml", help="Show the NETCONF payloads.")) -> None:
    """Validate a change file and show what would be sent (does not connect)."""
    try:
        change_set = load_change_file(change_file)
        build_checks(change_set.checks)
    except NetRewindError as exc:
        _fail(str(exc))
    console.print(_changes_table(change_set))
    if xml:
        for i, change in enumerate(change_set.changes, 1):
            console.print(Panel(Syntax(change.config_xml().replace("><", ">\n<"), "xml",
                                       word_wrap=True),
                                title="edit-config payload for change {}".format(i)))
    console.print("[green]✔[/] Change file is valid ({} change(s), {} check(s))".format(
        len(change_set.changes), len(change_set.checks)))


# --- apply ------------------------------------------------------------------------
def _print_event(stage: str, message: str, data: dict) -> None:
    console.print("  {} {}".format(LEVEL_ICON.get(data.get("level", "info"), "•"), message))


@app.command()
def apply(ctx: typer.Context,
          change_file: Path = typer.Argument(..., help="YAML change file."),
          yes: bool = typer.Option(False, "--yes", "-y", help="Do not ask for confirmation."),
          no_notify: bool = typer.Option(False, "--no-notify", help="Skip the Webex message.")
          ) -> None:
    """Back up, apply the changes, verify, and roll back automatically on failure."""
    state: AppState = ctx.obj
    try:
        change_set = load_change_file(change_file)
        checks = build_checks(change_set.checks)
    except NetRewindError as exc:
        _fail(str(exc))

    console.print(_changes_table(change_set))
    target = state.device.host + (" [magenta](mock device)[/]" if state.mock else "")
    if not yes and not typer.confirm("Apply these changes to {}?".format(state.device.host)):
        raise typer.Exit(1)

    notifier = None
    webex = state.settings.webex
    if webex.enabled and not no_notify:
        notifier = WebexNotifier(webex.token, webex.room_id)
    elif not no_notify:
        console.print("[yellow]⚠[/] Webex not configured - result will only be logged locally")

    console.rule("Running {} on {}".format(change_set.id, target))
    try:
        with state.client() as client:
            report = ChangeEngine(client, change_set, state.settings.backup_dir,
                                  notifier=notifier,
                                  history=ChangeHistory(state.settings.log_dir),
                                  on_event=_print_event, checks=checks,
                                  check_delay=0 if state.mock else 2.0).run()
    except NetRewindError as exc:
        _fail(str(exc))

    style = OUTCOME_STYLE[report.outcome]
    summary = Table.grid(padding=(0, 2))
    summary.add_row("Outcome", "[{}]{}[/]".format(style, report.outcome))
    for step in report.steps:
        summary.add_row("Change {}".format(step.index),
                        "{} - {}".format(step.status, step.change.summary()))
    if report.backup and report.backup.path:
        summary.add_row("Backup", str(report.backup.path))
    if report.rollback_performed:
        summary.add_row("Rollback", report.rollback_detail)
    if report.error:
        summary.add_row("Cause", report.error)
    summary.add_row("Duration", "{:.1f}s".format(report.duration_s))
    console.print(Panel(summary, title="Run {}".format(report.run_id), border_style=style))
    raise typer.Exit(EXIT_CODES[report.outcome])


# --- history ----------------------------------------------------------------------
@app.command()
def history(ctx: typer.Context,
            limit: int = typer.Option(10, "--limit", "-n", help="How many runs to show.")) -> None:
    """Show recent change runs from the local change log."""
    state: AppState = ctx.obj
    entries = ChangeHistory(state.settings.log_dir).recent(limit)
    if not entries:
        console.print("No change runs recorded yet.")
        return
    table = Table(box=box.SIMPLE_HEAVY, title="Recent change runs")
    for col in ("Run ID", "CR", "Host", "Outcome", "Operator", "Duration"):
        table.add_column(col)
    for e in entries:
        outcome = e.get("outcome", "?")
        table.add_row(e.get("run_id", "?"), str(e.get("change_request")), str(e.get("host")),
                      "[{}]{}[/]".format(OUTCOME_STYLE.get(outcome, "white"), outcome),
                      str(e.get("operator")), "{}s".format(e.get("duration_s")))
    console.print(table)


# --- notify-test ------------------------------------------------------------------
@app.command("notify-test")
def notify_test(ctx: typer.Context) -> None:
    """Send a test message to the Webex room."""
    webex = ctx.obj.settings.webex
    if not webex.enabled:
        _fail("Set WEBEX_BOT_TOKEN and WEBEX_ROOM_ID in .env first")
    try:
        WebexNotifier(webex.token, webex.room_id).send_markdown(
            "👋 **NetRewind** test message - notifications are working.")
    except WebexError as exc:
        _fail(str(exc))
    console.print("[green]✔[/] Test message sent")
