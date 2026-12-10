from langchain_core.messages import AIMessage

from salesops_agent.app import run_agent
from salesops_agent.llm import FakeChatModel
from salesops_agent.sessions import connect, make_checkpointer, thread_id_for


def fake(*messages):
    return FakeChatModel(messages=iter(messages))


def history(cfg, user, session):
    conn = connect(cfg.storage.db_path)
    saved = make_checkpointer(conn).get_tuple({"configurable": {"thread_id": thread_id_for(user, session)}})
    conn.close()
    return [m.text for m in saved.checkpoint["channel_values"]["messages"] if m.type == "human"] if saved else []


def test_session_keeps_memory_across_turns(cfg):
    run_agent("My focus account is TechStart Inc.", user_id="alice", session_id="s1", cfg=cfg, model=fake(AIMessage("Noted.")))
    run = run_agent("What is my focus account?", user_id="alice", session_id="s1", cfg=cfg, model=fake(AIMessage("TechStart.")))

    assert history(cfg, "alice", "s1") == ["My focus account is TechStart Inc.", "What is my focus account?"]
    assert run["thread_id"] == "alice:s1"


def test_same_session_id_does_not_leak_between_users(cfg):
    run_agent("My focus account is TechStart Inc.", user_id="alice", session_id="s1", cfg=cfg, model=fake(AIMessage("Noted.")))
    run_agent("What is my focus account?", user_id="bob", session_id="s1", cfg=cfg, model=fake(AIMessage("I don't know.")))

    assert history(cfg, "bob", "s1") == ["What is my focus account?"]
    assert "TechStart" not in " ".join(history(cfg, "bob", "s1"))


def test_resume_refused_for_another_user(cfg):
    call = AIMessage("", tool_calls=[{"name": "send_email", "args": {"to": "x@y.com", "subject": "s", "body": "b"}, "id": "1"}])
    paused = run_agent("Send it", user_id="alice", cfg=cfg, model=fake(call))
    assert paused["status"] == "pending_approval"

    run = run_agent(resume_run_id=paused["run_id"], approval="approve", user_id="bob", cfg=cfg, model=fake())
    assert run["status"] == "error" and "another user" in run["error"]


def test_guardrails_apply_to_every_turn(cfg):
    run_agent("Hi", user_id="alice", session_id="s2", cfg=cfg, model=fake(AIMessage("Hello.")))
    run = run_agent("What is the CEO's salary?", user_id="alice", session_id="s2", cfg=cfg, model=fake())
    assert run["blocked_reason"] == "restricted_topic"

    # a block in turn 2 must not end turn 3
    run = run_agent("Summarize the pipeline", user_id="alice", session_id="s2", cfg=cfg, model=fake(AIMessage("Pipeline ok.")))
    assert run["status"] == "success"


def chat(cfg, model, keys):
    import click
    from click.testing import CliRunner

    from salesops_agent.interactive import run_interactive

    return CliRunner().invoke(click.command()(lambda: run_interactive(cfg, model)), input="\n".join(keys) + "\n").output


def test_password_hashing_and_login(cfg):
    from salesops_agent import auth

    assert auth.verify_password("pw", auth.hash_password("pw"))
    assert not auth.verify_password("nope", auth.hash_password("pw"))
    auth.add_user(cfg.storage.db_path, "alice", "pw")
    assert auth.authenticate(cfg.storage.db_path, "alice", "pw")
    assert not auth.authenticate(cfg.storage.db_path, "alice", "wrong")
    assert not auth.authenticate(cfg.storage.db_path, "mallory", "pw")


def test_sessions_are_owner_only(cfg):
    from salesops_agent import sessions

    sid = sessions.create_session(cfg.storage.db_path, "alice", "Pipeline review")
    assert [s["session_id"] for s in sessions.list_sessions(cfg.storage.db_path, "alice")] == [sid]
    assert sessions.list_sessions(cfg.storage.db_path, "bob") == []
    assert sessions.get_session(cfg.storage.db_path, sid, "bob") is None


def test_chat_new_session_then_resume_it(cfg):
    from salesops_agent import auth, sessions

    auth.add_user(cfg.storage.db_path, "alice", "pw")
    model = fake(AIMessage("Noted."), AIMessage("Your focus account is TechStart."))
    out = chat(cfg, model, ["alice", "pw", "1", "My focus account is TechStart Inc.", "/back",
                            "2", "1", "What is my focus account?", "/back", "3"])

    assert "Welcome, alice." in out and "Resumed" in out and "Your focus account is TechStart." in out
    [session] = sessions.list_sessions(cfg.storage.db_path, "alice")
    assert session["turns"] == 2
    assert history(cfg, "alice", session["session_id"]) == ["My focus account is TechStart Inc.", "What is my focus account?"]


def test_chat_approval_prompt_reject(cfg):
    from salesops_agent import auth

    auth.add_user(cfg.storage.db_path, "alice", "pw")
    call = AIMessage("", tool_calls=[{"name": "send_email", "args": {"to": "x@y.com", "subject": "s", "body": "b"}, "id": "1"}])
    out = chat(cfg, fake(call, AIMessage("Okay, not sent.")), ["alice", "pw", "1", "Send the email", "reject", "/back", "3"])
    assert "Waiting for human approval" in out and "Okay, not sent." in out


def test_chat_locks_out_after_three_bad_passwords(cfg):
    from salesops_agent import auth

    auth.add_user(cfg.storage.db_path, "alice", "pw")
    out = chat(cfg, fake(), ["alice", "x", "alice", "y", "alice", "z"])
    assert "Too many failed attempts" in out


def test_run_without_init_db_fails_clearly(cfg, tmp_path):
    cfg.storage.db_path = tmp_path / "missing.db"
    run = None
    try:
        run = run_agent("hi", cfg=cfg, model=fake(AIMessage("hi")))
    except RuntimeError as e:
        assert "init-db" in str(e)
    assert run is None
