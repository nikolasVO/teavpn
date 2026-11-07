import { Seo } from "@/components/common/Seo";
import { Hero } from "@/components/home/Hero";
import { Advantages } from "@/components/home/Advantages";
import { HowToConnect } from "@/components/home/HowToConnect";
import { TariffsSection } from "@/components/home/TariffsSection";
import { TelegramSection } from "@/components/home/TelegramSection";
import { ConditionsSection } from "@/components/home/ConditionsSection";
import { ComparisonSection, FaqSection, FinalCta } from "@/components/home/MoreSections";

export default function HomePage() {
  return (
    <>
      <Seo
        path="/"
        description="VPN для ваших устройств — простая настройка, удобные подписки TEA PLUS и персональные VIP-серверы с управлением через Telegram."
      />
      <Hero />
      <Advantages />
      <HowToConnect />
      <TariffsSection />
      <TelegramSection />
      <ConditionsSection />
      <ComparisonSection />
      <FaqSection />
      <FinalCta />
    </>
  );
}
