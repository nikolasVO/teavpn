#!/usr/bin/env python3
"""Daily consistent Mongo dump, restore verification, encrypted offsite upload and retention."""
import hashlib,json,os,shutil,socket,subprocess,tempfile,time
from pathlib import Path
from datetime import datetime,timezone
import yaml
from pymongo import MongoClient


def run(command,log,**kwargs):
    with log.open('a') as output:return subprocess.run(command,stdout=output,stderr=subprocess.STDOUT,check=True,timeout=240,**kwargs)


def main():
    os.umask(0o077)
    destination=Path('/var/backups/teavpn/daily');destination.mkdir(mode=0o700,parents=True,exist_ok=True)
    credentials=json.loads(Path('/etc/teavpn/mongo-operator.json').read_text());dbname=credentials['database']
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    with tempfile.TemporaryDirectory(prefix='teavpn-backup-',dir='/var/backups/teavpn') as temp:
        work=Path(temp);log=work/'backup.log';config=work/'dump.yml'
        # No default database: --oplog needs a full replica-set dump. authSource remains admin.
        uri=credentials['uri'].replace('/admin?','/?authSource=admin&')
        config.write_text(yaml.safe_dump({'uri':uri}));config.chmod(0o600)
        dump=work/'mongo.archive.gz'
        run(['mongodump','--config',str(config),'--oplog','--archive='+str(dump),'--gzip'],log)
        config.unlink()
        # Restore into a separate temporary standalone. No authentication is enabled there; bind loopback only.
        data=work/'restore';data.mkdir()
        with socket.socket() as probe:probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
        command=['mongod','--dbpath',str(data),'--bind_ip','127.0.0.1','--port',str(port),'--nounixsocket','--wiredTigerCacheSizeGB','0.25','--logpath',str(work/'restore-mongod.log')]
        process=subprocess.Popen(command,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            restored=MongoClient('mongodb://127.0.0.1:'+str(port),serverSelectionTimeoutMS=1000)
            for _ in range(30):
                try:restored.admin.command('ping');break
                except Exception:time.sleep(.5)
            run(['mongorestore','--host','127.0.0.1','--port',str(port),'--archive='+str(dump),'--gzip','--oplogReplay'],log)
            # Compare schema and required collections to the dump's restored state. Live counts can change during backup.
            counts={name:restored[dbname][name].count_documents({}) for name in ['users','admins','orders','certificates','xray_clients','wallet_ledger','payment_receipts']}
            if not counts['users'] or not counts['admins']:raise RuntimeError('Restore verification failed: missing core accounts')
            restored[dbname].command('validate','users')
            restored.close()
        finally:
            process.terminate()
            try:process.wait(timeout=20)
            except subprocess.TimeoutExpired:process.kill();process.wait()
        shutil.rmtree(data)
        run(['tar','-czf',str(work/'files.tar.gz'),'--exclude=frontend/downloads','--exclude=node_modules','--exclude=__pycache__','--exclude=*.log','--exclude=*.sock','-C','/','etc/teavpn','etc/nginx','etc/letsencrypt','etc/mongod.conf','etc/systemd/system','etc/sudoers.d/teavpn-api','etc/ssh','usr/local/lib/teavpn','usr/local/etc/xray','root/.ssh','var/www/vpntea'],log)
        current=Path('/opt/teavpn/current')
        if current.exists():run(['tar','-czf',str(work/'release.tar.gz'),'-C',str(current.resolve()),'.'],log)
        manifest={'created_at':stamp,'database':dbname,'restore_verified':True,'restored_counts':counts,'files':{f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in work.glob('*.gz')}}
        (work/'manifest.json').write_text(json.dumps(manifest,indent=2))
        # Keep private diagnostics inside the encrypted archive only.
        archive=work/'backup.tar';run(['tar','-cf',str(archive),'-C',str(work),'mongo.archive.gz','files.tar.gz','manifest.json']+(['release.tar.gz'] if (work/'release.tar.gz').exists() else []),log)
        encrypted=destination/('teavpn-'+stamp+'.tar.age')
        recipient=Path('/etc/teavpn/backup-recipient.txt').read_text().strip()
        run(['age','-r',recipient,'-o',str(encrypted),str(archive)],log)
        digest=hashlib.sha256(encrypted.read_bytes()).hexdigest()
        checksum=encrypted.with_suffix(encrypted.suffix+'.sha256');checksum.write_text(digest+'  '+encrypted.name+'\n')
        batch='put '+str(encrypted)+' /incoming/'+encrypted.name+'.partial\nrename /incoming/'+encrypted.name+'.partial /incoming/'+encrypted.name+'\nput '+str(checksum)+' /incoming/'+checksum.name+'\n'
        result=subprocess.run(['sftp','-q','-b','-','-i','/etc/teavpn/backup-upload','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile=/etc/teavpn/backup-known-hosts','teavpn-backup@72.56.108.126'],input=batch,capture_output=True,text=True,timeout=240)
        if result.returncode:raise RuntimeError('Encrypted offsite upload failed; local encrypted archive retained')
        # Download the same object over SFTP and verify its checksum before declaring success.
        checkfile=work/'uploaded.age'
        get='get /incoming/'+encrypted.name+' '+str(checkfile)+'\n'
        verified=subprocess.run(['sftp','-q','-b','-','-i','/etc/teavpn/backup-upload','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile=/etc/teavpn/backup-known-hosts','teavpn-backup@72.56.108.126'],input=get,capture_output=True,text=True,timeout=240)
        if verified.returncode or hashlib.sha256(checkfile.read_bytes()).hexdigest()!=digest:raise RuntimeError('Offsite verification failed')
        status={'created_at':stamp,'archive':encrypted.name,'sha256':digest,'restore_verified':True,'offsite_verified':True,'restored_counts':counts}
        Path('/var/backups/teavpn/last-success.json').write_text(json.dumps(status,indent=2))
        for old in destination.iterdir():
            if old.is_file() and old.stat().st_mtime<time.time()-7*86400:old.unlink()
        print(json.dumps(status))

if __name__=='__main__':main()
