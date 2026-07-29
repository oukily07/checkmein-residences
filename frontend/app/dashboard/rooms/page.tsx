"use client";

import { useEffect, useState, useCallback } from "react";
import Link from "next/link";
import { api, Apartment, ApartmentCreate, ApartmentUpdate, RoomOccupant } from "@/lib/api";
import { Card, CardHeader, Badge, ListSkeleton, ErrorBlock, Button } from "@/components/ui";

function formatTime(dateStr: string | null | undefined): string {
  if (!dateStr) return "";
  return new Date(dateStr).toLocaleTimeString("fr-FR", {
    hour: "2-digit",
    minute: "2-digit",
  });
}

// ── Empty form helper ──
const EMPTY_FORM: ApartmentCreate = {
  room_number: "",
  floor: "",
  address: "",
  google_maps_url: "",
  parking_info: "",
  wifi_name: "",
  wifi_password: "",
  house_rules: "",
  arrival_instructions: "",
  residence_guide: "",
  checkin_time: "",
  checkout_time: "",
  building_name: "",
  requires_identity_scan: true,
  requires_signature: false,
  access_code_reveal_mode: "immediate",
};

type Mode = "list" | "create" | "edit";

export default function ApartmentsPage() {
  const [apartments, setApartments] = useState<Apartment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>("list");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Formulaire partagé création / édition
  const [form, setForm] = useState<ApartmentCreate>({ ...EMPTY_FORM });

  // ── Search state ──
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<RoomOccupant[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [searched, setSearched] = useState(false);

  function load() {
    setLoading(true);
    api
      .listApartments()
      .then(setApartments)
      .catch(() => setError("Impossible de charger les appartements"))
      .finally(() => setLoading(false));
  }

  useEffect(load, []);

  // ── Debounced search ──
  useEffect(() => {
    if (!searchQuery.trim()) {
      setSearchResults(null);
      setSearched(false);
      return;
    }
    const timer = setTimeout(() => {
      setSearching(true);
      setSearched(true);
      api
        .searchRooms(searchQuery.trim())
        .then(setSearchResults)
        .catch(() => setSearchResults([]))
        .finally(() => setSearching(false));
    }, 300);
    return () => clearTimeout(timer);
  }, [searchQuery]);

  function resetForm() {
    setForm({ ...EMPTY_FORM });
  }

  function openCreate() {
    resetForm();
    setEditingId(null);
    setMode("create");
  }

  function openEdit(apt: Apartment) {
    setForm({
      room_number: apt.room_number,
      floor: apt.floor ?? "",
      address: apt.address ?? "",
      google_maps_url: apt.google_maps_url ?? "",
      parking_info: apt.parking_info ?? "",
      wifi_name: apt.wifi_name ?? "",
      wifi_password: apt.wifi_password ?? "",
      house_rules: apt.house_rules ?? "",
      arrival_instructions: apt.arrival_instructions ?? "",
      residence_guide: apt.residence_guide ?? "",
      checkin_time: apt.checkin_time ?? "",
      checkout_time: apt.checkout_time ?? "",
      building_name: apt.building_name ?? "",
      requires_identity_scan: apt.requires_identity_scan,
      requires_signature: apt.requires_signature,
      access_code_reveal_mode: apt.access_code_reveal_mode,
    });
    setEditingId(apt.id);
    setMode("edit");
  }

  function updateForm(key: keyof ApartmentCreate, value: string | boolean) {
    setForm((prev) => ({ ...prev, [key]: value }));
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!form.room_number.trim()) return;
    setSaving(true);
    setError(null);
    try {
      if (editingId) {
        const payload: ApartmentUpdate = {
          room_number: form.room_number.trim(),
          floor: form.floor?.trim() || undefined,
          address: form.address?.trim() || undefined,
          google_maps_url: form.google_maps_url?.trim() || undefined,
          parking_info: form.parking_info?.trim() || undefined,
          wifi_name: form.wifi_name?.trim() || undefined,
          wifi_password: form.wifi_password?.trim() || undefined,
          house_rules: form.house_rules?.trim() || undefined,
          arrival_instructions: form.arrival_instructions?.trim() || undefined,
          residence_guide: form.residence_guide?.trim() || undefined,
          checkin_time: form.checkin_time?.trim() || undefined,
          checkout_time: form.checkout_time?.trim() || undefined,
          building_name: form.building_name?.trim() || undefined,
          requires_identity_scan: form.requires_identity_scan,
          requires_signature: form.requires_signature,
          access_code_reveal_mode: form.access_code_reveal_mode,
        };
        await api.updateApartment(editingId, payload);
      } else {
        await api.createApartment(form);
      }
      setMode("list");
      resetForm();
      load();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Impossible de sauvegarder"
      );
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(roomId: string) {
    if (!confirm("Supprimer cet appartement ? Cette action est irréversible.")) return;
    setError(null);
    try {
      await api.deleteRoom(roomId);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Impossible de supprimer");
    }
  }

  async function handleRegenerateQr(roomId: string) {
    if (!confirm("Régénérer le QR code ? L'ancien code imprimé cessera de fonctionner.")) return;
    try {
      await api.regenerateQr(roomId);
    } catch {
      setError("Impossible de régénérer le QR code");
    }
  }

  const activeCount = apartments.filter((a) => a.is_active).length;

  // ── Form fields map ──
  interface FormField {
    key: keyof ApartmentCreate;
    label: string;
    type?: "text" | "textarea" | "select" | "url";
    placeholder?: string;
    options?: { value: string; label: string }[];
  }

  const FORM_SECTIONS: { title: string; fields: FormField[] }[] = [
    {
      title: "Identification",
      fields: [
        { key: "room_number", label: "Numéro de l'appartement", placeholder: "ex. 201" },
        { key: "floor", label: "Étage", placeholder: "ex. 2" },
        { key: "building_name", label: "Bâtiment / Résidence", placeholder: "ex. Salamanca 1" },
      ],
    },
    {
      title: "Accès et localisation",
      fields: [
        { key: "address", label: "Adresse", type: "textarea", placeholder: "123 Rue Exemple, Ville" },
        { key: "google_maps_url", label: "Lien Google Maps", type: "url", placeholder: "https://maps.google.com/..." },
        { key: "parking_info", label: "Informations parking", type: "textarea", placeholder: "Place n°3, parking souterrain" },
        { key: "arrival_instructions", label: "Instructions d'arrivée", type: "textarea", placeholder: "Sonner à l'interphone, code porte : 1234" },
      ],
    },
    {
      title: "WiFi",
      fields: [
        { key: "wifi_name", label: "Nom du réseau", placeholder: "ex. WiFi_Appartement" },
        { key: "wifi_password", label: "Mot de passe", placeholder: "••••••••" },
      ],
    },
    {
      title: "Séjour",
      fields: [
        { key: "checkin_time", label: "Heure d'arrivée (check-in)", placeholder: "15:00" },
        { key: "checkout_time", label: "Heure de départ (check-out)", placeholder: "11:00" },
        { key: "house_rules", label: "Règles de la maison", type: "textarea", placeholder: "Pas de fumeurs, animaux acceptés..." },
        { key: "residence_guide", label: "Guide de la résidence", type: "textarea", placeholder: "Informations sur les commerces à proximité, services..." },
      ],
    },
  ];

  // ── Loading ──
  if (loading && !apartments.length) {
    return <ListSkeleton rows={5} />;
  }

  return (
    <div className="max-w-3xl animate-reveal space-y-6">
      {/* Header */}
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl lg:text-3xl font-display italic text-ink tracking-tight">
            Appartements
          </h1>
          <p className="concierge-label mt-1">
            {apartments.length} appartement{apartments.length !== 1 ? "s" : ""}
            {activeCount > 0 &&
              ` · ${activeCount} actif${activeCount !== 1 ? "s" : ""}`}
          </p>
        </div>
        {mode === "list" && (
          <Button onClick={openCreate} size="sm">
            + Ajouter
          </Button>
        )}
      </div>

      {/* ── Search ── */}
      {mode === "list" && (
        <Card>
          <CardHeader
            icon={
              <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M21 21l-5.197-5.197m0 0A7.5 7.5 0 105.196 5.196a7.5 7.5 0 0010.607 10.607z" />
              </svg>
            }
            title="Rechercher un client par appartement"
          />
          <div className="relative">
            <svg
              className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-ink/30 pointer-events-none"
              fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}
            >
              <path strokeLinecap="round" strokeLinejoin="round" d="M21 21l-5.197-5.197m0 0A7.5 7.5 0 105.196 5.196a7.5 7.5 0 0010.607 10.607z" />
            </svg>
            <input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Numéro d'appartement, ex. 203"
              className="w-full border border-stone-dark/40 rounded-seal-sm pl-10 pr-4 py-2.5 text-sm bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
            />
          </div>

          {/* Search results */}
          {searching && (
            <div className="mt-4 flex items-center gap-2 text-sm text-ink/50">
              <svg className="w-4 h-4 animate-spin" fill="none" viewBox="0 0 24 24">
                <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
              </svg>
              Recherche...
            </div>
          )}

          {searched && !searching && searchResults !== null && (
            <div className="mt-4 space-y-3">
              {searchResults.length === 0 ? (
                <p className="text-sm text-ink/40 py-2 text-center">
                  Aucun appartement trouvé pour &quot;{searchQuery}&quot;
                </p>
              ) : (
                searchResults.map((item) => {
                  const isOccupied = !!item.occupant;
                  return (
                    <div key={item.room.id} className="rounded-seal-sm border border-stone/70 overflow-hidden">
                      <div className="flex items-center justify-between px-4 py-2.5 bg-stone/80">
                        <div className="flex items-center gap-2.5">
                          <span className="font-mono font-semibold text-sm text-ink">
                            App. {item.room.room_number}
                          </span>
                          {item.room.floor && (
                            <span className="font-mono text-[11px] text-ink/40 bg-linen rounded-seal-sm px-2 py-0.5">
                              Étage {item.room.floor}
                            </span>
                          )}
                        </div>
                        <span
                          className={`text-[11px] font-mono font-semibold px-2.5 py-1 rounded-seal-full ${
                            isOccupied
                              ? "bg-verde-mist text-verde-dark ring-1 ring-verde/20"
                              : "bg-stone text-ink/30 ring-1 ring-stone-dark/20"
                          }`}
                        >
                          {isOccupied ? "Occupé" : "Libre"}
                        </span>
                      </div>

                      {isOccupied && item.occupant ? (
                        <div className="px-4 py-3 bg-linen space-y-2.5">
                          <div className="flex items-center gap-3">
                            <div className="w-10 h-10 rounded-seal-sm bg-brass/10 flex items-center justify-center font-display text-sm text-brass-dark shrink-0">
                              {item.occupant.first_name?.[0] ?? "?"}
                              {item.occupant.last_name?.[0] ?? ""}
                            </div>
                            <div>
                              <p className="font-medium text-sm text-ink">
                                {[item.occupant.first_name, item.occupant.last_name].filter(Boolean).join(" ") || "Client"}
                              </p>
                              <p className="text-xs text-ink/50 mt-0.5">
                                {item.occupant.phone}
                              </p>
                            </div>
                          </div>
                          <div className="h-px bg-stone/80" />
                          <div className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-xs">
                            {item.occupant.nationality && (
                              <>
                                <span className="text-ink/40">Nationalité</span>
                                <span className="text-ink font-medium">{item.occupant.nationality}</span>
                              </>
                            )}
                            {item.checkin_status && (
                              <>
                                <span className="text-ink/40">Statut</span>
                                <span className="font-medium text-ink">{item.checkin_status}</span>
                              </>
                            )}
                          </div>
                        </div>
                      ) : (
                        <div className="px-4 py-3 bg-linen">
                          <p className="text-xs text-ink/40 text-center">Aucun client pour cet appartement</p>
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          )}
        </Card>
      )}

      {error && <ErrorBlock message={error} />}

      {/* ── Create / Edit Form ── */}
      {(mode === "create" || mode === "edit") && (
        <form onSubmit={handleSave} className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-display italic text-ink tracking-tight">
              {editingId ? "Modifier l'appartement" : "Nouvel appartement"}
            </h2>
            <div className="flex gap-2">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  setMode("list");
                  resetForm();
                }}
              >
                Annuler
              </Button>
              <Button type="submit" loading={saving} size="sm">
                {editingId ? "Enregistrer" : "Créer"}
              </Button>
            </div>
          </div>

          {FORM_SECTIONS.map((section) => (
            <Card key={section.title}>
              <CardHeader title={section.title} />
              <div className="flex flex-col gap-3.5">
                {section.fields.map((field) => (
                  <label key={field.key} className="flex flex-col gap-1.5 text-sm">
                    <span className="font-medium text-ink/70">{field.label}</span>
                    {field.type === "textarea" ? (
                      <textarea
                        value={String(form[field.key] ?? "")}
                        onChange={(e) => updateForm(field.key, e.target.value)}
                        placeholder={field.placeholder}
                        rows={3}
                        className="border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all resize-none"
                      />
                    ) : (
                      <input
                        type={field.type === "url" ? "url" : "text"}
                        value={String(form[field.key] ?? "")}
                        onChange={(e) => updateForm(field.key, e.target.value)}
                        placeholder={field.placeholder}
                        className="border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all w-full"
                      />
                    )}
                  </label>
                ))}
              </div>
            </Card>
          ))}

          {/* Options */}
          <Card>
            <CardHeader title="Options" />
            <div className="flex flex-col gap-4">
              <label className="flex items-center gap-3 text-sm cursor-pointer">
                <input
                  type="checkbox"
                  checked={form.requires_identity_scan}
                  onChange={(e) => updateForm("requires_identity_scan", e.target.checked)}
                  className="w-4 h-4 rounded border-stone-dark/40 text-brass focus:ring-brass"
                />
                <span className="text-ink/70">Nécessite un scan de pièce d&apos;identité</span>
              </label>
              <label className="flex items-center gap-3 text-sm cursor-pointer">
                <input
                  type="checkbox"
                  checked={form.requires_signature}
                  onChange={(e) => updateForm("requires_signature", e.target.checked)}
                  className="w-4 h-4 rounded border-stone-dark/40 text-brass focus:ring-brass"
                />
                <span className="text-ink/70">Nécessite une signature</span>
              </label>
              <label className="flex flex-col gap-1.5 text-sm">
                <span className="font-medium text-ink/70">Mode de révélation du code d'accès</span>
                <select
                  value={form.access_code_reveal_mode}
                  onChange={(e) => updateForm("access_code_reveal_mode", e.target.value)}
                  className="border border-stone-dark/40 rounded-seal-sm px-4 py-2.5 bg-linen focus:border-brass focus:ring-2 focus:ring-brass/15 transition-all"
                >
                  <option value="immediate">Visible immédiatement</option>
                  <option value="after_identity">Après vérification d'identité</option>
                </select>
              </label>
            </div>
          </Card>

          <div className="flex justify-end gap-2">
            <Button
              variant="secondary"
              onClick={() => {
                setMode("list");
                resetForm();
              }}
            >
              Annuler
            </Button>
            <Button type="submit" loading={saving}>
              {editingId ? "Enregistrer" : "Créer l'appartement"}
            </Button>
          </div>
        </form>
      )}

      {/* ── Apartments list ── */}
      {mode === "list" && (
        <div className="space-y-3">
          {apartments.length === 0 ? (
            <div className="bg-linen rounded-seal shadow-card p-10 text-center border border-stone/70">
              <div className="seal-ring w-16 h-16 mx-auto mb-4">
                <svg className="w-8 h-8 text-brass/40" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 21h19.5m-18-18v18m10.5-18v18m6-13.5V21M6.75 6.75h.75m-.75 3h.75m-.75 3h.75m3-6h.75m-.75 3h.75m-.75 3h.75M6.75 21v-3.375c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125V21" />
                </svg>
              </div>
              <p className="text-ink/70 text-sm font-medium">Aucun appartement</p>
              <p className="text-ink/40 text-xs mt-1">
                Créez votre premier appartement pour commencer.
              </p>
              <Button onClick={openCreate} className="mt-4">
                + Ajouter un appartement
              </Button>
            </div>
          ) : (
            apartments.map((apt, idx) => (
              <div
                key={apt.id}
                className="bg-linen rounded-seal shadow-card p-4 card-hover border border-stone/70"
                style={{ animation: `rise 0.3s ease-out ${idx * 40}ms both` }}
              >
                <div className="flex items-start gap-4">
                  {/* Number badge */}
                  <div
                    className={`w-12 h-12 rounded-seal-sm flex items-center justify-center font-mono text-lg font-semibold shrink-0 ${
                      apt.is_active
                        ? "bg-brass/10 text-brass-dark"
                        : "bg-stone text-ink/40"
                    }`}
                  >
                    {apt.room_number}
                  </div>

                  {/* Info */}
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <p className="font-medium text-sm text-ink">
                        Appartement {apt.room_number}
                      </p>
                      {apt.building_name && (
                        <span className="text-xs text-ink/40 bg-stone rounded-seal-sm px-2 py-0.5">
                          {apt.building_name}
                        </span>
                      )}
                      {apt.floor && (
                        <span className="font-mono text-xs text-ink/40 bg-stone rounded-seal-sm px-2 py-0.5">
                          Étage {apt.floor}
                        </span>
                      )}
                      {!apt.is_active && (
                        <Badge variant="error" size="sm">Inactif</Badge>
                      )}
                    </div>

                    {/* Infos fixes */}
                    <div className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-xs text-ink/50">
                      {apt.wifi_name && (
                        <>
                          <span>WiFi</span>
                          <span className="font-mono text-ink">
                            {apt.wifi_name}
                            {apt.wifi_password && ` / ${apt.wifi_password}`}
                          </span>
                        </>
                      )}
                      {apt.address && (
                        <>
                          <span>Adresse</span>
                          <span className="text-ink truncate">{apt.address}</span>
                        </>
                      )}
                      {apt.parking_info && (
                        <>
                          <span>Parking</span>
                          <span className="text-ink truncate">{apt.parking_info}</span>
                        </>
                      )}
                      {apt.checkin_time && (
                        <>
                          <span>Check-in</span>
                          <span className="text-ink">{apt.checkin_time}</span>
                        </>
                      )}
                      {apt.checkout_time && (
                        <>
                          <span>Check-out</span>
                          <span className="text-ink">{apt.checkout_time}</span>
                        </>
                      )}
                    </div>
                  </div>

                  {/* Actions */}
                  <div className="flex items-center gap-2 shrink-0">
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => openEdit(apt)}
                      icon={
                        <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                          <path strokeLinecap="round" strokeLinejoin="round" d="M16.862 4.487l1.687-1.688a1.875 1.875 0 112.652 2.652L10.582 16.07a4.5 4.5 0 01-1.897 1.13L6 18l.8-2.685a4.5 4.5 0 011.13-1.897l8.932-8.931zm0 0L19.5 7.125M18 14v4.75A2.25 2.25 0 0115.75 21H5.25A2.25 2.25 0 013 18.75V8.25A2.25 2.25 0 015.25 6H10" />
                        </svg>
                      }
                    >
                      Configurer
                    </Button>
                    <Button
                      variant="danger"
                      size="sm"
                      onClick={() => handleDelete(apt.id)}
                      icon={
                        <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.2}>
                          <path strokeLinecap="round" strokeLinejoin="round" d="M14.74 9l-.346 9m-4.788 0L9.26 9m9.968-3.21c.342.052.682.107 1.022.166m-1.022-.165L18.16 19.673a2.25 2.25 0 01-2.244 2.077H8.084a2.25 2.25 0 01-2.244-2.077L4.772 5.79m14.456 0a48.108 48.108 0 00-3.478-.397m-12 .562c.34-.059.68-.114 1.022-.165m0 0a48.11 48.11 0 013.478-.397m7.5 0v-.916c0-1.18-.91-2.164-2.09-2.201a51.964 51.964 0 00-3.32 0c-1.18.037-2.09 1.022-2.09 2.201v.916m7.5 0a48.667 48.667 0 00-7.5 0" />
                        </svg>
                      }
                    >
                      Suppr.
                    </Button>
                  </div>
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
