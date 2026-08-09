# OCR : Azure AI Document Intelligence (remplace DocTR/torch en prod)

Le scan de la CNIE ne s'appuie plus sur un modèle hébergé dans le conteneur
Railway (torch + ~123 Mo de poids → cold start, OOM sur 2 Go, re-téléchargement
à chaque restart). L'extraction « image → texte » est déléguée à
**Azure AI Document Intelligence, modèle `prebuilt-read`** (~1,50 $/1000 pages —
à ~24 appartements, < 0,50 $/mois ; couvert par le crédit étudiant Azure).

**Ce qui ne change pas** : tout le parsing reste local (MRZ TD1/TD3 ICAO 9303,
réparation à un caractère près des checksums, heuristiques nom/prénom, particules
marocaines, score de confiance). Seul le moteur de lecture du texte change —
`ocr_service._run_ocr()` choisit selon `OCR_BACKEND`.

## Pourquoi `prebuilt-read` et pas `prebuilt-idDocument`

`prebuilt-idDocument` (champs structurés) couvre un jeu limité de documents (US +
passeports courants) ; la CNIE marocaine n'y est pas garantie. Le pipeline local
(MRZ TD1 + réparation + particules) est déjà taillé pour la CNIE et très fiable :
on lui donne juste le texte brut, comme avant avec DocTR. Résultat identique, zéro
risque de dépendre de la couverture d'Azure.

## Choix du moteur (`OCR_BACKEND`)

| Valeur | Comportement |
|---|---|
| `auto` (défaut) | Azure si `AZURE_OCR_ENDPOINT` + `AZURE_OCR_KEY` configurés, sinon DocTR in-process (dev/tests) |
| `azure` | Azure forcé (prod Railway) |
| `doctr` | DocTR in-process forcé (contournement ponctuel) |

## Créer la ressource Azure (une fois)

1. Sur le portail Azure (compte étudiant), créer une ressource
   **Azure AI Document Intelligence** dans une région **UE**
   (`francecentral` ou `westeurope`) — les images de CNIE y sont traitées
   sans rétention durable.
2. Récupérer l'**Endpoint** (ex. `https://checkmein-ocr.cognitiveservices.azure.com/`)
   et une **clé** (Keys and Endpoint).
3. Ajouter dans Railway (backend) :

```
OCR_BACKEND=azure
AZURE_OCR_ENDPOINT=https://checkmein-ocr.cognitiveservices.azure.com/
AZURE_OCR_KEY=...
```

Le SDK `azure-ai-documentintelligence==1.0.0` est dans `requirements.txt`.

## Comportement en cas d'échec

- Azure injoignable / erreur de service → `ocr_ok=false`, code
  `ocr_backend_unavailable` → le frontend affiche « le service d'analyse (OCR)
  est temporairement indisponible » (clé i18n `ocr_error_backend_unavailable`,
  en fr/en/es/de/ar). La photo est déjà stockée ; le guest peut réessayer ou
  saisir manuellement.
- **Pas de repli automatique sur DocTR** quand `OCR_BACKEND=azure` : ça
  rechargerait torch dans Railway (le problème qu'on élimine) et dépasserait
  le budget de 120 s du frontend.

## Dev / tests

Sans ressource Azure configurée, `OCR_BACKEND=auto` retombe sur DocTR : les tests
existants (`tests/test_confidence.py`) et le dev local tournent inchangés.
Les tests du chemin Azure mockent le client Document Intelligence
(`tests/test_ocr_azure.py`).
