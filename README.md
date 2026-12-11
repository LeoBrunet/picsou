# Picsou sur mon Mac

Serveur [Picsou](https://github.com/Cloeille/picsou-finance) 1.3.10 et app Mac pour l'ouvrir. Usage personnel.

Picsou tourne dans Docker sur le Mac, à l'adresse `http://localhost:8080`. Rien n'est visible sur Internet ni sur le Wi-Fi.

## Installer

1. `scripts/picsou setup` : le navigateur s'ouvre, créer le compte admin **tout de suite**, puis activer la 2FA.
2. `scripts/picsou app` : construit l'app Mac dans `~/Applications` (Xcode requis).
3. `scripts/picsou doctor` : vérifie la sécurité.

Dans Docker Desktop, cocher « Start Docker Desktop when you sign in ».

## Au quotidien

| Commande | Effet |
|---|---|
| `scripts/picsou start` / `stop` | Démarrer, arrêter |
| `scripts/picsou status` / `logs` | État, journal |
| `scripts/picsou url` | Adresse de Picsou |
| `scripts/picsou backup` | Sauvegarde chiffrée dans `~/Picsou-Sauvegardes` |
| `scripts/picsou restore <fichier>` | Restaurer (remplace les données) |
| `scripts/picsou update 1.3.11` | Sauvegarder, puis mettre à jour |
| `scripts/picsou build` | Construire Picsou sur ce Mac, depuis le code relu |
| `scripts/picsou compare` | Comparer les images publiées à celles construites ici |
| `scripts/picsou enable tr` | Activer une banque « lourde » |
| `scripts/picsou test start` | Serveur jetable pour l'app mobile |
| `scripts/picsou sumeria` | Synchroniser Sumeria (`--essai` : sans rien écrire) |

BoursoBank, CIC, Crédit Mutuel ES, DEGIRO, Natixis et Sofidy fonctionnent sans `enable`.

## À savoir

- **Mac en veille = iPhone sans données.** L'app Mac peut empêcher la veille automatique, mais pas celle du capot fermé.
- **Enable Banking** refuse une adresse de retour en HTTP. Déclarer `https://localhost/sync/callback` (dans Picsou et chez Enable Banking), puis connecter la banque **depuis l'app Mac**, qui ramène ce retour vers Picsou.
- **Sumeria** n'a ni connecteur Picsou ni Enable Banking. `connectors/sumeria/` (d'après le projet MIT [CashCrawler](https://github.com/fabrahaingo/CashCrawler)) se connecte comme app.sumeria.eu, avec le numéro et le code reçu dans l'app, puis écrit dans Picsou par sa clé d'accès (`/mcp/hooks/transactions` et MCP), sans modifier Picsou. Un code par synchronisation : pas de mise à jour en arrière-plan. Le solde est recalé sur celui de Sumeria à chaque fois. Correspondance des comptes : `server/state/sumeria.json`.
- `server/.env` n'est pas publié sur GitHub. Garder le dépôt privé.
- Si le dossier du projet est déplacé, relancer `scripts/picsou app`.
- App Mac de ce dépôt ≠ app officielle : l'officielle a sa propre base et n'est pas joignable depuis l'iPhone.

## Plus tard : l'iPhone (facultatif)

Installer [Tailscale](https://tailscale.com/download) sur le Mac et l'iPhone, activer MagicDNS et HTTPS dans la [console](https://login.tailscale.com/admin/dns), puis `scripts/picsou iphone` et suivre les consignes affichées. Ne jamais activer **Funnel**, qui exposerait Picsou sur Internet. Sur iPhone, un seul VPN à la fois : pas de ProtonVPN en même temps.

## Développement

`bash tests/test_picsou.sh` teste le script avec de faux Docker et Tailscale.
L'app iPhone vit dans un autre dépôt : voir [docs/PLAN_PICSOU_MOBILE.md](docs/PLAN_PICSOU_MOBILE.md).
