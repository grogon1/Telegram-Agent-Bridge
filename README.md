# Telegram Agent Bridge

A small, self-hosted bridge between a private Telegram chat and local coding agents, plus a durable notification queue for ordinary scripts and services. Launch agent prompts from a phone, check progress, cancel a job and receive results without exposing a remote shell.

**[Try the interactive demo](https://grogon1.github.io/Telegram-Agent-Bridge/)** · [Source of the offline demo](docs/index.html)

![Illustrative preview with synthetic data only](docs/screenshots/demo.svg)

![Architecture showing private Telegram chat, allowlisted bridge, local agent and SQLite outbox](docs/screenshots/architecture.svg)

## Features

- `/codex <project> <prompt>` and `/anti <project> <prompt>` with locally configured CLI adapters. Add any non-reserved agent alias through configuration.
- `/projects`, `/jobs`, `/status <id>`, `/cancel <id>`; completed job notifications arrive automatically.
- A local `notify` CLI for sending event notifications from scripts, CI or cron through a persistent SQLite outbox; no Telegram credentials required by the producer.
- One verified owner in a private chat, named project allowlist, fixed argument vectors (never `shell=True`), bounded output, timeout, cancellation and configurable concurrency.
- Interactive, synthetic browser demo, with no network calls, tokens, accounts or real execution.

## Install on Linux

Python 3.11+ is required. The bridge uses only the Python standard library. Install and authenticate your chosen agent CLI separately, under a dedicated unprivileged user. The example CLI flags are starting points for local installations, not a guarantee of compatibility with every CLI release. Check your installed CLI's help and test it in an isolated sample workspace first.

```sh
git clone https://github.com/grogon1/Telegram-Agent-Bridge.git
cd Telegram-Agent-Bridge
cp config.example.json config.json
mkdir -p workspace/demo
printf '# Demo project\n' > workspace/demo/README.md
```

Create a Telegram bot using BotFather, obtain the bot token and determine your numeric Telegram **user** ID through a trusted method. Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_OWNER_ID` in the worker's environment using your usual secure secret-management approach. Never commit or paste your credentials into a prompt. `.env.example` lists variable names only; the worker does not automatically load `.env` files. Then run:

```sh
python3 -m bridge run --config config.json
```

Send `/help` to your bot in a private chat. Other users, groups, channels and bots are ignored. Only a single bridge worker should poll a given bot and use its state database.

### Example workflow

```text
/projects
/codex demo Summarize the README without editing files.
/anti demo Suggest two documentation improvements.
/jobs
/status <job-id>
/cancel <job-id>
```

The chat receives a job ID quickly, then a result when the process exits. Job records are in memory (up to 100); after a restart, running jobs are not recovered. Completed notices are queued once observed, with at-least-once delivery; a crash between send and acknowledge can theoretically duplicate a notification. Updates are marked consumed before command execution to prevent automatic replay; a crash in that tiny interval can lose a command. Do not rely on this as a transactional task scheduler.

### Send a notification from a script

```sh
python3 -m bridge notify --title 'Demo build' --message 'Checks passed.'
```

The enqueue command shares the same SQLite path as the worker (`state/bridge.sqlite` by default); use `--state /path/to/bridge.sqlite` before the subcommand when needed. Producers should share only the queue with the bridge, not its secret environment. Failed delivery is retried with bounded exponential delay. Queue content is local plaintext; protect it like private messages.

### Configuration

Copy `config.example.json`. Map friendly project names to directories under `workspace_root`. The configured root and project folders must exist. Symlinks resolving outside the root are rejected. Each agent has an `argv` array and `input` setting. `stdin` supplies the prompt through standard input; `argument` supports exactly one `{prompt}` or `--print={prompt}` argument, never a shell expression. Set `timeout_seconds`, `max_parallel_jobs` and `max_prompt_chars` for your resource budget. Jobs in the same project cannot overlap. Flags in the sample are read-only/planning-oriented; configure your own compatible adapters for your installed tools.

## Security model and limitations

This bridge is an **authorization and orchestration layer, not a filesystem sandbox**. The project allowlist chooses the initial working directory; an agent can access whatever its OS identity and its own sandbox allow. A malicious or mistaken prompt could cause an agent to act outside that directory. Use a separate low-privilege account/container, isolated checkouts and read-only mounts where appropriate. Never run as root or with automatic approval/full-access flags on production infrastructure. Install only trusted agents and do not give them access to credentials, sensitive files or live systems. Do not assume process-group termination stops a process that deliberately escapes its group. Review agent outputs before allowing them to reach Telegram, where they are handled by Telegram's infrastructure. The bridge does not log prompts or Telegram tokens and passes only a small environment allowlist to child agents, but cannot prevent an agent from reading files accessible to its OS user. Use a dedicated bot token, never share it publicly, and treat Telegram access to the authorized account as sensitive.

## Demo and tests

Open `docs/index.html` locally in a browser to try the fully offline demo. Start a mock Codex or Antigravity job, watch it progress, cancel it, or send a synthetic build notification. The demo never talks to Telegram, invokes a CLI or transmits prompts.

```sh
python3 -m unittest discover -s tests -v
```

Tests exercise project traversal/symlinks, owner checks, fixed prompt passing, child environment, output bounds, timeout/cancellation and durable notification queuing. They use local mock executables, not actual agent accounts or Telegram. No production service, account data or credentials are bundled.

## License

MIT. Contributions and issues welcome. Telegram Agent Bridge is an independent community project, not affiliated with Telegram or any agent vendor.
