import os
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from vocab_tutor.admin.registry import GuestAdmin
from vocab_tutor.config import external_notices, state_directory
from vocab_tutor.decks.publish import LEGACY_VERSION, read_catalog, write_catalog
from vocab_tutor.guest_notices import drain, main


class ExternalWorkerTests(TestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_external_delivery_is_opt_in(self):
        self.assertFalse(external_notices())
        os.environ.update(TUTOR_NOTICE_MODE="external", STATE_DIRECTORY="/tmp/example")
        self.assertTrue(external_notices())
        self.assertEqual(state_directory(), Path("/tmp/example"))
        os.environ["TUTOR_NOTICE_MODE"] = "typo"
        with self.assertRaises(ValueError):
            external_notices()

    @patch.dict(os.environ, {"TUTOR_NOTICE_MODE": "external", "TUTOR_NOTICE_SOCKET": "fixture"}, clear=True)
    @patch("sys.argv", ["guest_notices", "drain"])
    def test_only_deliverable_approvals_start_telegram(self):
        with TemporaryDirectory() as directory, patch("vocab_tutor.guest_notices.relay") as relay:
            os.environ["TUTOR_STATE_DIR"] = directory
            with closing(GuestAdmin(Path(directory) / "management.sqlite3")) as admin:
                with patch.dict(sys.modules, {"aiogram": None}):
                    main()
                    relay.assert_not_called()
                    admin.observe(123, "Guest", None)
                    main()
                    relay.assert_called_once()
                    admin.set_access(123, "approve")
                    admin.set_access(123, "ban")
                    main()
                admin.set_access(123, "unban")
                admin.observe(456, "Second", None)
                with patch("vocab_tutor.guest_notices.approvals", side_effect=TimeoutError) as send:
                    with self.assertRaises(TimeoutError):
                        main()
                    send.assert_awaited_once()
                self.assertEqual(relay.call_count, 2)

    def test_retry_uses_the_current_guest_status(self):
        with closing(GuestAdmin(":memory:")) as admin, patch("vocab_tutor.guest_notices.relay") as relay:
            admin.observe(123, "Guest", None)
            relay.side_effect = TimeoutError
            with self.assertRaises(TimeoutError):
                drain(admin, "fixture")
            admin.set_access(123, "approve")
            relay.side_effect = None
            drain(admin, "fixture")
            drain(admin, "fixture")
            self.assertEqual(relay.call_count, 2)
            self.assertEqual(relay.call_args.args[1]["buttons"][0]["callback_data"], "tutor-access:ban:123")

    def test_existing_catalog_keeps_its_installation_marker(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.json"
            write_catalog(path, {"version": LEGACY_VERSION, "cards": [{"answer": "de fiets"}]})
            self.assertEqual(read_catalog(path)["version"], LEGACY_VERSION)

    def test_external_commands_are_scoped_to_the_bridge(self):
        from vocab_tutor.admin.access import handle

        with closing(GuestAdmin(":memory:")) as admin:
            admin.observe(123, "Guest", None)
            args = admin, "tutor-info:users:1", Path(".")
            self.assertIn("/tutor approve", handle(*args, external=True))
            self.assertIn("/approve", handle(*args))
