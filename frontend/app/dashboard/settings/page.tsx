"use client";

import { useEffect, useRef, useState } from "react";
import { api, ResidenceSettings } from "@/lib/api";

type FormState = Omit<ResidenceSettings, "id">;

const EMPTY: FormState = {
  name: "",
  logo_url: null,
  welcome_message: null,
  whatsapp_number: null,
  emergency_contact: null,
};

interface SectionField {
  key: keyof FormState;
  label: string;
  type?: "text" | "phone" | "textarea";
  placeholder?: string;
  hint?: string;
}

const SECTIONS: { title: string; fields: SectionField[] }[] = [
  {
    title: "Compte",
    fields: [
      { key: "name", label: "Nom de la résidence" },
      { key: "welcome_message", label: "Message de bienvenue", type: "textarea", placeholder: 'ex. "Bienvenue dans votre résidence !"' },
    ],
  },
  {
    title: "Contact",
    fields: [
      { key: "whatsapp_number", label: "WhatsApp (envoi automatique)", type: "phone", placeholder: "+212 6XX XX XX XX" },
      { key: "emergency_contact", label: "Contact d'urgence", type: "phone", placeholder: "+212 6XX XX XX XX" },
    ],
  },
];

function SectionHeader({ title }: { title: string }) {
  return (
    <div className="flex items-center gap-4 mb-8">
      <h3 className="text-[11px] font-medium text-ink/40 uppercase tracking-[0.2em] whitespace-nowrap">
        {title}
      </h3>
      <div className="h-px w-full bg-stone/50 flex-1"></div>
      <div className="w-1 h-1 rounded-full bg-brass"></div>
    </div>
  );
}

export default function SettingsPage() {
  const [form, setForm] = useState<FormState>(EMPTY);
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState<string | null>(null);
  const [saveSuccess, setSaveSuccess] = useState(false);
  const [uploading, setUploading] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api
      .getMyResidence()
      .then((data) => setForm(data))
      .catch(() => setStatus("Impossible de charger les paramètres"))
      .finally(() => setLoading(false));
  }, []);

  function update(name: keyof FormState, value: string) {
    setForm((prev) => ({ ...prev, [name]: value === "" ? null : value }));
  }

  async function handleLogoUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setStatus(null);
    setSaveSuccess(false);
    try {
      const result = await api.uploadResidenceLogo(file);
      setForm((prev) => ({ ...prev, logo_url: result.logo_url }));
      setStatus("Logo téléchargé");
      setSaveSuccess(true);
    } catch {
      setStatus("Échec du téléchargement du logo");
      setSaveSuccess(false);
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setStatus("Enregistrement...");
    setSaveSuccess(false);
    try {
      const { name, ...rest } = form;
      await api.updateMyResidence({ name, ...rest });
      setStatus("Modifications enregistrées");
      setSaveSuccess(true);
    } catch {
      setStatus("Échec de l'enregistrement — veuillez réessayer");
      setSaveSuccess(false);
    }
  }

  if (loading) {
    return (
      <div className="max-w-2xl mx-auto py-12 space-y-12 animate-pulse">
        <div className="border-b border-stone/50 pb-4">
          <div className="h-8 w-48 bg-stone/20 rounded"></div>
          <div className="h-4 w-72 bg-stone/20 rounded mt-2"></div>
        </div>
        <div className="bg-white border border-stone/50 rounded-lg p-12 h-24"></div>
        <div className="bg-white border border-stone/50 rounded-lg p-12 h-48"></div>
      </div>
    );
  }

  const isError = status?.toLowerCase().includes("échec") || status?.toLowerCase().includes("impossible");

  return (
    <div className="max-w-2xl mx-auto py-12 space-y-12 animate-reveal">
      {/* Header */}
      <div className="border-b border-stone/50 pb-4">
        <h1 className="font-display italic text-3xl text-ink tracking-tight">
          Paramètres
        </h1>
        <p className="text-xs text-ink/40 mt-1 uppercase tracking-wider">
          Informations générales de votre résidence et contacts.
        </p>
      </div>

      {/* Logo upload */}
      <div className="bg-white border border-stone/50 rounded-lg p-10 md:p-12">
        <SectionHeader title="Identité visuelle" />
        <div className="flex items-center gap-8">
          {form.logo_url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img 
              src={form.logo_url} 
              alt="Logo" 
              className="h-20 w-20 rounded-md object-contain border border-stone/50 bg-stone/5 p-1" 
            />
          ) : (
            <div className="h-20 w-20 rounded-md border border-stone/50 flex items-center justify-center bg-stone/5">
              <svg aria-hidden="true" className="w-6 h-6 text-ink/20" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 15.75l5.159-5.159a2.25 2.25 0 013.182 0l5.159 5.159m-1.5-1.5l1.409-1.41a2.25 2.25 0 013.182 0l2.909 2.91m-18 3.75h16.5a1.5 1.5 0 001.5-1.5V6a1.5 1.5 0 00-1.5-1.5H3.75A1.5 1.5 0 002.25 6v12a1.5 1.5 0 001.5 1.5zm10.5-11.25h.008v.008h-.008V8.25zm.375 0a.375.375 0 11-.75 0 .375.375 0 01.75 0z" />
              </svg>
            </div>
          )}
          <div>
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              disabled={uploading}
              className="px-5 py-2.5 rounded-md border border-stone/50 text-xs font-medium uppercase tracking-[0.15em] text-ink/60 hover:text-ink hover:bg-stone/10 transition-colors duration-300 disabled:opacity-40 active:translate-y-px"
            >
              {uploading ? "Téléchargement..." : "Changer le logo"}
            </button>
            <p className="text-xs text-ink/40 mt-2">PNG ou JPG, max 5 Mo</p>
            <input ref={fileRef} type="file" accept="image/*" onChange={handleLogoUpload} className="hidden" />
          </div>
        </div>
      </div>

      <form onSubmit={handleSave} className="space-y-12">
        {SECTIONS.map((section) => (
          <div key={section.title} className="bg-white border border-stone/50 rounded-lg p-10 md:p-12">
            <SectionHeader title={section.title} />
            <div className="space-y-6">
              {section.fields.map((field) => (
                <label key={field.key} className="block">
                  <span className="text-[11px] font-medium text-ink/50 uppercase tracking-wider">
                    {field.label}
                  </span>
                  {field.type === "textarea" ? (
                    <textarea
                      value={form[field.key] ?? ""}
                      placeholder={field.placeholder}
                      onChange={(e) => update(field.key, e.target.value)}
                      rows={2}
                      className="mt-1 w-full px-4 py-2.5 text-sm bg-transparent border border-stone/50 rounded-md transition-colors duration-300 focus:outline-none focus:border-ink/80 focus:ring-0 resize-none placeholder:text-ink/20"
                    />
                  ) : (
                    <input
                      type="text"
                      value={form[field.key] ?? ""}
                      placeholder={field.placeholder}
                      onChange={(e) => update(field.key, e.target.value)}
                      className="mt-1 w-full px-4 py-2.5 text-sm bg-transparent border border-stone/50 rounded-md transition-colors duration-300 focus:outline-none focus:border-ink/80 focus:ring-0 placeholder:text-ink/20"
                    />
                  )}
                </label>
              ))}
            </div>
          </div>
        ))}

        {/* Save bar */}
        <div className="sticky bottom-4 z-20 bg-white/90 backdrop-blur-md border border-stone/50 rounded-lg p-4 flex items-center justify-between gap-4">
          <div className="flex items-center gap-2">
            {status && (
              <div className={`flex items-center gap-1.5 text-xs uppercase tracking-wider ${saveSuccess ? "text-verde-dark" : isError ? "text-clay-dark" : "text-ink/50"}`}>
                <span className={`w-1.5 h-1.5 rounded-full ${saveSuccess ? "bg-verde" : isError ? "bg-clay" : "bg-ink/30 animate-pulse"}`}></span>
                {status}
              </div>
            )}
          </div>
          <button
            type="submit"
            className="px-6 py-3 rounded-md bg-ink text-white text-xs font-medium uppercase tracking-[0.15em] hover:bg-ink-light transition-colors duration-300 active:translate-y-px"
          >
            Enregistrer
          </button>
        </div>
      </form>
    </div>
  );
}