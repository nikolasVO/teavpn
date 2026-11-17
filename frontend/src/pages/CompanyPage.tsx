import { Link } from "react-router-dom";
import { Seo } from "@/components/common/Seo";
import company from "@/config/company.json";
import { SUPPORT_TELEGRAM_URL } from "@/config/brand";
import "@/styles/company.css";

export default function CompanyPage() {
  return <div className="terminal-page company-page">
    <Seo title="Реквизиты и контакты продавца" path="/legal/company" description={`Услуги VPN TEA предоставляет ${company.name}, БИН ${company.bin}. Юридический адрес, контакты и банковские реквизиты.`} />
    <span className="terminal-kicker">VPN TEA / О КОМПАНИИ</span>
    <h1 className="terminal-title">Реквизиты<br /><span className="terminal-green">и контакты.</span></h1>
    <p className="company-intro">Продавец и исполнитель услуг VPN TEA на этом сайте — {company.legalName}.</p>

    <section className="company-section" aria-labelledby="company-details-title">
      <h2 id="company-details-title">Сведения о продавце</h2>
      <dl className="company-details">
        <div><dt>Полное наименование</dt><dd>{company.legalName}</dd></div>
        <div><dt>Сокращённое наименование</dt><dd>{company.name}</dd></div>
        <div><dt>БИН</dt><dd className="company-number">{company.bin}</dd></div>
        <div><dt>Юридический адрес</dt><dd>{company.address}</dd></div>
        <div><dt>Директор</dt><dd>{company.director}<small>{company.directorAuthority}</small></dd></div>
      </dl>
    </section>

    <section className="company-section" aria-labelledby="company-contacts-title">
      <h2 id="company-contacts-title">Контакты</h2>
      <p>По вопросам услуг, оплаты и обращениям к продавцу:</p>
      <dl className="company-details">
        <div><dt>Email</dt><dd><a href={`mailto:${company.email}`}>{company.email}</a></dd></div>
        <div><dt>Телефон</dt><dd><a href={`tel:${company.phoneHref}`}>{company.phone}</a></dd></div>
        <div><dt>Поддержка VPN TEA</dt><dd><a href={SUPPORT_TELEGRAM_URL} target="_blank" rel="noreferrer">Написать в Telegram ↗</a></dd></div>
        <div><dt>Сайт компании</dt><dd><a href={company.website} target="_blank" rel="noreferrer">life-global.kz ↗</a></dd></div>
      </dl>
    </section>

    <section className="company-section" aria-labelledby="company-bank-title">
      <h2 id="company-bank-title">Банковские реквизиты</h2>
      <dl className="company-details">
        <div><dt>Получатель</dt><dd>{company.name}</dd></div>
        <div><dt>Банк</dt><dd>{company.bank}</dd></div>
        <div><dt>БИК / SWIFT</dt><dd className="company-number">{company.swift}</dd></div>
      </dl>
      <div className="company-accounts">
        {company.accounts.map(account => <section key={account.currency} className="company-account" aria-label={`Счёт в ${account.currency}`}>
          <h3>{account.currency}</h3>
          <dl>
            <dt>ИИК / IBAN</dt><dd className="company-number">{account.iban}</dd>
            {account.correspondent && <><dt>Банк-корреспондент</dt><dd>{account.correspondent}</dd><dt>SWIFT банка-корреспондента</dt><dd className="company-number">{account.correspondentSwift}</dd></>}
          </dl>
        </section>)}
      </div>
    </section>
    <nav className="company-documents" aria-label="Документы сервиса">
      <Link to="/legal/terms">Пользовательское соглашение ↗</Link>
      <Link to="/legal/privacy">Конфиденциальность ↗</Link>
      <Link to="/legal/refund">Условия возврата ↗</Link>
    </nav>
  </div>;
}
