import SwiftUI

/// Aide-mémoire de l'installation : quelle banque se met à jour comment, et les commandes utiles.
struct MemoView: View {
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                Text("Mémo Picsou").font(.largeTitle.bold())

                section("Mes comptes", rows: [
                    ("building.columns", "La Banque Postale (et assurance vie), Bourse Direct, Trade Republic",
                     "Tableau de bord → Synchroniser."),
                    ("globe.europe.africa", "Danske Bank",
                     "Tableau de bord → Synchroniser. Tous les 90 à 180 jours, reconnecter la banque (Synchronisation → Banques), depuis cette app, pas un navigateur."),
                    ("iphone", "Sumeria",
                     "Terminal : scripts/picsou sumeria, puis le code affiché dans l'app Sumeria. Si ça bloque, attendre 15 minutes."),
                    ("chart.line.uptrend.xyaxis", "PEA EasyBourse",
                     "Compte manuel : ajouter un Achat ou une Vente à chaque ordre. Les cours se mettent à jour seuls."),
                    ("person.3", "Lendopolis",
                     "Compte manuel : mettre à jour le solde de temps en temps."),
                ])

                section("Commandes (Terminal, dans ~/Documents/DEV/picsou)", rows: [
                    ("play.circle", "scripts/picsou start · stop · status", "Démarrer, arrêter, état."),
                    ("stethoscope", "scripts/picsou doctor", "Vérifier l'installation et la sécurité."),
                    ("lock.doc", "scripts/picsou backup", "Sauvegarde chiffrée, une fois par mois."),
                    ("hammer", "scripts/picsou build", "Reconstruire Picsou avec le correctif local."),
                    ("macwindow", "scripts/picsou app", "Reconstruire cette app."),
                ])

                section("À ne pas oublier", rows: [
                    ("exclamationmark.triangle", "Nouvelle version de Picsou",
                     "Ne pas lancer scripts/picsou update seul : le correctif local (La Banque Postale, Danske en SEK, soldes en devise) doit être adapté à chaque version."),
                    ("arrow.up.doc", "Après chaque changement",
                     "git add -A && git commit -m \"…\" && git push (dépôt privé ; server/.env et server/state/ ne partent pas)."),
                    ("xmark.octagon", "Finary",
                     "Inutilisable : Finary bloque les connexions automatiques (bot_detected). Ne pas réessayer."),
                    ("key", "Identifiants",
                     "Les mots de passe bancaires ne sont jamais enregistrés. La clé d'accès Sumeria est dans server/.env."),
                ])
            }
            .padding(28)
            .frame(maxWidth: 720, alignment: .leading)
        }
        .frame(minWidth: 560, minHeight: 520)
        .textSelection(.enabled)
    }

    private struct Row: Identifiable {
        let icon: String, name: String, detail: String
        var id: String { name }
    }

    private func section(_ title: String, rows: [(String, String, String)]) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(title).font(.title3.weight(.semibold))
            ForEach(rows.map { Row(icon: $0.0, name: $0.1, detail: $0.2) }) { row in
                HStack(alignment: .firstTextBaseline, spacing: 12) {
                    Image(systemName: row.icon).frame(width: 22).foregroundStyle(.secondary)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(row.name).font(.body.weight(.medium))
                        Text(row.detail).font(.callout).foregroundStyle(.secondary)
                    }
                }
            }
        }
    }
}

/// Aide → Mémo Picsou (⌘?).
struct MemoCommand: View {
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        Button("Mémo Picsou") {
            openWindow(id: "memo")
            NSApp.activate()
        }
        .keyboardShortcut("?", modifiers: .command)
    }
}
