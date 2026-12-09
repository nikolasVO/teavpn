import { useState } from 'react';
import { AccountLink as Link } from "@/lib/accountNavigation";
import { toast } from 'sonner';
import { StatusIndicator } from '@/components/common/StatusIndicator';
import { DemoLabel } from '@/components/common/DemoLabel';
import { AutoRenewChip } from '@/components/dashboard/AutoRenew';
import { useDemoMode } from '@/contexts/DemoModeContext';
import { copyToClipboard } from '@/lib/clipboard';
import { daysLeft,formatDate } from '@/lib/utils';
import type { Subscription } from '@/types';
import { canConnect,getEffectiveStatus } from '@/lib/subscription';
import { subscriptionName } from '@/config/subscriptionPresentation';
export { canConnect } from '@/lib/subscription';
interface Props{subscription:Subscription;onShowQr:(s:Subscription)=>void;onRenew:(s:Subscription)=>void;hero?:boolean}
export function SubscriptionCard({subscription:s,onShowQr,onRenew}:Props){const{service}=useDemoMode();const[busy,setBusy]=useState(false);const enabled=canConnect(s);const link=async(qr:boolean)=>{setBusy(true);try{const value=await service.getSubscriptionLink(s.id);if(qr)onShowQr({...s,subscriptionUrl:value.qrValue});else await copyToClipboard(value.url);}catch(e){toast.error(e instanceof Error?e.message:'Ссылка пока недоступна');}finally{setBusy(false);}};return <article className="terminal-panel account-subscription-card" data-testid={`subscription-card-${s.id}`}><div className="terminal-actions" style={{alignItems:'center'}}><span className="terminal-kicker">[ {subscriptionName(s.category)} ]</span><StatusIndicator status={getEffectiveStatus(s)} testId={`subscription-status-${s.id}`}/><DemoLabel/><AutoRenewChip sub={s}/></div><h3 style={{fontSize:26,margin:'24px 0'}}>{s.tariffName}</h3><dl className="terminal-specs"><div><dt>СРОК</dt><dd>{s.lifetime?'Бессрочный доступ':s.expiresAt?`до ${formatDate(s.expiresAt)}`:'Срок не указан'}</dd></div>{s.expiresAt&&<div><dt>ОСТАЛОСЬ</dt><dd>{Math.max(0,daysLeft(s.expiresAt))} дн.</dd></div>}<div><dt>УСТРОЙСТВА</dt><dd>{s.devicesUsed} / {s.devicesLimit}</dd></div></dl><div className="terminal-actions" style={{marginTop:26}}><Link className="terminal-button" data-testid={`subscription-details-${s.id}`} to={`/dashboard/subscriptions/${s.id}${enabled ? "#connect" : ""}`}>{enabled ? "Настроить VPN" : "Подробнее"} →</Link><button type="button" className="terminal-button terminal-button--secondary" disabled={!enabled||busy} onClick={()=>link(false)} data-testid={`subscription-copy-${s.id}`}>Ссылка</button><button type="button" className="terminal-button terminal-button--secondary" disabled={!enabled||busy} onClick={()=>link(true)} data-testid={`subscription-qr-${s.id}`}>QR-код</button>{!s.lifetime&&<button type="button" className="terminal-button terminal-button--secondary" onClick={()=>onRenew(s)} data-testid={`subscription-renew-${s.id}`}>Продлить</button>}</div></article>;}
