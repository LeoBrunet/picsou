#!/usr/bin/env bash
# Teste scripts/picsou avec de faux docker, tailscale et curl. Aucun vrai serveur n'est touché.
set -euo pipefail
SRC=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$T/p/server" "$T/p/scripts" "$T/bin" "$T/home"
cp "$SRC/server/compose.yml" "$SRC/server/source.lock" "$SRC/server/.env.example" "$T/p/server/"; cp "$SRC/scripts/picsou" "$T/p/scripts/"
export LOG="$T/log" HOME="$T/home" STATE="$T/up" SERVE="$T/serve" TS_OK="$T/ts_ok"; : > "$LOG"; : > "$SERVE"

cat > "$T/bin/docker" <<'S'
#!/usr/bin/env bash
echo "docker $*" >> "$LOG"
case "$*" in
  info) exit 0 ;;
  *" ps -q app"*) [ -f "$STATE" ] && echo abc || true ;;
  *" rm --stop"*) ;;
  "build "*) [ -z "${FAIL_BUILD:-}" ] ;;
  *" pull"*) [ -z "${FAIL_PULL:-}" ] ;;
  *" up -d"*|*" start app"*) touch "$STATE" ;;
  *" stop"*) rm -f "$STATE" ;;
  *" cp app:/data/"*) echo archive > "${@: -1}" ;;
  *"import-archive"*) [ -z "${FAIL_IMPORT:-}" ] ;;
  *" port app 8080"*) echo "${BIND:-127.0.0.1:8080}" ;;
esac
S
cat > "$T/bin/curl" <<'S'
#!/usr/bin/env bash
[ -f "$STATE" ]
S
cat > "$T/bin/tailscale" <<'S'
#!/usr/bin/env bash
[ -f "$TS_OK" ] || exit 1
case "$*" in
  "status --json") echo '{}' ;;
  "serve status") cat "$SERVE" ;;
  "serve --bg"*) echo "proxy http://127.0.0.1:$3" > "$SERVE" ;;
esac
S
cat > "$T/bin/git" <<'S'
#!/usr/bin/env bash
case "$*" in
  *clone*) mkdir -p "${@: -1}"; echo "git $*" >> "$LOG" ;;
  *archive*) tar -cf - -T /dev/null ;;
  *rev-parse*) [ -d "$2" ] && echo "${COMMIT:-ac56870957ead73e3b8061ea10039062b059d9c5}" ;;
esac
S
printf '#!/bin/sh\necho mac.exemple.ts.net.\n' > "$T/bin/plutil"
printf '#!/bin/sh\nexit 0\n' > "$T/bin/open"
printf '#!/bin/sh\necho FileVault is On.\n' > "$T/bin/fdesetup"
chmod +x "$T"/bin/*; export PATH="$T/bin:$PATH"
P="$T/p/scripts/picsou"; N=0
ok() { N=$((N+1)); if eval "$2"; then echo "ok $N - $1"; else echo "ECHEC $N - $1"; exit 1; fi; }
env_has() { grep -qx "$1" "$T/p/server/.env"; }

ok "status refuse avant setup" '! bash "$P" status 2>/dev/null'
ok "setup réussit sans Tailscale" 'bash "$P" setup >/dev/null'
ok "adresse locale" '[ "$(bash "$P" url)" = http://localhost:8080 ]'
ok "iphone refuse sans Tailscale" '! bash "$P" iphone >/dev/null 2>&1'
touch "$TS_OK"
echo "proxy http://127.0.0.1:3000" > "$SERVE"
ok "iphone refuse d'écraser un autre partage" '! bash "$P" iphone >/dev/null 2>&1'
echo "Funnel on" > "$SERVE"
ok "iphone refuse si Funnel est actif" '! bash "$P" iphone >/dev/null 2>&1'
ok "doctor détecte Funnel" '! bash "$P" doctor >/dev/null'
ok "adresse locale intacte" '[ "$(bash "$P" url)" = http://localhost:8080 ]'
: > "$SERVE"
ok "iphone réussit" 'bash "$P" iphone >/dev/null && [ "$(bash "$P" url)" = https://mac.exemple.ts.net ]'
ok ".env privé" '[ "$(ls -l "$T/p/server/.env" | cut -c1-10)" = "-rw-------" ]'
key=$(grep APP_SIDECAR "$T/p/server/.env")
ok "clé de 64 caractères" '[ ${#key} -eq 84 ]'
bash "$P" setup >/dev/null
ok "relancer setup garde la clé" 'env_has "$key"'
ok "doctor passe" 'bash "$P" doctor >/dev/null'
ok "doctor détecte un port ouvert" '! BIND=0.0.0.0:8080 bash "$P" doctor >/dev/null'
ok "enable refuse un inconnu" '! bash "$P" enable pirate 2>/dev/null'
ok "enable refuse un nom vide" '! bash "$P" enable 2>/dev/null'
bash "$P" enable tr >/dev/null; bash "$P" enable revolut >/dev/null; bash "$P" enable tr >/dev/null
ok "connecteurs sans doublon" 'env_has COMPOSE_PROFILES=tr,revolut'
bash "$P" disable tr >/dev/null; ok "disable" 'env_has COMPOSE_PROFILES=revolut'
bash "$P" disable revolut >/dev/null; ok "disable le dernier" 'env_has COMPOSE_PROFILES='
pw='phrase secrete longue'
ok "phrase courte refusée" '! printf "court\ncourt\n" | bash "$P" backup >/dev/null 2>&1'
ok "phrases différentes refusées" '! printf "%s\nautre phrase longue\n" "$pw" | bash "$P" backup >/dev/null 2>&1'
ok "sauvegarde" 'printf "%s\n%s\n" "$pw" "$pw" | bash "$P" backup >/dev/null'
ok "phrase absente des commandes" '! grep -qF "$pw" "$LOG"'
f=$(ls "$HOME"/Picsou-Sauvegardes/*)
ok "restore annulable" '! printf "non\n" | bash "$P" restore "$f" >/dev/null 2>&1'
ok "serveur intact après annulation" '[ -f "$STATE" ]'
ok "restore échoué laisse arrêté" '! printf "REMPLACER\n%s\n" "$pw" | FAIL_IMPORT=1 bash "$P" restore "$f" >/dev/null 2>&1 && [ ! -f "$STATE" ]'
ok "restore" 'printf "REMPLACER\n%s\n" "$pw" | bash "$P" restore "$f" >/dev/null && [ -f "$STATE" ]'
sleep 1
ok "update refuse une version invalide" '! bash "$P" update latest 2>/dev/null'
ok "update introuvable revient en arrière" '! printf "%s\n%s\n" "$pw" "$pw" | FAIL_PULL=1 bash "$P" update 9.9.9 >/dev/null 2>&1 && env_has PICSOU_VERSION=1.3.10'
sleep 1
ok "update" 'printf "%s\n%s\n" "$pw" "$pw" | bash "$P" update 1.3.11 >/dev/null && env_has PICSOU_VERSION=1.3.11'
: > "$LOG"; bash "$P" test start >/dev/null; bash "$P" test reset >/dev/null
ok "le serveur de test est isolé" '! grep "compose" "$LOG" | grep -vq -- "-p picsou-test"'
bash "$P" stop >/dev/null; ok "stop" '[ ! -f "$STATE" ]'
bash "$P" start >/dev/null; ok "start" '[ -f "$STATE" ]'
ok "jamais de suppression du vrai volume" '! grep -E "down|volume rm" "$LOG" | grep -vq -- "-p picsou-test"'
sed -i.bak '/PICSOU_VERSION/d' "$T/p/server/.env"; echo PICSOU_VERSION=1.3.10 >> "$T/p/server/.env"
bash "$P" enable lbp >/dev/null
ok "build refuse un code non relu" '! COMMIT=pirate bash "$P" build >/dev/null 2>&1'
ok "build échoué garde les images actuelles" '! FAIL_BUILD=1 bash "$P" build >/dev/null 2>&1 && ! grep -q picsou-local "$T/p/server/.env"'
: > "$LOG"
ok "build réussit" 'bash "$P" build >/dev/null && env_has PICSOU_APP_IMAGE=picsou-local/app && env_has PICSOU_IMAGES=picsou-local'
ok "build inclut le connecteur" 'grep -q "picsou-local/lbp-auth:1.3.10" "$LOG"'
ok "build ne télécharge aucune image Picsou" '! grep -q " pull" <(grep -v -- "--pull never" "$LOG") && ! grep -q ghcr.io "$LOG"'
: > "$LOG"; bash "$P" enable tr >/dev/null
ok "enable construit aussi" 'grep -q "picsou-local/tr-auth" "$LOG" && env_has COMPOSE_PROFILES=lbp,tr'
ok "enable échoué n'active rien" '! FAIL_BUILD=1 bash "$P" enable corum >/dev/null 2>&1 && env_has COMPOSE_PROFILES=lbp,tr'
ok "update refuse une version non relue" '! printf "%s\n%s\n" "$pw" "$pw" | bash "$P" update 1.4.0 >/dev/null 2>&1 && env_has PICSOU_VERSION=1.3.10'
echo "1.4.0 ac56870957ead73e3b8061ea10039062b059d9c5" >> "$T/p/server/source.lock"; sleep 1
ok "update local échoué revient en arrière" '! printf "%s\n%s\n" "$pw" "$pw" | FAIL_BUILD=1 bash "$P" update 1.4.0 >/dev/null 2>&1 && env_has PICSOU_VERSION=1.3.10'
sleep 1
ok "update local" 'printf "%s\n%s\n" "$pw" "$pw" | bash "$P" update 1.4.0 >/dev/null && env_has PICSOU_VERSION=1.4.0'
mkdir -p "$T/p/server/patches"; printf -- '--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n' > "$T/p/server/patches/1.4.0.patch"
ok "build refuse une correction inapplicable" '! bash "$P" build >/dev/null 2>&1'
rm -f "$T/p/server/patches/1.4.0.patch"
ok "sumeria refuse sans terminal" '! bash "$P" sumeria </dev/null >/dev/null 2>&1'
ok "sumeria refuse une option inconnue" '! bash "$P" sumeria --tout </dev/null >/dev/null 2>&1'
echo "$N tests réussis"
