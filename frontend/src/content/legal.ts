import { CONTACTS, SUPPORT_TELEGRAM_URL, VPN_BRAND } from "@/config/brand";
import company from "@/config/company.json";
import offer from "./offer.json";

export type LegalDocId = "terms" | "privacy" | "privacy-en" | "refund";

export interface LegalSection {
  title: string;
  paragraphs: string[];
  id?: string;
  table?: { caption: string; columns: string[]; rows: string[][] };
}

export interface LegalDoc {
  id: LegalDocId;
  title: string;
  description: string;
  sections: LegalSection[];
  edition?: string;
}

const requisites: LegalSection = {
  title: "Реквизиты исполнителя",
  paragraphs: [
    `Наименование: ${company.legalName} (${company.name}).`,
    `БИН: ${company.bin}. Республика Казахстан.`,
    `Юридический адрес: ${company.address}.`,
    `Email: ${company.email}. Телефон: ${company.phone}.`,
    `Банк: ${company.bank}. БИК / SWIFT: ${company.swift}.`,
    ...company.accounts.map(account => `ИИК / IBAN (${account.currency}): ${account.iban}.`),
    `Поддержка: Telegram @${CONTACTS.supportTelegram} (${SUPPORT_TELEGRAM_URL})`,
  ],
};

export const LEGAL_DOCS: Record<LegalDocId, LegalDoc> = {
  terms: {
    ...offer,
    id: "terms",
    sections: [...offer.sections, requisites],
  },
  privacy: {
  "id": "privacy",
  "title": "Политика конфиденциальности",
  "description": "Политика конфиденциальности — VPN, TEA BREW, data, recipients, retention and deletion.",
  "edition": "16 декабря 2026 года",
  "sections": [
    {
      "title": "TeaVPN для iPhone и iPad: данные до первого использования",
      "paragraphs": [
        "Этот раздел описывает VPN-сервис приложения TeaVPN для iOS, в том числе бесплатный доступ TEA BREW, доступ по подписке и управление роутером. Общие положения сайта о покупке, доставке и платёжных операторах не означают, что эти операции или передача платёжных данных выполняются приложением iOS: покупок в приложении нет.",
        "До первого входа, создания гостевой игровой сессии, управления роутером или подключения приложение показывает отдельный экран «Данные и VPN». Он содержит данные и цели обработки, ссылку на эту политику и явный выбор пользователя. Согласие не выбрано заранее; при отказе сервисы не запускаются. Версия раскрытия и дата принятия хранятся на устройстве; новая редакция раскрытия требует нового решения. Текст можно повторно открыть в настройках приложения.",
        "Для входа и защиты аккаунта используются email либо подтверждённый идентификатор Apple или Telegram, идентификатор установки, сведения об устройстве и сеансе. Для доступа к VPN — идентификатор аккаунта или гостя, подписка или баланс времени, выбранная страна, время подключения и счётчики трафика. IP обращения к API используется для защиты от злоупотреблений. Секреты сеансов хранятся в Связке ключей устройства; пароли и одноразовые коды на телефоне не сохраняются.",
        "TEA BREW сохраняет подтверждённые нажатия, задания, игровой прогресс, начисление и расход времени, а также признаки злоупотреблений для расчёта баланса, сохранения прогресса и предотвращения накрутки. Управление роутером обрабатывает идентификатор роутера, команды, выбранную страну и введённые пользователем доменные исключения. Исключения являются настройками маршрутизации, а не историей посещённых сайтов. Число аккаунтов учитывается во внутренней статистике сервиса. Выдача призов TEA BREW ещё не запускалась; имя получателя, телефон и адрес доставки для призов сейчас не запрашиваются. До начала выдачи должны быть утверждены правила, необходимые данные, получатели и сроки обработки; сведения об этом предоставляются отдельно до сбора. Обращения в поддержку пользователь направляет добровольно через указанный канал связи."
      ]
    },
    {
      "title": "Обязательства по данным VPN-сервиса iOS",
      "paragraphs": [
        "Оператор не продаёт пользовательские данные, не предоставляет VPN-трафик рекламным сетям или брокерам данных и не использует историю посещений для рекламы или рекламного профилирования. В приложение не включены рекламные и отслеживающие SDK. Технические получатели данных и действующие ограничения обработки перечислены ниже; их перечисление не разрешает использование данных для произвольных сторонних целей.",
        "14 декабря 2026 года на десяти узлах текущего VPN-каталога отключена запись Xray-журналов посещённых доменов, назначений и DNS-запросов. На основном и резервном API отключены служебные сборщики, приём и обычный просмотр этой истории и связанное профилирование; механизм сопоставления посещённых доменов с реестром ограниченных ресурсов больше не используется для нового сбора. История посещений не нужна для расчёта баланса времени и объёма трафика.",
        "На выведенном из текущего каталога узле NL2 15 декабря обнаружен работающий сетевой access-журнал, после чего новая raw-запись Xray и Nginx отключена. Перед изменением в конфигурации не было VPN-клиентов и не было установленных Xray TCP-сеансов; прежние файлы сохранены. Полная остановка журналирования и удаление данных на всех остальных прежних серверах пока не подтверждены.",
        "15 декабря 2026 года после отдельного согласования владельца из действующей MongoDB удалены 34 580 доменных записей и 15 581 запись активности Xray. Проверены все три реплики: четыре целевые коллекции истории пусты. Подписки, балансы, VPN-профили и настройки не затрагивались. Это не удаляет прежние файлы, резервные копии или данные старых узлов: в них могут оставаться исходные IP, назначения, домены и идентификаторы профилей, связанные с пользователями. Срок окончательного удаления всех таких копий пока не установлен. Мы не заявляем абсолютный режим no-logs, отсутствие всех сетевых данных или удаление всех прежних копий.",
        "Сетевые адреса и DNS-запросы продолжают обрабатываться в реальном времени для маршрутизации и разрешения имён. На одиннадцати текущих серверах отключена новая запись raw access/error-журналов nginx; 15 декабря 2026 года дополнительно закрыто наследуемое журналирование ошибок соединений в общем/stream-контексте; прежние журналы могут содержать IP, время обращения и запрошенный адрес. Необходимые сведения о доступе, времени и трафике, защитные признаки, ошибки и системные служебные записи обрабатываются отдельно. UFW/firewall сохраняет исходные и конечные IP, порты и время заблокированных пакетов. Системные и SSH-журналы также могут содержать адреса. Их новые сокращённые сроки ещё не утверждены и не применены. Выбор страны VPN не определяет, где хранятся данные аккаунта и резервные копии. DNS-поставщики имеют собственную обработку и сроки, описанные ниже."
      ]
    },
    {
      "title": "Получатели данных приложения и VPN",
      "paragraphs": [
        "Apple обрабатывает запрос при выбранном входе через Apple; TeaVPN получает идентификатор и подтверждённый email, включая relay-адрес, если он предоставлен. Telegram обрабатывает выбранный вход, действия в официальном боте и обращения в Telegram-поддержку. TeaVPN получает необходимые идентификаторы и сведения профиля; доступ к адресной книге и личной переписке Telegram приложение не запрашивает. Политики: https://www.apple.com/legal/privacy/data/en/sign-in-with-apple/ и https://telegram.org/privacy. По запрошенным командам бот может передавать через Telegram ссылки подписки с токеном доступа к VPN-профилю, срок доступа и счётчики трафика. Это данные доступа и учёта, а не содержимое VPN-пакетов или история посещений.",
        "Для доставки почтового кода используется Resend (Plus Five Five, Inc.): ему передаются адрес получателя, отправитель и содержание письма с кодом. Срок действия кода в TeaVPN — 10 минут; это не срок хранения письма поставщиком. По опубликованным условиям Resend данные писем и журналы на Free, Pro и Scale хранятся 30 дней, на Enterprise срок зависит от договора; резервные копии имеют отдельный цикл. Условия: https://resend.com/security/gdpr и https://resend.com/legal/dpa. Поставщик использует субподрядчиков, в том числе для доставки, хранения и защиты от спама: https://resend.com/legal/subprocessors. Отправка OTP не означает передачу Resend VPN-трафика или истории посещений.",
        "Для DNS в действующих конфигурациях используются Cloudflare 1.1.1.1, в том числе DNS-over-HTTPS, и Google Public DNS 8.8.8.8. Резолвер получает запрошенное доменное имя и сетевые сведения запроса. При обработке через VPN-узел источником обычно выступает узел; это не гарантия сокрытия исходного адреса при любом сетевом сбое. Обработка и сроки у резолверов описаны в https://developers.cloudflare.com/1.1.1.1/privacy/public-dns-resolver/ и https://developers.google.com/speed/public-dns/privacy.",
        "В прежней серверной диагностике существовал механизм обращения к ip-api.com и внешнего обратного DNS для анализа IP назначения. 14 декабря 2026 года этот механизм удалён из активного кода обоих API; он больше не используется TeaVPN для анализа истории. Отключение не позволяет подтвердить отсутствие всех прежних обращений или автоматически удалить ранее обработанные внешними сервисами сведения.",
        "API, база данных, VPN-узлы и зашифрованные резервные копии используют инфраструктуру TeaVPN и арендованные мощности. Владелец подтвердил продавцов: ООО «Ай-Кью Хостинг» (основной API и российские входы), Evoxt Sdn Bhd (Германия, Великобритания и узел LV2, обозначенный в каталоге как Польша), xHost24 s.r.o. (узел DE4) и Hetzner Online GmbH (узлы Финляндии и Сингапура). Это сервисные локации, а не полное подтверждение физических стран всех дисков и копий. Кыргызские узлы находятся под управлением TeaVPN; полные условия размещения и участия сетевых контрагентов в рамках этой проверки не подтверждены. Обозначение узла как управляемого TeaVPN не означает отсутствия внешней сети или поставщиков инфраструктуры.",
        "Рабочая БД имеет реплики на основном API, RU3 и GB; зашифрованные backup находятся на API и LV2. Выбор страны VPN не определяет страну хранения аккаунта. Для прежних серверов подтверждены продавцы SERVA ONE LTD и AlfaHost; часть серверов выведена из каталога, но удаление всех дисков и provider snapshots не подтверждено. Полный состав применимых DPA, права доступа сотрудников, физические страны всех копий и сроки их удаления пока не установлены. Данные могут обрабатываться за пределами Казахстана. Публичные документы поставщиков: https://iqhost.ru/policy, https://evoxt.com/privacy-policy/, https://xhost24.com/privacy.php, https://docs.hetzner.com/general/company-and-policy/data-protection-at-hetzner/, https://serva.one/privacy-policy/ и https://alfahost.io/privacy. Публичная policy поставщика не является подтверждением всех условий конкретного заказа."
      ]
    },
    {
      "title": "1. Оператор и область действия",
      "paragraphs": [
        "Оператор персональных данных сервиса VPN TEA — Товарищество с ограниченной ответственностью «Skill Genius», БИН 230940003876, Республика Казахстан. Контакты и реквизиты приведены ниже. Политика распространяется на сайт teavpn.cc, кабинет, связанные приложения и официальный бот. Редакция от 16 декабря 2026 года.",
        "Данные обрабатываются для заключения и исполнения договора, выполнения законных обязанностей и на основании согласия пользователя в случаях, когда оно необходимо. Предоставление данных для покупки не означает согласия на рекламные рассылки."
      ]
    },
    {
      "title": "2. Какие данные обрабатываются",
      "paragraphs": [
        "Данные аккаунта: внутренний идентификатор, дата регистрации, имя и контакты, переданные пользователем, а также идентификаторы и сведения профиля выбранного способа входа — например, Telegram или Google. Совпадение email не является основанием для автоматического объединения аккаунтов.",
        "Данные покупки и оплаты: состав заказа, стоимость, скидки, валюта, платёжный идентификатор, подтверждённый статус, даты оплаты и возврата, email и телефон плательщика. Для доставки оборудования — имя, телефон, email и адрес получателя. Для реферальных расчётов — код или ссылка приглашения, связанные покупки и реквизиты получателя выплаты, когда это необходимо.",
        "Технические сведения: сведения об устройстве и сеансе входа, версия приложения, IP-адрес, если он доступен, user-agent, даты обращений, параметры и состояние подключения, счётчики трафика, сведения о серверах и служебные журналы. Обращения в поддержку содержат данные, которые пользователь сообщает при решении вопроса. Не отправляйте в поддержку пароли, коды подтверждения и полные данные банковской карты."
      ]
    },
    {
      "title": "3. Для чего нужны данные",
      "paragraphs": [
        "Вход и защита аккаунта, оформление и исполнение заказа, выдача VPN-доступа, учёт сроков, устройств и трафика, проверка платежей, возвраты, доставка оборудования, расчёт реферального вознаграждения и обработка обращений. Технические сведения также используются для диагностики, предотвращения злоупотреблений и обеспечения работоспособности Сервиса.",
        "Исполнитель не получает через форму VPN TEA полный номер карты, срок её действия и защитный код: банковские данные вводятся на стороне платёжного оператора или банка по их правилам."
      ]
    },
    {
      "title": "4. Передача X-Hub и другим получателям",
      "paragraphs": [
        "Для рублёвых платежей через X-Hub используются услуги XHUB PAYMENT SERVICE - FZCO, ОАЭ. При согласии на обработку платёжных данных оператору передаются email и телефон плательщика, стабильный идентификатор и настоящая дата регистрации аккаунта, номер, описание и сумма заказа, способ оплаты, а также доступные технические сведения о запросе — IP-адрес и user-agent. Эти данные необходимы для проведения платежа и проверок платёжного оператора.",
        "Перед оплатой пользователь знакомится с политикой и отдельно подтверждает согласие в форме оформления. При отказе данные для создания платежа X-Hub не передаются; оформить платёж этим способом без необходимых сведений невозможно. Правила X-Hub: https://docs.x-hub.online/legal/privacy/.",
        "Для автопродления по отдельному согласию X-Hub передаются телефон из первой оплаты, идентификатор аккаунта, номер привязки, согласованная сумма и периодичность. Мы сохраняем условия, дату и технические сведения о согласии, идентификаторы мандата и списаний, их подтверждённые статусы и запросы отмены. Банковский мандат подтверждается пользователем на стороне X-Hub и банка; полные банковские реквизиты сайт не получает.",
        "Также необходимые данные могут обрабатываться выбранными пользователем сервисами входа, Telegram при использовании бота и Telegram Stars, банками и платёжными организациями, перевозчиком для согласованной доставки и техническими поставщиками, обеспечивающими работу Сервиса. Государственным органам сведения предоставляются при наличии предусмотренных законом оснований.",
        "Работа с иностранным оператором может предполагать трансграничную передачу данных, в частности в ОАЭ при использовании X-Hub. Передача осуществляется только в объёме, необходимом для заявленной цели, на применимых законных основаниях и с соблюдением обязательных требований к обработке и защите данных. Согласие на платёж не разрешает партнёру произвольное использование данных в иных целях."
      ]
    },
    {
      "title": "5. Хранение, защита и удаление",
      "paragraphs": [
        "Данные хранятся в течение срока, необходимого для предоставления доступа, исполнения заказа, рассмотрения обращений и выполнения обязательных требований к учёту и хранению документов. Документы, которые должны сохраняться по закону или для разрешения незавершённого спора, не удаляются только из-за закрытия аккаунта. Когда законное основание и необходимость хранения прекращаются, данные удаляются или обезличиваются.",
        "Проверенные технические сроки: запрос почтового кода и Apple-входа действует 10 минут и имеет автоматическую очистку после истечения; запись запроса Telegram-входа — после истечения и дополнительного часа; запись сеанса мобильного аккаунта — после истечения и дополнительных 7 дней. Очистка MongoDB выполняется асинхронно и не гарантирует удаление в ту же секунду. Сетевой признак защиты гостевой регистрации имеет очистку через 2 дня. Служебные сессии и команды поддержки роутера имеют очистку через 7 дней от создания.",
        "Ранее сборщик удалял часть доменных записей с последним наблюдением старше 90 дней. Вместе с остановкой сборщика эта очистка больше не является действующим автоматическим сроком хранения; независимый TTL для старой доменной истории не установлен. Целевые коллекции доменной/Xray/DNS-истории очищены 15 декабря; это не доказывает удаления истории из файлов и backup. У игровых событий, операций, рисков и профилей нет общего автоматического конечного срока удаления. Эти записи фактически могут оставаться без такого предела. Срок действия бесплатного времени 30 дней означает истечение права использования секунд, а не удаление игровых записей через 30 дней.",
        "Для прежних файлов Xray/nginx настроена ежедневная ротация с 7 и 14 архивными копиями соответственно, помимо текущего файла; новая запись этих журналов на текущих узлах отключена. Число копий не гарантирует исчезновения старых записей за 7 или 14 дней: непополняемые файлы, отдельные архивы, системные журналы и резервные копии имеют собственный цикл. Автоматический предельный срок для части системных журналов, финансовых записей, истории обращений и старых копий не установлен или не подтверждён. Само отсутствие срока в настройке не является законным основанием сохранять данные бессрочно.",
        "Для регулярных локальных резервных копий основного сервера установлен ориентир 7 дней и лимит 2 ГБ, для отдельного backup-хранилища — 30 дней и 4 ГБ. Очистка выполняется периодически; алгоритм сохраняет как минимум последнюю копию, даже если она старше. Эти настройки не задают срок разовым архивам и собственным снимкам хостинг-провайдера. Кнопка удаления аккаунта не переписывает и не стирает сразу все зашифрованные архивы. Зашифрованная или псевдонимизированная запись не считается автоматически анонимной.",
        "В TeaVPN 0.5.0 (11) для удаления зарегистрированного аккаунта откройте «Настройки → Профиль → Удалить аккаунт»; для гостя — «Настройки → Гостевой аккаунт и удаление → Удалить гостевой аккаунт». Регистрация для удаления гостя не требуется. Нужны явное подтверждение и для зарегистрированного аккаунта при необходимости свежий вход. Сервер отзывает сеансы и доступ, стирает основные login-поля и подробные игровые записи; запрос отмены продлений, отзыв Apple-токена и согласование узлов выполняются асинхронно. Приложение показывает подтверждённый сервером результат, очищает гостевой секрет на устройстве и не создаёт нового гостя без отдельного действия пользователя. На старых версиях интерфейс гостевого удаления может отсутствовать; обратиться можно по контактам раздела 6.",
        "Процедура на сервере удаляет связанные игровые события, пакеты нажатий, tap sessions, дни, риски, уведомления и награды, очищает игровые device/network-поля и зашифрованные prize contacts. Обычная кнопка удаления не стирает полностью исторические файлы/сетевые копии, часть учётных идентификаторов, ledger/lease/tombstone-записей и backup. Отдельная глобальная очистка четырёх целевых коллекций истории 15 декабря не означает удаления всех копий. Конечный срок полного удаления пока не установлен; приложение сообщает это после операции. Все остаточные записи не объявляются автоматически обязательными по закону. Запросить состав, основание хранения и полное удаление можно по контактам раздела 6. Запросы к внешним системам и прежним копиям требуют отдельной обработки.",
        "Запросы на удаление у внешних получателей обрабатываются отдельно по их применимым процедурам. Например, отдельное отправленное письмо нельзя удалить обычным API Resend; запрос об удалении персональных данных передаётся поставщику через владельца аккаунта. TeaVPN не обещает мгновенное удаление данных из всех систем Apple, Telegram, DNS-поставщиков и резервных копий.",
        "Приложение обращается к API по HTTPS, сеансовые секреты находятся в Связке ключей устройства, резервные копии шифруются. Используются проверка прав и ограничение доступа к служебным файлам. Прежний HTTP-вызов ip-api.com для анализа истории отключён. Секреты платёжного API не передаются в браузер. Настройки и версия принятого раскрытия сохраняются локально на устройстве."
      ]
    },
    {
      "title": "6. Права пользователя и обращения",
      "paragraphs": [
        "Для запроса сведений об обработке, исправления, удаления, отзыва согласия или ограничения обработки напишите на info@life-global.kz либо в Telegram @vpn_tea_support_bot. Для защиты аккаунта может потребоваться подтверждение личности или принадлежности учётной записи.",
        "Обращения рассматриваются в порядке и сроки, установленные применимым законодательством. Отзыв согласия не делает незаконной предшествующую обработку и не прекращает хранение, которое обязательно по закону. Если без определённых данных невозможно исполнить договор или провести платёж, пользователю сообщаются последствия отказа и доступные способы урегулирования.",
        "До первого использования можно отказаться на экране «Данные и VPN». После принятия для отзыва согласия и запроса прекращения обработки обратитесь по указанным контактам; отключите VPN и завершите сеансы на устройстве. Само отключение VPN не удаляет аккаунт или историю. Не направляйте в обращении пароли, одноразовые коды, VPN-ключи или полную конфигурацию подключения."
      ]
    },
    {
      "title": "Реквизиты исполнителя",
      "paragraphs": [
        "Наименование: Товарищество с ограниченной ответственностью «Skill Genius» (ТОО «Skill Genius»).",
        "БИН: 230940003876. Республика Казахстан.",
        "Юридический адрес: 050016, Республика Казахстан, г. Алматы, Медеуский район, ул. Пушкина, здание 2/76.",
        "Email: info@life-global.kz. Телефон: +7 (747) 420-88-54.",
        "Банк: АО «Нурбанк», Республика Казахстан. БИК / SWIFT: NURSKZKX.",
        "ИИК / IBAN (KZT): KZ4084901KZ530388100.",
        "ИИК / IBAN (USD): KZ1884901US626819100.",
        "ИИК / IBAN (EUR): KZ6384901EU036819100.",
        "Поддержка: Telegram @vpn_tea_support_bot (https://t.me/vpn_tea_support_bot)"
      ]
    }
  ]
},
  "privacy-en": {
  "id": "privacy-en",
  "title": "Privacy Policy",
  "description": "Privacy Policy — VPN, TEA BREW, data, recipients, retention and deletion.",
  "edition": "December 16, 2026",
  "sections": [
    {
      "title": "TeaVPN for iPhone and iPad: information before first use",
      "paragraphs": [
        "This section describes the VPN service in the TeaVPN iOS app, including free TEA BREW access, subscription access and router management. General website provisions about purchasing, delivery and payment processors do not mean that these transactions or payment-data transfers occur in the iOS app. The app does not offer purchases.",
        "Before the first sign-in, creation of a guest game session, router management or connection, the app displays a separate “Data and VPN” screen. It explains the data and processing purposes, links to this policy and requires an explicit choice. Consent is not selected in advance; declining does not start the services. The disclosure version and acceptance date are stored on the device. A new disclosure version requires a new decision. The information can be reopened in Settings.",
        "Sign-in and account protection use an email address or a verified Apple or Telegram identifier, an installation identifier, and device/session information. VPN access uses an account or guest identifier, subscription or time balance, selected country, connection times and traffic counters. The address of an API request is used to prevent abuse. Session secrets are stored in the device Keychain. Passwords and one-time codes are not retained on the phone.",
        "TEA BREW stores confirmed taps, tasks, game progress, earned/spent time and abuse signals to calculate balances, preserve progress and prevent cheating. Router management processes router identifiers, commands, selected countries and user-entered domain exceptions. Exceptions are routing settings, rather than observed browsing history. Account counts are used in internal service statistics. TEA BREW prize distribution has not launched; prize recipient names, phone numbers and delivery addresses are not currently requested. Rules, necessary data, recipients and retention must be approved and disclosed separately before such collection starts. Users voluntarily provide support information through the listed contact channel."
      ]
    },
    {
      "title": "Commitments concerning iOS VPN data",
      "paragraphs": [
        "The operator does not sell user data, provide VPN traffic to advertising networks or data brokers, or use browsing history for advertising or advertising profiles. The app contains no advertising or tracking SDKs. Technical recipients and current processing limitations are identified below. Naming recipients does not authorize arbitrary unrelated uses.",
        "On December 14, 2026, recording of Xray logs of visited domains, destinations and DNS queries was disabled on the ten nodes in the current VPN catalogue. On the primary and standby APIs, the service collectors, ingestion, routine history viewing and related profiling were disabled. Comparing visited domains against a restricted-resources register is no longer used for new collection. Browsing history is unnecessary for calculating time balances and traffic totals.",
        "On December 15, an active network access log was found on the retired NL2 node outside the current catalogue. New raw Xray and Nginx logging was subsequently disabled. Before the change, no VPN clients were configured and no established Xray TCP sessions were present; older files were preserved. Complete cessation of logging and removal of data on all other older servers have not been confirmed.",
        "On December 15, 2026, following separate owner approval, 34,580 domain records and 15,581 Xray activity records were deleted from the production MongoDB. All three replicas were checked: the four targeted history collections are empty. Subscriptions, balances, VPN profiles and settings were not affected. This does not erase older files, backups or retired-node data, which may retain source addresses, destinations, domains and profile identifiers linked to users. A final deadline for erasing all such copies has not been established. We do not claim an absolute no-logs service, absence of all network records or destruction of every older copy.",
        "Network addresses and DNS queries continue to be processed in real time for routing and name resolution. New raw Nginx access/error recording is disabled on the eleven current hosts. On December 15, 2026, inherited connection-error logging in the main/stream context was additionally disabled. Older logs may contain addresses, request times and requested resources. Access, time and traffic accounting, security signals, errors and operating-system diagnostics are handled separately. UFW/firewall logs retain source/destination addresses, ports and times of blocked packets. System and SSH logs can also contain addresses. Proposed shorter retention has not yet been approved or applied. Choosing a VPN country does not determine where account data and backups are stored. DNS providers have their own processing and retention, described below."
      ]
    },
    {
      "title": "Recipients of app and VPN data",
      "paragraphs": [
        "Apple handles requests when the user chooses Sign in with Apple. TeaVPN receives the identifier and verified email, including a relay address, if provided. Telegram handles chosen sign-in, official-bot actions and Telegram support requests. TeaVPN receives the required identifiers and profile information. The app does not request access to the user's Telegram address book or private conversations. Policies: https://www.apple.com/legal/privacy/data/en/sign-in-with-apple/ and https://telegram.org/privacy. Requested bot commands can send subscription URLs containing a VPN-profile access token, access expiry and traffic counters through Telegram. These are access and usage data, rather than VPN packet contents or browsing history.",
        "Resend (Plus Five Five, Inc.) delivers email codes and receives the recipient address, sender and message containing the code. TeaVPN codes are valid for ten minutes; this is not the supplier's email-retention period. Resend's published Free, Pro and Scale terms provide thirty-day email/log retention; Enterprise retention depends on contract and backups have a separate cycle. Terms: https://resend.com/security/gdpr and https://resend.com/legal/dpa. Subprocessors handle delivery, storage and anti-spam: https://resend.com/legal/subprocessors. Sending an OTP does not mean sending VPN packet contents or browsing history to Resend.",
        "Current DNS configurations use Cloudflare 1.1.1.1, including DNS over HTTPS, and Google Public DNS 8.8.8.8. Resolvers receive requested domain names and request network metadata. When processing through a VPN node, the source is normally the node; this is not a guarantee of concealing the original address under every network failure. Provider processing and retention: https://developers.cloudflare.com/1.1.1.1/privacy/public-dns-resolver/ and https://developers.google.com/speed/public-dns/privacy.",
        "Older server diagnostics used ip-api.com and external reverse DNS to analyze destination addresses. On December 14, 2026, this mechanism was removed from active code on both APIs and is no longer used by TeaVPN for history analysis. Disabling it does not establish that no earlier external requests occurred or automatically erase information already processed externally.",
        "The API, database, VPN nodes and encrypted backups use TeaVPN-operated infrastructure and rented capacity. The owner identified these sellers: ООО «Ай-Кью Хостинг» (main API and Russian entries), Evoxt Sdn Bhd (Germany, United Kingdom and LV2, currently labelled Poland), xHost24 s.r.o. (DE4), and Hetzner Online GmbH (Finland and Singapore). These are service locations, rather than complete physical-storage attestations for every disk/copy. Kyrgyzstan nodes are operated by TeaVPN. Complete hosting terms and the involvement of network counterparties have not been confirmed in this verification. “TeaVPN-operated” does not mean that no external networks or infrastructure suppliers are involved.",
        "The production database has replicas on the main API, RU3 and GB infrastructure. Encrypted backups are on the API and LV2. Choosing an exit country does not constrain account storage to that country. SERVA ONE LTD and AlfaHost were identified as sellers of older servers. Some servers are outside the current catalogue, but destruction of all disks and provider snapshots is unconfirmed. The full applicable DPA set, staff access, physical countries of every copy and deletion periods remain unestablished. Data may be processed outside Kazakhstan. Supplier policies: https://iqhost.ru/policy, https://evoxt.com/privacy-policy/, https://xhost24.com/privacy.php, https://docs.hetzner.com/general/company-and-policy/data-protection-at-hetzner/, https://serva.one/privacy-policy/ and https://alfahost.io/privacy. A public supplier policy does not attest every term of a particular order."
      ]
    },
    {
      "title": "1. Operator and scope",
      "paragraphs": [
        "The personal-data operator of VPN TEA is Товарищество с ограниченной ответственностью «Skill Genius» (Skill Genius limited liability partnership), Business Identification Number 230940003876, Republic of Kazakhstan. Contacts and details appear below. This policy covers teavpn.cc, the account area, related applications and the official bot. Edition: December 16, 2026.",
        "Processing is for entering into and performing the contract, fulfilling legal duties, and based on consent where required. Providing purchase data is not consent to advertising mailings."
      ]
    },
    {
      "title": "2. Data processed",
      "paragraphs": [
        "Account data: internal identifier, registration date, user-provided name/contact details, and identifiers/profile information from the chosen sign-in service, for example Telegram or Google. Matching email addresses do not authorize automatic account merging.",
        "Purchase/payment data: order contents, price, discounts, currency, payment identifier, verified status, payment/refund dates, payer email and telephone. Equipment delivery uses the recipient name, telephone, email and delivery address. Referral accounting uses invitation codes/links, related purchases and recipient payout details where necessary.",
        "Technical information: device/session information, app version, available IP address, user-agent, request dates, connection settings/status, traffic counters, server information and service logs. Support requests contain the information users supply to resolve an issue. Do not send passwords, verification codes or complete bank-card details to support."
      ]
    },
    {
      "title": "3. Processing purposes",
      "paragraphs": [
        "Sign-in and account protection; placing/fulfilling orders; granting VPN access; accounting for validity periods, devices and traffic; verifying payments; refunds; equipment delivery; referral rewards; and handling enquiries. Technical information is also used for diagnostics, abuse prevention and service availability.",
        "The operator does not receive a full card number, expiry date or security code through the VPN TEA form. Bank details are entered on the payment processor's or bank's side under their rules."
      ]
    },
    {
      "title": "4. Transfers to X-Hub and other recipients",
      "paragraphs": [
        "Rouble payments through X-Hub use XHUB PAYMENT SERVICE - FZCO, United Arab Emirates. With consent to payment-data processing, the provider receives payer email and telephone, a stable account identifier and actual registration date, order number/description/amount, payment method and available request metadata (IP address and user-agent). These are needed for processing the payment and the provider's checks.",
        "Before paying, users review this policy and separately confirm consent in the checkout form. If they decline, data is not transmitted to create an X-Hub payment; this method cannot be used without the required information. X-Hub rules: https://docs.x-hub.online/legal/privacy/.",
        "Separately consented automatic renewals send X-Hub the telephone from the first payment, account identifier, binding reference, agreed amount and frequency. We retain the terms, date and technical consent information, mandate/debit references, verified statuses and cancellation requests. Users approve the banking mandate with X-Hub/the bank. The website does not receive complete banking credentials.",
        "Necessary information may also be processed by user-selected sign-in services, Telegram when using its bot/Telegram Stars, banks/payment institutions, a carrier for agreed delivery, and technical suppliers operating the service. Authorities receive information where the law provides a basis.",
        "Working with foreign operators may involve cross-border transfers, including to the UAE for X-Hub. Transfers are limited to the declared purpose and applicable lawful grounds, subject to mandatory processing/security requirements. Payment consent does not authorize unrelated partner uses."
      ]
    },
    {
      "title": "5. Storage, security and deletion",
      "paragraphs": [
        "Data is retained as necessary to provide access, fulfil orders, handle enquiries and comply with mandatory accounting/document-retention requirements. Documents required by law or an unresolved dispute are not erased solely because an account closes. When the lawful basis and need end, data is erased or anonymized.",
        "Verified technical periods: email-code/Apple-login requests are valid for ten minutes and have automatic post-expiry cleanup. Telegram-login requests are scheduled for deletion after expiry plus one hour. Mobile-account sessions are scheduled for deletion after expiry plus seven days. MongoDB cleanup is asynchronous and does not guarantee deletion at the exact second. The guest-signup network aggregate expires after two days. Router support sessions/commands have cleanup seven days after creation.",
        "The former collector deleted some domain records whose last observation was over ninety days old. Since the collector was stopped, that cleanup is no longer an active retention guarantee. Old domain history has no independent TTL. The targeted domain/Xray/DNS-history collections were cleared on December 15; this does not establish destruction of history in files or backups. Game events, transactions, risks and profiles lack a common automatic final-deletion deadline and can remain without such a configured limit. Free-time expiry after thirty days means the right to spend seconds expires; it does not erase game records after thirty days.",
        "Older Xray/Nginx files have daily rotation with seven and fourteen archived copies respectively, plus the active file; new recording on the current hosts is disabled. A copy count does not guarantee disappearance after seven/fourteen days: files no longer receiving data, separate archives, system logs and backups follow their own cycles. A final automatic limit for some system logs, financial records, support history and older copies is absent or unconfirmed. Lack of a configured deadline is not a lawful basis for indefinite retention.",
        "Regular local backups have a seven-day target and 2 GiB limit; offsite backups have a thirty-day target and 4 GiB limit. Pruning is periodic and preserves at least the newest copy even if it is older. These settings do not govern ad hoc archives or hosting-provider snapshots. Account deletion does not immediately rewrite/destroy all encrypted archives. Encryption or pseudonymization does not automatically make a record anonymous.",
        "In TeaVPN 0.5.0 (11), delete a registered account in Settings > Profile > DELETE ACCOUNT. For a guest, use Settings > Guest account and deletion > DELETE GUEST ACCOUNT. Guest deletion does not require registration. Explicit confirmation is required, with recent sign-in for registered accounts where necessary. The server revokes sessions/access, erases primary login fields and granular game records. Renewal-cancellation requests, Apple-token revocation and node reconciliation are asynchronous. The app shows the server-confirmed result, clears the device's guest secret and does not create another guest without a separate user action. Older versions may lack the guest-deletion interface; section 6 contacts are available.",
        "The server procedure erases related game events, tap batches/sessions, days, risks, notifications and rewards, and clears game device/network fields and encrypted prize contacts. The normal deletion operation does not comprehensively erase historical network files/copies, some accounting identifiers, ledger/lease/tombstone records or backups. The separate global purge of the four targeted history collections on December 15 does not erase every copy. A final completion deadline has not yet been established; the app states this after deletion. Residual records are not automatically represented as legally required. Users can request the data inventory, retention grounds and complete deletion through section 6. External systems and older copies require separate handling.",
        "External recipients handle erasure under their applicable procedures. For example, an individual sent email cannot be removed through the normal Resend API; the account owner must raise the personal-data erasure request with the supplier. TeaVPN does not promise immediate erasure from every Apple, Telegram, DNS or backup system.",
        "API requests use HTTPS, session secrets are kept in the device Keychain, and backups are encrypted. Access authorization and restricted service-file permissions are used. The former HTTP ip-api.com history-analysis call is disabled. Payment API secrets are not sent to browsers. Settings and the accepted disclosure version are stored locally."
      ]
    },
    {
      "title": "6. User rights and enquiries",
      "paragraphs": [
        "For processing information, correction, erasure, withdrawal of consent or restriction, contact info@life-global.kz or Telegram @vpn_tea_support_bot. Identity/account ownership verification may be required to protect the account.",
        "Requests are handled under applicable statutory procedures/deadlines. Withdrawal does not invalidate earlier processing or end legally mandatory retention. If certain information is required to perform a contract or payment, users are informed of the consequences of declining and available resolution options.",
        "Before first use, users may decline on “Data and VPN.” After acceptance, contact the listed channels to withdraw consent and request cessation of processing; disconnect the VPN and end device sessions. Disconnecting alone does not erase accounts/history. Do not include passwords, one-time codes, VPN keys or complete connection configurations in requests."
      ]
    },
    {
      "title": "Operator details",
      "paragraphs": [
        "Legal name: Товарищество с ограниченной ответственностью «Skill Genius» (ТОО «Skill Genius»).",
        "Business Identification Number: 230940003876. Republic of Kazakhstan.",
        "Registered address: 050016, Republic of Kazakhstan, Almaty, Medeu District, Pushkin Street, building 2/76.",
        "Email: info@life-global.kz. Telephone: +7 (747) 420-88-54.",
        "Bank: АО «Нурбанк», Republic of Kazakhstan. BIC / SWIFT: NURSKZKX.",
        "IBAN (KZT): KZ4084901KZ530388100.",
        "IBAN (USD): KZ1884901US626819100.",
        "IBAN (EUR): KZ6384901EU036819100.",
        "Support: Telegram @vpn_tea_support_bot (https://t.me/vpn_tea_support_bot)."
      ]
    }
  ]
},
  refund: {
    id: "refund",
    title: "Условия возврата",
    description: "Отказ от услуг VPN TEA, возврат роутеров и денежных средств, порядок обращения и сроки ответа.",
    edition: offer.edition,
    sections: [
      ...offer.sections.filter(section => section.title.startsWith("12.")),
      { title: "Как направить обращение", paragraphs: [
        `Email: ${company.email}. Поддержка в Telegram: @${CONTACTS.supportTelegram} (${SUPPORT_TELEGRAM_URL}). Укажите номер заказа, дату и способ оплаты, причину обращения и удобный контакт для ответа. Не отправляйте пароли, полные данные карты или коды подтверждения.`,
        "Полные условия покупки, скидок, доставки и реферального вознаграждения приведены в публичной оферте: https://teavpn.cc/legal/terms.",
      ] },
      requisites,
    ],
  },
};
