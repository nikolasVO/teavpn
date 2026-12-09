from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

try:
    from . import openflux_lab as lab
    from . import openflux_lab_remote as worker
except ImportError:
    import openflux_lab as lab
    import openflux_lab_remote as worker


class BoardSettingsTests(unittest.TestCase):
    def parse(self, text):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings"
            path.write_text(text)
            return lab.board_settings(path)

    def test_quoted_guest_link_and_password(self):
        url = "https://boards.yandex.ru/whiteboard/?hash=test_board_123"
        self.assertEqual(self.parse('OPENFLUX_BOARDS_URL="' + url + '"\n'
                                    'OPENFLUX_BOARDS_PASSWORD="a b#c"\n'), (url, "a b#c"))

    def test_untrusted_urls_are_rejected_without_disclosure(self):
        for url in ("http://boards.yandex.ru/?hash=secret", "https://evil.example/?hash=secret",
                    "https://boards.yandex.ru.evil.example/?hash=secret",
                    "https://user:secret@boards.yandex.ru/?hash=secret",
                    "https://boards.yandex.ru:abc/?hash=secret", "https://boards.yandex.ru/"):
            with self.subTest(url=url), self.assertRaises(lab.LabError) as raised:
                self.parse("OPENFLUX_BOARDS_URL=" + url)
            self.assertNotIn("secret", str(raised.exception))

    def test_settings_are_data_and_never_shell_expanded(self):
        self.assertEqual(self.parse("OPENFLUX_BOARDS_PASSWORD='$(do-not-run)'"),
                         ("", "$(do-not-run)"))

    def test_password_requires_authentication_adaptation_before_any_ssh(self):
        with mock.patch.object(lab, "board_settings", return_value=(
                "https://boards.yandex.ru/?hash=test_board", "secret-password")), \
                mock.patch.object(lab, "settings") as settings:
            with self.assertRaises(lab.LabError) as raised:
                lab.run_test("boards")
            self.assertNotIn("secret-password", str(raised.exception))
            settings.assert_not_called()


class IsolationTests(unittest.TestCase):
    def test_board_configs_cannot_silently_use_direct_fallback(self):
        for role in ("client", "exit"):
            config = worker.config_text(role, "boards", "/tmp/private-test",
                "127.0.0.1:12345", "https://boards.yandex.ru/?hash=test_board")
            self.assertIn('[Transport "boards"]', config)
            self.assertNotIn('[Transport "direct"]', config)
            self.assertNotIn("Dial =", config)
            self.assertIn("EncryptionKeyFile =", config)
            self.assertIn("--negotiate", worker.command("openflux", "private.conf"))
            self.assertNotIn("--sensitive", worker.command("openflux", "private.conf"))

    def test_client_proxy_and_transport_have_separate_addresses(self):
        config = worker.config_text("client", "direct", "/tmp/private-test",
            "127.0.0.1:12345", direct_address="127.0.0.1:23456")
        self.assertIn("Socks5 = 127.0.0.1:12345", config)
        self.assertIn("Dial = 127.0.0.1:23456", config)

    def test_config_injection_is_rejected(self):
        with self.assertRaises(ValueError):
            worker.config_text("client", "boards", "/tmp/private-test", "127.0.0.1:12345",
                               'https://boards.yandex.ru/?hash=x\n[Transport "direct"]')

    def test_credentials_are_owner_only(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.key"
            lab.write_private(path, "secret")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_ssh_requires_pinned_host_key_and_batch_key_auth(self):
        args = lab.ssh_base({"identity": "/tmp/key", "known_hosts": "/tmp/pins"})
        self.assertIn("StrictHostKeyChecking=yes", args)
        self.assertIn("BatchMode=yes", args)
        self.assertIn("IdentitiesOnly=yes", args)

    def test_wrong_exit_cannot_be_reported_as_a_working_tunnel(self):
        response = subprocess.CompletedProcess([], 0, b"ip=203.0.113.99\n", b"")
        with mock.patch.object(lab.subprocess, "run", return_value=response), \
                self.assertRaises(lab.LabError):
            lab.probe(12345, "203.0.113.1", mock.Mock(poll=lambda: None))

    def test_process_group_is_stopped_and_reaped(self):
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                   start_new_session=True)
        try:
            worker.stop_process(process)
            self.assertIsNotNone(process.poll())
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()

    def test_remote_controller_protocol_times_out(self):
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
            stdout=subprocess.PIPE, text=True, start_new_session=True)
        try:
            with self.assertRaises(lab.LabError):
                lab.wait_json(process, 0.05)
        finally:
            worker.stop_process(process)
            process.stdout.close()


if __name__ == "__main__":
    unittest.main()
