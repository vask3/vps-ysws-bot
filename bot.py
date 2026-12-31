import json
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv
from flask import Flask, jsonify, request
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

load_dotenv()

app = App(token=os.environ["SLACK_BOT_TOKEN"])
ADMIN_NAME = os.environ.get("ADMIN_NAME", "Vasil")
ADMIN_AVATAR_URL = os.environ.get("ADMIN_AVATAR_URL", "")
INTRO_MESSAGE = "I'm HackVPS, an assistant for the HackVPS team."

# New Year DM settings
NY_CHANNEL_ID = os.environ.get("NY_CHANNEL_ID", "C0CV9A7PJ3H")
NY_STATE_FILE = os.environ.get("NY_STATE_FILE", "ny_sent.json")
NY_YEAR = 2027
NY_MESSAGES = [
    "Happy New Year! Wishing you a calm, bug-free 2027 and lots of shipped projects.",
    "Happy New Year! May your servers stay up, your deploys stay green, and your ideas actually finish.",
    "Happy New Year! Hope 2027 brings good people, clean builds, and zero 3 AM outages.",
]

try:
    auth_info = app.client.auth_test()
    BOT_USER_ID = auth_info.get("user_id")
    BOT_ID = auth_info.get("bot_id")
except Exception:
    BOT_USER_ID = None
    BOT_ID = None

seen_dm_users = set()


def _extract_user_id(raw_target: str) -> str | None:
    target = raw_target.strip()
    match = re.match(r"^<@([UW][A-Z0-9]+)(?:\|[^>]+)?>$", target, re.IGNORECASE)
    if match:
        return match.group(1).upper()

    cleaned = target.lstrip("@").upper()
    if re.fullmatch(r"[UW][A-Z0-9]{8,}", cleaned):
        return cleaned

    return None


def _is_first_dm(client, dm_channel: str, target_user_id: str) -> bool:
    if target_user_id in seen_dm_users:
        return False

    try:
        history = client.conversations_history(channel=dm_channel, limit=20)
        for msg in history.get("messages", []):
            if (BOT_ID and msg.get("bot_id") == BOT_ID) or (
                BOT_USER_ID and msg.get("user") == BOT_USER_ID
            ):
                seen_dm_users.add(target_user_id)
                return False
    except Exception:
        pass

    return True


def _load_ny_sent() -> set[str]:
    if os.path.exists(NY_STATE_FILE):
        try:
            with open(NY_STATE_FILE, "r", encoding="utf-8") as f:
                return set(json.load(f))
        except Exception:
            pass
    return set()


def _save_ny_sent(sent: set[str]) -> None:
    try:
        with open(NY_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(sorted(sent), f)
    except Exception as err:
        print(f"[NY] Failed to save state: {err}")


def new_year_worker():
    sent = _load_ny_sent()
    print(f"[NY] Started watcher for channel {NY_CHANNEL_ID} (already sent: {len(sent)})")

    while True:
        try:
            now_utc = datetime.now(timezone.utc)
            members_resp = app.client.conversations_members(
                channel=NY_CHANNEL_ID, limit=1000
            )
            members = members_resp.get("members", [])

            for idx, uid in enumerate(members):
                if uid in sent or (BOT_USER_ID and uid == BOT_USER_ID):
                    continue

                info = app.client.users_info(user=uid).get("user", {})
                if info.get("is_bot") or info.get("deleted"):
                    continue

                tz_offset = info.get("tz_offset", 0)
                local_now = now_utc + timedelta(seconds=tz_offset)

                if (
                    local_now.year == NY_YEAR
                    and local_now.month == 1
                    and local_now.day == 1
                    and local_now.hour == 0
                    and local_now.minute < 5
                ):
                    dm = app.client.conversations_open(users=uid)
                    dm_channel = dm.get("channel", {}).get("id")
                    if dm_channel:
                        text = NY_MESSAGES[idx % len(NY_MESSAGES)]
                        app.client.chat_postMessage(
                            channel=dm_channel,
                            text=text,
                            username=ADMIN_NAME,
                            icon_url=ADMIN_AVATAR_URL if ADMIN_AVATAR_URL else None,
                        )
                        sent.add(uid)
                        _save_ny_sent(sent)
                        print(f"[NY] Sent New Year DM to {uid} (tz_offset={tz_offset})")
                        time.sleep(1.2)
        except Exception as err:
            print(f"[NY] Error: {err}")

        time.sleep(30)


@app.event("member_joined_channel")
def welcome_new_member(event, client, logger):
    channel_id = event["channel"]
    user_id = event["user"]

    try:
        client.chat_postEphemeral(
            channel=channel_id,
            user=user_id,
            text=f"Welcome to the channel, <@{user_id}>!",
            blocks=[
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": (
                            f"Welcome, <@{user_id}>!\n"
                            "Only *you* can see this message.\n\n"
                            "*Quick start:*\n"
                            "- Check the pinned messages.\n"
                            "- Ask questions directly in the channel."
                        ),
                    },
                },
                {
                    "type": "actions",
                    "elements": [
                        {
                            "type": "button",
                            "text": {"type": "plain_text", "text": "Got it"},
                            "style": "primary",
                            "action_id": "welcome_ack",
                        }
                    ],
                },
            ],
        )
    except Exception as err:
        logger.error(f"Failed to send welcome message: {err}")


@app.action("welcome_ack")
def handle_welcome_ack(ack, respond):
    ack()
    respond(replace_original=True, text="Confirmed. Enjoy the channel.")


@app.command("/announce")
def handle_announce(ack, command, client):
    ack()
    text = command.get("text", "").strip()
    channel_id = command["channel_id"]

    if not text:
        client.chat_postEphemeral(
            channel=channel_id,
            user=command["user_id"],
            text="Usage: `/announce Your message here`",
        )
        return

    clean_text = text.replace("<!channel>", "").replace("@channel", "").strip()

    msg = client.chat_postMessage(
        channel=channel_id,
        text=clean_text,
        username=ADMIN_NAME,
        icon_url=ADMIN_AVATAR_URL if ADMIN_AVATAR_URL else None,
    )

    try:
        client.pins_add(channel=channel_id, timestamp=msg["ts"])
    except Exception as err:
        client.chat_postEphemeral(
            channel=channel_id,
            user=command["user_id"],
            text=f"Posted, but could not pin: `{err}`",
        )


@app.command("/vps")
def handle_vps(ack, command, client):
    ack()
    channel_id = command["channel_id"]
    target = command.get("text", "").strip() or "hackvps-eu-1"
    client.chat_postMessage(
        channel=channel_id,
        text=(
            f"`{target}` · *online*\n"
            "• CPU: `0.4%` · RAM: `118/512 MB`\n"
            "• Uptime: `render-keepalive`\n"
            f"• Owner: *{ADMIN_NAME}*"
        ),
        username=ADMIN_NAME,
        icon_url=ADMIN_AVATAR_URL if ADMIN_AVATAR_URL else None,
    )


@app.command("/say")
def handle_say(ack, command, client):
    ack()
    channel_id = command["channel_id"]
    text = command.get("text", "").strip()
    if not text:
        client.chat_postEphemeral(
            channel=channel_id,
            user=command["user_id"],
            text="Usage: `/say message`",
        )
        return

    client.chat_postMessage(
        channel=channel_id,
        text=text,
        username=ADMIN_NAME,
        icon_url=ADMIN_AVATAR_URL if ADMIN_AVATAR_URL else None,
    )


@app.command("/drop")
def handle_drop(ack, command, client):
    ack()
    channel_id = command["channel_id"]
    payload = command.get("text", "").strip() or "NEXT SLOT OPEN"
    client.chat_postMessage(
        channel=channel_id,
        blocks=[
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*DROP*\n```{payload}```",
                },
            },
            {
                "type": "context",
                "elements": [
                    {"type": "mrkdwn", "text": f"Posted by *{ADMIN_NAME}*"}
                ],
            },
        ],
        username=ADMIN_NAME,
        icon_url=ADMIN_AVATAR_URL if ADMIN_AVATAR_URL else None,
    )


@app.command("/who")
def handle_who(ack, respond):
    ack()
    respond(
        response_type="ephemeral",
        text=f"Bot: *HackVPS* | Mode: *Socket Mode* | Alias: *{ADMIN_NAME}*",
    )


@app.command("/whisper")
def handle_whisper(ack, command, client):
    ack()
    text = command.get("text", "").strip()
    parts = text.split(maxsplit=1)

    if len(parts) < 2:
        client.chat_postEphemeral(
            channel=command["channel_id"],
            user=command["user_id"],
            text="Usage: `/whisper @user_or_ID Your message`",
        )
        return

    target_user_id = _extract_user_id(parts[0])
    message = parts[1].strip()

    if not target_user_id:
        client.chat_postEphemeral(
            channel=command["channel_id"],
            user=command["user_id"],
            text=f"Please use a Member ID (like `U0BUYUKP4TG`) or mention from Slack, not `{parts[0]}`.",
        )
        return

    try:
        dm_channel = client.conversations_open(users=target_user_id)["channel"]["id"]
        first_dm = _is_first_dm(client, dm_channel, target_user_id)

        if first_dm:
            client.chat_postMessage(
                channel=dm_channel,
                text=INTRO_MESSAGE,
            )

        client.chat_postMessage(
            channel=dm_channel,
            text=message,
            username=ADMIN_NAME,
            icon_url=ADMIN_AVATAR_URL if ADMIN_AVATAR_URL else None,
        )
        seen_dm_users.add(target_user_id)

        client.chat_postEphemeral(
            channel=command["channel_id"],
            user=command["user_id"],
            text=(
                f"DM sent to <@{target_user_id}>"
                + (" (with intro)." if first_dm else ".")
            ),
        )
    except Exception as err:
        client.chat_postEphemeral(
            channel=command["channel_id"],
            user=command["user_id"],
            text=f"Failed to send DM: `{err}`",
        )


@app.command("/undo")
def handle_undo(ack, command, client):
    ack()
    channel_id = command["channel_id"]
    raw_arg = command.get("text", "").strip()
    skip = int(raw_arg) - 1 if raw_arg.isdigit() and int(raw_arg) >= 1 else 0

    try:
        history = client.conversations_history(channel=channel_id, limit=100)
        messages = history.get("messages", [])

        bot_msgs = [
            msg
            for msg in messages
            if (BOT_ID and msg.get("bot_id") == BOT_ID)
            or (BOT_USER_ID and msg.get("user") == BOT_USER_ID)
        ]

        if skip >= len(bot_msgs):
            client.chat_postEphemeral(
                channel=channel_id,
                user=command["user_id"],
                text="No matching bot message found in the recent channel history.",
            )
            return

        target = bot_msgs[skip]
        client.chat_delete(channel=channel_id, ts=target["ts"])
        client.chat_postEphemeral(
            channel=channel_id,
            user=command["user_id"],
            text="Deleted bot message from channel history.",
        )
    except Exception as err:
        client.chat_postEphemeral(
            channel=channel_id,
            user=command["user_id"],
            text=f"Failed to delete message: `{err}`",
        )


web_app = Flask(__name__)


@web_app.route("/", methods=["GET"])
def health():
    return jsonify({"service": "HackVPS", "status": "ok"}), 200


@web_app.route("/portal/announce", methods=["POST"])
def portal_announce():
    payload = request.json or {}
    channel_id = payload.get("channel_id")
    message = payload.get("message")

    if not channel_id or not message:
        return jsonify({"error": "channel_id and message are required"}), 400

    clean_message = message.replace("<!channel>", "").replace("@channel", "").strip()

    msg = app.client.chat_postMessage(
        channel=channel_id,
        text=clean_message,
        username=ADMIN_NAME,
        icon_url=ADMIN_AVATAR_URL if ADMIN_AVATAR_URL else None,
    )
    try:
        app.client.pins_add(channel=channel_id, timestamp=msg["ts"])
    except Exception:
        pass
    return jsonify({"status": "sent"}), 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    threading.Thread(
        target=lambda: web_app.run(host="0.0.0.0", port=port),
        daemon=True,
    ).start()
    threading.Thread(
        target=new_year_worker,
        daemon=True,
    ).start()
    SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start()
