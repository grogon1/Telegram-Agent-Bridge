"""Run fixed argument vectors, bounded output, timeout and process-group cancellation."""
from dataclasses import dataclass, field
import os
import signal
import subprocess
import threading
import time
import uuid
from .config import Config

TERMINAL = {"succeeded", "failed", "cancelled", "timed_out"}
MAX_OUTPUT = 12000
ENV_NAMES = {"HOME", "PATH", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "USER"}

@dataclass
class Job:
    id: str
    agent: str
    project: str
    status: str = "queued"
    output: str = ""
    exit_code: int | None = None
    cancel: threading.Event = field(default_factory=threading.Event, repr=False)

class Jobs:
    def __init__(self, config: Config):
        self.config = config
        self.lock = threading.Lock()
        self.items: dict[str, Job] = {}

    def start(self, agent: str, project: str, prompt: str) -> str:
        if agent not in self.config.agents or project not in self.config.projects:
            raise ValueError("unknown agent or project; see /projects")
        if not prompt.strip() or len(prompt) > self.config.max_prompt or "\0" in prompt:
            raise ValueError("empty or oversized prompt")
        with self.lock:
            active = [j for j in self.items.values() if j.status not in TERMINAL]
            if len(active) >= self.config.parallel or any(j.project == project for j in active):
                raise ValueError("busy: wait for a current job or cancel it")
            while len(self.items) >= 100:
                old = next((k for k, v in self.items.items() if v.status in TERMINAL), None)
                if old is None:
                    break
                self.items.pop(old)
            job = Job(uuid.uuid4().hex[:12], agent, project)
            self.items[job.id] = job
        threading.Thread(target=self._run, args=(job, prompt), daemon=True).start()
        return job.id

    def _run(self, job: Job, prompt: str):
        proc = None
        tail = bytearray()
        status = "failed"
        code = None
        def read_output(stream):
            while chunk := stream.read(4096):
                tail.extend(chunk)
                if len(tail) > MAX_OUTPUT:
                    del tail[:-MAX_OUTPUT]
        def terminate(process):
            # Kill the process group, not only the parent. Linux/POSIX only.
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(process.pid, sig)
                except ProcessLookupError:
                    break
                if sig == signal.SIGTERM:
                    time.sleep(0.25)
        reader = None
        try:
            spec = self.config.agents[job.agent]
            cwd = self.config.projects[job.project].resolve(strict=True)
            if not cwd.is_dir() or not cwd.is_relative_to(self.config.root.resolve(strict=True)):
                raise ValueError("project path no longer inside workspace")
            argv = [a.replace("{prompt}", prompt) for a in spec.argv]
            if job.cancel.is_set():
                status = "cancelled"
                return
            proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE if spec.input == "stdin" else subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True,
                                    env={k: v for k, v in os.environ.items() if k in ENV_NAMES}, shell=False)
            with self.lock:
                job.status = "running"
            reader = threading.Thread(target=read_output, args=(proc.stdout,), daemon=True)
            reader.start()
            if spec.input == "stdin":
                def write_input():
                    try:
                        proc.stdin.write(prompt.encode("utf-8"))
                    except (BrokenPipeError, OSError):
                        pass
                    finally:
                        proc.stdin.close()
                threading.Thread(target=write_input, daemon=True).start()
            deadline = time.monotonic() + self.config.timeout
            while proc.poll() is None:
                if job.cancel.is_set() or time.monotonic() >= deadline:
                    status = "cancelled" if job.cancel.is_set() else "timed_out"
                    terminate(proc)
                    break
                time.sleep(0.05)
            else:
                status = "succeeded" if proc.returncode == 0 else "failed"
            code = proc.wait(timeout=2)
            # Ensure descendants don't keep stdout or keep running after parent exits.
            terminate(proc)
            if reader is not None:
                reader.join(timeout=2)
        except Exception:
            if proc is not None:
                terminate(proc)
                try: proc.wait(timeout=2)
                except subprocess.TimeoutExpired: pass
            if not tail:
                tail.extend(b"Unable to run configured agent. Check the local setup.")
        finally:
            if proc is not None and proc.stdout is not None and (reader is None or not reader.is_alive()):
                proc.stdout.close()
            with self.lock:
                job.status = status
                job.exit_code = code
                job.output = bytes(tail).decode("utf-8", errors="replace")

    def get(self, job_id):
        with self.lock:
            job = self.items.get(job_id)
            return None if job is None else {"id": job.id, "agent": job.agent, "project": job.project,
                "status": job.status, "exit_code": job.exit_code, "output": job.output}

    def ids(self, limit=20):
        with self.lock:
            ids = list(self.items)[::-1]
            return ids if limit is None else ids[:limit]

    def cancel(self, job_id):
        with self.lock:
            j = self.items.get(job_id)
            if not j or j.status in TERMINAL:
                return False
            j.cancel.set()
            return True
