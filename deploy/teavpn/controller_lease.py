"""Serialize configuration writers across API hosts, with expiring fencing tokens."""
import threading
import time
import uuid
from datetime import datetime, timezone

class ControllerLease:
    def __init__(self, db, node_id, ttl=120):
        from pymongo.read_concern import ReadConcern
        from pymongo.write_concern import WriteConcern
        self.collection = db.ha_leases.with_options(
            write_concern=WriteConcern('majority', wtimeout=5000),
            read_concern=ReadConcern('majority'))
        self.owner = str(node_id) + ':' + uuid.uuid4().hex
        self.ttl = ttl
        self.document = None
        self.stopping = threading.Event()
        self.lost = False

    def expiry(self):
        return {'$dateAdd': {'startDate': '$$NOW', 'unit': 'second', 'amount': self.ttl}}

    def __enter__(self):
        from pymongo import ReturnDocument
        from pymongo.errors import DuplicateKeyError
        try:
            self.collection.update_one({'_id': 'controller-write'}, {'$setOnInsert': {
                'owner': None, 'generation': 0,
                'expires_at': datetime(1970, 1, 1, tzinfo=timezone.utc)}}, upsert=True)
        except DuplicateKeyError:
            pass
        for _ in range(90):
            document = self.collection.find_one_and_update(
                {'_id': 'controller-write', '$expr': {'$lte': ['$expires_at', '$$NOW']}},
                [{'$set': {'owner': self.owner, 'expires_at': self.expiry(),
                           'generation': {'$add': ['$generation', 1]}}}],
                return_document=ReturnDocument.AFTER)
            if document:
                self.document = document
                self.thread = threading.Thread(target=self.heartbeat, daemon=True)
                self.thread.start()
                return self
            time.sleep(1)
        raise RuntimeError('VPN controller write lease unavailable')

    def heartbeat(self):
        from pymongo import ReturnDocument
        while not self.stopping.wait(self.ttl / 4):
            try:
                document = self.collection.find_one_and_update(
                    {'_id': 'controller-write', 'owner': self.owner,
                     'generation': self.document['generation'],
                     '$expr': {'$gt': ['$expires_at', '$$NOW']}},
                    [{'$set': {'expires_at': self.expiry()}}], return_document=ReturnDocument.AFTER)
                if not document:
                    raise RuntimeError('Controller lease expired')
                self.document = document
            except Exception:
                self.lost = True
                return

    def token(self):
        if self.lost or not self.document:
            raise RuntimeError('VPN controller lost its lease')
        deadline = self.document['expires_at']
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        if deadline.timestamp() <= time.time() + 2:
            raise RuntimeError('VPN controller lease too close to expiry')
        return {'generation': self.document['generation'], 'expires_at': deadline.timestamp()}

    def __exit__(self, *_):
        self.stopping.set()
        self.thread.join(timeout=6)
        try:
            self.collection.update_one(
                {'_id': 'controller-write', 'owner': self.owner,
                 'generation': self.document['generation']},
                [{'$set': {'owner': None, 'expires_at': '$$NOW'}}])
        except Exception:
            pass


def accept_fence(request, state, now=None):
    """Pure validation. Persist returned state under the node lock before writing."""
    now = time.time() if now is None else now
    token = request.get('fence', {})
    generation = token.get('generation')
    expiry = token.get('expires_at')
    if (type(generation) is not int or generation < 1 or not isinstance(expiry, (int, float))
            or expiry <= now or expiry > now + 180 or generation < state.get('generation', 0)):
        raise ValueError('Expired or superseded VPN writer')
    return {'generation': generation}
