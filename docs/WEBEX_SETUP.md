# Webex Teams Setup - Bot Token & Room ID

The tool and Jenkins post as a **Webex bot**.  Unlike a personal access token, a bot's
token does not expire every 12 hours, and messages clearly come from the tool, not a person.

## 1. Create the bot (Ken)

1. Sign in at <https://developer.webex.com> → avatar → **My Webex Apps** → **Create a New App** → **Create a Bot**.
2. Name: `NetRewind Bot` · Username: e.g. `netrewind-bot` (becomes `netrewind-bot@webex.bot`) · pick an icon.
3. Click **Add Bot** and **copy the Bot Access Token immediately** - it is shown only once.
   (Lost it? Use *Regenerate Access Token* on the same page.)

## 2. Create the room and add the bot

1. In the Webex app create a space, e.g. **"NetRewind - Change Incidents"**.
2. Add Ken, Christian, Miko **and** the bot's email (`netrewind-bot@webex.bot`).

## 3. Find the room ID

With the bot token (a bot only sees rooms it belongs to):

```bash
curl -s https://webexapis.com/v1/rooms \
     -H "Authorization: Bearer $WEBEX_BOT_TOKEN" | python3 -m json.tool
```

Copy the `id` of your room.

## 4. Configure the tool

In `.env` (never commit this file):

```ini
WEBEX_BOT_TOKEN=<bot access token>
WEBEX_ROOM_ID=<room id>
```

Then:

```bash
netrewind check          # last line: ✔ Webex bot can post to room "NetRewind - Change Incidents"
netrewind notify-test    # a test message appears in the room
```

## 5. Configure Jenkins

Add the same two values as **Secret text** credentials with IDs `netrewind-webex-token` and
`netrewind-webex-room-id` (see [JENKINS_SETUP.md](JENKINS_SETUP.md)).

## Security notes

* The token gives full control of the bot - treat it like a password.  If it is ever
  committed, regenerate it at once (removing the commit is not enough).
* The tool sends `Authorization: Bearer <token>` over HTTPS only (`https://webexapis.com/v1`).
