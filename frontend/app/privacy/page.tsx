"use client";

import Link from "next/link";
import { useI18n } from "@/lib/i18n/I18nProvider";

export default function PrivacyPage() {
  const { locale } = useI18n();
  const isFr = locale === "fr";

  return (
    <main className="min-h-screen px-6 py-10 max-w-3xl mx-auto text-sm leading-relaxed text-ink/80">
      <Link href="/" className="text-brass font-medium text-sm mb-6 inline-block hover:text-brass-dark transition-colors">
        &larr; {isFr ? "Retour" : "Back"}
      </Link>

      {isFr ? <French /> : <English />}
    </main>
  );
}

function English() {
  return (
    <article>
      <h1 className="text-2xl lg:text-3xl font-display italic text-ink tracking-tight mb-1">Privacy Policy</h1>
      <p className="concierge-label mb-8">Last updated: July 2026</p>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">1. What We Collect</h2>
        <p className="mb-2">
          When you use the digital check-in flow, we collect the following data:
        </p>
        <ul className="list-disc pl-6 space-y-1">
          <li><strong>Contact information:</strong> email address and phone number</li>
          <li><strong>Identity document data:</strong> document image, document number, expiration date, nationality, date of birth, gender, and name from your passport or national ID</li>
          <li><strong>Signature:</strong> a digital image of your handwritten signature</li>
          <li><strong>Stay information:</strong> room number, number of guests, arrival time</li>
        </ul>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">2. How We Use Your Data</h2>
        <p className="mb-2">Your data is used exclusively for:</p>
        <ul className="list-disc pl-6 space-y-1">
          <li>Completing the residence check-in and registration process</li>
          <li>Complying with legal registration requirements in the residence&rsquo;s jurisdiction (e.g. lodging forms in Morocco)</li>
          <li>Communicating with you about your stay via the contact information you provided</li>
        </ul>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">3. Data Retention &amp; Deletion</h2>
        <ul className="list-disc pl-6 space-y-1">
          <li><strong>Identity documents and signatures</strong> are stored in encrypted, private storage buckets on Supabase (AWS eu-west-3).</li>
          <li>We retain your data for the duration required by local lodging laws (typically 1 year after your stay).</li>
          <li>After the retention period, your identity document images and signature are permanently deleted. Anonymized check-in records (without personal data) may be kept for analytics.</li>
          <li>You may request early deletion by contacting the residence or writing to privacy@checkmein.app.</li>
        </ul>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">4. Data Sharing</h2>
        <ul className="list-disc pl-6 space-y-1">
          <li>Your data is shared with the residence operator for their internal registration and record-keeping.</li>
          <li>We do <strong>not</strong> sell your personal data to third parties.</li>
          <li>We may share data if required by law or to protect our legal rights.</li>
        </ul>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">5. Security</h2>
        <p className="mb-2">
          We use Supabase Storage with server-side encryption. Identity documents and signatures are stored in
          private buckets accessible only through short-lived signed URLs (1-hour expiry). The backend API
          authenticates every request using JWT Bearer tokens, and rate limiting protects public endpoints from
          abuse.
        </p>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">6. Your Rights</h2>
        <p className="mb-2">Depending on your jurisdiction (GDPR in Europe, Law 09-08 in Morocco), you may have:</p>
        <ul className="list-disc pl-6 space-y-1">
          <li>The right to access your personal data</li>
          <li>The right to rectification of inaccurate data</li>
          <li>The right to erasure (&ldquo;right to be forgotten&rdquo;)</li>
          <li>The right to data portability</li>
        </ul>
        <p className="mt-2">To exercise these rights, contact the residence or email privacy@checkmein.app.</p>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">7. Contact</h2>
        <p>
          CheckMeIn &mdash; contact@checkmein.app<br />
          Data controller: the residence operator you are checking into
        </p>
      </section>
    </article>
  );
}

function French() {
  return (
    <article>
      <h1 className="text-2xl lg:text-3xl font-display italic text-ink tracking-tight mb-1">Politique de confidentialité</h1>
      <p className="concierge-label mb-8">Dernière mise à jour : juillet 2026</p>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">1. Données collectées</h2>
        <p className="mb-2">Lorsque vous utilisez l&rsquo;enregistrement numérique, nous collectons :</p>
        <ul className="list-disc pl-6 space-y-1">
          <li><strong>Coordonnées :</strong> adresse email et numéro de téléphone</li>
          <li><strong>Pièce d&rsquo;identité :</strong> image du document, numéro, date d&rsquo;expiration, nationalité, date de naissance, genre et nom</li>
          <li><strong>Signature :</strong> une image numérique de votre signature manuscrite</li>
          <li><strong>Séjour :</strong> numéro de chambre, nombre de clients, heure d&rsquo;arrivée</li>
        </ul>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">2. Utilisation de vos données</h2>
        <p className="mb-2">Vos données sont utilisées exclusivement pour :</p>
        <ul className="list-disc pl-6 space-y-1">
          <li>L&rsquo;enregistrement à l&rsquo;hôtel</li>
          <li>Le respect des obligations légales (fiches de police au Maroc)</li>
          <li>La communication concernant votre séjour</li>
        </ul>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">3. Conservation et suppression</h2>
        <ul className="list-disc pl-6 space-y-1">
          <li>Les documents d&rsquo;identité et signatures sont stockés dans des buckets privés cryptés sur Supabase (AWS eu-west-3).</li>
          <li>Nous conservons vos données pendant la durée requise par la loi (généralement 1 an après votre séjour).</li>
          <li>Après cette période, les images sont définitivement supprimées.</li>
          <li>Vous pouvez demander une suppression anticipée à privacy@checkmein.app.</li>
        </ul>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">4. Partage des données</h2>
        <ul className="list-disc pl-6 space-y-1">
          <li>Vos données sont partagées avec l&rsquo;hôtel pour son enregistrement interne.</li>
          <li>Nous ne vendons <strong>pas</strong> vos données personnelles.</li>
          <li>Nous pouvons partager des données si la loi l&rsquo;exige.</li>
        </ul>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">5. Sécurité</h2>
        <p className="mb-2">
          Nous utilisons Supabase Storage avec cryptage côté serveur. Les documents d&rsquo;identité et signatures
          sont stockés dans des buckets privés accessibles uniquement via des URLs signées à durée limitée (1 heure).
          L&rsquo;API backend authentifie chaque requête avec des jetons JWT Bearer.
        </p>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">6. Vos droits</h2>
        <p className="mb-2">Selon votre juridiction (RGPD en Europe, Loi 09-08 au Maroc), vous disposez de :</p>
        <ul className="list-disc pl-6 space-y-1">
          <li>Droit d&rsquo;accès à vos données</li>
          <li>Droit de rectification</li>
          <li>Droit à l&rsquo;effacement (&ldquo;droit à l&rsquo;oubli&rdquo;)</li>
          <li>Droit à la portabilité</li>
        </ul>
        <p className="mt-2">Pour exercer ces droits, contactez privacy@checkmein.app.</p>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">7. Contact</h2>
        <p>
          CheckMeIn &mdash; contact@checkmein.app<br />
          Responsable du traitement : l&rsquo;hôtel chez qui vous vous enregistrez
        </p>
      </section>
    </article>
  );
}
