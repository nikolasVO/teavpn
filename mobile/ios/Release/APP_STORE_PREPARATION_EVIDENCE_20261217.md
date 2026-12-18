# Подготовка App Store: 17 декабря 2026 года

Текущий запрос владельца: публикация приложения, передача инвестору отменена;
все текущие территории App Store, кроме материкового Китая; конкурсы отложены.
Основная инструкция: [APP_STORE_PUBLISH_GUIDE_RU.md](APP_STORE_PUBLISH_GUIDE_RU.md).
Машинный план: [APP_STORE_RELEASE_PLAN.json](APP_STORE_RELEASE_PLAN.json).

Последующее уточнение владельца: web-покупка подписки и вход в тот же аккаунт
TeaVPN в iOS. Текущий код уже получает эти права с backend; ввод сертификата/
кода не добавляется. После snapshot `f6bbe23` из draft-disclosure убраны две
отрицательные фразы о покупках RU/EN, из английского storefront description —
та же фраза. Это изменение текста, не остановка обработки данных. Проверки
Release/2 UI ниже относятся к `f6bbe23`; последняя правка копии прошла
отдельные5 существующих PrivacyConsentTests без ошибок. Наличие продуктов IAP и настройки
портала остаются не прочитаны. [Проверка Apple settings](APPLE_DEVELOPER_SETTINGS_RU.md).

## Исходники и сохранение конкурсов

Полная прежняя iOS-реализация сохранена в каноническом репозитории в ветке
`archive/ios-contests-20261217`, commit
`864dfacc54d42fd1591cfb302bcbde36d01ad2bb`. Она содержит состояния/запросы
лидеров, призов, claim и правил. Это исторический snapshot; не deployment branch.

В текущем исходном коде удалены пять DTO конкурсов, `leagueEnabled`, enum
`.league` и недоступная заглушка этой панели. Из раскрытия удалено описание
будущей выдачи призов; версия `2026-12-17.1`. Проверен поиск оставшихся моделей,
панели и обращений к конкурсным endpoints в iOS. Отдельная проверка API-совместимости
декодирует состояние с `league_enabled=false`, `true` и без этого поля: баланс,
нажатия и права бесплатного доступа сохраняются. Серверный флаг не создаёт панели
конкурсов в клиенте. Базовый TEA BREW, серверные данные, тарифы и балансы не менялись.

## Проверки текущего исходного кода

| Проверка | Результат | Ограничение |
| --- | --- | --- |
| Swift Package | 174 tests, 0 failures | Включает новый тест совместимости; не physical QA |
| Release arm64 iPhone app + PacketTunnel | Build PASS, native locks проверены | Unsigned; не App Store archive/upload |
| Store Preview UI: принятие/повторное чтение disclosure | PASS | iPhone Simulator iOS26.0.1, Swift -O |
| Store Preview UI: отмена/подтверждение удаления гостя | PASS | Изолированные mock stores; не production deletion |
| Политики RU/EN ↔ frontend | 20 sections/96 paragraphs exact match | Только prepared source; сайт не публиковался |
| Остальные legal objects | Bytes unchanged | Terms/refund/requisites не переписаны |
| Frontend TypeScript | Typecheck PASS | Текст политики, без deployment |
| Release plan/локальные ссылки | JSON valid; local links checked, 0 broken | Не подтверждает сохранение ASC |
| Прежний Build11 tag | Все58 shipping hashes подтверждены по immutable tag | Текущий main уже отличается в4 shipping files |

Private receipts: `artifacts/appstore-publication-20261217/`:
`swift-tests.log`, `release-device-build.log`, `contest-free-privacy.xcresult`,
`contest-free-privacy-summary.json`, `contest-free-privacy-exit.json`,
`frontend-typecheck.log`, `policy-sync.json`, `source-and-doc-validation.json`.
Они исключены из Git; пароли, профили доступа и raw production data не добавлены.

## Что подтверждено и что нужно сохранить в ASC

Read-only архив чтения от15.12:
`artifacts/final-release-20261215/asc-appInfo.private.json` и
`asc-initial-1.private.json` содержат `contests=INFREQUENT_OR_MILD`,
`gambling=false`, `gamblingSimulated=NONE`, `lootBox=false`.
Целевое новое значение contests — `NONE`; остальные три остаются отрицательными.
Это Age Ratings, а не категории данных App Privacy. Gameplay Content и Product
Interaction остаются применимыми к обычному TEA BREW; их не снимаем.

Read-only попытка17.12 через существующую Chrome-сессию остановилась:
`Existing ASC tab unavailable`. Новые ответы/страны не сохранялись. Прежняя роль
Developer недостаточна для availability/age/privacy/Review; инструкция разделяет
Mac Developer upload и действия Owner/App Manager в ASC. План стран — Specific
Countries or Regions: все текущие кроме `CHN`, HKG/MAC/TWN включены; auto-add
future territories выключен. Количество доступных стран не предполагается.

## Бинарные файлы и оставшиеся условия

Ранее подписанный IPA 0.5.0 (11), SHA
`57a8ed077086761495a40c99c06c082c6d0581129bed84b8ed0edd8d096de581`,
не изменялся и не содержит нового disclosure17.1/очистки моделей. Позже17.12 после скриншота uploaded9/8/7 подготовлен новый signed candidate12,
source3e1df9050c7c586c2325965f1d7f1f62d4683018. Все4 signatures/profiles PASS;
source/resource hashes174 match. [Точный IPA/receipt и ограничения](BUILD12_CANDIDATE.md).
Build number в generator и обоих targets теперь12. Upload/TestFlight12 не выполнялись.

Новые privacy/footer тексты сами по себе не закрывают required-reason
FileTimestamp, точную классификацию Go/GOST/OpenSSL, полномочия AVISEN/Skill Genius,
условия поставщиков/остаточных копий/retention, публикацию policy, модель web-access
без IAP и оставшийся TestFlight/network QA. Удаление прежних approved50161 records
не повторялось; новые erasure/retention операции не выполнялись.

После закрытия этих условий нужны validation/processing/QA итогового архива
и актуализация данных Review. EN/RU reply/Notes переведены на фактическую
подготовленную версию0.5.0(12), но это не означает отправку Apple.
Сохранённые в Release тексты о Build11 — прежняя проверенная база, не доказательство
проверки нового IPA. Apple reply/Review upload/resubmit/public release не выполнялись.


## Позднее17.12: владелец загрузил12, повторный вход ревьюера

Последние снимки владельца подтверждают Organizer0.5.0(12) Uploaded with
warnings и TestFlight0.5.0(12) Complete. Warning90725 сообщает о SDK26.2 и
будущем сроке SDK27 с апреля2027. Это не ошибка обработки и не одобрение Review.
В TestFlight у12 пока нет значка группы; у9/8/7 есть TeaVPN Internal. Снимок
App Review: Unresolved Issues, item Ready for Review, прикреплён0.5.0(9).
Следующие действия: добавить12 в существующую внутреннюю группу, установить и
проверить через TestFlight, в существующей версии0.5.0 заменить привязку9 на12.
Новую версию приложения создавать не требуется. Мы upload/resubmit не выполняли.

17.12 в23:32МСК прежние закрытые credentials ASC проверены через публичный
HTTPS с проверкой сертификата: login200, account200, active до08.06.2027,
6 servers/1 profile. Созданная QA-сессия отозвана200. Пароль, коммерческие
лимиты и права не менялись; пароль/token в receipt и Git не записаны.
Private receipt: `artifacts/build12-20261217/review-account-20261217-curl.json`.
Предыдущие попытки urllib/browser с ошибками транспорта не были отказом
аутентификации. Текущий успешный curl использовал стандартную проверку TLS;
секретный request config передавался только через stdin, без shell/аргументов.
Это не чтение текущих полей владельца в ASC и не физический TestFlight QA.
Notes сохранены в пределах4000 UTF-8 bytes. Условия native/export/publisher/
providers/policy/3.1 остаются открытыми; кнопка Resubmit пока не подтверждает
готовность отправки.


## Обновление18.12: назначение12 в TestFlight

Владелец сообщил, что снял Enable automatic distribution и назначение стало
доступным. Скриншот TeaVPN QA12:0.5.0(12), Ready to Test,1 Build,0 Testers.
Ранее QA12 была автоматической и содержала9/8/7; теперь назначение12 подтверждено.
Это не подтверждает приём приглашения, установку/физический QA или отправку
App Review. Фактический ответ анкеты шифрования не показан; Ready to Test
не используется как доказательство корректности export classification.
Следующий этап подготовки: Distribution → существующая0.5.0 → Build → заменить9
на12 → Save. Перед resubmit нужны актуальные VPN-ответы/Notes и закрытие условий
native/export/legal/policy/модели доступа. Ничего в Apple нами не отправлено.


18.12, после скриншота Ready to Test владелец явно сообщил о сохранении None
в App Encryption Documentation и неуверенности в ответе. Это записано как
owner report, без live API readback. Такой ответ не соответствует поставке
Go/OpenSSL/ГОСТ. Коррекция в ASC не выполнялась. Подтверждена документированная
возможность PATCH build encryption setting; она не означает установленной
экспортной классификации. Новая сборка только ради открытия формы не создавалась.


## Уточнение18.12: владелец выбрал12 и запросил исправление декларации

Owner report: build12 прикреплён к версии0.5.0. Новая отправка не подтверждена.
На вопрос о документах ответ «Нет или неизвестно»; наличие ANSSI/CCATS/
одобренной Apple декларации не предполагается. Повторный hash-check локального
IPA12 PASS; все174 shipping source/resource hashes совпали с source receipt.
Обновлена ENCRYPTION_FORM: build12, текущий план всех стран кроме CHN,
France YES по этому плану, точные подтверждённые поля и незакрытая категория
standard-only/both. РФ-only/build11 в этой текущей таблице больше не используются.
В описании убрано утверждение о приложении inventory, пока он не приложен.
EN/RU VPN responses уточняют датировку технических проверок15–17 и owner report18.
Notes сохранены3979 UTF-8 bytes. Native, production, тарифы, IPA не менялись.

Прямого инструмента ASC в проверенном каталоге plugin-management не найдено;
в Chrome на Mac нет ASC tab. Подключать предложенные общие website builders
не предлагалось: их tools не управляют декларацией существующего Apple app.
API Modify a build подтверждает возможность обновления exemption setting/
declaration relationship, но не даёт готовой классификации. API/внешние записи
не изменялись, Support/Review messages не отправлялись.


18.12, последующее решение владельца: исключить Францию из первого выпуска
вместе с материковым Китаем. Новый желаемый список exclusions: CHN/FRA.
Сохранение в ASC не подтверждено; прежний owner report относится к плану CHN-only.
Текст запроса Support и ENCRYPTION_FORM обновлены под новый план. Ответ French
Store NO применяется после реального сохранения исключения FRA. Наличие общей
экспортной exemption или классификации ГОСТ из этого не выводится.
Владелец намерен отправить запрос сам; sending не подтверждён. Пункты исправления
декларации, QA/privacy/legal и подачи Review отложены, без отказа от требований.
Новые внешние действия/билды/изменения production не выполнялись.


18.12, новое прямое уточнение владельца: этапы3–5 не отложены; все этапы должны
быть выполнены. Прежняя отметка deferred отменена, историческая запись сохранена
в instruction history. Каноническая инструкция переписана в единый порядок без
повторения уже завершённой привязки12 и с разделением VPS/владельца, iPhone и
работы разработчика. План стран остаётся CHN/FRA exclusions, сохранение не подтверждено.
Свежий статический анализ точного IPA12: app stat/fstat/lstat; extension также
fstatat. Private receipt artifacts/build12-20261218/native-imports.json.
Это не runtime reachability/purpose и не готовый reason. Запрос FileTimestamp
переведён на точный12/source/hash. QA-план теперь нацелен на TestFlight12;
прежние Build11 receipts не переобозначены как12. ASC/production/новая сборка/
Support messages/Review submission этой работой не выполнялись.


18.12, новое уточнение владельца: повторную установку12 на iPhone можно не
выполнять, прежняя проверка работы удовлетворительна. Установка/ручной smoke12
исключены из обязательного owner checklist. testflight_qa_completed остаётсяfalse,
физический PASS12 не переносится с11. Остальные условия не отменены.
Официальные Apple encryption-docs и TestFlight overview повторно получены через
обычный curl с проверкой TLS после сбоя web tool; копии сохранены приватно в
artifacts/build12-20261218/public-apple. Таблица Apple для proprietary указывает
CCATS, French declaration — при Франции. Это не готовая классификация ГОСТ;
собственный bridge/патчи сами по себе не доказывают proprietary алгоритм.
Внешние декларации, сообщения, code/IPA/production не менялись.
