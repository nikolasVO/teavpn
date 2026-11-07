import type { ReactNode } from "react";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";

interface ConfirmDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: ReactNode;
  confirmLabel: string;
  onConfirm: () => void;
  loading?: boolean;
  testId?: string;
}

export function ConfirmDialog({ open, onOpenChange, title, description, confirmLabel, onConfirm, loading, testId = "confirm-dialog" }: ConfirmDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent data-testid={testId} closeTestId={`${testId}-close`}>
        <div className="pr-8">
          <DialogTitle>{title}</DialogTitle>
          {description && <DialogDescription className="mt-2">{description}</DialogDescription>}
        </div>
        <div className="mt-2 grid grid-cols-2 gap-2.5">
          <Button variant="secondary" data-testid={`${testId}-cancel`} onClick={() => onOpenChange(false)}>Отмена</Button>
          <Button
            data-testid={`${testId}-confirm`}
            disabled={loading}
            onClick={onConfirm}
            className="bg-destructive text-destructive-foreground shadow-none hover:bg-destructive/90 [background-image:none]"
          >
            {confirmLabel}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
