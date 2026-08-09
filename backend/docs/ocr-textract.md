# OCR : AWS Textract (remplace DocTR/torch en prod)

Le scan de la CNIE ne s'appuie plus sur un modèle hébergé dans le conteneur
Railway (torch + ~123 Mo de poids → cold start, OOM sur 2 Go, re-téléchargement
à chaque restart). L'extraction « image → texte » est déléguée à
**AWS Textract `DetectDocumentText`** (~0,0015 $/page — à ~24 appartements,
c'est < 0,50 $/mois).

**Ce qui ne change pas** : tout le parsing reste local (MRZ TD1/TD3 ICAO 9303,
réparation à un caractère près des checksums, heuristiques nom/prénom, particules
marocaines, score de confiance). Seul le moteur de lecture du texte change —
`ocr_service._run_ocr()` choisit selon `OCR_BACKEND`.

## Choix du moteur (`OCR_BACKEND`)

| Valeur | Comportement |
|---|---|
| `auto` (défaut) | Textract si `AWS_ACCESS_KEY_ID` est présent dans l'env, sinon DocTR in-process (dev/tests sans creds) |
| `textract` | Textract forcé (prod Railway) |
| `doctr` | DocTR in-process forcé (contournement ponctuel) |

## Prérequis AWS (une fois)

1. Créer un utilisateur IAM avec la politique gérée `AmazonTextractFullAccess`
   (ou une politique restreinte : `textract:DetectDocumentText`).
2. Créer des credentials (Access Key) **dans la même région** que
   `AWS_REGION` (défaut `eu-west-1`).
3. Ajouter les variables d'env dans Railway (backend) :

```
OCR_BACKEND=textract
AWS_REGION=eu-west-1
AWS_ACCESS_KEY_ID=AKIA...
AWS_SECRET_ACCESS_KEY=...
```

`boto3` est déjà dans `requirements.txt` ; `AWS_ACCESS_KEY_ID` /
`AWS_SECRET_ACCESS_KEY` sont les variables standard boto3, lues automatiquement.

## Comportement en cas d'échec

- Textract injoignable / erreur AWS → `ocr_ok=false`, code
  `ocr_backend_unavailable` → le frontend affiche « le service d'analyse (OCR)
  est temporairement indisponible » (clé i18n `ocr_error_backend_unavailable`,
  en fr/en/es/de/ar). La photo est déjà stockée ; le guest peut réessayer ou
  saisir manuellement.
- **Pas de repli automatique sur DocTR** quand `OCR_BACKEND=textract` : ça
  rechargerait torch dans Railway (le problème qu'on élimine) et dépasserait
  le budget de 120 s du frontend.

## Dev / tests

Sans creds AWS dans l'env, `OCR_BACKEND=auto` retombe sur DocTR : les tests
existants (`tests/test_confidence.py`) et le dev local tournent inchangés.
Les tests du chemin Textract mockent `boto3.client` (`tests/test_ocr_textract.py`).
