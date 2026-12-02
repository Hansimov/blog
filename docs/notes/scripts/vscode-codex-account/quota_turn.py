"""Submit one short, ephemeral Codex turn after the account's weekly quota is full."""
from time import monotonic
from uuid import uuid4


def send_once(client, claim, accepted):
    """The caller durably records claim() before transmission and accepted() on acknowledgement."""
    started = client.request("thread/start", {
        "ephemeral": True,
        "cwd": client.cwd,
        "modelProvider": "openai",
        "sandbox": "read-only",
        "approvalPolicy": "never",
        "dynamicTools": [],
        "serviceTier": "default",
        "config": {
            "web_search": "disabled",
            "mcp_servers": {},
            "features": {"shell_tool": False, "unified_exec": False, "apps": False, "plugins": False,
                         "hooks": False, "browser_use": False, "multi_agent": False, "code_mode": False},
        },
        "baseInstructions": "Answer the user's brief message directly. Do not use any tools.",
    })
    thread = started["thread"]
    thread_id = thread["id"]
    if not isinstance(thread_id, str) or not thread_id or thread.get("ephemeral") is not True:
        raise ValueError("The app-server did not confirm an ephemeral thread.")
    if started.get("modelProvider") != "openai":
        raise ValueError("The thread is not using the ChatGPT Codex provider.")
    sandbox = started.get("sandbox") or {}
    if (started.get("approvalPolicy") != "never" or sandbox.get("type") != "readOnly"
            or sandbox.get("networkAccess")):
        raise ValueError("Could not confirm the requested read-only, offline tool permissions.")

    quota = client.weekly()
    if quota["usedPercent"] != 0:
        return None
    message_id = str(uuid4())
    params = {"threadId": thread_id, "clientUserMessageId": message_id, "effort": "low",
              "input": [{"type": "text", "text": "Please reply only with OK."}]}
    # The app-server does not promise idempotent turn submission. An unknown outcome stays claimed.
    claim(thread_id, message_id, quota)
    turn_id = client.request("turn/start", params)["turn"]["id"]
    if not isinstance(turn_id, str) or not turn_id:
        raise ValueError("The app-server did not supply a turn ID.")
    accepted(turn_id)

    reply_received = False
    deadline = monotonic() + 240
    while True:
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError("No completion confirmed for the submitted message.")
        notice = client.notification(timeout=remaining)
        data = notice.get("params") or {}
        if data.get("threadId") != thread_id:
            continue
        method = notice.get("method")
        if method == "item/completed" and data.get("turnId") == turn_id:
            item = data.get("item") or {}
            if item.get("type") == "agentMessage" and (item.get("text") or "").strip():
                reply_received = True
        if method == "turn/completed":
            turn = data.get("turn") or {}
            if turn.get("id") != turn_id:
                continue
            if turn.get("status") != "completed":
                raise RuntimeError("The submitted turn did not complete successfully.")
            if not reply_received:
                reply_received = any(item.get("type") == "agentMessage" and
                                     (item.get("text") or "").strip() for item in (turn.get("items") or []))
            if not reply_received:
                raise RuntimeError("The submitted turn completed without a confirmed assistant reply.")
            return {"turnId": turn_id, "replyReceived": True}
