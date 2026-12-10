import { useEffect } from "react";

// Keep the legacy /privacy entry point aligned with the canonical policy.
const PRIVACY_URL = "https://teavpn.cc/legal/privacy";

export default function PrivacyPolicyPage() {
  useEffect(() => { window.location.replace(PRIVACY_URL); }, []);
  return (
    <main className="min-h-screen flex flex-col items-center justify-center gap-4 p-6">
      <h1 className="text-xl font-bold">Политика конфиденциальности TeaVPN</h1>
      <a href={PRIVACY_URL} className="underline">Открыть актуальную политику конфиденциальности</a>
    </main>
  );
}
