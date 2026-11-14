Проверка strict candidate для Xiaomi AX3000T RD23 / OpenWrt 25.12.6,
14 ноября 2026 года.

`build.py --strict-core /path/to/xray` добавляет только проверенное ядро
Linux AArch64 из `shared/network/persistent-fakedns/core-lock.json`.
Проверяются точный SHA-256, тип ELF и архитектура AArch64. Для текущего ядра
`26.10.21-teavpn-persistent-fakedns-v1` SHA-256 равен
`f4cd119a271d7d618771c053e36ee9320e590540df1722989993a2b8fe85c8ef`;
размер — 29 753 468 байт.

Stock package `xray-core=26.10.21-r1`, ABI, зависимости и профиль загрузчика
не изменяются. Проверенный executable входит в отдельный FILES overlay как
`usr/bin/xray`. Исключение из лимита 16 MiB действует только для этого пути
с совпадающим закреплённым SHA. Другие большие файлы по-прежнему запрещены.
Без `--strict-core` ядро в overlay не добавляется.

Рядом помещается `usr/share/teavpn/strict-core.json` с версией, платформой,
SHA ядра, SHA исходного core lock и SHA публичных policy anchors.
`pinned_ru_contract.json` сохраняет прежние девять `runtime_files` и добавляет
`strict_core` и `image_files`, связывающие executable, metadata и anchors.
Runtime preflight отдельно сверяет SHA настоящего `/usr/bin/xray` с
закреплённым `pinned_ru.CORE_SHA256`; marker версии сам по себе не достаточен.

Публичные RSA anchors разрешены только в
`etc/teavpn/policy-keys/<key_id>.pem`, с проверкой public PEM и RSA 2048–8192.
Private keys, произвольные `.pem`, персональные Wi-Fi настройки и symlinks
остаются запрещены. `openssl-util` входит в release package lock.
`keep.d/teavpn` сохраняет enrollment/floor, anchors и
`/etc/teavpn/fakedns-state/` при обновлении; распределитель не инициализируется
заново в публичном образе.

Выполнены 347 build-тестов и 429 подтестов. Среди них — отказ при изменении
SHA, проверка отдельного разрешения большого ядра, запрет private key под
видом public anchor и воспроизводимость overlay/recovery contract.
Реальный `--check --strict-core` прошёл с текущим 29.8 MB binary.

Дважды собранный staged overlay совпал побайтно по manifest. Материалы
находятся в игнорируемом каталоге
`artifacts/pinned-ru-stage1-20261113/router-strict-v1-20261114/`:

- `staged-overlay/` и `reproduction-overlay/` — одинаковые 48 файлов;
- `overlay-manifest.json` — SHA, размеры и права каждого файла;
- `candidate.json` — параметры сборки и явные ограничения;
- `strict-stage-recovery.tar.gz` — детерминированный архив публичных файлов,
  SHA-256 `29910cc730fe94713562d52046a24b8a8a5c84b82360c0e17d308e6ffd549641`.

Этот архив не является sysupgrade image и не предназначен для прошивки.
После запуска уже установленного локального Docker Desktop фактический
sysupgrade собран в отдельном каталоге
`artifacts/pinned-ru-stage1-20261113/router-strict-image-20261114/teavpn-ax3000t-rd23-25.12.6-strict-v1/`.
Файл `openwrt-25.12.6-mediatek-filogic-xiaomi_mi-router-ax3000t-squashfs-sysupgrade.bin`
имеет размер 25 006 368 байт и SHA-256
`c99ec9c36e21be2517b8ab09336b904452d8ad7b65e8df2fda60eb3b73b428d9`.
Все 48 файлов извлечены из конечного squashfs и сверены с overlay manifest,
включая actual `/usr/bin/xray`, metadata, policy anchor и пересобранный UI.
Package manifest подтверждает `openssl-util=3.5.9-r1` и stock
`xray-core=26.10.21-r1`. Отдельный повторный `--verify-release` прошёл.
Прежние verified images не изменялись, удалённые builder/services не трогались.

Команды для подготовленного builder:

```sh
python3 routers/firmware/build/build.py --check --strict-core /path/to/reviewed/xray-teavpn-26.10.21-linux-arm64
python3 routers/firmware/build/build.py --artifacts /path/to/separate/artifacts --strict-core /path/to/reviewed/xray-teavpn-26.10.21-linux-arm64
python3 routers/firmware/build/build.py --verify-release /path/to/separate/artifacts/teavpn-ax3000t-rd23-25.12.6-strict-v1
```

Финальная strict-сборка имеет отдельное имя `...-strict-v1` и не перезаписывает
legacy release directory. Проверка финального образа сравнивает каждый
файл из squashfs с overlay manifest, проверяет SHA ядра/anchors, пакетные
версии и исходный stock layout. Этот же образ проверен на физическом AX3000T
командой `sysupgrade -T`: код завершения 0, SHA совпал. Временные файлы удалены;
действующие сеть, настройки и PID TeaVPN сохранились. Отчёт:
`artifacts/pinned-ru-stage1-20261113/completion-deploy/router-image-sysupgrade-test.json`.
Это была первоначальная проверка без записи flash. После отдельного разрешения
владельца 14.11.2026 тот же образ установлен на физический AX3000T с сохранением
настроек. Перед `sysupgrade -f` обе резервные копии выгружены на Mac и проверены
по SHA; все 26 критичных файлов включены в восстанавливаемый архив.

После перезагрузки сохранены SSH host key, пароль, сеть и учётные данные
(26/26 файлов, SHA и права совпадают). Проверены 47 работающих файлов overlay
и один штатно удаляемый first-boot script в `/rom`, actual native SHA,
runtime 0.2.0 и `engine.strict_preflight()`. LAN/WAN, оба Wi-Fi radio,
TeaVPN, DNS, SSH, firewall и UI доступны; внешний HTTPS проходит.
Профили strict автоматически не выдавались, пользовательские ключи не отзывались.
Локальные отчёты и резервные копии исключены из Git:
`artifacts/router-strict-flash-20261114/summary.json` и `postflash-final.json`.
