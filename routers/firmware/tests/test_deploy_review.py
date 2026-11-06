"""Deployment preservation regressions; temp files and mocked commands only."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("router_deploy_review", ROOT / "deploy/teavpn/deploy_router_release.py")
deployment = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(deployment)


class PreservationReviewTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.base = Path(self.stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.releases = self.base / "releases"
        self.previous = self.releases / "previous"
        self.previous.mkdir(parents=True)
        self.current = self.base / "current"
        self.current.symlink_to(self.previous)
        self.state = self.base / "state"
        self.payload = self.base / "payload"
        self.payload.mkdir()
        self.put(self.previous, "api/server.py", "async def startup_event():\n    await db.command('ping')\n")
        self.put(self.previous, "api/routes/__init__.py", 'api_router = APIRouter(prefix="/api")\n')
        self.put(self.previous, "web/assets/legacy-feature.js", "existing-admin-and-user-features")
        for name in ("api/routes/router_devices.py", "api/services/router_devices.py", "operators/router_test_access.py"):
            self.put(self.payload, name, "# synthetic router payload\n")
        self.put(self.payload, "web/router/activate/index.html", "<p>synthetic activation</p>")
        self.put(self.payload, "web/router/activate/assets/activation-fixture.js", "// synthetic asset")
        config = self.base / "live-config"
        config.write_text("preserved service/nginx configuration")
        self.stack.enter_context(patch.multiple(deployment, CURRENT=self.current, RELEASES=self.releases,
                                              STATE=self.state, PRESERVE_CONFIGS=(config,)))
        self.stack.enter_context(patch.object(deployment, "run", return_value=subprocess.CompletedProcess([], 0, "", "")))
        self.stack.enter_context(patch.object(deployment.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")))
        self.stack.enter_context(patch.object(deployment, "check_api", return_value=7))

    @staticmethod
    def put(root, name, value):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)
        return path

    def prepare(self, update_router=False):
        # Keep preservation tests independent of the tag validator regression.
        with contextlib.redirect_stdout(io.StringIO()), patch.object(deployment, "state_file", side_effect=lambda tag: self.state / (tag + ".json")):
            deployment.prepare(self.payload, self.previous, update_router=update_router)
        return json.loads(next(self.state.glob("*.json")).read_text())

    def test_generated_versioned_tag_is_accepted_by_the_state_validator(self):
        tag = "3.1.0-router-20261106T010000Z-a123"
        self.assertEqual(deployment.state_file(tag), self.state / (tag + ".json"))

    def test_payload_cannot_follow_an_existing_file_symlink_into_live_shared_data(self):
        victim = self.base / "shared-live-module.py"
        victim.write_text("live shared module must stay intact")
        target = self.previous / "api/services/router_devices.py"
        target.parent.mkdir(parents=True)
        target.symlink_to(victim)
        with self.assertRaises((ValueError, RuntimeError)):
            self.prepare()
        self.assertEqual(victim.read_text(), "live shared module must stay intact")
        self.assertEqual(self.current.resolve(), self.previous)

    def test_payload_cannot_follow_a_parent_directory_symlink_outside_the_candidate(self):
        shared = self.base / "shared-live-services"
        shared.mkdir()
        victim = shared / "router_devices.py"
        victim.write_text("shared module before deployment")
        (self.previous / "api/services").symlink_to(shared, target_is_directory=True)
        with self.assertRaises((ValueError, RuntimeError)):
            self.prepare()
        self.assertEqual(victim.read_text(), "shared module before deployment")
        self.assertEqual(self.current.resolve(), self.previous)

    def test_patch_cannot_write_through_the_live_server_module_symlink(self):
        victim = self.base / "shared-live-server.py"
        original = "async def startup_event():\n    await db.command('ping')\n"
        victim.write_text(original)
        path = self.previous / "api/server.py"
        path.unlink()
        path.symlink_to(victim)
        with self.assertRaises((ValueError, RuntimeError)):
            self.prepare()
        self.assertEqual(victim.read_text(), original)

    def test_both_patched_entrypoints_are_frozen_after_candidate_checks(self):
        metadata = self.prepare()
        target = Path(metadata["target"])
        for relative in ("api/server.py", "api/routes/__init__.py"):
            with self.subTest(relative=relative):
                path = target / relative
                original = path.read_text()
                path.write_text(original + "\n# unreviewed change after candidate checks\n")
                try:
                    with self.assertRaises(RuntimeError):
                        deployment.verify_state(metadata)
                finally:
                    path.write_text(original)

    def test_update_changes_only_allowed_router_payload_and_preserves_registration(self):
        routes = self.previous / 'api/routes/__init__.py'
        startup = self.previous / 'api/server.py'
        routes.write_text(deployment.patch_routes(routes.read_text()))
        startup.write_text(deployment.patch_startup(startup.read_text()))
        original_routes, original_startup = routes.read_text(), startup.read_text()
        self.put(self.previous, 'api/services/router_devices.py', '# old router service\n')
        metadata = self.prepare(update_router=True)
        target = Path(metadata['target'])
        self.assertEqual((target / 'api/routes/__init__.py').read_text(), original_routes)
        self.assertEqual((target / 'api/server.py').read_text(), original_startup)
        self.assertEqual((target / 'api/services/router_devices.py').read_text(), '# synthetic router payload\n')
        self.assertEqual((target / 'web/assets/legacy-feature.js').read_text(), 'existing-admin-and-user-features')
        self.assertEqual(deployment.verify_state(metadata), target)


if __name__ == "__main__":
    unittest.main()
