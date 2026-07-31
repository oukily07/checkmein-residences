# Réponses du client — questions ouvertes du pivot Salamanca

Ce document répond aux 8 questions posées par l'agent (capture d'écran) et
précise, pour chacune, ce que ça change concrètement par rapport à
`pivot_salamanca.md`. **Plusieurs réponses corrigent des hypothèses prises
dans ce premier document — elles priment dessus.**

---

## 1. Une pièce d'identité par réservation (pas par adulte)

**Réponse du client : une pièce d'identité par réservation.**

Ça confirme que le système actuel (`attach_identity_document`, un seul
document par `CheckIn`) convient tel quel. **Aucun changement de schéma
nécessaire ici.** Ça répond et clôt le point §8.1 du document précédent
(le "trou légal" suspecté n'en est pas un — le client valide qu'une seule
pièce par réservation suffit, même si `number_of_guests` > 1).

---

## 2. Signature du règlement intérieur : nécessaire

**Réponse du client : oui, nécessaire.**

L'étape de signature (`sign_and_complete`, `SignatureCanvas`) doit rester
dans le parcours client, inchangée. Ça clôt le point §8.2. Rien à modifier
dans le code existant sur ce point.

---

## 3. Horaires fixes (pas de planning check-in/check-out par réservation)

**Réponse du client : horaire fixe.**

Pas de `checkin_date`/`checkout_date` par réservation — les horaires de
check-in/check-out sont fixes par appartement (déjà prévu en §1 du document
précédent : `checkin_time`, `checkout_time` sur `Room`), pas une date de
séjour variable par client.

**Conséquence importante sur §2 et §4 du document précédent :**
- **Retirer** `checkin_date`, `checkout_date`, `booking_reference` de la liste
  des champs à ajouter à `CheckIn` (§2) — ils ne sont plus nécessaires
  puisqu'il n'y a pas de suivi de dates de séjour.
- **Revoir la recommandation d'expiration de lien (§4)** en conséquence :
  puisqu'on n'a plus de `checkout_date` pour calculer "valide jusqu'au départ
  + marge", il faut une **durée fixe configurable** à la place — par exemple
  un champ `RESERVATION_LINK_VALIDITY_DAYS` (variable d'environnement ou
  paramètre par appartement, ex. 7 jours par défaut), suffisamment long pour
  couvrir un séjour type en location courte durée, décompté depuis la date
  de création de la réservation (`CheckIn.created_at`), pas depuis une date
  de check-out qui n'existe plus dans ce modèle.
- Le garde-fou "duplicate check-in" (§4, deuxième point) reste pertinent :
  toujours comparer par fenêtre de temps glissante (basée sur cette durée
  fixe) plutôt que par simple statut "non complété", pour ne pas bloquer une
  nouvelle réservation sur le même appartement.

---

## 4. Salamanca 1 vs Salamanca 2 : vraie interface de filtrage, pas juste un label

**Réponse du client :** une interface qui ressemble aux deux résidences,
mais avec la possibilité de sélectionner Salamanca 1 pour ne voir que ses
appartements, et pareil pour Salamanca 2.

**Ça corrige le document précédent (§5 et §7)**, qui proposait un simple
champ texte affiché en groupe visuel. Le client veut un vrai filtre
fonctionnel, pas juste un regroupement passif à l'affichage. Concrètement :

- Garder le champ simple sur `Room` (`building: str`, valeurs "Salamanca 1" /
  "Salamanca 2") — **pas besoin d'une table `Residence` séparée**, la
  demande porte sur l'expérience de filtrage, pas sur la modélisation.
- Sur l'écran "Nouvelle réservation" ET sur l'écran "Appartements" (§7 du
  document précédent), ajouter un **sélecteur de résidence en premier**
  (deux boutons/onglets "Salamanca 1" / "Salamanca 2" ou un dropdown), qui
  filtre la liste d'appartements affichée ensuite — l'hôte ne doit jamais
  parcourir les 24 appartements mélangés, seulement les 9 ou les 15 de la
  résidence choisie.
- L'endpoint `GET /rooms` (existant) doit accepter un paramètre de filtre,
  ex. `?building=Salamanca%201`, pour que ce filtrage ne soit pas fait
  uniquement côté client sur la liste complète.

---

## 5. Code d'accès visible seulement après le scan de la pièce d'identité

**Réponse du client : après le scan.**

**Ça corrige une lecture initiale du brief** (qui semblait indiquer que
toutes les infos, y compris le code d'accès, étaient visibles dès
l'ouverture du lien). Le client confirme maintenant que le **code d'accès
spécifiquement** doit être **masqué/verrouillé** tant que la pièce
d'identité n'a pas été scannée (et probablement jusqu'à la signature du
règlement, à confirmer si besoin — mais le scan ID est le minimum
explicitement demandé).

**Implication concrète pour la page client (`/r/{checkin_id}`) :**
- Affichés **immédiatement** à l'ouverture du lien : adresse, localisation
  Google Maps, parking, wifi, horaires check-in/check-out, règlement
  intérieur, contacts utiles, guide de la résidence, formulaire de scan ID.
- **Masqué initialement, révélé seulement après `confirm_identity` réussi**
  (et signature si le client confirme que ça doit aussi être conditionné à
  ça) : le champ `access_code`. Avant ça, afficher un état visuel clair du
  type "code d'accès disponible après vérification de votre pièce
  d'identité" plutôt qu'un champ vide ou une erreur.
- Ça a aussi une logique de sécurité réelle, pas juste UX : ne pas donner
  physiquement accès au logement avant d'avoir confirmé l'identité du
  voyageur, cohérent avec l'objectif légal du scan ID.
- Ça répond aussi complètement au point §8.3 du document précédent (la page
  après complétion) : au retour sur un lien déjà complété, le code d'accès
  reste affiché (puisqu'il a déjà été débloqué), pas besoin de re-scanner.

---

## 6. Langues : garder le système i18n actuel

**Réponse du client :** garder le même système i18n, langue dynamique, avec
possibilité de sélection manuelle si le client le souhaite.

Aucun changement à faire ici — le système actuel (5 langues, détection
automatique + sélecteur manuel `LanguageSelector.tsx`) correspond déjà
exactement à cette demande. Ça clôt une question qui n'était pas dans le
premier document mais qui était implicite. **Rien à construire.**

---

## 7. Envoi par email (Resend), pas par WhatsApp — changement de canal

**Réponse du client :** envoyer un email via Resend. Le client (hôte) va
désormais saisir le **nom** et l'**email** du voyageur en plus du téléphone.

**Ceci est le changement le plus important de cette liste — il corrige
directement deux points du document précédent :**

### a) Le canal d'envoi change : Resend (email), pas Infobip WhatsApp
Le document précédent (§0, §5, §8.5) proposait `messaging_service.
send_template_to_guest` (Infobip WhatsApp) comme canal principal, avec du
SMS en fallback en cas d'échec. **Le client tranche différemment : le canal
principal devient l'email, via Resend.** Ça simplifie en fait le problème du
§8.5 ("que faire si WhatsApp échoue") — il n'y a plus besoin de fallback
complexe, Resend est directement le canal choisi.

**Nouveau service à créer**, analogue à `messaging_service.py` :
```python
# app/services/email_service.py
import resend

def send_checkin_link(guest_email: str, guest_name: str, checkin_url: str, room: Room) -> bool:
    """Envoie le lien sécurisé de check-in par email via Resend."""
    ...
```
Nouvelle config (`app/core/config.py`) :
```python
RESEND_API_KEY: str | None = None
RESEND_FROM_EMAIL: str | None = None  # ex. "checkin@salamanca-residences.com"
```
Le paquet `resend` (client Python officiel) est à ajouter à
`requirements.txt`.

### b) `guest_email` devient obligatoire — corrige §3 du document précédent
**Le document précédent recommandait de rendre l'email optionnel** (en se
basant sur la formulation initiale du brief, "et éventuellement son adresse
e-mail"). **Cette réponse du client l'annule explicitement** : puisque
l'email est maintenant le canal d'envoi du lien, il devient **obligatoire**,
pas optionnel. Revenir sur ce point :
```python
class HostCreateReservationInput(BaseModel):
    room_id: UUID
    access_code: str
    guest_name: str          # nouveau champ, obligatoire
    guest_phone: str
    guest_email: EmailStr    # redevient obligatoire (annule §3 du doc précédent)
```

### c) `Guest` a besoin d'un champ nom
`app/models/guest.py` doit gagner un champ `full_name` (ou `first_name` +
`last_name`, à choisir selon convention existante) rempli par l'hôte à la
création — actuellement le modèle ne capture le nom du guest qu'après l'OCR
de la pièce d'identité, ce qui est trop tard pour personnaliser l'email
("Bonjour {guest_name}, voici votre lien...").

---

## 8. Équipe d'un seul hôte — simplifie la gestion des rôles

**Réponse du client : non nécessaire, un seul hôte.**

Ça clôt le point §8.6 du document précédent. **Recommandation concrète pour
l'agent :** ne pas investir de temps à construire/tester le flow d'invitation
d'équipe multi-rôles (`staff_service`, invites, `super_admin` vs
`hotel_admin` vs `reception_staff`) pour ce client — le code peut rester tel
quel en base (il ne gêne pas), mais un seul compte `hotel_admin` suffit
largement. Pas de page "Staff" à peaufiner dans le dashboard pour ce
lancement.

---

## Résumé des corrections à apporter à `pivot_salamanca.md`

| Section du doc précédent | Correction |
|---|---|
| §2 (champs `CheckIn`) | Retirer `checkin_date`/`checkout_date`/`booking_reference` — horaires fixes, pas de dates de séjour |
| §3 (email optionnel) | **Annulé** — l'email redevient obligatoire (canal d'envoi Resend) |
| §4 (expiration de lien) | Remplacer "jusqu'à checkout_date" par une durée fixe configurable depuis `created_at` |
| §5/§7 (Salamanca 1/2 = simple label) | Remplacé par un vrai filtre fonctionnel (sélecteur de résidence + paramètre de filtre sur `GET /rooms`) |
| §0 (canal d'envoi = WhatsApp/Infobip) | Remplacé par email via Resend ; ajouter `guest_name` obligatoire |
| §8.1, §8.2, §8.6 | Clos par les réponses ci-dessus, rien à construire de plus |
| §8.3 | Résolu naturellement par la réponse à la Q5 (code visible dès que débloqué, reste débloqué au retour) |
| §8.5 | Résolu — plus de fallback WhatsApp à gérer, Resend est le canal direct |
| §8.4 (rappels), §8.7 (import en masse), §8.8 (contacts utiles) | **Toujours sans réponse** — à reposer au client si l'agent veut les traiter avant le lancement |
