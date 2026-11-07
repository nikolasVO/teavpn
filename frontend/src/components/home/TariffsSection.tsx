import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { SectionHeading } from "@/components/common/SectionHeading";
import { TariffsGrid } from "@/components/tariffs/TariffsGrid";
import { Button } from "@/components/ui/button";

export function TariffsSection() {
  return (
    <section id="tariffs" data-testid="home-tariffs-section" className="relative py-16 lg:py-24">
      <div className="container-x">
        <div className="flex flex-col justify-between gap-6 md:flex-row md:items-end">
          <SectionHeading
            eyebrow="Тарифы"
            title={
              <>
                <span className="text-primary">TEA PLUS</span> и <span className="text-secondary">VIP</span>
              </>
            }
            description="Общие серверы для повседневных задач или личный сервер для полного контроля."
          />
          <Button asChild variant="secondary" data-testid="home-tariffs-all-link">
            <Link to="/tariffs">
              Все тарифы и сравнение <ArrowRight />
            </Link>
          </Button>
        </div>
        <div className="mt-12">
          <TariffsGrid idPrefix="home" />
        </div>
      </div>
    </section>
  );
}
