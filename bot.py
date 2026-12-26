@app.command("/vps")
def handle_vps(ack, command, client):
    ack()
    target = command.get("text", "").strip() or "hackvps-eu-1"
    client.chat_postMessage(
        channel=command["channel_id"],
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
    text = command.get("text", "").strip()
    if not text:
        client.chat_postEphemeral(
            channel=command["channel_id"],
            user=command["user_id"],
            text="Usage: `/say message`",
        )
        return

    client.chat_postMessage(
        channel=command["channel_id"],
        text=text,
        username=ADMIN_NAME,
        icon_url=ADMIN_AVATAR_URL if ADMIN_AVATAR_URL else None,
    )


@app.command("/drop")
def handle_drop(ack, command, client):
    ack()
    payload = command.get("text", "").strip() or "NEXT SLOT OPEN"
    client.chat_postMessage(
        channel=command["channel_id"],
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
