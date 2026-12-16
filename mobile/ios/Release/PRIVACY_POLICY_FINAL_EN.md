# Privacy Policy — Build 11 candidate, English translation

**PREPARED; NOT PUBLISHED.** This is the English translation of
PRIVACY_POLICY_FINAL.md. It describes the current service and iOS Build 11.
Proposed shorter retention, recursive DNS, complete file/backup erasure and an independent
erasure registry are not represented as deployed. The operator and commercial
provisions are preserved. The legal relationship between AVISEN and Skill Genius
remains unconfirmed. Neither language version certifies compliance with Apple
Guideline 5.4 or replaces the operator's approval. Publication remains held pending operator/publisher/legal confirmation;
no website deployment has occurred.

---

# Privacy Policy

December 16, 2026

## TeaVPN for iPhone and iPad: information before first use

This section describes the VPN service in the TeaVPN iOS app, including free TEA BREW access, subscription access and router management. General website provisions about purchasing, delivery and payment processors do not mean that these transactions or payment-data transfers occur in the iOS app. The app does not offer purchases.

Before the first sign-in, creation of a guest game session, router management or connection, the app displays a separate “Data and VPN” screen. It explains the data and processing purposes, links to this policy and requires an explicit choice. Consent is not selected in advance; declining does not start the services. The disclosure version and acceptance date are stored on the device. A new disclosure version requires a new decision. The information can be reopened in Settings.

Sign-in and account protection use an email address or a verified Apple or Telegram identifier, an installation identifier, and device/session information. VPN access uses an account or guest identifier, subscription or time balance, selected country, connection times and traffic counters. The address of an API request is used to prevent abuse. Session secrets are stored in the device Keychain. Passwords and one-time codes are not retained on the phone.

TEA BREW stores confirmed taps, tasks, game progress, earned/spent time and abuse signals to calculate balances, preserve progress and prevent cheating. Router management processes router identifiers, commands, selected countries and user-entered domain exceptions. Exceptions are routing settings, rather than observed browsing history. Account counts are used in internal service statistics. TEA BREW prize distribution has not launched; prize recipient names, phone numbers and delivery addresses are not currently requested. Rules, necessary data, recipients and retention must be approved and disclosed separately before such collection starts. Users voluntarily provide support information through the listed contact channel.

## Commitments concerning iOS VPN data

The operator does not sell user data, provide VPN traffic to advertising networks or data brokers, or use browsing history for advertising or advertising profiles. The app contains no advertising or tracking SDKs. Technical recipients and current processing limitations are identified below. Naming recipients does not authorize arbitrary unrelated uses.

On December 14, 2026, recording of Xray logs of visited domains, destinations and DNS queries was disabled on the ten nodes in the current VPN catalogue. On the primary and standby APIs, the service collectors, ingestion, routine history viewing and related profiling were disabled. Comparing visited domains against a restricted-resources register is no longer used for new collection. Browsing history is unnecessary for calculating time balances and traffic totals.

On December 15, an active network access log was found on the retired NL2 node outside the current catalogue. New raw Xray and Nginx logging was subsequently disabled. Before the change, no VPN clients were configured and no established Xray TCP sessions were present; older files were preserved. Complete cessation of logging and removal of data on all other older servers have not been confirmed.

On December 15, 2026, following separate owner approval, 34,580 domain records and 15,581 Xray activity records were deleted from the production MongoDB. All three replicas were checked: the four targeted history collections are empty. Subscriptions, balances, VPN profiles and settings were not affected. This does not erase older files, backups or retired-node data, which may retain source addresses, destinations, domains and profile identifiers linked to users. A final deadline for erasing all such copies has not been established. We do not claim an absolute no-logs service, absence of all network records or destruction of every older copy.

Network addresses and DNS queries continue to be processed in real time for routing and name resolution. New raw Nginx access/error recording is disabled on the eleven current hosts. On December 15, 2026, inherited connection-error logging in the main/stream context was additionally disabled. Older logs may contain addresses, request times and requested resources. Access, time and traffic accounting, security signals, errors and operating-system diagnostics are handled separately. UFW/firewall logs retain source/destination addresses, ports and times of blocked packets. System and SSH logs can also contain addresses. Proposed shorter retention has not yet been approved or applied. Choosing a VPN country does not determine where account data and backups are stored. DNS providers have their own processing and retention, described below.

## Recipients of app and VPN data

Apple handles requests when the user chooses Sign in with Apple. TeaVPN receives the identifier and verified email, including a relay address, if provided. Telegram handles chosen sign-in, official-bot actions and Telegram support requests. TeaVPN receives the required identifiers and profile information. The app does not request access to the user's Telegram address book or private conversations. Policies: https://www.apple.com/legal/privacy/data/en/sign-in-with-apple/ and https://telegram.org/privacy. Requested bot commands can send subscription URLs containing a VPN-profile access token, access expiry and traffic counters through Telegram. These are access and usage data, rather than VPN packet contents or browsing history.

Resend (Plus Five Five, Inc.) delivers email codes and receives the recipient address, sender and message containing the code. TeaVPN codes are valid for ten minutes; this is not the supplier's email-retention period. Resend's published Free, Pro and Scale terms provide thirty-day email/log retention; Enterprise retention depends on contract and backups have a separate cycle. Terms: https://resend.com/security/gdpr and https://resend.com/legal/dpa. Subprocessors handle delivery, storage and anti-spam: https://resend.com/legal/subprocessors. Sending an OTP does not mean sending VPN packet contents or browsing history to Resend.

Current DNS configurations use Cloudflare 1.1.1.1, including DNS over HTTPS, and Google Public DNS 8.8.8.8. Resolvers receive requested domain names and request network metadata. When processing through a VPN node, the source is normally the node; this is not a guarantee of concealing the original address under every network failure. Provider processing and retention: https://developers.cloudflare.com/1.1.1.1/privacy/public-dns-resolver/ and https://developers.google.com/speed/public-dns/privacy.

Older server diagnostics used ip-api.com and external reverse DNS to analyze destination addresses. On December 14, 2026, this mechanism was removed from active code on both APIs and is no longer used by TeaVPN for history analysis. Disabling it does not establish that no earlier external requests occurred or automatically erase information already processed externally.

The API, database, VPN nodes and encrypted backups use TeaVPN-operated infrastructure and rented capacity. The owner identified these sellers: ООО «Ай-Кью Хостинг» (main API and Russian entries), Evoxt Sdn Bhd (Germany, United Kingdom and LV2, currently labelled Poland), xHost24 s.r.o. (DE4), and Hetzner Online GmbH (Finland and Singapore). These are service locations, rather than complete physical-storage attestations for every disk/copy. Kyrgyzstan nodes are operated by TeaVPN. Complete hosting terms and the involvement of network counterparties have not been confirmed in this verification. “TeaVPN-operated” does not mean that no external networks or infrastructure suppliers are involved.

The production database has replicas on the main API, RU3 and GB infrastructure. Encrypted backups are on the API and LV2. Choosing an exit country does not constrain account storage to that country. SERVA ONE LTD and AlfaHost were identified as sellers of older servers. Some servers are outside the current catalogue, but destruction of all disks and provider snapshots is unconfirmed. The full applicable DPA set, staff access, physical countries of every copy and deletion periods remain unestablished. Data may be processed outside Kazakhstan. Supplier policies: https://iqhost.ru/policy, https://evoxt.com/privacy-policy/, https://xhost24.com/privacy.php, https://docs.hetzner.com/general/company-and-policy/data-protection-at-hetzner/, https://serva.one/privacy-policy/ and https://alfahost.io/privacy. A public supplier policy does not attest every term of a particular order.

## 1. Operator and scope

The personal-data operator of VPN TEA is Товарищество с ограниченной ответственностью «Skill Genius» (Skill Genius limited liability partnership), Business Identification Number 230940003876, Republic of Kazakhstan. Contacts and details appear below. This policy covers teavpn.cc, the account area, related applications and the official bot. Edition: December 16, 2026.

Processing is for entering into and performing the contract, fulfilling legal duties, and based on consent where required. Providing purchase data is not consent to advertising mailings.

## 2. Data processed

Account data: internal identifier, registration date, user-provided name/contact details, and identifiers/profile information from the chosen sign-in service, for example Telegram or Google. Matching email addresses do not authorize automatic account merging.

Purchase/payment data: order contents, price, discounts, currency, payment identifier, verified status, payment/refund dates, payer email and telephone. Equipment delivery uses the recipient name, telephone, email and delivery address. Referral accounting uses invitation codes/links, related purchases and recipient payout details where necessary.

Technical information: device/session information, app version, available IP address, user-agent, request dates, connection settings/status, traffic counters, server information and service logs. Support requests contain the information users supply to resolve an issue. Do not send passwords, verification codes or complete bank-card details to support.

## 3. Processing purposes

Sign-in and account protection; placing/fulfilling orders; granting VPN access; accounting for validity periods, devices and traffic; verifying payments; refunds; equipment delivery; referral rewards; and handling enquiries. Technical information is also used for diagnostics, abuse prevention and service availability.

The operator does not receive a full card number, expiry date or security code through the VPN TEA form. Bank details are entered on the payment processor's or bank's side under their rules.

## 4. Transfers to X-Hub and other recipients

Rouble payments through X-Hub use XHUB PAYMENT SERVICE - FZCO, United Arab Emirates. With consent to payment-data processing, the provider receives payer email and telephone, a stable account identifier and actual registration date, order number/description/amount, payment method and available request metadata (IP address and user-agent). These are needed for processing the payment and the provider's checks.

Before paying, users review this policy and separately confirm consent in the checkout form. If they decline, data is not transmitted to create an X-Hub payment; this method cannot be used without the required information. X-Hub rules: https://docs.x-hub.online/legal/privacy/.

Separately consented automatic renewals send X-Hub the telephone from the first payment, account identifier, binding reference, agreed amount and frequency. We retain the terms, date and technical consent information, mandate/debit references, verified statuses and cancellation requests. Users approve the banking mandate with X-Hub/the bank. The website does not receive complete banking credentials.

Necessary information may also be processed by user-selected sign-in services, Telegram when using its bot/Telegram Stars, banks/payment institutions, a carrier for agreed delivery, and technical suppliers operating the service. Authorities receive information where the law provides a basis.

Working with foreign operators may involve cross-border transfers, including to the UAE for X-Hub. Transfers are limited to the declared purpose and applicable lawful grounds, subject to mandatory processing/security requirements. Payment consent does not authorize unrelated partner uses.

## 5. Storage, security and deletion

Data is retained as necessary to provide access, fulfil orders, handle enquiries and comply with mandatory accounting/document-retention requirements. Documents required by law or an unresolved dispute are not erased solely because an account closes. When the lawful basis and need end, data is erased or anonymized.

Verified technical periods: email-code/Apple-login requests are valid for ten minutes and have automatic post-expiry cleanup. Telegram-login requests are scheduled for deletion after expiry plus one hour. Mobile-account sessions are scheduled for deletion after expiry plus seven days. MongoDB cleanup is asynchronous and does not guarantee deletion at the exact second. The guest-signup network aggregate expires after two days. Router support sessions/commands have cleanup seven days after creation.

The former collector deleted some domain records whose last observation was over ninety days old. Since the collector was stopped, that cleanup is no longer an active retention guarantee. Old domain history has no independent TTL. The targeted domain/Xray/DNS-history collections were cleared on December 15; this does not establish destruction of history in files or backups. Game events, transactions, risks and profiles lack a common automatic final-deletion deadline and can remain without such a configured limit. Free-time expiry after thirty days means the right to spend seconds expires; it does not erase game records after thirty days.

Older Xray/Nginx files have daily rotation with seven and fourteen archived copies respectively, plus the active file; new recording on the current hosts is disabled. A copy count does not guarantee disappearance after seven/fourteen days: files no longer receiving data, separate archives, system logs and backups follow their own cycles. A final automatic limit for some system logs, financial records, support history and older copies is absent or unconfirmed. Lack of a configured deadline is not a lawful basis for indefinite retention.

Regular local backups have a seven-day target and 2 GiB limit; offsite backups have a thirty-day target and 4 GiB limit. Pruning is periodic and preserves at least the newest copy even if it is older. These settings do not govern ad hoc archives or hosting-provider snapshots. Account deletion does not immediately rewrite/destroy all encrypted archives. Encryption or pseudonymization does not automatically make a record anonymous.

In TeaVPN 0.5.0 (11), delete a registered account in Settings > Profile > DELETE ACCOUNT. For a guest, use Settings > Guest account and deletion > DELETE GUEST ACCOUNT. Guest deletion does not require registration. Explicit confirmation is required, with recent sign-in for registered accounts where necessary. The server revokes sessions/access, erases primary login fields and granular game records. Renewal-cancellation requests, Apple-token revocation and node reconciliation are asynchronous. The app shows the server-confirmed result, clears the device's guest secret and does not create another guest without a separate user action. Older versions may lack the guest-deletion interface; section 6 contacts are available.

The server procedure erases related game events, tap batches/sessions, days, risks, notifications and rewards, and clears game device/network fields and encrypted prize contacts. The normal deletion operation does not comprehensively erase historical network files/copies, some accounting identifiers, ledger/lease/tombstone records or backups. The separate global purge of the four targeted history collections on December 15 does not erase every copy. A final completion deadline has not yet been established; the app states this after deletion. Residual records are not automatically represented as legally required. Users can request the data inventory, retention grounds and complete deletion through section 6. External systems and older copies require separate handling.

External recipients handle erasure under their applicable procedures. For example, an individual sent email cannot be removed through the normal Resend API; the account owner must raise the personal-data erasure request with the supplier. TeaVPN does not promise immediate erasure from every Apple, Telegram, DNS or backup system.

API requests use HTTPS, session secrets are kept in the device Keychain, and backups are encrypted. Access authorization and restricted service-file permissions are used. The former HTTP ip-api.com history-analysis call is disabled. Payment API secrets are not sent to browsers. Settings and the accepted disclosure version are stored locally.

## 6. User rights and enquiries

For processing information, correction, erasure, withdrawal of consent or restriction, contact info@life-global.kz or Telegram @vpn_tea_support_bot. Identity/account ownership verification may be required to protect the account.

Requests are handled under applicable statutory procedures/deadlines. Withdrawal does not invalidate earlier processing or end legally mandatory retention. If certain information is required to perform a contract or payment, users are informed of the consequences of declining and available resolution options.

Before first use, users may decline on “Data and VPN.” After acceptance, contact the listed channels to withdraw consent and request cessation of processing; disconnect the VPN and end device sessions. Disconnecting alone does not erase accounts/history. Do not include passwords, one-time codes, VPN keys or complete connection configurations in requests.

## Operator details

Legal name: Товарищество с ограниченной ответственностью «Skill Genius» (ТОО «Skill Genius»).

Business Identification Number: 230940003876. Republic of Kazakhstan.

Registered address: 050016, Republic of Kazakhstan, Almaty, Medeu District, Pushkin Street, building 2/76.

Email: info@life-global.kz. Telephone: +7 (747) 420-88-54.

Bank: АО «Нурбанк», Republic of Kazakhstan. BIC / SWIFT: NURSKZKX.

IBAN (KZT): KZ4084901KZ530388100.

IBAN (USD): KZ1884901US626819100.

IBAN (EUR): KZ6384901EU036819100.

Support: Telegram @vpn_tea_support_bot (https://t.me/vpn_tea_support_bot).
