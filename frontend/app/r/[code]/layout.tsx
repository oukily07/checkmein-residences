"use client";

import { useI18n } from "@/lib/i18n/I18nProvider";

function RtlWrapper({ children }: { children: React.ReactNode }) {
  const { locale } = useI18n();
  return <div dir={locale === "ar" ? "rtl" : "ltr"}>{children}</div>;
}

export default function GuestFlowLayout({ children }: { children: React.ReactNode }) {
  return <RtlWrapper>{children}</RtlWrapper>;
}
