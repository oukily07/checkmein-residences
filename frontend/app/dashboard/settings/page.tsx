"use client";

import { useEffect, useRef, useState } from "react";
import { api, ResidenceSettings } from "@/lib/api";
import { Card, CardHeader, Button } from "@/components/ui";

type FormState = Omit<ResidenceSettings, "id">;

const EMPTY: FormState = {
  name: "",
  logo_url: null,
  welcome_message: null,
  reception_phone: null,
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

const SECTIONS: { title: string; icon: React.ReactNode; fields: SectionField[] }[] = [
  {
    title: "Compte",
    icon: (
      <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
        <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 21h19.5m-18-18v18m10.5-18v18m6-13.5V21M6.75 6.75h.75m-.75 3h.75m-.75 3h.75m3-6h.75m-.75 3h.75m-.75 3h.75M6.75 21v-3.375c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125V21" />
      </svg>
    ),
    fields: [
      { key: "name", label: "Nom de la résidence" },
      { key: "welcome_message", label: "Message de bienvenue", type: "textarea", placeholder: 'ex. "Bienvenue dans votre résidence !"' },
    ],
  },
  {
    title: "Contact",
    icon: (
      <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
        <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 6.75c0 8.284 6.716 15 15 15h2.25a2.25 2.25 0 002.25-2.25v-1.372c0-.516-.351-.966-.852-1.091l-4.423-1.106c-.44-.11-.902.055-1.173.417l-.97 1.293c-.282.376-.769.542-1.21.38a12.035 12.035 0 01-7.143-7.143c-.162-.441.004-.928.38-1.21l1.293-.97c.363-.271.527-.734.417-1.173L6.963 3.102a1.125 1.125 0 00-1.091-.852H4.5A2.25 2.25 0 002.25 4.5v2.25z" />
      </svg>
    ),
    fields: [
      { key: "reception_phone", label: "Téléphone d'accueil", type: "phone", placeholder: "+212 5XX XX XX XX" },
      { key: "whatsapp_number", label: "WhatsApp (envoi automatique)", type: "phone", placeholder: "+212 6XX XX XX XX" },
      { key: "emergency_contact", label: "Contact d'urgence", type: "phone", placeholder: "+212 6XX XX XX XX" },
    ],
  },
];

function FormField({
  field,
  value,
  onChange,
}: {
  field: SectionField;
  value: string | null;
  onChange: (key: keyof FormState, value: string) => void;
}) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-sm font-medium text-ink/70">{field.label}</span>
      {field.type === "textarea" ? (
        <textarea
          value={value ?? ""}
          placeholder={field.placeholder}
          onChange={(e) => onChange(field.key, e.target.value)}
          rows={2}
          className="border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 text-sm bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all resize-none"
        />
      ) : (
        <input
          type="text"
          value={value ?? ""}
          placeholder={field.placeholder}
          onChange={(e) => onChange(field.key, e.target.value)}
          className="w-full border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 text-sm bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
        />
      )}
    </label>
  );
}

function SectionCard({
  title,
  icon,
  fields,
  values,
  onChange,
}: {
  title: string;
  icon: React.ReactNode;
  fields: SectionField[];
  values: FormState;
  onChange: (key: keyof FormState, value: string) => void;
}) {
  return (
    <Card>
      <CardHeader icon={icon} title={title} />
      <div className="flex flex-col gap-3.5">
        {fields.map((field) => (
          <FormField key={field.key} field={field} value={values[field.key]} onChange={onChange} />
        ))}
      </div>
    </Card>
  );
}

export default function SettingsPage() {
  const [form, setForm] = useState<FormState>(EMPTY);
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState<string | null>(null);
  const [saveSuccess, setSaveSuccess] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);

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
    try {
      const result = await api.uploadResidenceLogo(file);
      setForm((prev) => ({ ...prev, logo_url: result.logo_url }));
      setStatus("Logo téléchargé");
    } catch {
      setStatus("Échec du téléchargement du logo");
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
      <div className="max-w-2xl animate-pulse flex flex-col gap-4">
        <div className="h-7 bg-stone-dark/20 rounded-seal-sm w-24" />
        <div className="h-4 bg-stone-dark/20 rounded-seal-sm w-64" />
        {[...Array(2)].map((_, i) => (
          <div key={i} className="h-36 bg-stone-dark/10 rounded-seal" />
        ))}
      </div>
    );
  }

  return (
    <div className="max-w-2xl animate-reveal space-y-6">
      {/* Header */}
      <div>
        <h1 className="text-2xl lg:text-3xl font-display italic text-ink tracking-tight">
          Paramètres
        </h1>
        <p className="concierge-label mt-1">
          Informations générales de votre résidence et contacts.
        </p>
      </div>

      {/* Logo upload */}
      <Card>
        <div className="flex items-center gap-4">
          {form.logo_url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={form.logo_url} alt="Logo" className="h-16 w-16 rounded-seal-sm object-contain border border-stone/70 bg-linen" />
          ) : (
            <div className="h-16 w-16 rounded-seal-sm border-2 border-dashed border-stone-dark/30 flex items-center justify-center bg-stone">
              <svg aria-hidden="true" className="w-6 h-6 text-ink/30" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 15.75l5.159-5.159a2.25 2.25 0 013.182 0l5.159 5.159m-1.5-1.5l1.409-1.41a2.25 2.25 0 013.182 0l2.909 2.91m-18 3.75h16.5a1.5 1.5 0 001.5-1.5V6a1.5 1.5 0 00-1.5-1.5H3.75A1.5 1.5 0 002.25 6v12a1.5 1.5 0 001.5 1.5zm10.5-11.25h.008v.008h-.008V8.25zm.375 0a.375.375 0 11-.75 0 .375.375 0 01.75 0z" />
              </svg>
            </div>
          )}
          <div>
            <Button
              variant="secondary"
              size="md"
              onClick={() => fileRef.current?.click()}
              loading={uploading}
            >
              {uploading ? "Téléchargement..." : "Changer le logo"}
            </Button>
            <p className="text-xs text-ink/40 mt-1">PNG ou JPG, max 5 Mo</p>
            <input ref={fileRef} type="file" accept="image/*" onChange={handleLogoUpload} className="hidden" />
          </div>
        </div>
      </Card>

      <form onSubmit={handleSave} className="flex flex-col gap-4">
        {SECTIONS.map((section) => (
          <SectionCard
            key={section.title}
            title={section.title}
            icon={section.icon}
            fields={section.fields}
            values={form}
            onChange={update}
          />
        ))}

        {/* Save bar */}
        <div className="sticky bottom-4 mt-2 rounded-seal bg-linen/80 backdrop-blur-xl border border-stone/70 shadow-elevated p-4 flex items-center justify-between">
          <div>
            {status && (
              <span className={`text-sm font-medium ${saveSuccess ? "text-verde" : "text-ink/50"}`}>
                {saveSuccess ? (
                  <span className="flex items-center gap-1.5">
                    <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                    </svg>
                    {status}
                  </span>
                ) : (
                  status
                )}
              </span>
            )}
          </div>
          <Button type="submit">Enregistrer</Button>
        </div>
      </form>
    </div>
  );
}
