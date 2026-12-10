# Picsou Mobile : plan pour l'agent de développement

> Version 4, 10 décembre 2026 (Tailscale repoussé : simulateur d'abord). Base : `Cloeille/picsou-finance`, tag **1.3.10**.
> L'analyse a été faite sur `main` (`c2ce598`, juste après 1.3.10). Si un fichier cité diffère au tag, **le tag fait foi**.

## 1. Mission

Construire une app **React Native / Expo** qui se connecte au serveur Picsou de Léo, hébergé sur son Mac. Elle doit offrir les mêmes fonctions et la même UI/UX que le projet.

**L'app Mac n'a pas d'interface propre.** C'est une fenêtre Tauri qui affiche le frontend web (`frontend/`). Ce frontend a déjà une version mobile (barre du bas, sous 768 px). La référence visuelle est donc :

- **iPhone** : le web à 390 px de large. Reproduire cet affichage, pas en inventer un autre.
- **Règles de design** : `DESIGN.md`, à lire en entier avant d'écrire un écran.

**Second objectif, de même importance : Léo apprend React Native et Expo en construisant l'app.** Il est développeur mobile et pratique Kotlin/Jetpack Compose et Swift/SwiftUI au quotidien. L'agent est donc autant mentor que développeur : voir **section 11, obligatoire**.

### Dans le périmètre
Toutes les routes du tableau de la section 6, en clair et sombre, dans les 4 langues existantes (fr, en, de, es).

### Hors périmètre
- Ce qui n'a de sens que sur ordinateur : icône de barre des menus, lancement au démarrage, mise à jour de l'app Mac, verrou desktop.
- Toute modification du backend. Si une tâche semble en exiger une, s'arrêter et demander à Léo.
- Nouvelles fonctions et refonte visuelle.

## 2. Décisions

| # | Décision | Raison |
|---|---|---|
| D1 | Serveur Mac en **Docker**, pas l'app Mac | En mode desktop, le backend refuse toute écoute hors loopback et tout en-tête `Host` étranger (`backend-rs/src/lib.rs`, `http/mod.rs`). Le téléphone ne pourrait pas s'y connecter. Sur le Mac, le même écran s'ouvre dans le navigateur. |
| D2 | **Simulateur + `localhost` d'abord**, Tailscale plus tard pour l'iPhone réel | Tailscale n'est pas requis pour développer. Le réel demande HTTPS : Tailscale le fournit sans rien exposer. |
| D3 | **Nouveau dépôt privé** `picsou-mobile` | Le backend n'est pas modifié, donc un fork est inutile. Un fork GitHub d'un dépôt public serait public. |
| D4 | Connexion par **cookies de session** (`/api/auth/login`), comme le web | Voir section 4. L'OAuth `picsou-ios` existant ne convient pas. |
| D5 | **Écrans natifs + WebView** pour les écrans rares | Parité complète plus tôt. Les quelque 25 connecteurs bancaires ont chacun leur parcours. |
| D6 | Développement sur **données de démo** | L'agent ne doit jamais voir les finances ou identifiants réels de Léo. |
| D7 | **Apprentissage intégré à chaque lot** | Léo écrit une partie du code. Une livraison plus lente est acceptée si elle lui permet de comprendre. |

### À confirmer par Léo
Sans réponse, appliquer la valeur par défaut.

| # | Question | Défaut |
|---|---|---|
| Q1 | iOS seul, ou Android aussi ? | iOS d'abord, sans rien qui bloque Android |
| Q2 | WebView acceptée pour connecteurs, admin et assistant de configuration ? | Oui |
| Q3 | Mise en page iPad (barre latérale) ? | Non en v1 |
| Q4 | Quelle part du code Léo écrit-il ? | Un exercice de 30 à 60 min par notion clé, environ un quart des écrans |

## 3. Architecture

```
iPhone (Expo) ──HTTPS / Tailscale──> Mac : tailscale serve ──> 127.0.0.1:8080
                                                               Docker : Picsou 1.3.10 (Rust + SQLite)
Mac (navigateur) ─────────────────────────────────────────────> même serveur
```

### Stack

| Besoin | Choix |
|---|---|
| Base | Expo SDK 58 (React Native 0.88), TypeScript strict, **development build** et non Expo Go |
| Navigation | Expo Router, avec les mêmes chemins que le web |
| Style | **Uniwind** (Tailwind v4, comme le web, donc classes reprises). À valider au lot 0 ; repli : NativeWind v5 RC |
| Données | TanStack Query 5, axios, zustand 5, zod 4, react-hook-form : identiques au web |
| Graphiques | `react-native-svg` + `d3-shape` / `d3-sankey` / `d3-hierarchy` (recharts n'existe pas en natif) |
| Icônes | `phosphor-react-native`, `regular` ; `fill` sur l'onglet actif |
| Polices | DM Sans + Libre Franklin, embarquées dans l'app |
| Web embarqué | `react-native-webview` |
| Verrouillage | `expo-local-authentication` (Face ID) |

### Ce qui se réutilise
Environ 15 000 lignes de logique sont réutilisables, contre environ 54 000 lignes d'interface à réécrire.

| Source (`frontend/src/`) | Action |
|---|---|
| `types/`, `i18n/locales/*.json` | Copier tel quel |
| `features/*/api.ts`, `hooks.ts` | Copier presque tel quel |
| `lib/` (calculs, formats, erreurs) | Copier ; adapter les fichiers qui utilisent le navigateur |
| `demo/` | Copier : adaptateur axios complet, sans réseau |
| `stores/` | Copier ; remplacer `localStorage` par AsyncStorage |
| `components/`, `pages/` | **Réécrire** en natif, en suivant la structure et les textes |

Fichiers à adapter car liés au navigateur : `lib/api-client.ts`, `theme.ts`, `utils.ts`, `download.ts`, `image-avatar.ts`, `back-navigation.ts`, `reset-client-state.ts`, `sso-revalidate.ts`, `chunk-reload.ts` (à supprimer), `features/auth/*`, `stores/app-store.ts`, `stores/auth-store.ts`, `i18n/index.ts`.

Garder une copie de référence hors du code de l'app :

```bash
git clone --depth 1 --branch 1.3.10 https://github.com/Cloeille/picsou-finance vendor/picsou
```

Ignorer `vendor/` dans git. Chaque fichier repris indique sa source en commentaire. **Licence** : Apache 2.0 + Commons Clause. Conserver `LICENSE`, usage personnel, pas de vente.

## 4. Connexion au serveur

### Pourquoi pas l'OAuth `picsou-ios`
Le backend a déjà un client OAuth PKCE (`picsou://callback`), mais **il n'émet pas de refresh token** (`identity/oauth/server.rs`) : il faudrait se reconnecter souvent. De plus, les actions sensibles exigent un cookie `reauth_proof`. Les cookies donnent toutes les fonctions sans toucher au backend.

### Parcours
1. Premier lancement : saisir l'URL du serveur. Refuser `http://` hors build de développement. Vérifier avec `GET /api/setup/status`.
2. `POST /api/auth/login` avec `{ username, password, rememberMe: true }`. **`rememberMe` est obligatoire** : sinon les cookies disparaissent à la fermeture.
3. Réponse `mfaRequired: true` : écran 2FA, puis `POST /api/auth/mfa/verify`.
4. Cookies `HttpOnly` gérés par le système : `access_token` (15 min), `refresh_token`, `persistent_token` (90 jours).
5. Sur 401 : **un seul** `POST /api/auth/refresh` à la fois. Le `persistent_token` tourne avec détection de vol ; des refresh parallèles peuvent couper la session. `api-client.ts` gère déjà cette file d'attente : la conserver.
6. Déconnexion : `POST /api/auth/logout`, puis vider cookies, cache React Query et stores.

### Différences avec `lib/api-client.ts`
- `baseURL` absolue (`https://…/api`), `withCredentials: true` conservé.
- Remplacer les redirections `window.location` par Expo Router.
- Conserver `memberId` (profils famille) et `isSetupRequiredResponse`.

### Pièges
- La connexion est limitée à **5 essais / 15 min par IP**. Derrière Tailscale, tous les appareils peuvent partager la même IP : pas de boucle de connexion automatique.
- Ne pas ajouter d'en-tête `Origin` à la main : le backend refuse les requêtes qu'il juge intersites.

### Sécurité (obligatoire)
- Mot de passe jamais enregistré ; aucun cookie, montant ou réponse d'API dans les logs.
- Aucun SDK d'analyse ou de crash.
- Face ID à l'ouverture et après 5 min en arrière-plan ; contenu masqué dans le sélecteur d'apps.
- Cache React Query en mémoire seulement.
- WebView limitée à l'origine du serveur ; les autres liens s'ouvrent dans le navigateur système.

## 5. Règles UI à ne pas casser

Extraites de `DESIGN.md` ; les valeurs exactes sont dans `frontend/src/index.css`.

- **Vert émeraude** (`#0B6B4F` clair, `#49C89B` sombre) : actions et éléments actifs seulement, 10 % de l'écran au plus.
- **Montants** : encre noire (blanche en sombre), jamais grisés. Vert et rouge réservés aux **variations**, via `signedAmountClass`.
- **Cartes plates** : bordure fine, rayon 14 px, padding 16 px, sans ombre. L'ombre est réservée à ce qui flotte.
- **Deux polices** : Libre Franklin pour les titres, DM Sans pour le reste. Chiffres tabulaires.
- **Titres de carte** : 16 px, graisse 600, pas plus grands.
- **Barre du bas** : 7 icônes **sans libellé**, dans un bloc arrondi flottant à 16 px des bords : Tableau de bord, Comptes, Analyse, Objectifs, Budget, Famille, Réglages. Copier `MobileBottomNav.tsx` ; **ne pas utiliser la tab bar native iOS**.
- **Onglets** : segments texte, sans icône, actif en vert plein.
- **Courbes** : lisses, sans points au repos.
- Pas de sélecteur natif iOS : reproduire celui du web.
- Respecter « Réduire les animations » et le mode confidentialité (montants masqués).

Seuls écarts permis, car propres au tactile : zones sûres, retour par glissement, clavier, survol remplacé par un appui. Tout autre écart : demander à Léo.

`oklch()` peut ne pas être pris en charge : convertir les couleurs en hexadécimal, dans **un seul** fichier de thème.

## 6. Écrans

Chemins relatifs à `frontend/src/pages/`.

| Route | Source | Mode | Lot |
|---|---|---|---|
| Saisie du serveur | nouveau, dans le style de `login/` | Natif | 1 |
| `/login`, `/login/mfa` | `login/` | Natif | 1 |
| `/` | `dashboard/` | Natif | 2 |
| `/accounts`, `/accounts/:id` | `accounts/` | Natif | 2 |
| `/budget` | `budget/OverviewTab` | Natif | 3 |
| `/budget/spending`, `/:categoryId` | `SpendingPage`, `CategoryDetailPage` | Natif | 3 |
| `/budget/transactions` | `BudgetTransactionsPage` | Natif | 3 |
| `/budget/subscriptions` | `RecurringTab` | Natif | 3 |
| `/budget/envelopes` | `EnvelopesTab` | Natif | 3 |
| `/budget/review` | `CategorizeTab` | Natif | 3 |
| `/budget/settings` | `ManageTab` | Natif | 3 |
| `/analysis` | `analysis/` | Natif | 4 |
| `/goals`, `/goals/:id`, `/calendar` | `goals/` | Natif | 4 |
| `/family`, `/settings/family` | `family/`, `settings/` | Natif | 5 |
| `/settings` | `settings/` | Natif | 5 |
| Tout synchroniser, état des banques | `components/sync/SyncAllModal` | Natif | 5 |
| `/sync` (connecter une banque, imports) | `sync/` | **WebView** | 6 |
| `/admin` | `admin/` | **WebView** | 6 |
| `/settings/contributors` | `settings/` | **WebView** | 6 |
| `/setup`, `/activate`, `/consent`, SSO | `setup/`, `activation/`, `oauth/`, `login/` | **Hors app** : navigateur du Mac | - |

Points à vérifier en WebView : téléversement de fichiers (imports), téléchargements (exports), retour OAuth des banques, et absence de **double barre de navigation**, car le web affiche la sienne. Ne pas injecter de script dans les pages où se saisissent des identifiants bancaires.

## 7. Lots

Un lot = une branche et une PR. Ne pas commencer un lot tant que les critères du précédent ne sont pas remplis, **bilan d'apprentissage compris** (section 11.6).

### Lot 0 : preuves techniques (bloquant)
App jetable de quelques écrans, pour lever les risques :

1. Expo 58 + Uniwind : une carte et un bouton identiques au web, en clair et sombre.
2. Login par cookies contre un **serveur Picsou jetable avec un compte de test** ; la session survit à la fermeture de l'app et à 20 min d'inactivité.
3. WebView ouvrant `/sync` **déjà connectée** (`sharedCookiesEnabled`), puis retour au natif sans perdre la session.
4. Courbe du patrimoine en SVG, avec sélection au doigt.

**Fini quand** : les 4 fonctionnent sur le **simulateur** (l'iPhone réel se valide avant l'usage quotidien), et un compte rendu `docs/LOT0.md` le montre. **Si 2 ou 3 échoue : s'arrêter et prévenir Léo**, car D4 et D5 sont à revoir.

### Lot 1 : fondations
Thème, polices, équivalents natifs de `components/ui/`, barre du bas, i18n, client API, mode démo, login + 2FA, Face ID, états de chargement, d'erreur et hors ligne.
**Fini quand** : on se connecte et on navige entre 7 écrans vides ; le mode démo marche sans réseau.

### Lot 2 : tableau de bord et comptes
Patrimoine (total, brut, financier), courbe 24H → Tout, répartition, dettes, immobilier, favoris ; liste et détail de compte, positions, transactions, ajout et modification, tous les types de compte (prêts, SCPI, immobilier, métaux, prêts entre particuliers).
**Fini quand** : les chiffres sont identiques au web sur les mêmes données. **Première version utile pour Léo.**

### Lot 3 : budget
Les 8 routes, dont le diagramme de flux (Sankey), les règles et les enveloppes.

### Lot 4 : analyse et objectifs
Pyramide, diversification, projection, simulations ; objectifs et calendrier.

### Lot 5 : famille, réglages, synchronisation
Profils, partage, apparence, langue, sécurité (2FA, sessions), clés d'accès ; tout synchroniser et suivi.

### Lot 6 : WebView et finitions
Connecteurs, imports, exports, admin. Puis revue de parité complète.

## 8. Vérifier la parité

Lancer la référence (données fictives) :

```bash
cd vendor/picsou/frontend
bun install
VITE_DEMO_MODE=true bun run dev
```

Pour chaque écran :

- [ ] Captures web (390 × 844) et app côte à côte dans la PR, en clair et sombre, en français
- [ ] Mêmes sections, même ordre, mêmes textes (clés i18n, jamais de texte en dur)
- [ ] Mêmes chiffres sur les données de démo
- [ ] États chargement, vide, erreur et hors ligne
- [ ] Toutes les actions du web présentes (menus, filtres, tris, modales)
- [ ] Mode confidentialité, grande taille de texte et VoiceOver
- [ ] `tsc`, lint et tests au vert
- [ ] Section « À retenir » dans la PR (section 11.4)

Les données de démo dépendent de la date : faire les deux captures le même jour.

## 9. Serveur à utiliser

Le serveur et l'app Mac sont dans un dépôt séparé, `picsou`. L'agent mobile **ne les modifie pas**.

| Besoin | Serveur |
|---|---|
| Écrans, tests | Aucun : mode démo |
| Lot 0, login réel | Jetable : `scripts/picsou test start`, sur `http://localhost:18080` |
| Repartir de zéro | `scripts/picsou test reset` |
| Usage réel (Léo seulement) | `scripts/picsou url` |

- Le serveur jetable sert au **simulateur iOS**. Créer un compte de test dans son assistant, avec l'option cookies sécurisés **désactivée** (HTTP).
- Pour un **iPhone réel**, Léo le partage en HTTPS : `tailscale serve --bg --https=8443 18080`, puis `test reset` et un nouvel assistant ouvert depuis cette adresse `https://….ts.net:8443`. Ensuite : `tailscale serve --https=8443 off`.
- **Ne jamais pointer l'app en développement vers le serveur réel.**

## 10. Consigne de démarrage, à coller à l'agent

> Tu développes `picsou-mobile`, une app Expo. Lis `PLAN_PICSOU_MOBILE.md` en entier, puis clone la référence dans `vendor/picsou` (tag 1.3.10) et lis `DESIGN.md`, `frontend/src/app/routes.tsx`, `frontend/src/lib/api-client.ts` et `frontend/src/index.css`.
>
> Je suis développeur mobile (Kotlin/Compose et Swift/SwiftUI au quotidien) et **je veux apprendre React Native et Expo avec ce projet**. Applique la section 11 : explique par comparaison avec SwiftUI et Compose, laisse-moi écrire les exercices prévus, et ne donne pas la solution avant que j'aie essayé. Ne m'explique pas les bases du mobile.
>
> Fais **uniquement le lot 0**, puis arrête-toi et rends compte. N'utilise que des données de démo ou un compte de test jetable. Ne demande jamais mes identifiants bancaires ou Picsou. Ne modifie pas le backend. La référence visuelle est le web à 390 px : en cas de doute, reproduis-le. Si le plan contredit le code au tag 1.3.10, signale-le.

## 11. Apprentissage : React Native pour un dev SwiftUI / Compose

### 11.1 Point de départ
- **Acquis, ne pas réexpliquer** : UI déclarative, état et flux unidirectionnel, cycle de vie, async, navigation, MVVM, Xcode, Gradle, signature, publication.
- **À apprendre** : le modèle de rendu de React, TypeScript, l'outillage Expo, et les cas où l'intuition Swift/Kotlin induit en erreur.

**But final** : Léo peut ajouter seul un écran complet (route, données, UI, tests), résoudre un problème de rendu, et écrire un module natif appelé depuis TypeScript.

### 11.2 Table de correspondance

| SwiftUI | Compose | React Native / Expo |
|---|---|---|
| `struct View` | `@Composable` | Composant fonction |
| `@State` | `remember { mutableStateOf() }` | `useState` |
| `@Binding` | Valeur + lambda | `value` + `onChange` en props |
| `@Environment` | `CompositionLocal` | Context |
| `@Observable` (modèle de vue) | `ViewModel` + `StateFlow` | Hook maison + TanStack Query (serveur) + zustand (local) |
| `.task(id:)` | `LaunchedEffect(key)` | `useEffect` avec dépendances (**pas** pour charger des données : TanStack Query) |
| `.onDisappear` | `DisposableEffect` / `onDispose` | Fonction de nettoyage de `useEffect` |
| `VStack` / `HStack` | `Column` / `Row` | `View` + `flexDirection` (`column` par défaut) |
| `Spacer()` | `Modifier.weight(1f)` | `flex: 1` |
| `ScrollView` + `VStack` | `Column` + `verticalScroll` | `ScrollView` |
| `List` / `LazyVStack` | `LazyColumn` | `FlatList` / `FlashList` |
| `NavigationStack` | `NavHost` | Expo Router : un fichier = une route |
| `.sheet` | `ModalBottomSheet` | `Modal` ou route modale |
| `withAnimation` | `animate*AsState` | Reanimated |
| `Canvas` / `Path` | `Canvas` / `Path` | `react-native-svg` |
| `Codable` | `kotlinx.serialization` | Type TypeScript + **zod** pour valider à l'exécution |
| `#Preview` | `@Preview` | Fast Refresh + mode démo |
| SPM | Gradle | `npx expo install` |
| `#if os(iOS)` | `expect` / `actual` | `Platform.OS` ou `.ios.tsx` / `.android.tsx` |
| Instruments | Profiler | React Native DevTools, puis Instruments / Profiler |

### 11.3 Les pièges quand on vient du natif
À signaler dès qu'ils apparaissent dans le vrai code :

1. **Un rendu relance toute la fonction, enfants compris.** Compose saute les composables dont les paramètres n'ont pas changé ; React non, sauf mémoïsation ou React Compiler.
2. **Les closures sont figées.** Une closure voit les valeurs du rendu qui l'a créée. C'est la source classique du bug « ma valeur est ancienne ».
3. **L'état ne se modifie pas sur place.** `liste.push(x)` n'affiche rien : il faut un nouveau tableau. Réflexe inverse des `struct` Swift.
4. **`useEffect` n'est pas `onAppear`.** Il sert à se synchroniser avec l'extérieur. Un écran recouvert reste souvent monté : pour « à chaque affichage », c'est `useFocusEffect`.
5. **Les hooks se suivent dans un ordre fixe** : jamais dans un `if` ou une boucle.
6. **Les types disparaissent à l'exécution.** `as Compte` ne vérifie rien, contrairement à `Codable`. D'où zod aux frontières.
7. **L'ordre des styles n'est pas celui des modificateurs.** Un style est un objet ; `padding` puis `background` ne s'enchaînent pas comme en SwiftUI ou Compose.
8. **Le style du texte ne s'hérite pas d'une `View`**, et tout texte doit être dans `<Text>`.
9. **Un seul thread JS pour le code de l'app.** Un calcul lourd fige l'interaction. `async` ne change pas de thread, contrairement à `Dispatchers.Default`.
10. **Pas de concurrence structurée.** Quitter l'écran n'annule pas une promesse : il faut `AbortController` ou TanStack Query.
11. **`0 && <Vue/>` affiche 0**, ce qui plante hors d'un `<Text>`. Écrire `x > 0 && …`.

### 11.4 Comment travaille l'agent
- **Avant une notion nouvelle** : 10 lignes au plus. L'équivalent SwiftUI / Compose, ce qui change, le fichier du projet où la voir.
- **Pendant** : code idiomatique React, jamais du SwiftUI traduit. Petits commits qui se lisent dans l'ordre. Commenter le *pourquoi*.
- **Dans chaque PR**, section « À retenir » : 3 notions, 1 piège rencontré, 1 lien vers la doc officielle.
- **Relecture du code de Léo** : questions et indices d'abord. Ne pas réécrire son code ; distinguer « bug », « pas idiomatique » et « goût personnel ».
- **Si Léo bloque** : indice, puis piste précise, puis solution. Il peut demander la solution à tout moment, ou dire **« mode livraison »** pour que l'agent avance sans pédagogie.
- **Carnet** : tenir `docs/APPRENTISSAGE.md` (notions vues, acquises, à revoir).
- **Vérifier les versions** : s'appuyer sur la doc d'Expo SDK 58 et le dire en cas de doute, au lieu d'enseigner une pratique périmée.

### 11.5 Parcours par lot
Principe : **l'agent montre un premier exemple, Léo écrit le suivant.**

| Lot | Notions | Exercice de Léo |
|---|---|---|
| **0** | Création d'un projet Expo, development build, Fast Refresh, TypeScript, rôle de `ios/` et `android/` générés | Créer le projet lui-même et lancer l'app sur le simulateur. Coder la carte et le bouton. |
| **1** | Props, `useState`, composition, styles, Context, Expo Router, i18n | Écrire `Badge`, `Progress` et `Switch` après l'exemple `Button`, puis la barre du bas. |
| **2** | TanStack Query, hooks maison, listes, clés, SVG et gestes | Écrire la **liste des comptes** de bout en bout, l'agent ayant fait le tableau de bord. Ajouter la sélection au doigt sur une courbe. |
| **3** | Formulaires (react-hook-form + zod), mutations, invalidation de cache, mise à jour optimiste | Écrire l'écran **Enveloppes** : création, modification, suppression. |
| **4** | Reanimated, thread UI et thread JS, performances | Trouver et corriger un rendu inutile avec React Native DevTools. Animer la progression d'un objectif. |
| **5** | zustand, persistance, tests (Jest + React Native Testing Library) | Écrire l'écran **Apparence** et ses tests, sans exemple. |
| **6** | WebView, Expo Modules, build et distribution | Écrire un **petit module Expo en Swift et en Kotlin** qui masque l'écran dans le sélecteur d'apps, en remplacement de la bibliothèque utilisée depuis le lot 1. Son expérience native devient ici un avantage. |

Les exercices suivent les mêmes critères de parité (section 8). Le login, les cookies et la sécurité restent écrits par l'agent et **relus avec Léo**.

### 11.6 Bilan de fin de lot
15 minutes, avant de passer au suivant :

1. Léo explique avec ses mots 3 notions du lot ; l'agent corrige.
2. L'agent montre un extrait contenant un bug lié aux pièges 11.3 ; Léo le trouve.
3. Mise à jour de `docs/APPRENTISSAGE.md` ; ce qui n'est pas acquis devient un exercice du lot suivant.
