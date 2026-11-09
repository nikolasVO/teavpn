"""Offline preservation checks for the narrowly scoped account API deployment."""
import ast
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

DEPLOY = Path(__file__).resolve().parents[3] / "deploy" / "teavpn"
sys.path.insert(0, str(DEPLOY))
import deploy_router_provisioning_release as deployment


OLD = '''from datetime import timedelta

async def paid_client(db):
    # Preserve settled-order validation verbatim.
    return "settled purchase"

async def router_test_grant(db):
    return "existing bounded test grant"

async def router_access(db):
    return "old access"

async def account_clients(db):
    return "old clients"

async def approve_pairing(db):
    return "old pairing"

async def poll_pairing(db):
    return "live pair exchange"

async def entitlement(db):
    return "old entitlement"

async def revoke_device(db):
    return "live revocation"

async def authenticate_device(db):
    return "live token verification"

async def existing_owner_router_control(db):
    # Keep owner command scoping and traffic aggregation untouched.
    return "live owner control and traffic"
'''
REVIEWED = OLD.replace('return "old access"', 'return await operator_router_access(db)').replace('return "old clients"', 'return "new clients"').replace('return "old pairing"', 'return "new pairing"').replace('return "old entitlement"', 'return "new entitlement"').replace('return "live revocation"', 'return "UNPUBLISHED OWNER CONTROL"') + '''
async def operator_router_access(db):
    return "explicit grant only"

async def unrelated_owner_command(db):
    return "DO NOT DEPLOY"
'''
REVIEWED_MANUAL = REVIEWED.replace('return "live token verification"', 'return "manual principal branch plus unchanged normal token verification"').replace('return "live pair exchange"', 'return "manual principal exchange plus unchanged normal exchange"') + '''
def manual_profile_eligible(client):
    return "explicit active manual profile"

async def device_principal_active(db):
    return "manual owner principal or ordinary active user"

async def operator_manual_access(db):
    return "explicit owner-approved device-code grant"

async def device_access(db):
    return "scoped device access"
'''


class ProvisioningDeploymentTests(unittest.TestCase):
    def test_selective_merge_preserves_paid_revocation_auth_and_ignores_unpublished_owner_code(self):
        merged = deployment.merge_device_patch(OLD, REVIEWED)
        self.assertIn('return "live revocation"', merged)
        self.assertNotIn("UNPUBLISHED", merged)
        self.assertNotIn("DO NOT DEPLOY", merged)
        self.assertNotIn("unrelated_owner_command", merged)
        self.assertIn("explicit grant only", merged)
        self.assertIn("# Preserve settled-order validation verbatim.", merged)
        ast.parse(merged)
        self.assertEqual(deployment.merge_device_patch(merged, REVIEWED), merged)

    def test_direct_broad_device_replacement_is_rejected(self):
        with self.assertRaises(ValueError):
            deployment.verify_device_patch(OLD, REVIEWED)

    def test_manual_branch_requires_explicit_policy_and_preserves_owner_paid_and_revocation(self):
        old = deployment.merge_device_patch(OLD, REVIEWED)
        with self.assertRaisesRegex(ValueError, "explicit --manual-profile"):
            deployment.merge_device_patch(old, REVIEWED_MANUAL)
        merged = deployment.merge_device_patch(old, REVIEWED_MANUAL, manual_profile=True)
        self.assertIn("manual principal branch", merged)
        self.assertIn("manual principal exchange", merged)
        self.assertIn("explicit owner-approved device-code grant", merged)
        self.assertIn("live owner control and traffic", merged)
        self.assertIn("# Keep owner command scoping and traffic aggregation untouched.", merged)
        self.assertIn('return "live revocation"', merged)
        self.assertIn('return "settled purchase"', merged)
        self.assertNotIn("UNPUBLISHED OWNER CONTROL", merged)
        self.assertNotIn("unrelated_owner_command", merged)
        self.assertEqual(deployment.merge_device_patch(merged, REVIEWED_MANUAL, manual_profile=True), merged)
        with self.assertRaises(ValueError):
            deployment.verify_device_patch(old, merged)
        with self.assertRaises(ValueError):
            deployment.verify_device_patch(old, merged.replace('return "live owner control and traffic"', 'return "changed owner scope"'), manual_profile=True)
        # Even an explicit manual deployment cannot replace account/purchase
        # access with an unrelated change from the developer's working tree.
        reviewed = REVIEWED_MANUAL.replace('return "explicit grant only"', 'return "unpublished customer grant change"').replace('return "new clients"', 'return "unpublished customer list change"')
        restricted = deployment.merge_device_patch(old, reviewed, manual_profile=True)
        self.assertNotIn("unpublished customer grant change", restricted)
        self.assertNotIn("unpublished customer list change", restricted)

    def test_changed_imports_or_protected_function_fail_verifier(self):
        merged = deployment.merge_device_patch(OLD, REVIEWED)
        for changed in (merged.replace("from datetime import timedelta", "import os"),
                        merged.replace('return "settled purchase"', 'return "unsafe order shortcut"')):
            with self.assertRaises(ValueError):
                deployment.verify_device_patch(OLD, changed)

    def test_route_and_startup_patches_accept_fleet_and_owner_bases_without_replacing_them(self):
        for name in ("router_fleet", "router_control"):
            before = "from ." + name + " import router as " + name + "_router\napi_router.include_router(" + name + "_router)\n"
            patched = deployment.patch_routes(before)
            self.assertIn(before.splitlines()[0], patched)
            self.assertEqual(deployment.patch_routes(patched), patched)
        for name in ("ensure_fleet_indexes", "ensure_router_fleet_indexes", "ensure_router_control_indexes"):
            before = "async def startup():\n    await " + name + "(db)\n    existing_feature()\n"
            patched = deployment.patch_startup(before)
            self.assertIn("    existing_feature()", patched)
            self.assertEqual(deployment.patch_startup(patched), patched)

    def test_auth_probe_preserves_actual_owner_surface_only_when_deployed(self):
        response = (401, b"", {"Cache-Control": "no-store"})
        with patch.object(deployment, "check_fleet_api", return_value=15) as fleet, patch.object(deployment, "check_owner_api", return_value=20) as owner, patch.object(deployment, "request", return_value=response):
            self.assertEqual(deployment.check_api("http://fixture"), 18)
            owner.assert_not_called(); fleet.assert_called_once()
            self.assertEqual(deployment.check_api("http://fixture", True), 23)
            owner.assert_called_once()
            self.assertEqual(deployment.check_api("http://fixture", True, manual_profile=True), 27)
            self.assertEqual(deployment.check_api("http://fixture", True, manual_profile=True, existing_account_only=True), 29)

    def test_previously_unchanged_release_rejects_new_files_before_activation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            previous = root / "previous"; previous.mkdir()
            (previous / "old.py").write_text("existing code")
            current = root / "current"; current.symlink_to(previous)
            state = root / "state"; state.mkdir()
            tag = "3.1.0-router-provisioning-20261106T150000Z-abcd"
            metadata = {"status": "candidate_passed", "previous": str(previous), "original_files": deployment.tree_hashes(previous)}
            (state / (tag + ".json")).write_text(json.dumps(metadata))
            (previous / "concurrent-feature.py").write_text("feature added after preparation")
            with patch.multiple(deployment, CURRENT=current, STATE=state), patch.object(deployment, "switch") as switch, patch.object(deployment, "run") as run:
                with self.assertRaisesRegex(RuntimeError, "Previous release files changed"):
                    deployment.activate(tag)
                switch.assert_not_called(); run.assert_not_called()

    def test_candidate_clones_live_tree_merges_entitlement_and_preserves_config_and_frontend(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            previous = root / "releases" / "live-fleet"; previous.mkdir(parents=True)
            files = {"api/services/router_devices.py": OLD,
                     "api/routes/__init__.py": "from .router_fleet import router as router_fleet_router\napi_router.include_router(router_fleet_router)\n",
                     "api/server.py": "async def startup():\n    await ensure_router_fleet_indexes(db)\n    old_feature()\n",
                     "web/index.html": "EXISTING SPA + XRAY FEATURES",
                     "web/admin/routers/index.html": "EXISTING ROUTER INVENTORY",
                     "api/unpublished_but_live.py": "LIVE EXTRA MUST REMAIN"}
            for relative, value in files.items():
                path = previous / relative; path.parent.mkdir(parents=True, exist_ok=True); path.write_text(value)
            current = root / "current"; current.symlink_to(previous)
            environment = root / "private.env"; environment.write_text("unchanged")
            payload = root / "payload"
            for relative in deployment.REQUIRED:
                path = payload / relative; path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(REVIEWED if relative.endswith("router_devices.py") else "# reviewed new API\n")
            output = io.StringIO()
            with patch.multiple(deployment, CURRENT=current, RELEASES=root / "releases", STATE=root / "state", ENVIRONMENT=str(environment), PRESERVE_CONFIGS=()), patch.object(deployment, "run"), patch.object(deployment.subprocess, "run"), patch.object(deployment, "check_api", return_value=18), redirect_stdout(output):
                deployment.prepare(payload, str(previous), hashlib.sha256(OLD.encode()).hexdigest())
                report = json.loads(output.getvalue())
                metadata = json.loads((root / "state" / (report["tag"] + ".json")).read_text())
                candidate = deployment.verify_state(metadata)
                self.assertEqual(current.resolve(), previous)
                for relative, value in files.items():
                    if relative not in deployment.PATCHED and relative != "api/services/router_devices.py":
                        self.assertEqual((candidate / relative).read_text(), value)
                merged = (candidate / "api/services/router_devices.py").read_text()
                self.assertIn("live revocation", merged)
                self.assertNotIn("UNPUBLISHED OWNER CONTROL", merged)
                self.assertFalse(metadata["owner_control_present"])
                self.assertEqual(environment.read_text(), "unchanged")
                (candidate / "web/index.html").write_text("altered after checks")
                with self.assertRaises(RuntimeError):
                    deployment.verify_state(metadata)

    def test_payload_rejects_unrelated_files_and_symlinks(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for relative in deployment.REQUIRED:
                path = root / relative; path.parent.mkdir(parents=True, exist_ok=True); path.write_text("# source")
            self.assertEqual(set(deployment.validate_payload(root)), deployment.REQUIRED)
            extra = root / "web/index.html"; extra.parent.mkdir(); extra.write_text("unrequested replacement")
            with self.assertRaises(ValueError):
                deployment.validate_payload(root)
            extra.unlink(); extra.symlink_to(root / "api/services/router_devices.py")
            with self.assertRaises(ValueError):
                deployment.validate_payload(root)

    def test_existing_account_payload_accepts_only_two_provisioning_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for relative in deployment.EXISTING_ACCOUNT_FILES:
                path = root / relative; path.parent.mkdir(parents=True, exist_ok=True); path.write_text("# reviewed endpoint additions")
            self.assertEqual(set(deployment.validate_payload(root, existing_account_only=True)), deployment.EXISTING_ACCOUNT_FILES)
            path = root / "api/services/router_devices.py"; path.write_text("# unrequested device changes")
            with self.assertRaises(ValueError):
                deployment.validate_payload(root, existing_account_only=True)

    def test_existing_account_overlay_preserves_current_router_mobile_registration_and_web_exactly(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            previous = root / "releases" / "live-owner-manual"; previous.mkdir(parents=True)
            routes = deployment.patch_routes("from .router_control import router as router_control_router\napi_router.include_router(router_control_router)\n")
            startup = deployment.patch_startup("async def startup():\n    await ensure_router_control_indexes(db)\n    other_live_feature()\n")
            files = {"api/services/router_devices.py": OLD,
                     "api/services/mobile_account.py": "# exact live mobile service, device token and PKCE logic\n",
                     "api/routes/mobile_account.py": "# exact live mobile routes\n",
                     "api/routes/__init__.py": routes, "api/server.py": startup,
                     "api/services/router_provisioning.py": "# previous account issuance and manual approval\n",
                     "api/routes/router_provisioning.py": '@router.get("/manual-profiles")\n@router.post("/manual-approve")\n',
                     "web/index.html": "EXISTING PUBLIC SPA",
                     "web/admin/routers/index.html": "EXISTING FLEET SPA",
                     "api/live_unrelated.py": "# unrelated live feature\n"}
            for relative, value in files.items():
                path = previous / relative; path.parent.mkdir(parents=True, exist_ok=True); path.write_text(value)
            current = root / "current"; current.symlink_to(previous)
            environment = root / "private.env"; environment.write_text("unchanged")
            payload = root / "payload"
            for relative in deployment.EXISTING_ACCOUNT_FILES:
                path = payload / relative; path.parent.mkdir(parents=True, exist_ok=True); path.write_text("# reviewed existing-account endpoint addition\n")
            output = io.StringIO()
            with (patch.multiple(deployment, CURRENT=current, RELEASES=root / "releases", STATE=root / "state", ENVIRONMENT=str(environment), PRESERVE_CONFIGS=()),
                  patch.object(deployment, "run"), patch.object(deployment.subprocess, "run"),
                  patch.object(deployment, "merge_device_patch", side_effect=AssertionError("Existing-account overlay must never merge router-device code")),
                  patch.object(deployment, "check_api", return_value=29) as probe, redirect_stdout(output)):
                deployment.prepare(payload, str(previous), hashlib.sha256(OLD.encode()).hexdigest(), existing_account_only=True)
                report = json.loads(output.getvalue())
                metadata = json.loads((root / "state" / (report["tag"] + ".json")).read_text())
                self.assertTrue(metadata["existing_account_only"])
                self.assertTrue(metadata["manual_profile"])
                self.assertEqual(set(metadata["preserved_account_files"]), set(deployment.PRESERVED_ACCOUNT_FILES))
                probe.assert_called_once_with("http://127.0.0.1:" + str(deployment.PORT), True, True, True)
                candidate = deployment.verify_state(metadata)
                self.assertEqual(current.resolve(), previous)
                for relative, value in files.items():
                    if relative not in deployment.EXISTING_ACCOUNT_FILES:
                        self.assertEqual((candidate / relative).read_text(), value)
                (candidate / "api/services/mobile_account.py").write_text("# accidental token logic change\n")
                with self.assertRaises(RuntimeError):
                    deployment.verify_state(metadata)

    def test_existing_account_mode_requires_existing_mount_and_rejects_mixed_scope(self):
        with self.assertRaisesRegex(ValueError, "cannot be combined"):
            deployment.prepare("not-read", "not-read", "not-read", manual_profile=True, existing_account_only=True)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            previous = root / "live"; (previous / "api/services").mkdir(parents=True)
            (previous / "api/routes").mkdir()
            (previous / "api/services/router_devices.py").write_text(OLD)
            (previous / "api/routes/__init__.py").write_text("from .router_fleet import router as router_fleet_router\napi_router.include_router(router_fleet_router)\n")
            (previous / "api/server.py").write_text("async def startup():\n    await ensure_router_fleet_indexes(db)\n")
            current = root / "current"; current.symlink_to(previous)
            payload = root / "payload"
            for relative in deployment.EXISTING_ACCOUNT_FILES:
                path = payload / relative; path.parent.mkdir(parents=True, exist_ok=True); path.write_text("# source")
            with patch.object(deployment, "CURRENT", current), patch.object(deployment, "run") as run:
                with self.assertRaisesRegex(RuntimeError, "requires current provisioning registration"):
                    deployment.prepare(payload, str(previous), hashlib.sha256(OLD.encode()).hexdigest(), existing_account_only=True)
                run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
