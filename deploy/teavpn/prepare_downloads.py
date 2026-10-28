#!/usr/bin/env python3
"""Build public demo downloads and an explicit capability/installation manifest."""
from pathlib import Path
import shutil,json,hashlib,zipfile,subprocess,html,tarfile
root=Path.cwd();out=Path('/tmp/teavpn-downloads');out.mkdir(exist_ok=True)
items=[]
def add(source,label,status,name=None):
 target=out/(name or Path(source).name);shutil.copyfile(source,target)
 digest=hashlib.sha256(target.read_bytes()).hexdigest();items.append({'file':target.name,'title':label,'status':status,'bytes':target.stat().st_size,'sha256':digest})
for suffix,label in [('Windows-x64.zip','Windows x64'),('Linux-x64.tar.gz','Linux x64'),('macOS-Intel.zip','macOS Intel'),('macOS-AppleSilicon.zip','macOS Apple Silicon')]:
 add(root/'desktop/release'/('TEA-VPN-0.2.1-'+suffix),label,'Демонстрационная сборка 0.2.1. Без системного VPN, без релизной подписи.')
add(root/'mobile/android/app/build/outputs/apk/website/debug/app-website-debug.apk','Android','Тестовый APK. Деморежим; настоящего VPN-туннеля нет.','TEA-VPN-Android-0.1.0-demo.apk')
add(root/'mobile/android/tv/build/outputs/apk/debug/tv-debug.apk','Android TV / Google TV и совместимые проекторы','Тестовый TV APK. Демонстрационный интерфейс.','TEA-VPN-Android-TV-0.1.0-demo.apk')
for source,title in [('tv/release/TEA-VPN-TV-0.1.0-browser.zip','TV: браузерный интерфейс'),('tv/release/TEA-VPN-TV-0.1.0-tizen-unsigned-source.zip','Samsung Tizen'),('tv/release/app.teavpn.tv.demo_0.1.0_all.ipk','LG webOS'),('routers/release/TEA-VPN-Router-0.1.0.zip','Панель для роутеров'),('routers/release/TEA-VPN-Router-0.1.0-OpenWrt-sdk-source.zip','Исходники пакета OpenWrt')]:
 add(root/source,title,'Демонстрационный интерфейс / исходники. Поддержка VPN зависит от прошивки и платформы.')
for prefix,title,name in [('mobile/ios','iOS','TEA-VPN-iOS-source.zip'),('tv/apple','tvOS','TEA-VPN-tvOS-source.zip')]:
 target=out/name
 files=subprocess.check_output(['git','ls-files','-z',prefix],cwd=root).decode().split('\0')
 with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as archive:
  for f in files:
   if f and (root/f).is_file():archive.write(root/f,arcname=f)
 digest=hashlib.sha256(target.read_bytes()).hexdigest();items.append({'file':name,'title':title,'status':'Xcode-проект и исходники. Подписанной IPA-сборки нет.','bytes':target.stat().st_size,'sha256':digest})
(out/'manifest.json').write_text(json.dumps({'mode':'offline-demo','artifacts':items},ensure_ascii=False,indent=2)+'\n')
(out/'SHA256SUMS').write_text(''.join(i['sha256']+'  '+i['file']+'\n' for i in items))
rows=''.join(f'<article><h2>{html.escape(i["title"])}</h2><p>{html.escape(i["status"])}</p><a href="{html.escape(i["file"])}" download>Скачать · {i["bytes"]/1048576:.1f} МБ</a><small>SHA-256: {i["sha256"][:16]}…</small></article>' for i in items)
page='''<!doctype html>
<html lang="ru">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>TEA VPN — сборки</title>
<style>:root{font-family:Inter,system-ui,sans-serif;color-scheme:dark;background:#0a111b;color:#f1f6f7}body{margin:0;padding:32px 20px;max-width:1000px;margin-inline:auto}a{color:#baf57b}h1{font-size:36px;letter-spacing:-1px}p{line-height:1.7;color:#a8b7c1}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(255px,1fr));gap:18px}article,.notice{padding:22px;background:#131f2c;border:1px solid #294050;border-radius:18px}h2{font-size:20px;margin-top:0}small{display:block;color:#91a4ae;margin-top:16px;overflow-wrap:anywhere}.notice{margin-block:25px;border-color:#7c9871}a:focus-visible{outline:2px solid #baf57b;outline-offset:4px}</style>
<a href="/">← Личный кабинет</a>
<h1>Приложения TEA VPN</h1>
<div class="notice">
<strong>Это демонстрационные сборки интерфейса.</strong>
<p>В этих приложениях пока нет реального системного VPN и входа в серверный аккаунт. Они не меняют IP и не защищают трафик. Рабочие VPN-профили доступны в личном кабинете для совместимых клиентов VLESS / Xray. На ТВ без VPN API подключение организуется через совместимый роутер.</p>
<p>Установочные пакеты не подписаны релизными сертификатами. iOS/tvOS предоставлены как исходники для Xcode. Универсального устанавливаемого приложения для всех телевизоров, проекторов и прошивок роутеров нет.</p>
</div>
<div class="grid">'''+rows+'''</div>
<p>
<a href="SHA256SUMS">Контрольные суммы всех файлов</a> · <a href="manifest.json">Манифест сборок</a>
</p>
</html>'''
(out/'index.html').write_text(page)
for f in out.iterdir():f.chmod(0o644)
with tarfile.open('/tmp/teavpn-downloads.tar','w') as archive:
 for f in out.iterdir():archive.add(f,arcname=f.name)
print(json.dumps({'artifacts':len(items),'bytes':sum(i['bytes'] for i in items),'package':'/tmp/teavpn-downloads.tar'}))
