"""Transient download retries must preserve strict TLS, hash pins and cached bytes."""
import hashlib
import importlib.util
import io
from pathlib import Path
import ssl
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

spec = importlib.util.spec_from_file_location('fetch_core', Path(__file__).resolve().parents[1] / 'Scripts/fetch-vpn-core.py')
fetch = importlib.util.module_from_spec(spec);spec.loader.exec_module(fetch)


class FetchCoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.archive = Path(self.tmp.name) / 'core.zip'
        self.payload = b'synthetic verified release bytes'
        self.digest = hashlib.sha256(self.payload).hexdigest()
        self.pause = patch.object(fetch.time, 'sleep');self.pause.start();self.addCleanup(self.pause.stop)

    def test_gateway_timeout_retries_the_same_url_and_verifies_bytes(self):
        error = HTTPError('https://example.invalid/core', 504, 'gateway', {}, None)
        with patch.object(fetch.urllib.request, 'urlopen', side_effect=[error, io.BytesIO(self.payload)]) as open_url:
            fetch.fetch_archive('https://example.invalid/core', self.archive, self.digest)
        self.assertEqual(open_url.call_count, 2)
        self.assertEqual(open_url.call_args_list[0], open_url.call_args_list[1])
        self.assertEqual(self.archive.read_bytes(), self.payload)
        self.assertEqual(list(self.archive.parent.iterdir()), [self.archive])

    def test_checksum_mismatch_never_retries_or_replaces_cached_bytes(self):
        self.archive.write_bytes(b'preserved cache')
        with patch.object(fetch.urllib.request, 'urlopen', return_value=io.BytesIO(b'corrupt')) as open_url:
            with self.assertRaisesRegex(ValueError, 'checksum'):
                fetch.fetch_archive('https://example.invalid/core', self.archive, self.digest)
        self.assertEqual(open_url.call_count, 1)
        self.assertEqual(self.archive.read_bytes(), b'preserved cache')
        self.assertEqual(list(self.archive.parent.iterdir()), [self.archive])

    def test_nontransient_http_error_is_not_retried(self):
        with patch.object(fetch.urllib.request, 'urlopen', side_effect=HTTPError('x', 403, 'denied', {}, None)) as open_url:
            with self.assertRaises(HTTPError):fetch.fetch_archive('x', self.archive, self.digest)
        self.assertEqual(open_url.call_count, 1)
        self.assertFalse(self.archive.exists())

    def test_invalid_certificate_is_not_retried_or_accepted(self):
        error = URLError(ssl.SSLCertVerificationError('untrusted'))
        with patch.object(fetch.urllib.request, 'urlopen', side_effect=error) as open_url:
            with self.assertRaises(URLError):fetch.fetch_archive('x', self.archive, self.digest)
        self.assertEqual(open_url.call_count, 1)
        self.assertFalse(self.archive.exists())

    def test_transport_retries_are_bounded_and_leave_no_partial_file(self):
        with patch.object(fetch.urllib.request, 'urlopen', side_effect=TimeoutError) as open_url:
            with self.assertRaises(TimeoutError):fetch.fetch_archive('x', self.archive, self.digest, attempts=3)
        self.assertEqual(open_url.call_count, 3)
        self.assertEqual(list(self.archive.parent.iterdir()), [])

    def test_interrupted_stream_does_not_append_partial_bytes_on_retry(self):
        class Interrupted(io.BytesIO):
            def read(self, size=-1):
                if self.tell():raise ConnectionResetError('interrupted')
                return super().read(3)
        with patch.object(fetch.urllib.request, 'urlopen', side_effect=[Interrupted(b'partial'), io.BytesIO(self.payload)]):
            fetch.fetch_archive('x', self.archive, self.digest)
        self.assertEqual(self.archive.read_bytes(), self.payload)
        self.assertEqual(list(self.archive.parent.iterdir()), [self.archive])


if __name__ == '__main__':unittest.main()
