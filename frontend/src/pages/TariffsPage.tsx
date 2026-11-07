import { Seo } from "@/components/common/Seo";
import { SectionHeading } from "@/components/common/SectionHeading";
import { ComparisonTable } from "@/components/common/ComparisonTable";
import { PaymentMethodCard } from "@/components/common/PaymentMethodCard";
import { TariffsGrid } from "@/components/tariffs/TariffsGrid";
import { PAYMENT_METHODS } from "@/config/payments";

export default function TariffsPage() {
  return (
    <>
      <Seo
        title="Тарифы"
        path="/tariffs"
        description="Тарифы TEA PLUS на 1, 3 и 12 месяцев и персональный VIP-сервер с собственным IP. Выберите срок и узнайте стоимость в месяц."
      />
      <section className="pb-12 pt-28 sm:pt-36">
        <div className="container-x">
          <SectionHeading
            as="h1"
            testId="tariffs-page-title"
            eyebrow="Тарифы"
            title="Выберите свой формат"
            description="TEA PLUS — подписка на общие серверы. VIP — личный сервер с собственным IP. Цены указаны за весь срок; ниже — эквивалент в месяц."
          />
          <div id="standard" className="mt-12">
            <TariffsGrid idPrefix="tariffs" />
          </div>
        </div>
      </section>
      <section className="py-12 lg:py-20">
        <div className="container-x grid gap-10 lg:grid-cols-[0.8fr_1.2fr] lg:gap-16">
          <SectionHeading eyebrow="Сравнение" title="TEA PLUS и VIP" description="Ключевые различия форматов в одной таблице." />
          <ComparisonTable />
        </div>
      </section>
      <section className="py-12 lg:py-20">
        <div className="container-x">
          <SectionHeading eyebrow="Оплата" title="Способы оплаты" description="Оплата будет подключена на следующем этапе — сейчас способы показаны для ознакомления." />
          <div className="mt-10 grid gap-4 md:grid-cols-3">
            {PAYMENT_METHODS.map((m) => (
              <PaymentMethodCard key={m.id} method={m} disabled badge={m.channel === "telegram" ? "Telegram" : "Сайт"} />
            ))}
          </div>
        </div>
      </section>
    </>
  );
}
