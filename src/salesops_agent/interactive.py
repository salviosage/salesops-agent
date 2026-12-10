import click

from salesops_agent import auth, sessions
from salesops_agent.app import run_agent
from salesops_agent.config import AppConfig

MAX_LOGIN_ATTEMPTS = 3


def run_interactive(cfg: AppConfig, model=None) -> None:
    """Login, then pick a new or previous session and chat in it."""
    try:
        user_id = _login(cfg)
        if user_id is None:
            click.echo("Too many failed attempts. Goodbye.")
            return
        click.echo(f"\nWelcome, {user_id}.")
        _menu_loop(cfg, user_id, model)
    except (click.Abort, EOFError, KeyboardInterrupt):
        click.echo("\nGoodbye.")


def _login(cfg: AppConfig) -> str | None:
    for _ in range(MAX_LOGIN_ATTEMPTS):
        user_id = click.prompt("\nUser id").strip()
        password = click.prompt("Password", hide_input=True)
        if auth.authenticate(cfg.storage.db_path, user_id, password):
            return user_id
        click.echo("Invalid credentials.")
    return None


def _menu_loop(cfg: AppConfig, user_id: str, model) -> None:
    db = cfg.storage.db_path
    while True:
        click.echo("\n  1) New session\n  2) Resume a session\n  3) Logout")
        choice = click.prompt("Choose", type=click.Choice(["1", "2", "3"]))
        if choice == "1":
            first = _prompt_nonempty("\nWhat do you want to ask")
            session_id = sessions.create_session(db, user_id, first)
            _turn(cfg, user_id, session_id, first, model)
            _chat_loop(cfg, user_id, session_id, model)
        elif choice == "2":
            session_id = _pick_session(cfg, user_id)
            if session_id:
                _chat_loop(cfg, user_id, session_id, model)
        else:
            click.echo("Logged out. Goodbye.")
            return


def _pick_session(cfg: AppConfig, user_id: str) -> str | None:
    mine = sessions.list_sessions(cfg.storage.db_path, user_id)
    if not mine:
        click.echo("\nYou have no previous sessions.")
        return None
    click.echo("\n--- Your sessions ---")
    for i, s in enumerate(mine, 1):
        click.echo(f"  {i}) {s['title']}  ·  {s['turns']} turns  ·  {s['last_active_at'][:16].replace('T', ' ')}")
    chosen = mine[click.prompt("Resume which", type=click.IntRange(1, len(mine))) - 1]
    session = sessions.get_session(cfg.storage.db_path, chosen["session_id"], user_id)
    click.echo(f'Resumed "{session["title"]}"')
    return session["session_id"]


def _chat_loop(cfg: AppConfig, user_id: str, session_id: str, model) -> None:
    click.echo("(type /back to return to the menu)")
    while True:
        message = click.prompt("\nyou").strip()
        if message == "/back":
            return
        if message:
            _turn(cfg, user_id, session_id, message, model)


def _turn(cfg: AppConfig, user_id: str, session_id: str, message: str, model) -> None:
    run = run_agent(message, user_id=user_id, session_id=session_id, cfg=cfg, model=model)
    if run["status"] == "pending_approval":
        click.echo(f"\nsalesops> {run['answer']}")
        decision = click.prompt("Approve or reject", type=click.Choice(["approve", "reject"]))
        run = run_agent(resume_run_id=run["run_id"], approval=decision, user_id=user_id, cfg=cfg, model=model)
    sessions.touch_session(cfg.storage.db_path, session_id)
    click.echo(f"\nsalesops> {run['error'] or run['answer']}")


def _prompt_nonempty(text: str) -> str:
    while True:
        value = click.prompt(text).strip()
        if value:
            return value
        click.echo("Please enter a value.")
