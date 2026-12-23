"""CLI: run the worker, or enqueue a local notification without bot credentials."""
import argparse
import os
from pathlib import Path
from .config import Config
from .jobs import Jobs
from .telegram import Telegram
from .outbox import Outbox
from .app import Bridge


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--state", type=Path, default=Path("state/bridge.sqlite"))
    sub = ap.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--config", type=Path, default=Path("config.json"))
    notify = sub.add_parser("notify")
    notify.add_argument("--title", required=True)
    notify.add_argument("--message", required=True)
    args = ap.parse_args()
    os.umask(0o077)
    if args.command == "notify":
        print("Queued notification", Outbox(args.state).add(args.title + "\n" + args.message))
        return
    config = Config.load(args.config)
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    owner = int(os.environ.get("TELEGRAM_OWNER_ID", "0"))
    bridge = Bridge(config, Jobs(config), owner)
    telegram = Telegram(token)
    outbox = Outbox(args.state)
    try:
        bridge.run(telegram, outbox)
    except KeyboardInterrupt:
        for job_id in bridge.jobs.ids():
            bridge.jobs.cancel(job_id)
        # Give worker threads time to terminate process groups.
        import time
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline and any(bridge.jobs.get(i)["status"] in {"queued", "running"} for i in bridge.jobs.ids()):
            time.sleep(.1)

if __name__ == "__main__":
    main()
