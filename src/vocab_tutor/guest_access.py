"""Handle one request from a trusted local administrator over a private socket."""

import json
import sys
from contextlib import closing

from vocab_tutor.admin.access import handle
from vocab_tutor.admin.registry import GuestAdmin
from vocab_tutor.config import state_directory


def main():
    state = state_directory()
    request = sys.stdin.buffer.readline(128).decode("ascii").rstrip("\n")
    with closing(GuestAdmin(state / "management.sqlite3")) as admin:
        result = handle(admin, request, state / "users", external=True)
        print(json.dumps(result, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
