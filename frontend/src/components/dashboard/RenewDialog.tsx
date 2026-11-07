import { SUPPORT_TELEGRAM_URL } from "@/config/brand";
import { useDemoMode } from "@/contexts/DemoModeContext";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { PeriodSwitch } from "@/components/common/PeriodSwitch";
import { applyResumeDiscount, formatPrice, getTariffById, orderAmount, standardByPeriod } from "@/config/pricing";
import { ResumeBadge, useResumeOffer } from "@/components/common/ResumeOffer";
import { isExpiredSub } from "@/lib/subscription";
import type { StandardPeriod, Subscription } from "@/types";

interface RenewDialogProps {
  subscription: Subscription | null;
  onOpenChange: (open: boolean) => void;
}

function PreviewRenewDialog({ subscription, onOpenChange }: RenewDialogProps) {
  const navigate = useNavigate();
  const [period, setPeriod] = useState<StandardPeriod>(3);
  const offer = useResumeOffer(subscription);
  useEffect(() => {
    setPeriod(3);
  }, [subscription]);
  if (!subscription) return null;

  const isVip = subscription.category === "vip";
  const tariff = isVip ? getTariffById(subscription.tariffId) : standardByPeriod(period);
  const fullPrice = tariff ? orderAmount(tariff, period) : 0;
  const price = offer ? applyResumeDiscount(fullPrice, offer.percent) : fullPrice;
  const tariffId = isVip ? subscription.tariffId : standardByPeriod(period).id;

  return (
    <Dialog open onOpenChange={onOpenChange}>
      <DialogContent data-testid="renew-dialog" closeTestId="renew-dialog-close">
        <div className="pr-8">
          <DialogTitle>{isExpiredSub(subscription) ? "Возобновление подписки" : "Продление подписки"}</DialogTitle>
          <DialogDescription className="mt-1.5">{subscription.tariffName} · ссылка подписки останется прежней</DialogDescription>
        </div>
        <PeriodSwitch value={period} onChange={setPeriod} idPrefix="renew" showBestValue={!isVip} />
        {offer && <div><ResumeBadge offer={offer} testId="renew-resume-badge" /></div>}
        <div className="flex items-baseline justify-between rounded-2xl bg-muted/40 p-4">
          <span className="text-sm text-muted-foreground">К оплате</span>
          <span>
            {offer && <s data-testid="renew-price-original" className="mr-2 text-sm text-muted-foreground">{formatPrice(fullPrice)}</s>}
            <span data-testid="renew-price" className="font-display text-2xl font-bold">{formatPrice(price)}</span>
          </span>
        </div>
        <Button size="lg" data-testid="renew-continue-button" onClick={() => navigate(`/checkout?tariff=${tariffId}&period=${period}&renew=${subscription.id}`)}>
          Перейти к оплате <ArrowRight />
        </Button>
      </DialogContent>
    </Dialog>
  );
}

export function RenewDialog(props:RenewDialogProps){
 const {demoMode}=useDemoMode();
 if(!props.subscription)return null;
 if(demoMode)return <PreviewRenewDialog {...props}/>;
 const sub=props.subscription;
 return <Dialog open onOpenChange={props.onOpenChange}><DialogContent data-testid="renew-dialog" closeTestId="renew-dialog-close"><DialogTitle>Продление VPN-доступа</DialogTitle><DialogDescription>{sub.tariffName}</DialogDescription><p className="terminal-notice">Продление конкретного профиля вручную через сайт пока не поддерживается сервером. Обратитесь в поддержку, чтобы сохранить текущий профиль и получить точную стоимость.</p>{sub.canAutoRenew&&<p className="terminal-muted">Для этого профиля доступно автопродление с баланса USD в настройках подписки. Списание с банковской карты не включается.</p>}<a className="terminal-button" href={SUPPORT_TELEGRAM_URL} target="_blank" rel="noreferrer">ПОДДЕРЖКА ↗</a><Link className="terminal-link" onClick={()=>props.onOpenChange(false)} to="/tariffs">Каталог новых подписок ↗</Link></DialogContent></Dialog>;
}
