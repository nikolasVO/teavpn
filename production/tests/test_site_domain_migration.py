"""A domain migration must preserve published code, credentials, and old APIs."""
import importlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "deploy/teavpn"))
migration = importlib.import_module("migrate_site_domain")


@pytest.fixture
def published(tmp_path):
    root = tmp_path / "published"
    contents = {
        "index.html": '<script src="/static/js/main.12345678.js"></script>',
        "static/js/main.12345678.js": 'const site="https://vpn-free.org";const api="";/* already published */',
        "static/js/123.aaaaaaaa.chunk.js": "/* already published lazy chunk */",
        "asset-manifest.json": json.dumps({"files": {"main.js": "/static/js/main.12345678.js"}}),
        "robots.txt": "Sitemap: https://vpn-free.org/sitemap.xml\n",
        "sitemap.xml": "<loc>https://vpn-free.org/tariffs</loc>",
    }
    files = {}
    for name, value in contents.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)
        files[name] = {"sha256": migration.digest(path), "bytes": path.stat().st_size}
    (root / "release.json").write_text(json.dumps({"release": "published-1", "domain": "vpn-free.org", "files": files}))
    return root, tmp_path / "next"


def test_migration_renames_changed_bundle_and_keeps_old_immutable_urls(published):
    root, target = published
    original = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    renames = migration.migrate_public(root, target, "domain-test")
    new = next(iter(renames.values()))
    assert new != "static/js/main.12345678.js"
    assert "https://teavpn.cc" in (target / new).read_text()
    assert 'const api=""' in (target / new).read_text()
    assert new in (target / "index.html").read_text()
    assert new in (target / "asset-manifest.json").read_text()
    for name in ("static/js/main.12345678.js", "static/js/123.aaaaaaaa.chunk.js"):
        assert (target / name).read_bytes() == (root / name).read_bytes()
    assert "vpn-free.org" not in (target / "sitemap.xml").read_text()
    assert "teavpn.cc" in (target / "robots.txt").read_text()
    manifest = json.loads((target / "release.json").read_text())
    assert manifest["migrated_from"] == "published-1"
    for name, expected in manifest["files"].items():
        assert migration.digest(target / name) == expected["sha256"]
    assert original == {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_changed_published_release_is_rejected_before_copy(published):
    root, target = published
    (root / "index.html").write_text("an unrelated later deployment")
    with pytest.raises(ValueError, match="checksum"):
        migration.migrate_public(root, target, "domain-test")
    assert not target.exists()


def test_private_or_unreviewed_entries_cannot_enter_public_release(published):
    root, target = published
    (root / ".env").write_text("SECRET=fixture-only")
    with pytest.raises(ValueError, match="unreviewed"):
        migration.migrate_public(root, target, "domain-test")
    assert not target.exists()


def test_env_change_preserves_secret_lines_and_existing_origins():
    source = "# private fixture\nSECRET='fixture only'\nWEBAPP_URL='https://vpntea.store'\nCORS_ORIGINS='https://existing.example,https://vpntea.store'\n"
    patched = migration.patch_environment(source)
    assert "SECRET='fixture only'\n" in patched
    assert "WEBAPP_URL=https://teavpn.cc\n" in patched
    assert "https://existing.example,https://vpntea.store,https://teavpn.cc" in patched
    assert "GOOGLE_AUTH_ORIGINS=" in patched
    assert migration.patch_environment(patched) == patched


def test_redirects_preserve_requests_but_old_api_still_proxies():
    config = migration.nginx()
    assert "server_name vpn-free.org www.vpn-free.org;" in config
    assert "server_name teavpn.cc;" in config
    assert "server_name www.teavpn.cc;" in config
    assert config.count("location / { return 308 https://teavpn.cc$request_uri; }") == 3
    assert config.count("location ^~ /api/ {") == 2
    assert config.count("location ^~ /api/ws/ {") == 2
    assert config.count("location /static/ {") == 2
    assert "ssl_certificate /etc/letsencrypt/live/vpn-free.org/fullchain.pem;" in config
    assert "proxy_ssl_verify on;" in config
    assert '"https://teavpn.cc" "https://vpntea.store";' in config
    assert "listen 443" not in config
    assert "location ~ ^/(admin|assets|legacy|mobile-auth|router-tools|downloads" in config


@pytest.mark.parametrize("name", ["teavpn.cc; return 200;", "../teavpn.cc", "https://teavpn.cc", "teavpn.cc\n"])
def test_domain_cannot_inject_nginx(name):
    with pytest.raises(ValueError):
        migration.nginx(name)
