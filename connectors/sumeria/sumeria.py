"""Connecteur Sumeria (ex-Lydia) pour Picsou, hors de Picsou lui-même.

Tourne dans un conteneur jetable (scripts/picsou sumeria), avec l'image Chromium des connecteurs
déjà construite sur ce Mac. Rien n'est modifié dans Picsou : le script passe par les deux portes
qu'il prévoit pour les automatisations, protégées par une clé d'accès (psk_) :
  - POST /mcp/hooks/transactions : ajoute une opération, une seule fois par clé d'idempotence ;
  - le serveur MCP (/mcp) : liste et crée les comptes, enregistre le solde du jour.

Connexion Sumeria : numéro de téléphone puis code à 6 chiffres reçu dans l'app Sumeria, comme sur
app.sumeria.eu. Le jeton obtenu (valable environ 30 minutes) reste en mémoire et n'est jamais écrit.
Aucun mot de passe n'existe ni n'est stocké.

Sur le disque (server/state/sumeria.json, lisible par toi seul) : la correspondance entre comptes
Sumeria et comptes Picsou, et la date de dernière synchronisation de chacun. Aucun montant.

Méthode reprise du projet CashCrawler (licence MIT), voir NOTICE.

Le solde affiché par Picsou est toujours celui de Sumeria : chaque synchronisation se termine par
un relevé du jour. Les opérations servent au budget et à l'historique.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

APP_URL = "https://app.sumeria.eu"
LOGIN_URL = f"{APP_URL}/login"
API_BASE = "https://api.lydia-app.com"
ACCOUNTS_URL = f"{API_BASE}/accounts"
HISTORY_URL = f"{API_BASE}/history/_search"
PAGE_SIZE = 100
API_HEADERS = {"Accept": "application/json, text/plain, */*", "x-app-source": "banking-web"}

# Statuts d'opérations qui n'ont pas bougé d'argent. Les opérations refusées sont déjà exclues par
# la recherche elle-même (declined_transactions).
SKIPPED_STATUSES = {"canceled", "cancelled", "refused", "failed", "declined", "rejected", "expired"}
# Recouvrement entre deux synchronisations : une opération peut apparaître avec quelques jours de
# retard (paiement par carte validé plus tard).
OVERLAP_DAYS = 7
HOOK_MAX_KEY = 64
DESCRIPTION_MAX = 255
STATE_FILE = Path(os.environ.get("SUMERIA_STATE", "/state/sumeria.json"))


class Stop(Exception):
    """Erreur expliquée à l'utilisateur, sans trace Python."""


# --------------------------------------------------------------------------------------------
# Opérations Sumeria → opérations Picsou (fonctions pures, testées dans test_sumeria.py)
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Operation:
    key: str
    date: dt.date
    amount: float
    description: str
    status: str


def to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", "."))
    except ValueError:
        return None


def local_date(created_at: Any) -> dt.date | None:
    """Date de l'opération à l'heure de Paris (une opération à 0 h 30 compte pour ce jour-là)."""
    if not isinstance(created_at, str) or not created_at:
        return None
    raw = created_at.strip().replace("Z", "+00:00")
    try:
        moment = dt.datetime.fromisoformat(raw)
    except ValueError:
        try:
            return dt.date.fromisoformat(raw[:10])
        except ValueError:
            return None
    if moment.tzinfo is None:
        return moment.date()
    try:
        from zoneinfo import ZoneInfo

        return moment.astimezone(ZoneInfo("Europe/Paris")).date()
    except Exception:  # pas de base de fuseaux dans l'image : on garde la date UTC
        return moment.astimezone(dt.timezone.utc).date()


def describe(item: dict[str, Any]) -> str:
    for field in ("user_label", "title", "subtitle"):
        text = " ".join(str(item.get(field) or "").split())
        if text:
            return text[:DESCRIPTION_MAX]
    return "Opération Sumeria"


def party_id(item: dict[str, Any], side: str) -> str:
    nested = item.get(side)
    if isinstance(nested, dict) and nested.get("id") is not None:
        return str(nested["id"])
    flat = item.get(f"{side}_id")
    return "" if flat is None else str(flat)


def signed_amounts(items: list[dict[str, Any]], emitter_id: str) -> dict[str, list[float]]:
    """Les deux lectures possibles du montant, faute de documentation de l'API :
    - « brut » : le montant est déjà signé ;
    - « sens » : le montant est positif, et sortant quand le compte est l'émetteur.
    """
    raw, by_side = [], []
    for item in items:
        amount = to_float(item.get("amount"))
        if amount is None:
            raw.append(0.0)
            by_side.append(0.0)
            continue
        raw.append(amount)
        outgoing = party_id(item, "emitter") == emitter_id and party_id(item, "receiver") != emitter_id
        by_side.append(-abs(amount) if outgoing else abs(amount))
    return {"brut": raw, "sens": by_side}


def choose_convention(items: list[dict[str, Any]], emitter_id: str, balance: float | None) -> tuple[str, str]:
    """Retourne (convention, raison). Si l'historique complet retombe sur le solde, c'est la preuve ;
    sinon, des montants négatifs montrent que l'API les signe déjà."""
    sums = {name: round(sum(values), 2) for name, values in signed_amounts(items, emitter_id).items()}
    if balance is not None:
        matching = [name for name, total in sums.items() if abs(total - balance) < 0.01]
        if len(matching) == 1:
            return matching[0], "la somme des opérations retombe exactement sur le solde"
    if any((to_float(i.get("amount")) or 0) < 0 for i in items):
        return "brut", "l'API donne des montants négatifs, elle les signe donc déjà"
    return "sens", "montants tous positifs : le sens vient de l'émetteur de l'opération"


def operations(items: list[dict[str, Any]], emitter_id: str, convention: str, since: dt.date) -> list[Operation]:
    amounts = signed_amounts(items, emitter_id)[convention]
    out: list[Operation] = []
    seen: set[str] = set()
    for item, amount in zip(items, amounts):
        status = str(item.get("status") or "").strip().lower()
        if status in SKIPPED_STATUSES or amount == 0:
            continue
        day = local_date(item.get("created_at"))
        if day is None or day < since:
            continue
        ident = str(item.get("id") or "").strip()
        if not ident:
            continue
        key = f"sumeria:{ident}"[:HOOK_MAX_KEY]
        if key in seen:
            continue
        seen.add(key)
        out.append(Operation(key, day, round(amount, 2), describe(item), status))
    out.sort(key=lambda op: (op.date, op.key))
    return out


def account_type(account: dict[str, Any]) -> str:
    kind = f"{account.get('type') or ''} {account.get('subtype') or ''}".lower()
    if any(word in kind for word in ("saving", "epargne", "épargne", "livret", "pocket", "vault")):
        return "SAVINGS"
    return "CHECKING"


def history_query(emitter_id: str, offset: int) -> dict[str, Any]:
    return {
        "from": offset,
        "size": PAGE_SIZE,
        "query": {"bool": {"must": [{"bool": {"should": [{"multi_match": {
            "query": emitter_id, "operator": "or", "fields": ["emitter.id", "receiver.id"]}}]}}]}},
        "extras": {"queries": [{"key": "declined_transactions", "args": {"included": False}}]},
        "sort": [{"createdAt": "desc"}],
    }


# --------------------------------------------------------------------------------------------
# État local
# --------------------------------------------------------------------------------------------


def load_state() -> dict[str, Any]:
    try:
        data = json.loads(STATE_FILE.read_text())
    except FileNotFoundError:
        return {"accounts": {}}
    except (OSError, ValueError) as exc:
        raise Stop(f"{STATE_FILE.name} illisible ({exc}). Corrige-le ou supprime-le.") from exc
    data.setdefault("accounts", {})
    return data


def save_state(state: dict[str, Any]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
    os.chmod(tmp, 0o600)
    tmp.replace(STATE_FILE)


# --------------------------------------------------------------------------------------------
# Sumeria
# --------------------------------------------------------------------------------------------


class Sumeria:
    def __init__(self, page: Any, token: str):
        self.request = api_client(page)
        self.headers = {**API_HEADERS, "Authorization": f"Bearer {token}"}

    def _check(self, response: Any, what: str) -> Any:
        if response.status == 401:
            raise Stop("Sumeria a refusé la session (expirée ?). Relance la synchronisation.")
        if not response.ok:
            raise Stop(f"Sumeria a répondu {response.status} pour {what}.")
        return response.json()

    def accounts(self) -> list[dict[str, Any]]:
        data = self._check(self.request.get(ACCOUNTS_URL, headers=self.headers), "la liste des comptes")
        items = data.get("items") if isinstance(data, dict) else data
        return [a for a in (items or []) if isinstance(a, dict)]

    def history(self, emitter_id: str, since: dt.date | None) -> list[dict[str, Any]]:
        """Opérations du plus récent au plus ancien, jusqu'à `since` (None : tout l'historique)."""
        items: list[dict[str, Any]] = []
        offset = 0
        while True:
            body = history_query(emitter_id, offset)
            page = self._check(
                self.request.post(HISTORY_URL, headers={**self.headers, "Content-Type": "application/json"},
                                       data=json.dumps(body)),
                "l'historique")
            batch = [i for i in (page.get("items") or []) if isinstance(i, dict)]
            items.extend(batch)
            offset += len(batch)
            total = int(page.get("total") or 0)
            oldest = local_date(batch[-1].get("created_at")) if batch else None
            if not batch or offset >= total or (since and oldest and oldest < since):
                return items


def api_client(page: Any) -> Any:
    """Client HTTP du navigateur (mêmes empreinte et cookies que la page ; remplacé dans les tests)."""
    return page.request


def fetch(route: Any) -> Any:
    """Envoie la requête interceptée à Sumeria (remplacé dans les tests)."""
    return route.fetch()


def visible_text(page: Any) -> str:
    """Le texte visible de la page, chiffres masqués (ni numéro ni montant), pour comprendre un refus."""
    try:
        text = page.inner_text("body", timeout=3000)
    except Exception:
        return "(illisible)"
    text = re.sub(r"[0-9]", "7", " ".join(text.split()))
    return f"« {text[:400]} »" if text else "(page vide)"


def login(page: Any, phone: str, ask_code: Callable[[], str]) -> str:
    # La réponse de vérification est lue au passage (route.fetch), avant que la page ne quitte
    # /login : après la navigation, son contenu n'est plus lisible.
    token: dict[str, Any] = {}

    def verify(route: Any) -> None:
        if route.request.method != "POST":
            route.continue_()
            return
        response = fetch(route)
        body = response.body()
        try:
            token["value"] = (json.loads(body).get("oauth") or {}).get("access_token")
        except Exception:
            token["value"] = None
        token["status"] = response.status
        route.fulfill(status=response.status, headers=response.headers, body=body)

    page.route("**/oauth/otp/_verify*", verify)
    page.goto(LOGIN_URL, wait_until="domcontentloaded")
    try:
        field = page.wait_for_selector('input[type="tel"]', timeout=20000)
    except Exception as exc:
        raise Stop("la page de connexion Sumeria n'a pas le champ du numéro attendu "
                   "(site modifié, ou robot détecté).") from exc
    number = phone.strip().replace(" ", "")
    if number.startswith("+33"):
        number = "0" + number[3:]
    field.click()
    field.fill(number)
    page.get_by_role("button", name="Continuer").first.click()
    try:
        page.wait_for_selector('input[maxlength="1"]', state="visible", timeout=20000)
    except Exception as exc:
        raise Stop("Sumeria n'a pas demandé de code. La page affiche : " + visible_text(page)) from exc
    code = ask_code()
    page.locator('input[maxlength="1"]').first.click()
    page.keyboard.type(code, delay=80)
    deadline = time.monotonic() + 5
    while "status" not in token and time.monotonic() < deadline:
        page.wait_for_timeout(250)
    if "status" not in token:
        try:  # certains écrans demandent de valider le code
            page.get_by_role("button", name="Continuer").first.click(timeout=3000)
        except Exception:
            pass
    deadline = time.monotonic() + 30
    while "status" not in token and time.monotonic() < deadline:
        page.wait_for_timeout(250)
    if token.get("value"):
        return str(token["value"])
    raise Stop("connexion refusée : code faux ou expiré ?")


# --------------------------------------------------------------------------------------------
# Picsou
# --------------------------------------------------------------------------------------------


class Picsou:
    def __init__(self, base_url: str, key: str, http: Any = None):
        if http is None:
            import httpx

            http = httpx.Client(base_url=base_url, timeout=60,
                                headers={"Authorization": f"Bearer {key}", "Accept": "application/json"})
        self.http = http
        self.session: str | None = None
        self.next_id = 0

    def _post(self, path: str, payload: dict[str, Any], headers: dict[str, str] | None = None) -> Any:
        for attempt in range(6):
            response = self.http.post(path, json=payload, headers=headers or {})
            if response.status_code != 429:
                break
            time.sleep(15 * (attempt + 1))  # 120 appels par minute et par clé
        if response.status_code in (401, 403):
            raise Stop("Picsou refuse la clé d'accès (révoquée, expirée, ou permission manquante : "
                       "accounts:read, accounts:write, transactions:write).")
        if response.status_code == 404 and path == "/mcp":
            raise Stop("le serveur MCP de Picsou est désactivé (MCP_ENABLED).")
        return response

    def _rpc(self, method: str, params: dict[str, Any] | None = None) -> Any:
        if self.session is None:
            init = self._post("/mcp", {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {
                "protocolVersion": "2025-03-26", "capabilities": {},
                "clientInfo": {"name": "picsou-sumeria", "version": "1"}}})
            if init.status_code != 200:
                raise Stop(f"Picsou a répondu {init.status_code} à l'ouverture de la session MCP.")
            self.session = init.headers.get("mcp-session-id")
            if not self.session:
                raise Stop("Picsou n'a pas ouvert de session MCP.")
            self._post("/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"},
                       {"mcp-session-id": self.session})
        self.next_id += 1
        response = self._post("/mcp", {"jsonrpc": "2.0", "id": self.next_id, "method": method,
                                       "params": params or {}}, {"mcp-session-id": self.session})
        if response.status_code != 200:
            raise Stop(f"Picsou a répondu {response.status_code} à {method}.")
        body = response.json()
        if "error" in body:
            raise Stop(f"Picsou : {body['error'].get('message')}")
        return body.get("result") or {}

    def tool(self, tool_name: str, /, **arguments: Any) -> Any:
        result = self._rpc("tools/call", {"name": tool_name, "arguments": arguments})
        text = "".join(part.get("text", "") for part in result.get("content") or [])
        if result.get("isError"):
            raise Stop(f"Picsou ({tool_name}) : {text}")
        try:
            return json.loads(text)
        except ValueError:
            return text

    def accounts(self) -> dict[int, dict[str, Any]]:
        data = self.tool("list_accounts")
        items = data.get("accounts", data.get("items", [])) if isinstance(data, dict) else data
        return {int(a["id"]): a for a in items if isinstance(a, dict) and "id" in a}

    def add(self, account_id: int, op: Operation) -> bool:
        response = self._post("/mcp/hooks/transactions", {
            "accountId": account_id, "date": op.date.isoformat(), "amount": op.amount,
            "description": op.description, "currency": "EUR", "idempotencyKey": op.key})
        if response.status_code == 201:
            return True
        if response.status_code == 200:
            return False
        if response.status_code == 404:
            raise Stop(f"Picsou ne trouve pas le compte n° {account_id} ({response.text[:120]}). "
                       "Retire sa ligne de server/state/sumeria.json pour que le prochain lancement en recrée un.")
        raise Stop(f"Picsou a refusé une opération du {op.date} ({response.status_code}) : {response.text[:300]}")


# --------------------------------------------------------------------------------------------
# Programme
# --------------------------------------------------------------------------------------------


def masked(text: Any) -> str:
    text = str(text or "")
    return text if len(text) <= 4 else "…" + text[-4:]


def ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError as exc:
        raise Stop("pas de terminal pour répondre. Lance la commande dans le Terminal.") from exc


def ask_code() -> str:
    for _ in range(3):
        code = "".join(ch for ch in ask("Code à 6 chiffres affiché dans l'app Sumeria : ") if ch.isdigit())
        if len(code) == 6:
            return code
        print("Il faut exactement 6 chiffres.")
    raise Stop("code non saisi.")


def link_accounts(sumeria_accounts: list[dict[str, Any]], picsou: Picsou | None,
                  state: dict[str, Any], dry_run: bool) -> None:
    links = state["accounts"]
    for account in sumeria_accounts:
        sid = str(account.get("id"))
        if sid in links:
            continue
        name = f"Sumeria – {account.get('name') or account.get('display_name') or sid}"
        kind = account_type(account)
        if dry_run:
            print(f"  [essai] créerait le compte manuel « {name} » ({kind}).")
            continue
        answer = ask(f"Créer dans Picsou le compte « {name} » ({kind}) ? [O/n] ").lower()
        if answer in ("n", "non", "no"):
            links[sid] = {"picsou_id": None, "skip": True}
            continue
        created = picsou.tool("create_manual_account", name=name, type=kind, currency="EUR", currentBalance=0)
        links[sid] = {"picsou_id": int(created["id"])}
        save_state(state)
        print(f"  Compte créé (n° {created['id']}).")


def make_picsou(base_url: str, key: str) -> Picsou:
    return Picsou(base_url, key)


def new_page(browser: Any) -> Any:
    return browser.new_context(locale="fr-FR", timezone_id="Europe/Paris").new_page()


def run(args: argparse.Namespace) -> int:
    from playwright.sync_api import sync_playwright

    phone = os.environ.get("SUMERIA_PHONE", "").strip()
    if not phone:
        raise Stop("numéro Sumeria manquant (SUMERIA_PHONE dans server/.env).")
    picsou = None
    if not args.dry_run:
        key = os.environ.get("PICSOU_SUMERIA_KEY", "").strip()
        if not key.startswith("psk_"):
            raise Stop("clé d'accès Picsou manquante (PICSOU_SUMERIA_KEY dans server/.env).")
        picsou = make_picsou(os.environ.get("PICSOU_INTERNAL_URL", "http://app:8080"), key)
        picsou.accounts()  # vérifie la clé avant de déranger Sumeria
    state = load_state()
    today = dt.datetime.now(dt.timezone.utc).date()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = new_page(browser)
            print("Connexion à Sumeria…")
            token = login(page, phone, ask_code)
            sumeria = Sumeria(page, token)
            accounts = [a for a in sumeria.accounts() if str(a.get("currency") or "EUR").upper() == "EUR"]
            if not accounts:
                raise Stop("Sumeria ne renvoie aucun compte en euros.")
            print(f"{len(accounts)} compte(s) Sumeria.")
            link_accounts(accounts, picsou, state, args.dry_run)

            for account in accounts:
                sid = str(account.get("id"))
                link = state["accounts"].get(sid) or {}
                if link.get("skip"):
                    continue
                emitter = str(account.get("emitter_id") or "")
                balance = to_float(account.get("balance"))
                name = account.get("name") or sid
                if not emitter:
                    print(f"« {name} » : pas d'identifiant d'historique, seul le solde est repris.")
                    items: list[dict[str, Any]] = []
                else:
                    # La première fois, tout l'historique : il sert aussi à vérifier le sens des montants.
                    last = link.get("synced")
                    since = (dt.date.fromisoformat(last) - dt.timedelta(days=OVERLAP_DAYS)) if last else None
                    items = sumeria.history(emitter, since)
                convention = link.get("convention")
                reason = "choisie lors de la première synchronisation"
                if not convention:
                    convention, reason = choose_convention(items, emitter, balance)
                floor = (today - dt.timedelta(days=args.days)) if not link.get("synced") else \
                    dt.date.fromisoformat(link["synced"]) - dt.timedelta(days=OVERLAP_DAYS)
                ops = operations(items, emitter, convention, floor)

                print(f"\n« {name} » ({account.get('type')}/{account.get('subtype')}, IBAN {masked(account.get('iban'))})")
                print(f"  solde Sumeria : {balance if balance is not None else '?'} €")
                print(f"  {len(items)} opérations lues, {len(ops)} à reprendre depuis le {floor:%d/%m/%Y}")
                print(f"  sens des montants : {convention} ({reason})")
                if args.dry_run:
                    sums = {k: round(sum(v), 2) for k, v in signed_amounts(items, emitter).items()}
                    statuses: dict[str, int] = {}
                    for item in items:
                        s = str(item.get("status") or "?").lower()
                        statuses[s] = statuses.get(s, 0) + 1
                    print(f"  sommes de l'historique : brut {sums['brut']} €, sens {sums['sens']} €")
                    print(f"  statuts : {statuses}")
                    continue

                picsou_id = int(link["picsou_id"])
                added = 0
                for op in ops:
                    added += picsou.add(picsou_id, op)
                if balance is not None:
                    # En dernier : le relevé du jour fixe le solde, quelles que soient les opérations.
                    picsou.tool("add_balance_snapshot", accountId=picsou_id, balance=round(balance, 2),
                                date=today.isoformat())
                link.update({"synced": today.isoformat(), "convention": convention})
                state["accounts"][sid] = link
                save_state(state)
                print(f"  {added} nouvelle(s) opération(s), solde mis à jour.")
        finally:
            browser.close()
    print("\nTerminé." if not args.dry_run else "\nEssai terminé : rien n'a été écrit dans Picsou.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Synchronise Sumeria vers Picsou.")
    parser.add_argument("--essai", dest="dry_run", action="store_true",
                        help="lit Sumeria et affiche ce qui serait fait, sans rien écrire")
    parser.add_argument("--jours", dest="days", type=int, default=365,
                        help="profondeur de la première reprise, en jours (365 par défaut)")
    args = parser.parse_args()
    try:
        return run(args)
    except Stop as stop:
        print(f"Erreur : {stop}", file=sys.stderr)
        return 1
    except Exception as exc:  # message court : les traces de Playwright recopient les en-têtes
        first = str(exc).splitlines()[0] if str(exc) else ""
        first = re.sub(r"Bearer\s+\S+", "Bearer …", first)
        print(f"Erreur inattendue ({type(exc).__name__}) : {first}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrompu.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
