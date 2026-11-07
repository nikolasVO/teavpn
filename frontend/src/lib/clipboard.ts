import { toast } from "sonner";

export async function copyToClipboard(text: string, successMessage = "Ссылка скопирована"): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    toast.success(successMessage);
    return true;
  } catch {
    toast.error("Не удалось скопировать автоматически — выделите ссылку и скопируйте её вручную.");
    return false;
  }
}
