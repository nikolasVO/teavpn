"""
Database configuration and connection
"""

import os
from motor.motor_asyncio import AsyncIOMotorClient

# MongoDB Configuration
MONGO_URL = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
DB_NAME = os.environ.get("DB_NAME", "vpn_tea")

# Global database instance
client = None
db = None


async def init_db():
    """Initialize database connection"""
    global client, db
    client = AsyncIOMotorClient(MONGO_URL)
    db = client[DB_NAME]
    return db


async def close_db():
    """Close database connection"""
    global client
    if client:
        client.close()


def get_db():
    """Get database instance"""
    return db
