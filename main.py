"""Entry point: scans the demo bucket, classifies objects, deletes the safe
ones (guarded), hands off the risky ones, and verifies the outcome -- all
traced via OpenTelemetry. Dry-run by default; pass --live to perform real
deletes.
"""

from __future__ import annotations

import argparse
import logging
import os
import time
import uuid
from datetime import datetime

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table
from strands.hooks import AfterNodeCallEvent, BeforeNodeCallEvent
from strands.telemetry import StrandsTelemetry

from harness import config
from harness.graph import build_graph
from harness.session import build_session_manager
from harness.tools import get_last_listing

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

console = Console()

NODE_LABELS = {
    "list_objects": "Scanning bucket",
    "classify_objects": "Classifying objects",
    "decide_action": "Deciding & acting",
    "verify_cleanup": "Verifying cleanup",
}


def _setup_observability(show_spans: bool) -> None:
    """Feature 5: OpenTelemetry traces.

    Spans carry tool name, tool input/output, and (for model-invocation spans)
    token usage -- the full audit trail. The raw console dump is opt-in via
    --trace since it's a wall of JSON that drowns out the run's progress
    output otherwise; pass --trace to see it. Point OTEL_EXPORTER_OTLP_ENDPOINT
    at an OTel Collector (e.g. ADOT, exporting to AWS X-Ray/CloudWatch) to also
    ship traces there regardless of --trace.
    """
    telemetry = StrandsTelemetry()
    if show_spans:
        telemetry.setup_console_exporter()
    if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        telemetry.setup_otlp_exporter()


def _human_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "K", "M", "G"):
        if size < 1024 or unit == "G":
            return f"{size:.0f}{unit}" if unit == "B" else f"{size:.1f}{unit}"
        size /= 1024
    return f"{size:.1f}G"


def _print_listing() -> None:
    """Render the most recent list_s3_objects result like `ls -la`, instead of
    letting the model's own prose/markdown description of the bucket through.
    """
    listing = get_last_listing()
    if not listing:
        console.print("  [dim](bucket is empty)[/dim]")
        return
    for key in sorted(listing):
        obj = listing[key]
        size = _human_size(obj["size_bytes"])
        modified = datetime.fromisoformat(obj["last_modified"]).strftime("%b %d %H:%M")
        tags = ",".join(f"{k}={v}" for k, v in obj["tags"].items())
        tag_suffix = f"  [dim]{{{tags}}}[/dim]" if tags else ""
        console.print(
            f"  [dim]{obj['storage_class']:<10}[/dim] {size:>6}  {modified}  {key}{tag_suffix}", soft_wrap=True
        )


def _attach_progress(graph, verbose: bool) -> None:
    """Print a line when each node starts and finishes, so a run that spends
    tens of seconds inside a single LLM call doesn't look like it hung.
    """
    started_at: dict[str, float] = {}

    def on_start(event: BeforeNodeCallEvent) -> None:
        started_at[event.node_id] = time.monotonic()
        label = NODE_LABELS.get(event.node_id, event.node_id)
        console.print(
            f"[bold cyan]▶[/bold cyan] {label} [dim]({event.node_id})[/dim]"
            if verbose
            else f"[bold cyan]▶[/bold cyan] {label}"
        )

    def on_end(event: AfterNodeCallEvent) -> None:
        elapsed = time.monotonic() - started_at.get(event.node_id, time.monotonic())
        label = NODE_LABELS.get(event.node_id, event.node_id)
        console.print(f"[green]✓[/green] {label} [dim]({elapsed:.1f}s)[/dim]")
        if event.node_id == "list_objects":
            _print_listing()

    graph.add_hook(on_start, BeforeNodeCallEvent)
    graph.add_hook(on_end, AfterNodeCallEvent)


def _confirm_live_run(bucket: str) -> bool:
    console.print(
        Panel(
            f"About to run [bold]LIVE[/bold] against [bold]{bucket}[/bold] -- matching objects "
            "will be permanently deleted.\nRe-run with a plain (dry-run) pass first if you haven't "
            "already reviewed what would happen.",
            title="[bold yellow]⚠ Live run[/bold yellow]",
            border_style="yellow",
        )
    )
    try:
        answer = console.input("Type [bold]yes[/bold] to continue: ").strip().lower()
    except (KeyboardInterrupt, EOFError):
        console.print()
        return False
    return answer == "yes"


def _print_summary(result) -> None:
    table = Table(title="Run summary", show_header=False, title_style="bold")
    status_style = "green" if str(result.status).endswith("COMPLETED") else "red"
    table.add_row("Status", f"[{status_style}]{result.status}[/{status_style}]")
    table.add_row("Nodes completed", f"{result.completed_nodes}/{result.total_nodes}")
    table.add_row("Execution order", " → ".join(node.node_id for node in result.execution_order))
    console.print(table)

    verify_result = result.results.get("verify_cleanup")
    if verify_result is not None:
        console.print(Panel(Markdown(str(verify_result.result)), title="Final audit", border_style="blue"))
    elif "decide_action" not in result.results:
        console.print("[dim]Nothing needed action -- decide_action and verify_cleanup were skipped.[/dim]")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="S3 housekeeping bot (Strands harness demo).",
        epilog="Examples:\n"
        "  uv run python main.py                  # dry run against the configured bucket\n"
        "  uv run python main.py --live            # perform real deletes (asks to confirm)\n"
        "  uv run python main.py --live --yes      # perform real deletes, skip confirmation\n"
        "  uv run python main.py --bucket my-other-bucket\n"
        "  uv run python main.py --trace           # also print the raw OTel span JSON\n",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Perform real deletions instead of the default dry run.",
    )
    parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Skip the confirmation prompt before a --live run (for scripts/CI).",
    )
    parser.add_argument(
        "--bucket",
        help=f"Override the target bucket (default: {config.DEMO_BUCKET}).",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Show node ids alongside progress labels and raise log level to INFO.",
    )
    parser.add_argument(
        "--trace",
        action="store_true",
        help="Print the raw OpenTelemetry span JSON for each model/tool call (the Feature 5 audit trail).",
    )
    args = parser.parse_args()

    config.DRY_RUN = not args.live
    if args.bucket:
        config.DEMO_BUCKET = args.bucket
    if args.verbose:
        logging.getLogger().setLevel(logging.INFO)

    if args.live and not args.yes:
        if not _confirm_live_run(config.DEMO_BUCKET):
            console.print("[yellow]Aborted -- no changes made.[/yellow]")
            raise SystemExit(1)

    _setup_observability(args.trace)

    run_id = uuid.uuid4().hex[:8]
    session_manager = build_session_manager(run_id)
    graph = build_graph(session_manager, verbose=args.verbose)
    _attach_progress(graph, args.verbose)

    mode = "[bold red]LIVE[/bold red]" if args.live else "[bold]DRY-RUN[/bold]"
    console.print(
        Panel(
            f"Run [bold]{run_id}[/bold] -- {mode}\nBucket: [bold]{config.DEMO_BUCKET}[/bold]",
            title="S3 Housekeeping Bot",
            border_style="cyan",
        )
    )

    try:
        result = graph(f"Clean up bucket {config.DEMO_BUCKET}")
    except Exception as exc:
        root_cause = getattr(exc, "original_exception", exc)
        console.print()
        console.print(
            Panel(
                f"{type(root_cause).__name__}: {root_cause}\n\n"
                "The run did not complete. Progress logged above (if any) already happened; "
                "nothing further was deleted or handed off. Re-run to retry, or pass --verbose "
                "for the full traceback.",
                title="[bold red]✗ Run failed[/bold red]",
                border_style="red",
            )
        )
        if args.verbose:
            console.print_exception(show_locals=False)
        raise SystemExit(1) from None

    console.print()
    _print_summary(result)


if __name__ == "__main__":
    main()
