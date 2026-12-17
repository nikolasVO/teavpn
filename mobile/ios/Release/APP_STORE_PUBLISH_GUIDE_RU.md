# TeaVPN: публикация в App Store

Актуальное задание на 17 декабря 2026 года: публикация TeaVPN 0.5.0, все
текущие страны App Store, кроме материкового Китая; конкурсов в iOS нет.
Гонконг, Макао и Тайвань остаются отдельными включёнными территориями.
Подготовка материалов для инвестора прекращена.

Уточнение владельца: пользователь покупает подписку на сайте, затем входит
в тот же аккаунт TeaVPN в iOS; приложение получает действующий доступ с backend.
Сценарий уже реализован. Отдельный ввод сертификата/кода не добавляется.
Что именно проверить в Apple Developer, Monetization и App Privacy:
[APPLE_DEVELOPER_SETTINGS_RU.md](APPLE_DEVELOPER_SETTINGS_RU.md).
Владелец сообщил17.12, что настройки ASC изменены. Это отчёт владельца;
независимое чтение сохранённых значений здесь не выполнено. Скриншот TestFlight
подтвердил загруженные builds9/8/7. Для нового локального кандидата выбран12.

**Настройки карточки сохранены по сообщению владельца. Финальную отправку пока нельзя считать
готовой:** новый исходный код отличается от подписанного Build 11.
[Подписанный локальный кандидат12](BUILD12_CANDIDATE.md) подготовлен; upload,
TestFlight QA нового IPA и условия в конце инструкции ещё не закрыты.
Настройки ниже подготовлены, но этой работой в App Store Connect не сохранялись:
активной сессии ASC в доступном браузере 17 декабря нет.

## Какой аккаунт и компьютер использовать

| Действие | Где | Какая учётная запись |
| --- | --- | --- |
| Код, Xcode, сборка, подпись, загрузка | Ваш Mac | Ваш Apple Account, уже приглашённый в Apple team `GYKLS69DQ3`; Developer достаточно для upload |
| Страны, возрастная анкета, App Privacy, отправка Review | Браузер ASC на VPS, где доступен владелец | Account Holder; также подходят Admin/App Manager с доступом к TeaVPN |
| Договоры Apple, подтверждение организации и DSA | Браузер ASC владельца на VPS | Account Holder; для DSA также Admin |
| TestFlight и тест VPN | iPhone | Разрешённый тестер из команды/группы TeaVPN |

Переключать пользователя macOS или iCloud не нужно. Учётная запись для Xcode
задаётся отдельно: Xcode → Settings → Accounts. Во всех инструментах выбирайте
ту же команду `GYKLS69DQ3` и существующую карточку TeaVPN, Bundle ID
`app.teavpn.ios`, App ID `6845230672`.

Вариант с меньшим числом переключений: владелец в **Users and Access** выдаёт
вашему уже добавленному Apple Account роль **App Manager** с доступом к TeaVPN.
Тогда карточку и отправку можно вести с Mac под своим аккаунтом. Договоры и
юридические подтверждения остаются у владельца. Текущая роль Developer ранее
получала 403 при чтении цен/территорий.

Apple допускает Developer для [загрузки сборки](https://developer.apple.com/help/app-store-connect/manage-builds/upload-builds/),
но [отправка на Review](https://developer.apple.com/help/app-store-connect/manage-submissions-to-app-review/submit-an-app)
требует Account Holder, Admin или App Manager.

## 1. Владелец на VPS: страны и цена приложения

1. App Store Connect → Apps → TeaVPN → **Pricing and Availability**.
2. В App Availability нажмите Manage → Manage Availability; если раздел ещё
   не настроен — Set Up Availability.
3. Нужен список выбранных территорий / Specific Countries or Regions:
   отметьте все текущие территории, затем снимите **China mainland / Китай
   (материковый)**. В сохранённом состоянии должен отсутствовать код `CHN`.
4. Не снимайте отдельно Hong Kong, Macao и Taiwan. Возможность автоматически
   добавлять будущие страны оставьте выключенной: новые территории сначала
   проверяются, чтобы сохранить исключение Китая.
5. Next → Confirm. Повторно откройте список и проверьте исключение.
6. Цена загрузки приложения — Free / 0. Это цена приложения в App Store;
   коммерческие VPN-тарифы, балансы и права существующих клиентов не меняются.

Это настройка магазина, а не списка VPN-серверов. Страны серверов и бесплатный
выход через Кыргызстан остаются прежними. Если у отдельной территории появится
статус с требованием документов, владелец закрывает именно это требование:
выбор страны в ASC сам по себе не подтверждает разрешение на VPN.
[Путь в интерфейсе и роли — Apple](https://developer.apple.com/help/app-store-connect/manage-your-apps-availability/manage-availability-for-your-app-on-the-app-store/).

## 2. Владелец на VPS: убрать декларацию конкурсов

Apps → TeaVPN → General → **App Information → Age Ratings → Edit**.
В разделе **Chance-Based Activities**:

| Поле | Что поставить |
| --- | --- |
| Contests / Конкурсы | **None / Нет** |
| Simulated Gambling | **None / Нет** |
| Gambling | **No / Нет** |
| Loot Boxes | **No / Нет** |

Пройти оставшиеся страницы и нажать Save. Итоговый возраст вычисляет Apple;
не подгонять остальные ответы ради 4+. Made for Kids не включать.
Возрастной override и ограничения пользовательского соглашения проверяются
отдельно, если они уже заданы.

Сохранённое чтение ASC от 15 декабря: `contests=INFREQUENT_OR_MILD`,
`gambling=false`, `gamblingSimulated=NONE`, `lootBox=false`. Требуется заменить
именно первый ответ на `NONE` и проверить остальные три. Новое сохранение не
подтверждено. Текущий код iOS не предлагает соревнований между пользователями,
рейтингов, выдачи/получения призов. Личные серии, кружки и гарантированные секунды
за подтверждённые нажатия TEA BREW сохраняются.
[Возрастная анкета](https://developer.apple.com/help/app-store-connect/manage-app-information/set-an-app-age-rating/),
[определения категорий](https://developer.apple.com/help/app-store-connect/reference/app-information/age-ratings-values-and-definitions/).

**App Privacy — другая анкета.** Снимать Gameplay Content или Product Interaction
из-за удаления конкурсов нельзя: прогресс и нажатия TEA BREW продолжают
обрабатываться. Name нужен для обычного входа. Телефон/адрес доставки в iOS не
запрашиваются. Полная таблица: [APP_PRIVACY_FINAL.md](APP_PRIVACY_FINAL.md).

## 3. Владелец на VPS: организация и европейские страны

В Business → Agreements проверить, что нет неподписанного действующего
соглашения. В Compliance → Digital Services Act закончить требуемую Apple
проверку trader status и контактов, если она ещё не завершена. Ответ должен
соответствовать реальному коммерческому статусу; бесплатная загрузка приложения
не превращает коммерческий VPN в некоммерческий проект. Для организации Apple
использует её адрес и проверяет телефон/email; документы предоставляет владелец.
[Инструкция Apple по DSA](https://developer.apple.com/help/app-store-connect/manage-compliance-information/manage-european-union-digital-services-act-trader-requirements).

Владелец также подтверждает, кто юридически предоставляет VPN и на каком
основании используется Apple team AVISEN при указанном в политике операторе
ТОО «Skill Genius». Это не выбор между «разработчик» и «сервис» в анкете:
связь и полномочия должны быть фактическими. По 5.4 VPN должен предлагаться
организацией; для территорий с обязательной VPN-лицензией Apple требует сведения
о ней в Notes. Исключение материкового Китая не снимает остальные условия.
[Guideline 5.4](https://developer.apple.com/app-store/review/guidelines/#vpn-apps).

## 4. На Mac под своим аккаунтом: новый бинарный кандидат

1. Использовать текущий `main`, не архивную ветку конкурсов. Она указана в
   [CONTESTS_DEFERRED.md](CONTESTS_DEFERRED.md).
2. Локальный кандидат12 готовится для validation и дальнейшего QA. До финального
   Review нужно закрыть native FileTimestamp и экспортную классификацию; если
   потребуется исправление SDK/manifest, оно войдёт в итоговый архив до отправки.
   Не добавлять произвольный reason code ради прохождения формы.
3. Скриншот владельца17.12: TestFlight → iOS → Build Uploads и Version0.5.0
   показывают builds9,8,7. Для нового кандидата выбран **12**; Version0.5.0
   и Bundle ID сохраняются. Список раскрывается треугольником у0.5.0;
   новые загрузки/Processing также видны в Build Uploads.
   В Xcode Build номер должен совпадать у
   приложения и PacketTunnel. В этом репозитории источник номера —
   `mobile/ios/Scripts/generate-project.py`, настройка `CURRENT_PROJECT_VERSION`
   (сейчас `12`); разработчик меняет её при необходимости и выполняет
   `python3 mobile/ios/Scripts/generate-project.py` из корня репозитория.
   Менять только отображаемый номер в сгенерированном проекте недостаточно.
4. Xcode → Settings → Accounts: свой приглашённый Apple Account; Signing &
   Capabilities обоих targets → team GYKLS69DQ3. Собрать Release-архив для
   Any iOS Device. Проверить его Validate App.
5. Organizer → выбрать новый архив → Distribute App → App Store Connect → Upload.
   Дождаться processing и появления именно этого build в ASC. Загрузка сама
   по себе не отправляет приложение на Review. Linux/Windows VPS для сборки
   через Xcode в этом процессе не используется.
6. Через существующую внутреннюю группу TeaVPN установить новый build из
   TestFlight и проверить согласие `2026-12-17.1`, вход, бесплатный/аккаунтный VPN,
   отмену и подтверждение удаления, перезапуск, Wi‑Fi/LTE и переподключение.
   Новая версия раскрытия запросит согласие заново. Для этого этапа нужен iPhone.

Прежний IPA Build 11 остаётся прежним: он подписан из `89f6419` и содержит
раскрытие `2026-12-16.1`. Он не включает нынешнюю очистку исходников и не должен
выдаваться за новый архив. Проект переведён на build12 по предоставленному скриншоту ASC; новый подписанный
IPA12 экспортирован и локально проверен: [файл/подписи/следующие действия](BUILD12_CANDIDATE.md).

## 5. На VPS владельца: Export Compliance и тексты

В TestFlight у нового build открыть Manage / Provide Export Compliance.
Приложение использует шифрование: ответ об использовании — **Yes**. Оно не
ограничено криптографией Apple OS: в поставке остаются Go/GOST/OpenSSL. Точную
категорию алгоритмов, исключение и запрашиваемые документы нужно установить по
фактической библиотеке; готового подтверждённого ответа для них пока нет.
Если форма спрашивает о распространении во Франции, в выбранном плане это
**Yes**. Коды CCATS/ANSSI/лицензий не придумывать; чужой ответ от Build 9 не копировать.
[Export Compliance](https://developer.apple.com/help/app-store-connect/manage-app-information/overview-of-export-compliance/).

Затем в карточке 0.5.0 проверить:

- General → App Information: Utilities; возрастная анкета из пункта 2.
- App Privacy: действительные данные по [таблице](APP_PRIVACY_FINAL.md), Privacy
  Policy URL `https://teavpn.cc/legal/privacy`, Support `https://teavpn.cc/help`.
  Новая согласованная policy должна реально быть опубликована после подтверждения
  оператора/полномочий; загрузка файла в Git не публикует сайт.
- Описания RU/EN — [APP_STORE_METADATA.json](APP_STORE_METADATA.json). Удалить
  из выбранных скриншотов/превью и любых In-App Events соревнования/призы, если
  они там добавлены. Не добавлять события из архивной ветки.
- Build: выбрать фактически проверенный новый номер, не оставлять Build 9.
- App Review Information: действующие контакты, Sign-in required и сохранённый
  тестовый аккаунт; пароль вводить только в закрытые поля ASC.
- Notes — [APP_REVIEW_NOTES_FINAL.md](APP_REVIEW_NOTES_FINAL.md), ответ в переписку —
  [APP_REVIEW_VPN_RESPONSE_EN.md](APP_REVIEW_VPN_RESPONSE_EN.md). Эти текущие тексты
  описывают подготовленный Build12 и production; до отправки проверить
  фактическую привязку12, результаты его TestFlight QA и статус policy. Нельзя
  заявлять опубликованную policy, полное удаление или no-logs без выполнения.

App Privacy редактирует Account Holder/Admin/App Manager:
[роли и порядок Apple](https://developer.apple.com/help/app-store-connect/manage-app-information/manage-app-privacy/).

## 6. Владелец на VPS: отправка и выпуск

После закрытия пунктов ниже: сохранить карточку, ответить на три VPN-вопроса
в App Review, выбрать новый build → **Add for Review** → открыть draft submission
→ **Submit for Review**. Отсутствие конкурсов в новой анкете должно совпадать
с выбранным бинарным файлом и скриншотами. Обычная загрузка IPA и Add for Review
ещё не означают отправку Apple.

Сохранить **Manually release this version**. После статуса Pending Developer
Release и финального smoke владелец нажимает **Release This Version** — это и
будет выпуск в выбранных странах, а не публикация файлов на GitHub.
[Отправка Apple](https://developer.apple.com/help/app-store-connect/manage-submissions-to-app-review/submit-an-app).

## Что ещё действительно не закрыто

| Условие | Кто выполняет следующий шаг | Чем закрывается |
| --- | --- | --- |
| FileTimestamp | Разработчик с данными поставщика native SDK | Подтверждённое назначение required-reason API и допустимый reason либо исправленный/проверенный SDK |
| Шифрование/export | Разработчик даёт состав библиотек, владелец подтверждает классификацию/документы в ASC | Фактические ответы новой сборки и принятые Apple документы, если запрошены |
| AVISEN/Skill Genius | Владелец Apple team/оператора | Подтверждённые организация, роль поставщика VPN, права публикации и корректная policy |
| Поставщики/хранение/старые копии | Владелец подтверждает договорные факты, разработчик проверяет реализацию | Получатели, страны, сроки/доступ/удаление, соответствующие реальной инфраструктуре; без выдуманного no-logs |
| Web-доступ без IAP | Владелец подтвердил web-подписку и вход в тот же аккаунт; издатель/разработчик проверяют применимое основание | Подтверждённое основание по3.1 либо отдельное согласованное изменение продукта; отсутствие кнопок само по себе его не устанавливает |
| Новый подписанный кандидат | Разработчик на Mac, тестер на iPhone | Новый source/номер/IPA, прошедшие validation, processing и TestFlight QA |

Смена стран и возрастных ответов эти условия не закрывает. Старые согласованные
50 161 Mongo records уже удалены; повторно удалять их или все бэкапы по этой
инструкции не нужно. Коммерческие тарифы сохраняются.

Технические основания: [FINAL_RELEASE_STATUS.md](FINAL_RELEASE_STATUS.md),
[APP_REVIEW_VPN_EVIDENCE.md](APP_REVIEW_VPN_EVIDENCE.md),
[FILE_TIMESTAMP_REVIEW_REQUEST_EN.md](FILE_TIMESTAMP_REVIEW_REQUEST_EN.md).
