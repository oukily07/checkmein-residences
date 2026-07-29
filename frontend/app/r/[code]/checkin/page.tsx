"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n/I18nProvider";
import { StepNumbers, Button } from "@/components/ui";

export default function RegistrationPage({ params }: { params: { code: string } }) {
  const { t } = useI18n();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [guests, setGuests] = useState(1);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const checkin = await api.startCheckin(params.code, { email, phone, number_of_guests: guests });
      router.push(`/r/${params.code}/checkin/identity?checkin_id=${checkin.id}`);
    } catch (err) {
      setError("Something went wrong. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="min-h-screen bg-stone bg-wax-pattern">
      <div className="h-1 bg-seal-gradient opacity-80" />

      <div className="px-6 py-8 max-w-lg mx-auto animate-reveal">
        {/* Step indicator */}
        <StepNumbers current={0} total={4} className="mb-8" />

        {/* Header */}
        <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 p-7 text-center mb-6 seal-stamp">
          <div className="seal-ring w-16 h-16 mx-auto mb-4">
            <svg className="w-8 h-8 text-brass" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M21.75 9v.906a2.25 2.25 0 01-1.183 1.981l-6.478 3.488M2.25 9v.906a2.25 2.25 0 001.183 1.981l6.478 3.488m8.839 2.51l-4.66-2.51m0 0l-1.023-.55a2.25 2.25 0 00-2.134 0l-1.022.55m0 0l-4.661 2.51m16.5 1.615a2.25 2.25 0 01-2.25 2.25h-15a2.25 2.25 0 01-2.25-2.25V8.844a2.25 2.25 0 011.183-1.981l7.5-4.039a2.25 2.25 0 012.134 0l7.5 4.039a2.25 2.25 0 011.183 1.98V19.5z" />
            </svg>
          </div>
          <h1 className="text-2xl font-display italic text-ink tracking-tight">{t("step_register_title")}</h1>
          <p className="text-ink/50 text-sm mt-1.5 font-light">{t("step_register_subtitle")}</p>
        </div>

        {/* Form */}
        <div className="bg-linen rounded-seal-lg shadow-elevated border border-stone/70 p-7">
          <form onSubmit={handleSubmit} className="flex flex-col gap-5">
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="font-medium text-ink/70">{t("step_register_email")}</span>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="border border-stone-dark/40 rounded-seal-sm px-4 py-3 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
                placeholder="vous@exemple.com"
              />
            </label>

            <label className="flex flex-col gap-1.5 text-sm">
              <span className="font-medium text-ink/70">{t("step_register_phone")}</span>
              <input
                type="tel"
                required
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                className="border border-stone-dark/40 rounded-seal-sm px-4 py-3 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
                placeholder="+33 6 12 34 56 78"
              />
            </label>

            <label className="flex flex-col gap-1.5 text-sm">
              <span className="font-medium text-ink/70">{t("step_register_guests")}</span>
              <input
                type="number"
                min={1}
                value={guests}
                onChange={(e) => setGuests(Number(e.target.value))}
                className="border border-stone-dark/40 rounded-seal-sm px-4 py-3 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
              />
            </label>

            {error && (
              <div className="flex items-center gap-2.5 text-clay-dark text-sm bg-clay-mist rounded-seal-sm px-4 py-3 border border-clay/20">
                <svg className="w-5 h-5 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
                </svg>
                <span>{error}</span>
              </div>
            )}

            <Button
              type="submit"
              loading={loading}
              size="lg"
              className="mt-1 w-full"
            >
              {loading ? t("saving") : t("step_register_continue")}
            </Button>
          </form>
        </div>
      </div>
    </main>
  );
}
