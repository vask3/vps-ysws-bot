import os
import threading
from dotenv import load_dotenv
from flask import Flask, request, jsonify
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

load_dotenv()

app = App(token=os.environ["SLACK_BOT_TOKEN"])
ADMIN_NAME = os.environ.get("ADMIN_NAME", "Vasil")
ADMIN_AVATAR_URL = os.environ.get("ADMIN_AVATAR_URL", "")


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

    client.chat_postMessage(
        channel=channel_id,
        text=text,
        username=ADMIN_NAME,
        icon_url=ADMIN_AVATAR_URL if ADMIN_AVATAR_URL else None,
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

    app.client.chat_postMessage(
        channel=channel_id,
        text=message,
        username=ADMIN_NAME,
        icon_url=ADMIN_AVATAR_URL if ADMIN_AVATAR_URL else None,
    )
    return jsonify({"status": "sent"}), 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    threading.Thread(
        target=lambda: web_app.run(host="0.0.0.0", port=port),
        daemon=True,
    ).start()
    SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start()
