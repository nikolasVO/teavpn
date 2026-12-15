# TeaVPN 0.5.0 (10): актуальная передача

Главный текущий отчёт: [FINAL_RELEASE_STATUS.md](FINAL_RELEASE_STATUS.md).
Технические доказательства: [APP_REVIEW_VPN_EVIDENCE.md](APP_REVIEW_VPN_EVIDENCE.md).

Единственный текущий финальный кандидат: `20261215-185531`.
IPA SHA-256: `873f336361be8d978b9ed41590070aa1453d5ccbcce2a972ddac490429f76611`.
Ранние `20261215-161401`/`20261215-163415` superseded, в Apple не загружены.

Разрешённый purge 50 161 records выполнен; все три live replicas пусты в четырёх
целевых history collections. Файлы/backup не удалены. Новые Release test flags
закрыты DEBUG-gate; signed archive/IPA проверены. Policy RU/EN подготовлены,
публикация удержана. App Privacy прочитана и совпала с локальной таблицей.

Upload/resubmit/release не выполнены: остаются publisher/operator/export/native,
residual erasure/retention/DNS/поставщики, физический QA и account permissions.
Полные статусы всех этапов и действия владельца — в главном отчёте выше.
