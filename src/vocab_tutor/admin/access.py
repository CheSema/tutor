"""Validate guest management actions from the owner."""
import re
from pathlib import Path

from vocab_tutor.admin.inspection import inspect_guests
from vocab_tutor.admin.registry import GuestAdmin, access_card


def handle(admin: GuestAdmin, request: str, directory: Path, *, external=False):
    action = re.fullmatch(r"tutor-access:(approve|ban|unban):([1-9][0-9]{0,14})", request)
    if action:
        row = admin.set_access(int(action[2]), action[1])
        return access_card(row) if row is not None else None
    inspection = re.fullmatch(r"tutor-info:(users|stats|profile):([1-9][0-9]{0,14})", request)
    if inspection:
        return inspect_guests(admin, directory, inspection[1], int(inspection[2]), external=external)
    return None
