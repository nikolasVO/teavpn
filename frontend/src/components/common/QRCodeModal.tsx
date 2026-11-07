import { useDemoMode } from "@/contexts/DemoModeContext";
import { QRCodeSVG } from "qrcode.react";
import { Copy } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { copyToClipboard } from "@/lib/clipboard";

interface QRCodeModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  value: string;
  title?: string;
  isDemo?: boolean;
}

export function QRCodeModal({ open, onOpenChange, value, title = "QR-код подписки", isDemo: explicitDemo }: QRCodeModalProps) {
  const {demoMode}=useDemoMode();
  const isDemo=explicitDemo??demoMode;
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent data-testid="qr-modal" closeTestId="qr-modal-close-button">
        <div className="pr-8">
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription className="mt-1.5">
            Отсканируйте код камерой или в приложении, поддерживающем импорт по QR-коду.
          </DialogDescription>
        </div>
        <div className="relative mx-auto rounded-3xl bg-white p-5 shadow-[0_20px_60px_-20px_var(--glow-lime)]">
          <QRCodeSVG data-testid="qr-modal-code" value={value} size={208} level="M" bgColor="#ffffff" fgColor="#0a0f1e" />
          {isDemo && (
            <span className="absolute -top-2.5 left-1/2 -translate-x-1/2 rounded-full bg-warning px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-black">
              Демо
            </span>
          )}
        </div>
        <p data-testid="qr-modal-link" className="break-all rounded-xl bg-muted/60 px-3 py-2.5 font-mono text-xs text-muted-foreground">
          {value}
        </p>
        {isDemo && <p className="text-xs text-warning">Демонстрационная ссылка — она не даёт доступа к VPN.</p>}
        <Button data-testid="qr-modal-copy-button" variant="secondary" onClick={() => copyToClipboard(value)}>
          <Copy /> Скопировать ссылку
        </Button>
      </DialogContent>
    </Dialog>
  );
}
