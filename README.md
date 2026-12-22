# palgate-grok

[עברית](README.he.md)

A small personal MCP server with one tool, `open_gate`. It lets Grok open your PalGate gate when you ask it to.
Each person runs their own copy, with their own PalGate account, on their own free Vercel account.

> **The connector address is a key.** Anyone who has the full address can open your gate. Do not post it, send it or show it in a screenshot.
>
> This is an unofficial project. It is not made or supported by PalGate and may stop working if PalGate changes its service. Use it only for a gate that you are allowed to open, and at your own risk.

## What you need

- A gate that already opens over the internet from your PalGate app.
- Python 3.10 or newer, and Node.js (for the Vercel CLI, 69.0.0 or newer).
- A [Vercel](https://vercel.com) account.
- A Grok account that can add a custom connector.

## Setup

Run the commands in a terminal, inside this folder. On Windows, use WSL.

**1. Link your PalGate account**

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install qrcode
python scripts/link_device.py
```

The script shows a QR code. In the PalGate app, open the menu (⋮) > Linked Devices > Link a Device, and scan it.
If you have several gates, pick one. The script creates a random `MCP_SECRET` and saves everything to `.env.local` on your computer. It does not print the secrets.

**2. Deploy to Vercel in dry-run mode**

```bash
npm install -g vercel@latest
vercel login
vercel link
grep -E '^(MCP_SECRET|PALGATE_|DRY_RUN)' .env.local | vercel env set --file - --environment production
vercel deploy --prod
```

`DRY_RUN=1` is already set, so the server answers but never opens the gate.

**3. Add it to Grok**

Open [grok.com/connectors](https://grok.com/connectors) > New Connector > Custom, and enter:

```
https://<your-project>.vercel.app/mcp/<MCP_SECRET>
```

Use the production address that Vercel shows and the `MCP_SECRET` value from `.env.local`.
Ask Grok to open the gate. It should report a dry run.

**4. Go live**

```bash
vercel env set DRY_RUN=0 --environment production --force
vercel deploy --prod
```

Try it once while you can see the gate.

## Environment variables

| Name | Meaning |
|---|---|
| `MCP_SECRET` | 32+ characters. The key in the address (or `Authorization: Bearer`). |
| `MCP_SECRET_<NAME>` | Optional extra person, with a different secret. Logged as `<name>`. |
| `PALGATE_PHONE`, `PALGATE_SESSION_TOKEN`, `PALGATE_TOKEN_TYPE` | Your PalGate link, from `scripts/link_device.py`. |
| `PALGATE_DEVICE_ID` | Gate id, optionally `<id>:<output>`. |
| `PALGATE_OUTPUT_NUM` | Optional output number override. |
| `DRY_RUN` | `1` = never call PalGate. |

A change to a variable takes effect only after another `vercel deploy --prod`.

## Add or remove a person

Give each person their own secret, so you can remove one without affecting the others:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
vercel env add MCP_SECRET_GUEST --environment production
vercel deploy --prod
```

To remove them, run `vercel env remove MCP_SECRET_GUEST --environment production` and deploy again.

## Safety

- If an address leaks, set a new `MCP_SECRET`, deploy, and update the connector in Grok.
- To cut the server off completely, remove the linked device in the PalGate app (menu > Linked Devices).
- Never commit `.env.local`. Git and Vercel uploads already ignore it.
- Vercel logs the request path, which holds the secret. Do not share those logs.

## If Grok says the gate opened but it did not

Grok can claim success without calling the tool. In the Vercel project's logs, look for `open_gate.result`:

- No such line: Grok did not call the server. Check the connector, and ask again in a new chat.
- `"ok": false`: PalGate refused. The line holds its message.
- `open_gate.dry_run`: `DRY_RUN` is still on, or you did not deploy after changing it.

## Code

- `api/mcp.py`: Vercel Python function (MCP Streamable HTTP, JSON responses, standard library only).
- `api/_palgate/core.py`: MCP handling, config, PalGate call, 5-second cooldown, logs without secrets.
- `api/_palgate/pylgate/`: unmodified copy of the token generator from [DonutByte/pylgate](https://github.com/DonutByte/pylgate) (commit 36afc13).
- `scripts/link_device.py`: links a PalGate account and writes `.env.local`.

```bash
pip install pytest
python3 -m pytest -q tests
```

## License

GPL-3.0, see [LICENSE](LICENSE). It includes pylgate, by DonutByte and contributors, under the same license.
If you pass on a changed version, keep it under GPL-3.0 and include the source. There is no warranty.
