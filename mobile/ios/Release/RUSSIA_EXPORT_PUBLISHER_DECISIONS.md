# TeaVPN: издатель, РФ, экспорт и монетизация — решения перед загрузкой

Обновлено 16.12.2026 для подписанного Build 11. **Не является подтверждением лицензии, классификации или готовности.**
Техническая поставка привязана к [artifact manifest](../../../docs/investor/BUILD_ARTIFACTS.json),
source89f6419, signed archive090743. Обращения Apple/органам/поставщикам не отправлялись.

## Подтверждённое и необходимое решение

| Вопрос | Проверенное состояние | Что требуется для закрытия |
| --- | --- | --- |
| Signing publisher | Distribution certificate: AVISEN - Alta Vista Innovation Society European Network, Team GYKLS69DQ3 | Документ о юридическом лице/полномочиях публикации и отношении к оператору Skill Genius; владелец предоставит позднее |
| Operator policy | ТОО «Skill Genius», БИН 230940003876, Казахстан; реквизиты сохранены | Подтверждение фактического оператора, lawful bases/трансграничной обработки; не заменять на AVISEN автоматически |
| Organization VPN developer | Apple 5.4 требует organization developer для VPN | Проверить membership/договорное основание для конкретного publisher/operator; сертификат сам по себе этого не устанавливает |
| Third-party VPN data | Hosting/network/DNS processing существует; старая история и IP logs остаются | Проверка конкретной цепочки по 5.4 и обязательств получателей; consent/название hosting не являются автоматическим разрешением |
| Territory | Пользователь задал только Россию; actual availability/price API в текущем Developer account дают 403 | Проверить фактическую RUS-only availability/price под надлежащей ролью; возрастные рейтинги «172 стран» не означают 172 storefronts |
| Россия: VPN service | Есть инфраструктура доступа и иностранные VPN exits | Проверить применимость ст. 15.8 закона №149-ФЗ, взаимодействие с уполномоченными органами и разрешения конкретного оператора; не подменять проверку сбором browsing history |
| РФ/ЕАЭС: криптография | В поставке сторонняя VPN-криптография и ГОСТ | Установить режим именно программной поставки через App Store и необходимость лицензии/нотификации либо основание исключения. Наличие ГОСТ/приложения само по себе не доказывает ни обязанность, ни освобождение |
| US export/reexport | Стороннее шифрование, издатель/экспортёр не определён документально | Определить применимость EAR, ECCN/массовый рынок, конечных пользователей, исключения/отчётность/разрешения для РФ. Не назначать 5D992.c или ENC только по названию OpenSSL |
| Apple Export Compliance | У Build 9/8/7 в прочитанном ASC поле usesNonExemptEncryption=false; документальное основание в проекте отсутствует | Подтвердить либо исправить классификацию перед финальной декларацией. Сохранённое значение — факт формы, не техническое доказательство exemption |
| Standard/proprietary | Standard outside Apple OS доказан; GOST TLS patches и их classification отдельно | Подтверждение квалифицированной классификации exact supplied binaries; standard-only/both не выбирать наугад |
| France | Разрешение только RUS задано владельцем, actual availability ещё не прочитана | Не выводить применимость French declaration без фактических территорий; если Франция включена, проверить условия таблицы Apple |
| No IAP | Бесплатный app, free BREW и существующие права; checkout/StoreKit не добавлены | Проверить допустимость конкретного companion/access сценария у Apple; 3.1.3(f) не даёт универсального исключения всем VPN-приложениям. Не менять тарифы/монетизацию ради догадки |
| Required Reason APIs | Stat-family imports и pinned Go/OpenSSL callers сохранены; FileTimestamp purpose не доказан | Конкретные reachable iOS call sites/purpose и допустимый SDK manifest либо безопасное воспроизводимое устранение путей с новым signed build и regression. Произвольный reason не добавлять |

## Фактическая криптография и ответы, которые можно обосновать

LibXray v26.10.31, Go 1.27.3, Xray-core
`a4a3dff5b20c2faae567b742c172c7b95e75c083`; VLESS/TLS/REALITY, optional XTLS
Vision; TeaGOST и patched OpenSSL 3.5.10. ГОСТ TLS profile:
KUZNYECHIK_MGM_L, GC256A, gostr34102012_256a. HTTPS авторизации/API использует
системную TLS, но это не вся криптография приложения. Неиспользование optional
ГОСТ-wrapper в конкретном маршруте не удаляет встроенные компоненты.

Encryption used: **YES**. Only Apple OS encryption: **NO**. Standard third-party
encryption: **YES**. Exemption, proprietary/both, ECCN/CCATS, применимость
отчётности/лицензий и документы: **не подтверждены**. Коды Apple/ANSSI/CCATS не
выдумывать; `ITSAppUsesNonExemptEncryption=NO` без основания не добавлять.
Pinned native library payloads/locks проверены и не менялись. Swift extension
изменился с system TLS/Mux: прежнее совпадение 43 sections относится только к
старому archive194829 и не применяется к Build11. Ни hashes, ни signature не
устанавливают правовую классификацию.

Предлагаемое техническое описание для подтверждённой декларации (не отправлено):

> TeaVPN provides encrypted VPN connectivity for iPhone and iPad and optional
> router management. The Network Extension embeds LibXray v26.10.31 built with
> Go 1.27.3 for VLESS over TLS/REALITY and optional XTLS Vision. TeaGOST embeds
> patched OpenSSL 3.5.10 and a built-in GOST provider supporting the supplied
> GOST TLS 1.3 profile. API and authentication connections also use system TLS.
> The app contains third-party cryptographic implementations and is not limited
> to Apple operating-system encryption.

## Проверенные источники и границы

- [Apple 5.4 и business rules](https://developer.apple.com/app-store/review/guidelines/#vpn-apps):
  organization, pre-use disclosure, data restrictions и местное право. Из этого
  не следует, что любого VPS-процессора можно исключить из раскрытия.
- [Apple encryption documentation table](https://developer.apple.com/help/app-store-connect/reference/app-information/export-compliance-documentation-for-encryption):
  различает OS-only, стороннее standard и proprietary, с территориальным условием
  для французской декларации. Реальная криптография определяет ответы.
- [BIS EAR §740](https://www.bis.gov/regulations/ear/740) и
  [§746](https://www.bis.gov/regulations/ear/746): применимость зависит от
  классификации, направления, конечного пользователя и условий исключения.
  Нельзя объявить любой consumer VPN разрешённым без этой проверки.
- [Ст. 15.8 закона №149-ФЗ, актуальный текст](https://www.consultant.ru/document/cons_doc_LAW_61798/1a807328c80a540bd0bb724927d6e774595431dc/):
  правила средств доступа — отдельный вопрос от сроков хранения конкретной БД.
  Официальный итоговый вывод/ответ ведомства для TeaVPN не получен.
- [ЕЭК: положения о шифровальных средствах](https://eec.eaeunion.org/upload/files/catr/EP.pdf/%D0%9F%D1%80%D0%B8%D0%BB%D0%BE%D0%B6%D0%B5%D0%BD%D0%B8%D0%B5%209_%D1%80%D0%B5%D0%B4%20131%20%286%29.pdf):
  требуется применимость к конкретному способу поставки, а не перенос правил
  физического ввоза роутера на загрузку любого приложения.

Юридически значимые ответы/документы утверждаются уполномоченным владельцем и
при необходимости специалистом. Технический отчёт с заполненными неизвестными
не превращается в разрешение на распространение. Самостоятельная загрузка в
этой задаче разрешена только после обязательных технических/юридических проверок;
сейчас это условие не выполнено. Resubmit и публичный выпуск требуют своих
последующих подтверждений.
