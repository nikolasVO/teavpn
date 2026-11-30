"""A dead TLS peer must not prevent the management client from reconnecting."""
import asyncio
import contextlib
import io
import socket
import unittest
from unittest.mock import patch

from deploy.teavpn import wg_tcp_transport as transport


class Writer:
    def __init__(self, shutdown='complete'):
        self.shutdown = shutdown
        self.closed = False
        self.aborted = False
        self.transport = self
        self.shutdown_started = asyncio.Event()

    def close(self):
        self.closed = True

    def abort(self):
        self.aborted = True

    async def wait_closed(self):
        self.shutdown_started.set()
        if self.shutdown == 'stalled':
            await asyncio.Event().wait()
        if self.shutdown == 'error':
            raise ConnectionResetError('peer disappeared during TLS shutdown')


class BridgeShutdownTests(unittest.IsolatedAsyncioTestCase):
    async def run_bridge(self, writer):
        reader = asyncio.StreamReader()
        # A terminated peer ends the reader task while the UDP task is waiting.
        reader.feed_eof()
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.setblocking(False)
        udp.bind(('127.0.0.1', 0))
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                await transport.bridge(reader, writer, udp)
        finally:
            udp.close()

    async def test_unresponsive_tls_shutdown_releases_bridge_for_reconnect(self):
        writer = Writer('stalled')
        with patch.object(transport, 'TLS_SHUTDOWN_TIMEOUT', 0.01):
            await asyncio.wait_for(self.run_bridge(writer), 0.5)
        self.assertTrue(writer.closed)
        self.assertTrue(writer.aborted)

    async def test_graceful_shutdown_finishes_without_abort(self):
        writer = Writer()
        await asyncio.wait_for(self.run_bridge(writer), 0.5)
        self.assertTrue(writer.closed)
        self.assertFalse(writer.aborted)

    async def test_failed_tls_shutdown_releases_transport(self):
        writer = Writer('error')
        await asyncio.wait_for(self.run_bridge(writer), 0.5)
        self.assertTrue(writer.closed)
        self.assertTrue(writer.aborted)

    async def test_cancelled_bridge_propagates_cancellation_after_bounded_shutdown(self):
        writer = Writer('stalled')
        reader = asyncio.StreamReader()
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.setblocking(False)
        udp.bind(('127.0.0.1', 0))
        try:
            with patch.object(transport, 'TLS_SHUTDOWN_TIMEOUT', 0.01):
                task = asyncio.create_task(transport.bridge(reader, writer, udp))
                await asyncio.sleep(0)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await asyncio.wait_for(task, 0.5)
            self.assertTrue(writer.closed)
            self.assertTrue(writer.aborted)
        finally:
            udp.close()

    async def test_cancel_during_tls_shutdown_aborts_transport_and_propagates(self):
        writer = Writer('stalled')
        task = asyncio.create_task(self.run_bridge(writer))
        try:
            await asyncio.wait_for(writer.shutdown_started.wait(), 0.5)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(task, 0.5)
            self.assertTrue(writer.closed)
            self.assertTrue(writer.aborted)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


if __name__ == '__main__':
    unittest.main()
