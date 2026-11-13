"""Majority-backed leadership for background jobs on redundant API hosts."""
import asyncio
import inspect
import logging
import os
import socket
import uuid
from datetime import datetime, timezone

from pymongo import ReturnDocument, timeout
from pymongo.errors import DuplicateKeyError
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

log = logging.getLogger(__name__)
LEASE_ID = 'background-tasks'
LEASE_MS = 15000
POLL_SECONDS = 3
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def leases(db):
    return db['ha_leases'].with_options(
        write_concern=WriteConcern('majority', wtimeout=5000),
        read_concern=ReadConcern('majority'))


def expiry():
    return {'$dateAdd': {'startDate': '$$NOW', 'unit': 'millisecond', 'amount': LEASE_MS}}


async def active_leader(db):
    with timeout(5):
        return await leases(db).find_one(
            {'_id': LEASE_ID, 'owner': {'$ne': None}, '$expr': {'$gt': ['$expires_at', '$$NOW']}},
            {'owner': 1, 'node_id': 1, 'generation': 1, 'expires_at': 1})


class BackgroundLeader:
    def __init__(self, node_id=None, enabled=None):
        self.node_id = node_id or os.getenv('TEAVPN_HA_NODE_ID') or socket.gethostname()
        self.enabled = (os.getenv('TEAVPN_HA_ENABLED', '').lower() == 'true'
                        if enabled is None else enabled)
        self.owner = self.node_id + ':' + uuid.uuid4().hex
        self.generation = None
        self.is_leader = False
        self.worker = None
        self.seeded = False
        self.blocked = False

    async def readiness(self, db):
        # A standby can serve API requests without owning background leadership.
        await active_leader(db)
        return {'ok': True, 'node_id': self.node_id, 'leader': self.is_leader,
                'generation': self.generation, 'ha_enabled': self.enabled}

    async def seed(self, collection):
        if self.seeded:
            return
        try:
            with timeout(5):
                await collection.update_one({'_id': LEASE_ID}, {'$setOnInsert': {
                    'owner': None, 'node_id': None, 'generation': 0, 'expires_at': EPOCH}}, upsert=True)
        except DuplicateKeyError:
            pass
        self.seeded = True

    async def acquire(self, collection):
        same = {'$eq': ['$owner', {'$literal': self.owner}]}
        valid = {'$and': [same, {'$gt': ['$expires_at', '$$NOW']}]}
        with timeout(5):
            return await collection.find_one_and_update(
                {'_id': LEASE_ID, '$expr': {'$or': [same, {'$lte': ['$expires_at', '$$NOW']}] }},
                [{'$set': {'owner': {'$literal': self.owner}, 'node_id': {'$literal': self.node_id},
                           'generation': {'$cond': [valid, {'$ifNull': ['$generation', 0]},
                                                   {'$add': [{'$ifNull': ['$generation', 0]}, 1]}]},
                           'renewed_at': '$$NOW', 'expires_at': expiry()}}],
                return_document=ReturnDocument.AFTER)

    async def renew(self, collection):
        with timeout(5):
            result = await collection.find_one_and_update(
                {'_id': LEASE_ID, 'owner': self.owner, 'generation': self.generation,
                 '$expr': {'$gt': ['$expires_at', '$$NOW']}},
                [{'$set': {'renewed_at': '$$NOW', 'expires_at': expiry()}}],
                return_document=ReturnDocument.AFTER)
        if not result:
            raise RuntimeError('Background leadership lost')

    async def release(self, collection):
        generation, self.generation = self.generation, None
        if generation is None:
            return
        try:
            with timeout(5):
                await collection.update_one(
                    {'_id': LEASE_ID, 'owner': self.owner, 'generation': generation},
                    [{'$set': {'owner': None, 'node_id': None, 'expires_at': '$$NOW'}}])
        except Exception:
            log.warning('Lease release deferred to expiry')

    @staticmethod
    async def invoke(callback):
        result = callback()
        if inspect.isawaitable(result):
            result = await result
        if inspect.isawaitable(result):
            await result

    async def stop(self, callback):
        worker, self.worker = self.worker, None
        was_active, self.is_leader = self.is_leader, False
        if worker is None and not was_active:
            return
        if worker is not None:
            worker.cancel()
        stopping = asyncio.create_task(self.invoke(callback))
        tasks = {stopping} | ({worker} if worker else set())
        done, pending = await asyncio.wait(tasks, timeout=POLL_SECONDS)
        for task in pending:
            task.cancel()
        self.blocked = bool(pending)
        for task in done:
            if not task.cancelled() and task.exception() is not None:
                self.blocked = True
        if self.blocked:
            log.critical('Background shutdown incomplete; reacquisition blocked')

    async def run(self, db, start_callback, stop_callback):
        if not self.enabled:
            self.is_leader = True
            self.worker = asyncio.create_task(self.invoke(start_callback))
            try:
                await self.worker
                await asyncio.Event().wait()
            finally:
                await self.stop(stop_callback)
            return
        collection = leases(db)
        try:
            while True:
                if self.blocked:
                    await asyncio.sleep(POLL_SECONDS)
                    continue
                try:
                    await self.seed(collection)
                    document = await self.acquire(collection)
                    if document:
                        self.generation = document['generation']
                        self.is_leader = True
                        self.worker = asyncio.create_task(self.invoke(start_callback))
                        while True:
                            await asyncio.sleep(POLL_SECONDS)
                            if self.worker.done():
                                self.worker.result()
                            await self.renew(collection)
                except asyncio.CancelledError:
                    raise
                except Exception as error:
                    log.warning('Background leader stepping down (%s)', type(error).__name__)
                finally:
                    await self.stop(stop_callback)
                    await self.release(collection)
                await asyncio.sleep(POLL_SECONDS)
        finally:
            await self.stop(stop_callback)
            await self.release(collection)


def start_runtime(app, db, worker, start_scheduler=None, stop_scheduler=None):
    leader = BackgroundLeader()
    app.state.ha_runtime = leader

    async def start():
        if start_scheduler:
            start_scheduler()
        app.state.provisioning_worker = asyncio.create_task(worker(db))
        await app.state.provisioning_worker

    async def stop():
        if stop_scheduler:
            stop_scheduler()
        task = getattr(app.state, 'provisioning_worker', None)
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    app.state.background_supervisor = asyncio.create_task(leader.run(db, start, stop))


async def stop_runtime(app):
    supervisor = getattr(app.state, 'background_supervisor', None)
    if supervisor:
        supervisor.cancel()
        try:
            await supervisor
        except asyncio.CancelledError:
            pass
