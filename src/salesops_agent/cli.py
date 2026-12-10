import sys

import click

from salesops_agent import auth
from salesops_agent.app import run_agent
from salesops_agent.config import load_config
from salesops_agent.interactive import run_interactive
from salesops_agent.replay import format_report, reconstruct_context
from salesops_agent.sessions import init_db


@click.group()
def main():
    """SalesOps assistant agent."""


@main.command("init-db")
def init_db_command():
    """Create the SQLite tables (users, sessions, approvals, runs, checkpoints)."""
    db = load_config().storage.db_path
    init_db(db)
    click.echo(f"Initialised {db}")


@main.command("add-user")
@click.argument("user_id")
@click.password_option()
def add_user(user_id: str, password: str):
    """Create a user (or reset their password) for `chat`."""
    auth.add_user(load_config().storage.db_path, user_id, password)
    click.echo(f"User {user_id} saved.")


@main.command()
def chat():
    """Log in, then start a new session or resume one of yours."""
    run_interactive(load_config())


@main.command()
@click.argument("question")
@click.option("--approval", type=click.Choice(["approve", "reject"]), help="Decision for actions needing approval.")
def ask(question: str, approval: str | None):
    """Ask a one-off question (no login, no session memory)."""
    _finish(run_agent(question, approval=approval))


@main.command()
@click.argument("run_id")
@click.option("--approval", type=click.Choice(["approve", "reject"]), required=True)
def resume(run_id: str, approval: str):
    """Approve or reject the action a paused `ask` run is waiting on."""
    _finish(run_agent(resume_run_id=run_id, approval=approval))


@main.command()
@click.argument("run_id")
def replay(run_id: str):
    """Show what a past run did, rebuilt from its checkpoint and run log."""
    click.echo(format_report(reconstruct_context(run_id, load_config())))


def _finish(run: dict):
    if run["error"]:
        click.echo(f"Run failed: {run['error']}", err=True)
    else:
        click.echo(run["answer"])
    if run["status"] == "pending_approval":
        click.echo(f"\nResume with: salesops-agent resume {run['run_id']} --approval approve|reject")
    click.echo(f"\nrun_id: {run['run_id']}", err=True)
    sys.exit(1 if run["error"] else 0)
