"""Local ASGI + real Mongo load test; only disposable loopback test databases."""
import asyncio
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import secrets
import statistics
import sys
import time
from urllib.parse import urlsplit
import uuid

os.environ.setdefault("JWT_SECRET","synthetic-brew-load-key-never-for-production-0000000000")
os.environ["TEAVPN_TESTING"]="1"
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"api"))

import httpx
from fastapi import FastAPI
from motor.motor_asyncio import AsyncIOMotorClient
from core import dependencies
from routes.tea_brew import router
from services.tea_brew import service
logging.getLogger("httpx").setLevel(logging.WARNING)


async def main():
    uri=os.environ["TEAVPN_BREW_TEST_MONGO_URI"]
    if urlsplit(uri).hostname not in {"127.0.0.1","localhost"}:raise ValueError("Only disposable loopback Mongo is allowed")
    mongo=AsyncIOMotorClient(uri)
    db=mongo["teavpn_brew_load_"+uuid.uuid4().hex]
    dependencies.set_database(db)
    app=FastAPI();app.include_router(router,prefix="/api")
    await service.ensure_indexes(db)
    durations=[];failures=[];accepted=0
    started=time.perf_counter()
    async def player(index):
        nonlocal accepted
        transport=httpx.ASGITransport(app=app,client=("192.0.2."+str(index+1),10000+index))
        async with httpx.AsyncClient(transport=transport,base_url="https://synthetic.test") as client:
            async def request(method,path,**options):
                stamp=time.perf_counter();response=await client.request(method,"/api/tea-brew/v1"+path,**options)
                durations.append((time.perf_counter()-stamp)*1000)
                if response.status_code!=200:
                    failures.append({"path":path,"status":response.status_code});raise RuntimeError("Load request rejected")
                return response.json()
            guest=await request("POST","/auth/guest",json={"installation_id":str(uuid.uuid4()),"secret":secrets.token_urlsafe(32),"platform":"ios"})
            client.headers["Authorization"]="Bearer "+guest["token"]
            tap=await request("POST","/tap-sessions",json={})
            origin=datetime.fromisoformat(tap["server_time"])
            for _ in range(3):
                offset=max(0,int((datetime.now(origin.tzinfo)-origin).total_seconds()*1000))
                reply=await request("POST","/taps",json={"session_id":tap["session_id"],"batch_id":str(uuid.uuid4()),
                    "events":[{"id":str(uuid.uuid4()),"offset_ms":offset} for _ in range(8)]})
                accepted+=reply["accepted"]
                await asyncio.sleep(1.05)
            state=await request("GET","/state")
            if state["balance_seconds"]!=24:failures.append({"invariant":"balance_equals_confirmed_taps"})
    try:
        results=await asyncio.gather(*(player(i) for i in range(100)),return_exceptions=True)
        errors=sum(isinstance(result,BaseException) for result in results)
        error_kinds=sorted({type(result).__name__+":"+str(getattr(result,"code",None))+":"+str(getattr(result,"details",{}).get("codeName",""))
            for result in results if isinstance(result,BaseException)})
        values=sorted(durations)
        report={"kind":"Local in-process ASGI and isolated Mongo 7 replica set; not a public-network or VPN-capacity benchmark",
            "players":100,"requests":len(values),"accepted_taps":accepted,"errors":errors,"error_kinds":error_kinds,"failures":failures,
            "p50_ms":round(statistics.median(values),2),"p95_ms":round(values[min(len(values)-1,int(len(values)*.95))],2),
            "max_ms":round(max(values),2),"wall_seconds":round(time.perf_counter()-started,2)}
        target=Path(__file__).resolve().parents[2]/"build/tea-brew/load-test.json"
        target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps(report,indent=2))
        print(json.dumps(report))
        if errors or failures or accepted!=2400:raise RuntimeError("Load invariants failed")
    finally:
        await mongo.drop_database(db.name);mongo.close()


if __name__=="__main__":asyncio.run(main())
