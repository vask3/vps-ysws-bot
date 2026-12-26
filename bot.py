import os
import re
import threading
from dotenv import load_dotenv
from flask import Flask, jsonify, request
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

load_dotenv()

app = App(token=os.environ["SLACK_BOT_TOKEN"])
ADMIN_NAME = os.environ.get("ADMIN_NAME", "Vasil")
ADMIN_AVATAR_URL = os.environ.get("ADMIN_AVATAR_URL", "")

# Пази ID (ts) на последното съобщение от бота за всеки канал
last_bot_messages = {}


def _extract_user_id(raw_target: str, client) -> str | None:
    match = re.match(r"^<@([A-Z0-9]+)(?:\|[^>]+)?>$", raw_target.strip())
    if match:
        return match.group(1)

    cleaned = raw_target.strip().lstrip("@").lower()
    if re.fullmatch(r"[uw][a-z0-9]{8,}", cleaned):
        return cleaned.upper()

    cursor = None
    while True:
        resp = client.users_list(cursor=cursor)
        for member in resp.get("members", []):
            profile = member.get("profile", {})
            names = {
                member.get("name", "").lower(),
                profile.get("display_name", "").lower(),
                profile.get("real_name", "").lower(),
            }
            if cleaned in names:
                return member.get("id")
        cursor = resp.get("response_metadata", {}).get("next_cursor")
        if not cursor:
            break
    return None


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

    # Ако не си написал ръчно <!channel> или @channel, го добавя автоматично отпред
    if "<!channel>" not in text and "@channel" not in text:
        formatted_text = f"<!channel> {text}"
    else:
        formatted_text = text.replace("@channel", "<!channel>")

    msg = client.chat_postMessage(
        channel=channel_id,
        text=formatted_text,
        username=ADMIN_NAME,
        icon_url=ADMIN_AVATAR_URL if ADMIN_AVATAR_URL else None,
    )
    last_bot_messages[channel_id] = msg["ts"]


@app.command("/vps")
def handle_vps(ack, command, client):
    ack()
    channel_id = command["channel_id"]
    target = command.get("text", "").strip() or "hackvps-eu-1"
    msg = client.chat_postMessage(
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
    last_bot_messages[channel_id] = msg["ts"]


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

    msg = client.chat_postMessage(
        channel=channel_id,
        text=text,
        username=ADMIN_NAME,
        icon_url=ADMIN_AVATAR_URL if ADMIN_AVATAR_URL else None,
    )
    last_bot_messages[channel_id] = msg["ts"]


@app.command("/drop")
def handle_drop(ack, command, client):
    ack()
    channel_id = command["channel_id"]
    payload = command.get("text", "").strip() or "NEXT SLOT OPEN"
    msg = client.chat_postMessage(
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
    last_bot_messages[channel_id] = msg["ts"]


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
            text="Usage: `/whisper @user Your message`",
        )
        return

    target_user_id = _extract_user_id(parts[0], client)
    message = parts[1].strip()

    if not target_user_id:
        client.chat_postEphemeral(
            channel=command["channel_id"],
            user=command["user_id"],
            text=f"Could not find user `{parts[0]}`.",
        )
        return

    try:
        dm_channel = client.conversations_open(users=target_user_id)["channel"]["id"]
        client.chat_postMessage(
            channel=dm_channel,
            text=message,
            username=ADMIN_NAME,
            icon_url=ADMIN_AVATAR_URL if ADMIN_AVATAR_URL else None,
        )
        client.chat_postEphemeral(
            channel=command["channel_id"],
            user=command["user_id"],
            text=f"DM sent to <@{target_user_id}>.",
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
    ts = last_bot_messages.pop(channel_id, None)

    if not ts:
        client.chat_postEphemeral(
            channel=channel_id,
            user=command["user_id"],
            text="No recent bot message to delete in this channel.",
        )
        return

    try:
        client.chat_delete(channel=channel_id, ts=ts)
        client.chat_postEphemeral(
            channel=channel_id,
            user=command["user_id"],
            text="Last bot message deleted.",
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

    if "<!channel>" not in message and "@channel" not in message:
        formatted_message = f"<!channel> {message}"
    else:
        formatted_message = message.replace("@channel", "<!channel>")

    msg = app.client.chat_postMessage(
        channel=channel_id,
        text=formatted_message,
        username=ADMIN_NAME,
        icon_url=ADMIN_AVATAR_URL if ADMIN_AVATAR_URL else None,
    )
    last_bot_messages[channel_id] = msg["ts"]
    return jsonify({"status": "sent"}), 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    threading.Thread(
        target=lambda: web_app.run(host="0.0.0.0", port=port),
        daemon=True,
    ).start()
    SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start()
