import sys

import click

from salesops_agent.app import run_agent


@click.group()
def main():
    """SalesOps assistant agent."""


@main.command()
@click.argument("question")
@click.option("--approval", type=click.Choice(["approve", "reject"]), help="Decision for actions needing approval.")
def ask(question: str, approval: str | None):
    """Ask the agent a question."""
    _finish(run_agent(question, approval=approval))


@main.command()
@click.argument("run_id")
@click.option("--approval", type=click.Choice(["approve", "reject"]), required=True)
def resume(run_id: str, approval: str):
    """Approve or reject the action a paused run is waiting on."""
    _finish(run_agent(resume_run_id=run_id, approval=approval))


def _finish(run: dict):
    if run["error"]:
        click.echo(f"Run failed: {run['error']}", err=True)
    else:
        click.echo(run["answer"])
    click.echo(f"\nrun_id: {run['run_id']}", err=True)
    sys.exit(1 if run["error"] else 0)
