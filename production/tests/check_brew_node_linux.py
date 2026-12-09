"""Disposable Linux transport/kernel verification. No real nodes or credentials.

Separately records a missing kernel quota module instead of claiming the entire
free VPN passed. Requires Docker image teavpn-nft-check:local (see documentation).
"""
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
import time
import urllib.request
import uuid
import zipfile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/"build/tea-brew/node-test"
OUT.mkdir(parents=True,exist_ok=True)
spec=importlib.util.spec_from_file_location("brew_node",ROOT/"deploy/teavpn/brew_node.py")
node=importlib.util.module_from_spec(spec);spec.loader.exec_module(node)


def run(*args,check=True,input=None):
    return subprocess.run(args,capture_output=True,text=True,check=check,input=input,timeout=45)


def read(connection,count):
    result=b""
    while len(result)<count:
        part=connection.recv(count-len(result))
        if not part:raise EOFError()
        result+=part
    return result


def main():
    lock=json.loads((ROOT/"deploy/teavpn/brew-core-lock.json").read_text())
    archive=OUT/"Xray-linux-64.zip"
    if not archive.exists() or hashlib.sha256(archive.read_bytes()).hexdigest()!=lock["linux_amd64_sha256"]:
        with urllib.request.urlopen(lock["linux_amd64_url"],timeout=30) as response:archive.write_bytes(response.read(64*1024**2))
    if hashlib.sha256(archive.read_bytes()).hexdigest()!=lock["linux_amd64_sha256"]:raise RuntimeError("Xray checksum mismatch")
    with zipfile.ZipFile(archive) as package:(OUT/"xray").write_bytes(package.read("xray"))
    (OUT/"xray").chmod(0o755)
    private=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"kg.synthetic.test")])
    cert=x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(private.public_key()).serial_number(x509.random_serial_number()).not_valid_before(
        datetime.now(timezone.utc)-timedelta(days=1)).not_valid_after(datetime.now(timezone.utc)+timedelta(days=1)).add_extension(
        x509.SubjectAlternativeName([x509.DNSName("kg.synthetic.test")]),critical=False).sign(private,hashes.SHA256())
    (OUT/"certificate.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (OUT/"private.key").write_bytes(private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    (OUT/"private.key").chmod(0o600)
    identity="bvl_"+"a"*24
    credential=uuid.uuid4()
    grant={"_id":identity,"port":20000,"uuid":str(credential)}
    config=node.xray_config(grant,{"certificate_file":"/fixture/certificate.pem","key_file":"/fixture/private.key"},10085)
    config["log"]={"loglevel":"debug"} # Synthetic fixture only; shipping config disables logs.
    (OUT/"xray.json").write_text(json.dumps(config))
    shutil.copyfile(ROOT/"deploy/teavpn/brew_node.py",OUT/"brew_node.py")
    (OUT/"serve.py").write_text('''import subprocess,threading,time
from brew_node import SentinelServer,SentinelHandler
servers=[SentinelServer(("127.0.0.1",p),SentinelHandler) for p in (9444,9445)]
for server in servers:threading.Thread(target=server.serve_forever,daemon=True).start()
p=subprocess.Popen(["/fixture/xray","run","-config","/fixture/xray.json"])
while p.poll() is None:time.sleep(.1)
raise SystemExit(p.returncode)
''')
    name="teavpn-brew-node-test-"+uuid.uuid4().hex[:8]
    report={"xray_version":lock["version"],"archive_sha256":lock["linux_amd64_sha256"]}
    try:
        run("docker","run","--rm","-d","--name",name,"--cap-add","NET_ADMIN","-p","127.0.0.1::20000",
            "--mount","type=bind,src="+str(OUT)+",dst=/fixture,readonly","teavpn-nft-check:local","python3","/fixture/serve.py")
        port=int(run("docker","port",name,"20000/tcp").stdout.strip().rsplit(":",1)[1])
        context=ssl.create_default_context(cafile=str(OUT/"certificate.pem"))
        connection=None
        for _ in range(60):
            try:connection=context.wrap_socket(socket.create_connection(("127.0.0.1",port),timeout=2),server_hostname="kg.synthetic.test");break
            except OSError:time.sleep(.1)
        if connection is None:raise RuntimeError("Synthetic TLS server did not start")
        def ping(connection,credential,destination=9444):
            nonce=uuid.uuid4().hex
            header=b"\0"+credential.bytes+b"\0\1"+destination.to_bytes(2,"big")+b"\1\x7f\0\0\1"
            connection.sendall(header+b"PING "+nonce.encode()+b"\n")
            response=read(connection,2)
            if response[1]:read(connection,response[1])
            assert response[0]==0
            assert read(connection,38)==b"PONG "+nonce.encode()+b"\n"
        ping(connection,credential)
        report["authenticated_vless_tls_echo"]=True
        online=json.loads(run("docker","exec",name,"/fixture/xray","api","statsonline","-s","127.0.0.1:10085","-email",identity).stdout)
        report["idle_authenticated_session_observed"]=int(online["stat"]["value"])==1
        assert report["idle_authenticated_session_observed"]
        bad=context.wrap_socket(socket.create_connection(("127.0.0.1",port),timeout=2),server_hostname="kg.synthetic.test")
        rejected=False
        try:ping(bad,uuid.uuid4())
        except (OSError,EOFError,AssertionError):rejected=True
        finally:bad.close()
        assert rejected;report["wrong_uuid_rejected"]=True
        blocked=context.wrap_socket(socket.create_connection(("127.0.0.1",port),timeout=2),server_hostname="kg.synthetic.test")
        rejected=False
        try:ping(blocked,credential,destination=9445)
        except (OSError,EOFError,AssertionError):rejected=True
        finally:blocked.close()
        assert rejected;report["other_live_private_service_blocked"]=True
        rule=node.firewall(identity,20000,20,1048576,2)
        quota=run("docker","exec","-i",name,"nft","--check","-f","-",input=rule,check=False)
        report["full_quota_rules_available"]=quota.returncode==0
        report["full_quota_rules_failure"]=None if quota.returncode==0 else "Linux kernel rejected nft_quota; full quota enforcement is unverified and the production agent refuses to start"
        rest="\n".join(line for line in rule.splitlines() if not line.strip().startswith("quota budget")).replace('quota name "budget" ',"")
        run("docker","exec","-i",name,"nft","--check","-f","-",input=rest)
        report["other_production_firewall_primitives_compile"]=True
        run("docker","exec","-i",name,"nft","--check","-f","-",input=node.egress_firewall(65534))
        report["dedicated_uid_egress_guard_compiles"]=True
        # Exercise the actual timed gate/rate rules independently of the missing
        # quota object. This result is explicitly separate from the full rules.
        run("docker","exec","-i",name,"nft","-f","-",input=rest)
        time.sleep(2.2)
        connection.settimeout(1)
        connection.sendall(b"PING "+uuid.uuid4().hex.encode()+b"\n")
        stopped=False
        try:stopped=not connection.recv(100)
        except OSError:stopped=True
        assert stopped;report["kernel_gate_expires_without_controller"]=True
        connection.close()
        (OUT/"report.json").write_text(json.dumps(report,indent=2))
        print(json.dumps(report))
        return 0 if report["full_quota_rules_available"] else 2
    finally:
        logs=run("docker","logs",name,check=False)
        (OUT/"synthetic-container.log").write_text(logs.stdout+logs.stderr)
        run("docker","rm","-f",name,check=False)


if __name__=="__main__":raise SystemExit(main())
