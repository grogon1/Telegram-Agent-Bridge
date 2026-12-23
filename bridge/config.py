"""Fail-closed configuration; the chat cannot change any local command."""
from dataclasses import dataclass
import json
from pathlib import Path
import re

NAME = re.compile(r"[a-z][a-z0-9_-]{0,31}\Z")

@dataclass(frozen=True)
class Agent:
    argv: tuple[str, ...]
    input: str

@dataclass(frozen=True)
class Config:
    root: Path
    projects: dict[str, Path]
    agents: dict[str, Agent]
    timeout: int
    parallel: int
    max_prompt: int

    @classmethod
    def load(cls, path: Path):
        data = json.loads(path.read_text(encoding="utf-8"))
        root = (path.parent / data["workspace_root"]).resolve(strict=True)
        if not root.is_dir():
            raise ValueError("workspace_root must be a directory")
        projects = {}
        for name, value in data["projects"].items():
            directory = (root / value).resolve(strict=True)
            if not NAME.fullmatch(name) or not directory.is_relative_to(root) or not directory.is_dir():
                raise ValueError("invalid project name or project outside workspace")
            projects[name] = directory
        agents = {}
        for name, spec in data["agents"].items():
            argv = spec["argv"]
            mode = spec.get("input", "stdin")
            if not NAME.fullmatch(name) or name in {"help", "start", "jobs", "status", "cancel", "projects"}:
                raise ValueError("invalid or reserved agent name")
            if not isinstance(argv, list) or not argv or any(not isinstance(a, str) or not a or "\0" in a for a in argv):
                raise ValueError("argv must be a nonempty string array")
            if "{prompt}" in argv[0]:
                raise ValueError("prompt cannot choose the executable")
            slots = [a for a in argv if "{prompt}" in a]
            if mode == "argument":
                if slots != ["--print={prompt}"] and slots != ["{prompt}"]:
                    raise ValueError("argument mode needs exactly one prompt slot")
            elif mode != "stdin" or slots:
                raise ValueError("stdin mode cannot include prompt slots")
            agents[name] = Agent(tuple(argv), mode)
        def bounded(key, default, low, high):
            n = data.get(key, default)
            if type(n) is not int or not low <= n <= high:
                raise ValueError(f"invalid {key}")
            return n
        if not projects or not agents:
            raise ValueError("at least one project and agent required")
        return cls(root, projects, agents, bounded("timeout_seconds", 180, 5, 3600),
                   bounded("max_parallel_jobs", 1, 1, 4), bounded("max_prompt_chars", 4000, 1, 16000))
