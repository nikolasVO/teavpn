# Исторический worklist Build 11

17.12 задача передачи инвестору отменена. [Текущий план публикации](../../mobile/ios/Release/APP_STORE_PUBLISH_GUIDE_RU.md). Таблица ниже — состояние прежнего кандидата.

# App Store: исправлено и что остаётся

Срез 16.12.2026. Только App Store, текущий кандидат 0.5.0 (11).

| Пункт | Проверенный результат / действие | Статус |
| --- | --- | --- |
| История в live Mongo | Разрешённые 50 161 records удалены ранее; 3 replicas, 4 target collections=0; profiles/balances preserved | Выполнено, не повторять purge |
| Collector source | API/LV2: 8 modules, jobs, 32 routes retired; остальные 269 paths и auth сохранены | Deployed PASS |
| Node helpers | Domains collector removed на 10/10 current nodes, config SHA и Xray PID прежние | Deployed PASS |
| Raw/security logs | Current raw nginx off на 11 hosts; retired NL2 raw Xray/nginx off, UFW/OS/security logs остаются | Не основание no-logs |
| Старые files/backups | Exact Mongo approval не охватывает broad file/backup deletion; 4 retired hosts недоступны | Нужен content inventory, holds/access и точный reviewed scope |
| Retention | Terminal-only BSON markers и strict index checks реализованы/проверены; новые TTL disabled/indexes=0 | Reviewed сроки/основания нужны до необратимого expiry |
| Restore suppression | Independent registry/tools подготовлены, registry disabled | Нужны independent keys/authority/latest digest и restore gate |
| Guest/account deletion | Server DELETE+retry 200; старые fixture tokens/secret/account 401, primary login/game erased | Live disposable PASS; полное backup erasure не заявлено |
| iOS UI | Disclosure .1, explicit guest deletion/new guest, purchase CTA и unfinished/prize/demo UI убраны | Build 11 signed, simulator evidence |
| Платный web-доступ/3.1 | Существующие account rights доступны после входа, IAP нет; тарифы сохранены | Нужен обоснованный разбор модели по PURCHASE_MODEL_REVIEW.md; смена слов не даёт исключения |
| Release flags | Actual app/extension bytes без QA markers; 4 signatures/entitlements PASS | Выполнено |
| Reviewer account | HTTPS password/account 200, созданная session revoked 200 | Повторно проверено 16.12; не physical UI |
| Policy | RU/EN content согласован | Не публиковать до operator/legal условий |
| App Privacy | Последнее чтение: 14 linked/no tracking, Email Address выбран, Analytics только User ID | Не снимать Browsing History из-за одного live purge |
| AVISEN/Skill Genius | Signing org и названный оператор различаются | Сведения по AVISEN_OPERATOR_INFORMATION_REQUEST.md; договор не подтверждён |
| Providers/5.4 | Реальные infrastructure/DNS/auth recipients раскрыты | Договорная цепочка, страны/copies/access/retention/safeguards требуют подтверждения |
| FileTimestamp | Go/OpenSSL stat-family/system-file paths, нет доказанного reason | Vendor/Apple-compatible purpose либо проверенный native rebuild; не выдумывать C617.1 |
| Export/РФ | Bundled non-Apple crypto остаётся | Нужна exact classification/условия поставки; Build 9 flag не доказательство |
| Physical QA | Свежий Build11 guest KG2 4/4 HTTPS, registered GB2/2/exit и manual guest deletion+relaunch PASS | TestFlight, Wi-Fi/LTE, reconnect, IPv6 baseline и interactive auth остаются |
| Remote CI | Last completed run49898033849: verify/Release build, Store iPhone и backend220 после retry PASS; Development/iPad по1 failure. Test-only fixes182d312: оба сценария локально3/3 PASS | Полный повтор49911920668 запущен; итог ещё не подтверждён, весь CI не объявлен green |
| ASC роли/территория | Developer price/territory 403; последний read 15.12 REJECTED/Build9/MANUAL | Owner/Admin/App Manager; актуальная цель17.12: все текущие страны кроме материкового Китая, free, не менять коммерческие тарифы |
| Отправка Apple | EN/RU/Notes подготовлены, Notes <4000 символов | Upload/TestFlight/reply/resubmit не выполнялись; итоговое подтверждение после gates |

Apple в исходном сообщении фактически задала три VPN-вопроса по 2.1.
Остальные вопросы выявлены внутренней проверкой; не приписывать Apple новое письмо.
[Полный статус](../../mobile/ios/Release/FINAL_RELEASE_STATUS.md),
[Build 11 evidence](../../mobile/ios/Release/BUILD11_FIXES_EVIDENCE.md),
[точные проверки](VERIFICATION_20261215.md), [manifest](BUILD_ARTIFACTS.json).
