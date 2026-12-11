# Отдельный privacy-релиз TeaVPN — план до изменений production

> 11.12.2026: Mongo/Standby API восстановлены; privacy guard активирован на LV2,
> Xray logging отключён на 8/10 VPN nodes. Primary API/KG1/KG2 недоступны,
> nginx/system/backup sinks и полный fleet acceptance остаются открытыми.
> Browsing History всё ещё SELECT. Текущие доказательства, IP для владельца и
> оставшиеся проверки: [RELEASE_RECOVERY_20261211.md](RELEASE_RECOVERY_20261211.md).
> Предыдущие статусы «не deployed» ниже относятся к 10.12 и являются историческими.


Подготовлен 10.12.2026 по запросу владельца. Это самостоятельный пакет P;
mobile/router scope, тарифы, приобретённые права и платёжная модель не меняются.
Призы не запускались, выдачи нет — подтверждено владельцем в этой задаче.

## Условия начала и текущий STOP

Перед любой активацией: hash точного live baseline на каждом API, здоровый
Mongo primary/quorum, `/api/health` и `/api/ready`, свежая восстановимая резервная
копия без pruning, конфиги/service units и проверенный rollback. API payload
строится из каждого соответствующего live baseline; не копировать всю рабочую
ветку, в которой есть изменения прав.

Повторная проверка в 19:27 UTC: восемь VPN-хостов доступны; primary API SSH
timeout; standby SSH доступен, но чтение Mongo с primary read preference даёт
ReplicaSetNoPrimary. KG1/KG2 также недоступны. Это **STOP для production rollout**,
а не разрешение на изменение Mongo topology, принудительный failover или
восстановление старого dump. Диагностировать доступ и readiness повторно.
Отсутствие подключения не считать отключением logging.

## Пакет P: состав и проверяемые границы

1. API: прекратить collectors/ingest/history views/risk profiling и reverse
   lookup `ip-api.com` с пользовательскими назначениями. Доступ к старой истории
   закрыть, не удаляя её. Сохранить auth/401/403; owner/admin-only history
   endpoints после авторизации отвечают 410/no-store. Новые guards default-off. До активации явно проверить
   TEAVPN_LEGACY_DNS_HISTORY_ENABLED=false в effective окружении всех API/collectors;
   старый код без guards не отключается одним этим значением.
2. Node controller/helper и генераторы probe/Brew configs: отключить
   destination/access/DNS logs; запретить автоматическое повторное включение при
   provisioning/reconciliation. Счётчики Xray StatsService, квоты и lease
   enforcement сохранить. Не менять inbounds/outbounds/users/routing.
3. На каждом VPN node: только `log` → access/error/loglevel none, dnsLog false;
   отдельный prepare/STATE с хешами/previous/candidate, `xray -test` до активации.
   Действующий config и snapshot проверить на drift непосредственно перед заменой.
4. Nginx/Uvicorn: исключить новые raw IP/destination/URI/query из постоянного
   access/error logging. Operational status/health counters оставить без
   пользовательских назначений. Проверить effective вложенные overrides,
   journal sinks и exception logging. Старые файлы не truncate/vacuum/rotate -f.
5. Public policy: опубликовать только проверяемое состояние и границы прежних
   данных; не обещать прекращение сбора раньше полного production acceptance.
   Если узлы остаются непроверенными, это прямо указать. Оператор остаётся
   ТОО «Skill Genius»; реквизиты/тарифы/остальные коммерческие документы сохранить.
6. Клиент: согласовать текст «Данные и VPN» и обе manifest с фактическим
   production. Незапущенную выдачу призов не описывать как уже собирающую
   имя/телефон/адрес. Не добавлять неподходящий Required Reason ради формальной
   загрузки; native препятствие документировать и устранить доказуемым способом.

## Порядок активации после успешного preflight

1. Сохранить owner-only baseline/конфиги и encrypted backup без удаления старых
   архивов. Повторно проверить права существующих контрольных mobile/router
   профилей до/после; сравнивать разрешение доступа, не выводя credentials.
2. Проверить собранный API overlay локально: exact baseline diff, compile,
   auth/history guards, отсутствие DNS/reverse lookup/file read/DB writes при
   выключенном history, сохранение quota/account/подписки. Проверить candidate
   `/api/health`, `/api/ready`, OpenAPI при background jobs=false.
   Startup effects на живой БД должны быть известны до prepare.
3. Standby API, затем primary: immutable checked release и atomic pointer,
   последовательный backend restart. После каждого health/ready, protected
   endpoints, login/config, существующие права, Brew lease/quota.
4. Отключение nginx logging — отдельные конкретные backup/config diff,
   `nginx -t`, graceful reload. Не смешивать с routes/сертификатами/DNS.
5. Canary VPN node DE4 после проверки, что он не единственный обслуживающий
   маршрут: log-only activation, затем сквозной HTTPS/DNS/IPv6 и StatsService.
   Остальные exit nodes по одному, RU ingress последними. Недоступные KG не
   пропускать в итоговом acceptance и не объявлять fleet исправленным.
6. Проверить writers временных/probe configs и background/cron/systemd paths;
   убедиться, что reconcile не возвращает destination logging.
7. Полный read-only аудит сразу и минимум через два цикла collector (20–30
   минут): config hashes, старые файлы не растут/новые history sinks не
   создаются, counts **и max(updated_at/last_seen)** не меняются от контрольных
   запросов, новые `ip-api.com` обращения исключены кодом/egress-проверкой.
   Не создавать искусственную историю реальных пользователей для теста.
8. Policy render HTTPS без авторизации; сравнение с client disclosure/manifests;
   обновление APP_PRIVACY_CONNECT_FINAL.md по deployed состоянию. После этого
   подписанный 0.5.0 (8) либо следующий подтверждённо свободный номер. Не upload,
   не Review, не публикация labels.

## Риски и условия остановки

| Риск | Ограничение / STOP |
| --- | --- |
| Mongo primary/quorum недоступен | Никакой API activation; не менять replica set и не восстанавливать dump в production |
| API restart | Краткие ошибки соединения; последовательная активация с health/ready и автоматическим rollback |
| Xray restart | Действующие туннели могут кратко прерваться; не обещать нулевой downtime. Один узел за раз; квоты/права не сбрасываются |
| Изменение доступа/квот | Exact diff запрещает scope/subscription/auth changes; потеря права/lease/counters — немедленный STOP |
| Меньше диагностических logs | Сохранить статусы/health без destination data; не включать обратно историю ради диагностики |
| Legal retention прежней истории | Не удалять данные/ключи/backup до отдельного решения; остановка ненужного нового сбора не означает уничтожение прежних данных |
| Непроверенные KG | Нельзя подписать полный fleet acceptance или снять Browsing History только по исправлению остальных узлов |
| Native Required Reason не подходит | Нельзя подставить C617.1 для системного /etc; сборку не объявлять готовой к подаче без устранения/подтверждения |

## Rollback

- API: сохранённый checked deployment STATE, возврат к точному previous pointer,
  backend restart, health/ready/auth/access verification. **Mongo restore не
  используется:** он уничтожил бы новые записи/покупки/прогресс.
- До активации подготовить и проверить fallback на предыдущем baseline с
  минимальными privacy guards. Простой rollback checked-deployer на старый код
  может снова открыть history endpoints/collectors: прежний код не учитывает
  privacy flag. Такой fallback без защиты запускать нельзя. Остановка отдельных
  collector units и запрет history routes должны предшествовать restart;
  общий background-jobs=false нельзя оставлять как универсальное решение без
  проверки provisioning/lease enforcement. Непроверенный безопасный fallback — STOP.
- Privacy при API rollback: отдельно выключенные node/nginx sinks оставить
  выключенными; history collectors/ingest не возобновлять старым кодом.
  Если необходимо, остановить только соответствующий collector/закрыть endpoint,
  сохранив account/VPN access. Повторно проверить отсутствие reverse lookup.
- Xray: `privacy_node_logs.py rollback STATE` только при поломке маршрутизации/
  сервиса, с `xray -test` и canary. Возврат старого logging является privacy
  regression; предпочтительнее восстановить рабочую конфигурацию с logging none.
  Никогда не откатывать users/rights snapshot поверх новых прав без проверки drift.
- Nginx: восстановить конкретный backup соответствующего config, validate/reload;
  исключить возвращение raw logging как побочный эффект.
- Website: atomic возврат на предыдущий public release. Не менять API pointer/
  environment/права, если откатывается только policy.
- Клиент: Build 7/старые signed artifacts сохраняются; Build 8 не заменяет
  серверный rollback и не загружается автоматически.

## Что согласовывается отдельно

Утверждение сроков/оснований и deletion manifest для старых Mongo history,
raw/rotated logs, journal, offsite/encrypted backups и processor exports.
До такого решения нет deleteMany/truncate/vacuum/forced rotation/pruning или
удаления encryption keys. Юридическое заключение о конкретных обязанностях
оператора этот технический план не подменяет.

## Подготовленные локальные пакеты и изменение приоритета

По ответу владельца серверные вопросы отложены, локальный Build 8 готовится
раньше полного rollout. Это кандидат, не production acceptance и не разрешение
на upload/Review. API payload v2: 8 изменённых файлов + новый services/privacy.py
+ 5 обязательных baseline-файлов без изменений. Дополнительно guard prize claims
до encryption/storage при league/rules=false; сохранение приобретённых прав
не затрагивается. Baseline получен только от LV2; для primary нужен свой snapshot.

Публичная policy подготовлена как AST overlay ровно одного объекта LEGAL_DOCS.privacy
из фактического LV2 JS bundle; остальные байты bundle сохранены. Новое имя JS
по SHA и обновлённый index обеспечивают отдельный rollback без коммерческих
изменений. Payload не опубликован. После серверного исправления текст снова
пересмотреть: нынешняя редакция честно описывает продолжающийся сбор доменов.

Web overlay не является полным web release: для активации сначала клонировать
точный current web release со всеми неизменными CSS/chunks/assets, затем добавить
новый JS и index; проверить hash baseline, HTTPS render и только после этого
атомарно переключать pointer. Не удалять старый main JS и не собирать весь
frontend из ветки с посторонними коммерческими изменениями. Существующий
deploy_static_web_release.py содержит исторические service/domain checks;
его нельзя запускать без отдельной проверки пригодности к этим хостам.
