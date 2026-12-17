# TeaVPN 0.5.0 (11): исторический пакет кандидата

17.12: текущая цель — публикация в App Store, все текущие территории кроме China mainland, без конкурсов. Новые исходники отличаются от Build11; [локальный подписанный кандидат12](BUILD12_CANDIDATE.md) уже подготовлен, upload/TestFlight ещё не выполнялись. Актуальный порядок: [APP_STORE_PUBLISH_GUIDE_RU.md](APP_STORE_PUBLISH_GUIDE_RU.md).

Подготовленный кандидат. Не загружен, не отправлен Apple; отсутствие всех
release blockers не объявляется. Нет неподтверждённого publishing agreement,
обещания no-logs/отсутствия third parties или вымышленного C617.1.

- Полный [ответ EN](APP_REVIEW_VPN_RESPONSE_EN.md) и [перевод RU](APP_REVIEW_VPN_RESPONSE_RU.md).
- [Review Notes](APP_REVIEW_NOTES_FINAL.md), максимум 4000 символов.
- [App Store metadata RU/EN](APP_STORE_METADATA.json).
- [App Privacy: 14 категорий, включая Email Address](APP_PRIVACY_FINAL.md).
- [Production cleanup и retention scope](../../../docs/PRIVACY_CLEANUP_RU.md).
- [Exact signed artifact и текущая готовность](FINAL_RELEASE_STATUS.md).
- [Оставшийся device/TestFlight QA](PHYSICAL_QA_REMAINING.md).

## Изменения кандидата

Удалены неиспользуемые history collectors/jobs/routes; checked manifest v2
действительно удаляет только перечисленные source files в клоне release и
сохраняет rollback. Сроки TTL требуют явной активации и согласования; active
sessions исключены, admin sync корректно обрабатывает marker. Массовое удаление
коллекций/logs/backups заменено read-only census и ссылкой на exact-hash procedure.

В iOS раскрываются реальные данные, recipients и оставшиеся copies. Disclosure
2026-12-16.1 отражает выполненный live Mongo purge. Не добавлен произвольный
FileTimestamp reason, Browsing History не снята без проверки. Убраны незавершённые
notification/demo screens, prize UI, purchase CTA; «Account access» описывает
права, но не устанавливает само по себе соответствие правилам покупок.
Тарифы/балансы/права не меняются.
[Проверка модели web-доступа без IAP](../../../docs/investor/PURCHASE_MODEL_REVIEW.md)
остаётся условием отправки; исключение из3.1 не предполагается автоматически.

## Территория и шифрование

17.12 владелец изменил цель: все текущие storefronts, кроме материкового Китая; Hong Kong/Macao/Taiwan остаются включёнными. Фактическое availability/price
требует роли ASC с соответствующими правами; страны самостоятельно не менялись.
Сторонняя криптография остаётся в поставке. Exact export classification и
FileTimestamp требуют подтверждённого основания; сохранённый Build 9 exemption
flag не переносится автоматически. Нет придуманных CCATS/ANSSI/licence codes.

## Порядок после закрытия условий

1. Подтвердить полномочия издателя/оператора, recipients/retention, native/export и модель3.1.
2. Проверить exact signed source/hash, production receipts и оставшийся physical QA.
3. Опубликовать согласованную policy после выполнения её operator/legal условий.
4. Разрешённый upload → processing/export → existing TeaVPN Internal → TestFlight.
5. Проверить metadata/App Privacy/Notes, цену/территорию и exact attached build.
6. Единое подтверждение владельца → Reply/Notes/Resubmit. Public release отдельно.

Изменение build number не подтверждает готовность или успешную отправку.
