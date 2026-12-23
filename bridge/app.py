"""Owner-checked command routing and delivery loop."""
import time
from .jobs import Jobs, TERMINAL
from .telegram import TelegramError

class Bridge:
    def __init__(self, config, jobs: Jobs, owner: int):
        if type(owner) is not int or owner <= 0:
            raise ValueError("TELEGRAM_OWNER_ID must be a positive numeric Telegram user ID")
        self.config, self.jobs, self.owner = config, jobs, owner

    def handle(self, update):
        m = update.get("message", {})
        sender, chat = m.get("from", {}), m.get("chat", {})
        if chat.get("type") != "private" or chat.get("id") != self.owner or sender.get("id") != self.owner or sender.get("is_bot") is not False:
            return None
        text = m.get("text", "")
        if not isinstance(text, str) or not text.startswith("/"):
            return None
        parts = text.split(maxsplit=2)
        command = parts[0][1:].split("@", 1)[0].lower()
        if command in {"help", "start"}:
            return "Telegram Agent Bridge\n/projects — list agents and projects\n/jobs — recent jobs\n/status ID — result\n/cancel ID — stop job\n/AGENT PROJECT PROMPT — start a job (e.g. /codex demo summarize the README)"
        if command == "projects":
            return "Projects: " + ", ".join(self.config.projects) + "\nAgents: " + ", ".join(self.config.agents)
        if command == "jobs":
            return "\n".join(f"{j['id']}  {j['agent']}  {j['project']}  {j['status']}" for i in self.jobs.ids() if (j := self.jobs.get(i))) or "No jobs yet."
        if command in {"status", "cancel"}:
            if len(parts) != 2:
                return f"Usage: /{command} ID"
            if command == "cancel":
                return "Cancellation requested." if self.jobs.cancel(parts[1]) else "Unknown or already finished job."
            job = self.jobs.get(parts[1])
            return self.result(job) if job else "Unknown job."
        if command in self.config.agents:
            if len(parts) != 3:
                return f"Usage: /{command} PROJECT PROMPT"
            try:
                job_id = self.jobs.start(command, parts[1], parts[2])
                return f"Started {job_id}\n/status {job_id} · /cancel {job_id}"
            except ValueError as exc:
                return str(exc)
        return "Unknown command. /help"

    @staticmethod
    def result(job):
        header = f"Job {job['id']} — {job['status']}\nExit: {job['exit_code']}\n"
        output = job['output'] or '(No output yet)'
        return header + output[-(3500-len(header)):]

    def run(self, telegram, outbox):
        seen = set()
        while True:
            try:
                # Record completion notices in the durable outbox before delivering.
                for jid in self.jobs.ids(None):
                    job = self.jobs.get(jid)
                    if job and job["status"] in TERMINAL and jid not in seen:
                        outbox.add(self.result(job))
                        seen.add(jid)
                seen.intersection_update(self.jobs.ids(None))
                for _ in range(10):
                    item = outbox.next()
                    if item is None:
                        break
                    ident, message, attempts = item
                    try:
                        telegram.send(self.owner, message)
                    except TelegramError:
                        outbox.retry(ident, attempts)
                        break
                    else:
                        outbox.ack(ident)
                for update in telegram.updates(outbox.offset()):
                    # Consume IDs before starting work to avoid duplicate launches after restart.
                    if update["update_id"] < outbox.offset():
                        continue
                    outbox.save_offset(update["update_id"] + 1)
                    reply = self.handle(update)
                    if reply:
                        outbox.add(reply[:3500])
            except TelegramError:
                time.sleep(5)
