"use client";

import Link from "next/link";
import { useI18n } from "@/lib/i18n/I18nProvider";

export default function TermsPage() {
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
      <h1 className="text-2xl lg:text-3xl font-display italic text-ink tracking-tight mb-1">Terms of Service</h1>
      <p className="concierge-label mb-8">Last updated: July 2026</p>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">1. Service</h2>
        <p className="mb-2">
          CheckMeIn provides a digital check-in platform for residences and their guests. Guests scan a QR code placed
          in their room to complete registration, upload identity documents, and sign digitally — entirely
          from their phone.
        </p>
        <p>
          This service is provided to residences under a separate agreement between CheckMeIn and the residence operator.
          These Terms govern your use of the guest-facing check-in flow only.
        </p>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">2. Guest Use</h2>
        <p className="mb-2">By using the check-in flow you confirm that:</p>
        <ul className="list-disc pl-6 space-y-1">
          <li>The identity document you upload is your own and is valid</li>
          <li>The information you provide is accurate and truthful</li>
          <li>You are at least 18 years of age, or have the consent of a parent or guardian</li>
        </ul>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">3. Data &amp; Privacy</h2>
        <p className="mb-2">
          We collect and process your personal data (name, document details, signature, contact information)
          solely for the purpose of residence check-in and registration. See our{" "}
          <Link href="/privacy" className="text-brass underline hover:text-brass-dark transition-colors">Privacy Policy</Link> for details on how
          your data is stored, retained, and deleted.
        </p>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">4. Limitation of Liability</h2>
        <p className="mb-2">
          CheckMeIn provides the platform &ldquo;as is&rdquo; and is not liable for disputes between you and the residence
          regarding your stay, booking, or charges. The residence operator is solely responsible for verifying
          your identity at check-in and complying with local regulations.
        </p>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">5. Contact</h2>
        <p>
          For questions about these Terms, contact the residence directly or reach CheckMeIn at
          support@checkmein.app.
        </p>
      </section>
    </article>
  );
}

function French() {
  return (
    <article>
      <h1 className="text-2xl lg:text-3xl font-display italic text-ink tracking-tight mb-1">Conditions d&rsquo;utilisation</h1>
      <p className="concierge-label mb-8">Dernière mise à jour : juillet 2026</p>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">1. Service</h2>
        <p className="mb-2">
          CheckMeIn fournit une plateforme d&rsquo;enregistrement numérique pour les résidences et leurs clients.
          Les clients scannent un code QR placé dans leur appartement pour remplir leur enregistrement, télécharger
          leur pièce d&rsquo;identité et signer numériquement — le tout depuis leur téléphone.
        </p>
        <p>
          Ce service est fourni aux résidences dans le cadre d&rsquo;un accord séparé entre CheckMeIn et
          l&rsquo;exploitant de la résidence. Les présentes conditions régissent uniquement votre utilisation
          du parcours d&rsquo;enregistrement client.
        </p>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">2. Utilisation par les clients</h2>
        <p className="mb-2">En utilisant le parcours d&rsquo;enregistrement, vous confirmez que :</p>
        <ul className="list-disc pl-6 space-y-1">
          <li>La pièce d&rsquo;identité que vous téléchargez est la vôtre et est valide</li>
          <li>Les informations fournies sont exactes et véridiques</li>
          <li>Vous avez au moins 18 ans, ou avez le consentement d&rsquo;un parent ou tuteur</li>
        </ul>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">3. Données et confidentialité</h2>
        <p className="mb-2">
          Nous collectons et traitons vos données personnelles (nom, détails du document d&rsquo;identité,
          signature, coordonnées) uniquement dans le but de l&rsquo;enregistrement à la résidence. Consultez
          notre{" "}
          <Link href="/privacy" className="text-brass underline hover:text-brass-dark transition-colors">Politique de confidentialité</Link> pour
          plus de détails sur la conservation et la suppression de vos données.
        </p>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">4. Limitation de responsabilité</h2>
        <p className="mb-2">
          CheckMeIn fournit la plateforme &ldquo;telle quelle&rdquo; et n&rsquo;est pas responsable des litiges
          entre vous et la résidence concernant votre séjour, réservation ou facturation. L&rsquo;exploitant
          de la résidence est seul responsable de la vérification de votre identité lors de l&rsquo;enregistrement
          et du respect de la réglementation locale.
        </p>
      </section>

      <section className="mb-6">
        <h2 className="font-semibold text-[15px] text-ink mb-2">5. Contact</h2>
        <p>
          Pour toute question concernant ces conditions, contactez la résidence directement ou écrivez à
          CheckMeIn à support@checkmein.app
        </p>
      </section>
    </article>
  );
}
