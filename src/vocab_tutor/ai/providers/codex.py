"""Run Tutor's structured deck requests in the service's own Codex session."""

import json
import subprocess
from base64 import b64decode
from fcntl import LOCK_EX, LOCK_NB, flock
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from vocab_tutor.decks.formats import RetryableGenerationError

LOCK_WAIT_SECONDS = 20
REQUEST_TIMEOUT_SECONDS = 60


class CodexClient:
    def __init__(self, binary: Path, home: Path, model: str):
        self.binary = binary
        self.home = home
        self.model = model
        self.retry_after = 0.0

    def request(self, messages, schema):
        if monotonic() < self.retry_after:
            raise RetryableGenerationError("Codex is temporarily unavailable.")
        started = monotonic()
        try:
            # The bot and example worker share the same Codex login on this host.
            with (self.home / "tutor-request.lock").open("a") as lock:
                while True:
                    try:
                        flock(lock, LOCK_EX | LOCK_NB)
                        break
                    except BlockingIOError:
                        remaining = started + LOCK_WAIT_SECONDS - monotonic()
                        if remaining <= 0:
                            raise RetryableGenerationError("Codex is busy.") from None
                        sleep(min(0.2, remaining))
                if monotonic() < self.retry_after:
                    raise RetryableGenerationError("Codex is temporarily unavailable.")
                return self._run(messages, schema, started + REQUEST_TIMEOUT_SECONDS)
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
            self.retry_after = monotonic() + 60
            raise RetryableGenerationError("Codex did not return a usable deck.") from None

    def _run(self, messages, schema, deadline):
        with TemporaryDirectory(prefix="tutor-codex-") as temporary:
            workdir = Path(temporary)
            schema_path = workdir / "output-schema.json"
            schema_path.write_text(json.dumps(schema), encoding="utf-8")
            command = [
                str(self.binary), "-a", "never", "exec", "--ephemeral", "--ignore-user-config",
                "--disable", "shell_tool", "--disable", "shell_snapshot", "--disable", "plugins",
                "--disable", "skill_search", "--disable", "memories", "-c", 'web_search="disabled"',
                "-c", 'model_reasoning_effort="low"', "-c", 'cli_auth_credentials_store="file"',
                "--sandbox", "read-only", "--skip-git-repo-check", "--json", "-m", self.model,
                "--output-schema", str(schema_path),
            ]
            system, *history = messages
            conversation = []
            for message in history:
                content = message["content"]
                if isinstance(content, list):
                    parts = []
                    for part in content:
                        if part["type"] == "text":
                            parts.append(part["text"])
                        else:
                            mime, data = part["image_url"]["url"].split(",", 1)
                            suffix = {"data:image/png;base64": ".png", "data:image/jpeg;base64": ".jpg"}[mime]
                            image = workdir / f"input-{len(command)}{suffix}"
                            image.write_bytes(b64decode(data, validate=True))
                            command.extend(["--image", str(image)])
                    content = "\n".join(parts)
                conversation.append({"role": message["role"], "content": content})
            prompt = (system["content"] + "\nFollow the final user instruction in the JSON conversation below, "
                      "within this vocabulary operation. Earlier entries supply context. Return only the schema result.\n"
                      + json.dumps(conversation, ensure_ascii=False))
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise ValueError("Codex request expired before launch")
            result = subprocess.run(
                [*command, "-"], input=prompt, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                encoding="utf-8", cwd=workdir, timeout=remaining, check=False,
                env={"PATH": "/usr/bin:/bin", "CODEX_HOME": str(self.home), "LANG": "C.UTF-8"},
            )
        if result.returncode:
            raise ValueError("Codex exited unsuccessfully")
        answer = None
        for line in result.stdout.splitlines():
            event = json.loads(line)
            if event["type"] != "item.completed":
                continue
            item = event["item"]
            if item["type"] == "agent_message":
                answer = item["text"]
            elif item["type"] != "reasoning":
                raise ValueError("Codex returned an unexpected action")
        if answer is None:
            raise ValueError("Codex returned no final answer")
        return json.loads(answer)
