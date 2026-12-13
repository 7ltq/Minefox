# Lutra 0.11 – lokaler Prüfstand

Geprüft am 12. Dezember 2026 unter Windows x64. Grundlage ist `08676b5` aus `development/private-session`, mit den lokalen Änderungen auf `improve/usable-browser`. Es wurde nichts zu GitHub gepusht.

## Automatische Prüfungen

| Prüfung | Ergebnis |
| --- | --- |
| `cargo test --locked --workspace` | 39 Tests bestanden: 35 im Browser-Kern, 4 im Ressourcenmodul |
| `cargo clippy --locked --workspace --all-targets -- -D warnings` | Bestanden, ohne Warnungen |
| Nativer Release-Build mit Rust 1.97.1, Servo 0.7.0 und LLVM 20.1.8 | Bestanden; Windows-Linker meldet die erzeugte Importbibliothek |
| Gepackte EXE: `--check-config` | Engine-Konfiguration und temporäre Verzeichnisbereinigung bestanden |
| Gepackte EXE: `--smoke-startup` | Fenster, Grafik, erste Darstellung und reguläres Beenden bestanden |
| Gepackte EXE: `--smoke-render` | Lokales HTML geladen, erwarteter Titel, Ladeabschluss und dargestellter Frame bestätigt |
| ZIP-Prüfung | Alle 7 enthaltenen Dateien stimmen per SHA-256 mit dem geprüften Paketordner überein |
| `git diff --check` | Bestanden |

Die Workspace-Prüfungen umfassen den Browser-Kern und den alten UI-Prototyp. Die getrennte native Anwendung wurde durch den Release-Build und die Laufzeitprüfungen geprüft. Die Smoke-Prüfungen beweisen keine Pixelkorrektheit; die Oberfläche wurde zusätzlich im echten Fenster angesehen.

## Im Windows-Fenster geprüft

- Startseite mit dem vorhandenen Otter-Logo, dunkle und helle Darstellung.
- Einfügen in die Adressleiste, vollständige Auswahl durch Ctrl+L und anschließende Navigation.
- `https://example.com/` und eine DuckDuckGo-Suche nach „Servo browser“ einschließlich sichtbarer Suchergebnisse.
- Zurück/Vorwärts mit Alt+Links/Rechts, Scrollen und Seitenzoom auf 110 Prozent.
- Neuer Tab ohne Bildreste der vorherigen Webseite; Wechsel mit Ctrl+1 erhält die bestehende Seite und ihren Zoom.
- Offline-Testseite: Texteingabe und Apply, Auswahl von Option B, JavaScript-Alert und dessen Schließen.
- Offline-Testseite: Anforderung eines neuen Fensters, browserseitige Bestätigung und geladener zusätzlicher Tab.
- Lesezeichen per Ctrl+D, Liste per Ctrl+B, Beenden und Wiederfinden des Lesezeichens nach Neustart.
- Darstellung auf Hell umgestellt, im JSON gespeichert und nach Neustart wieder geladen.
- Physisches Verkleinern des Fensters auf ungefähr 710 × 522 Pixel, Startseite und Lesezeichen-Seitenleiste geprüft. Die Startseite ist bei geringer Höhe scrollbar.
- F11-Vollbild und Rückkehr zur Adressleiste mit Ctrl+L.
- Ablehnung einer HTTP-Adresse mit sichtbarer Fehlermeldung.

Alle interaktiven Profilprüfungen verwendeten `qa-artifacts/profile`, getrennt vom normalen Benutzerprofil. Der Profilinhalt enthält Einstellungen und das ausdrücklich gesetzte Test-Lesezeichen, keine serialisierte Verlaufsliste oder offenen Tabs.

## Korrigierte Fehler

Die Oberfläche war auf `main` noch ein Starter für getrennte Vorschaufenster. Der native Entwicklungszweig bildet jetzt die lokale Grundlage, und `build.bat` baut den tatsächlichen Browser.

Auswahlfelder wurden beim Öffnen sofort wieder geschlossen, weil Lutra die WebView unscharf schaltete. Website-Steuerungen behalten jetzt den Engine-Fokus, während Lutra weitere Seiteneingaben abfängt. Fehlende Windows-Zwischenablage-Unterstützung verhinderte das Einfügen in Browserfelder; die Oberfläche hat jetzt die erforderliche Anbindung.

Leere Tabs zeichneten über den letzten Webseiten-Frame. Die lokale Startseite deckt diesen nun vollständig ab. Navigationssymbole werden als Linien gezeichnet, statt von fehlenden Schriftzeichen abhängig zu sein. Einstellungen und Lesezeichen werden atomar lokal gespeichert, mit Validierung beim Laden. Beschädigte oder neuere Profilformate werden nicht überschrieben.

## Grenzen

Kein vollständiger Website-, Medien-, Download-, IME-, Touchpad-, DPI- oder Sicherheitstest. Andere Grafiktreiber und Rechner wurden nicht geprüft. Servo bleibt experimentell; es gibt keine verifizierte Sandbox oder Site-Isolation und keine Anonymitätsgarantie. Hintergrundseiten werden nicht automatisch vollständig suspendiert. Diese Prüfung enthält keinen Browser-Benchmark.

Die Servo-Smoke-Logs enthalten nicht fatale Warnungen, unter anderem beim Beenden des Speicherprofilers. Beide Prozesse endeten mit Exit-Code 0 und erreichten ihre Prüfmarken.

Ein zusätzlicher interaktiver Prozessstart mit dem CLI-Schalter `--temporary` wurde von der automatischen Ausführungsprüfung ohne nähere Begründung abgelehnt. Dieser separate Ablauf wurde daher nicht interaktiv geprüft. Die beiden Smoke-Modi verwenden denselben deaktivierten Profilspeicher intern. Die CLI-Verdrahtung wurde im Quelltext geprüft.

## Paket

Datei: `dist/Lutra-0.11.0-windows-x64.zip`, 48.756.695 Bytes.

SHA-256: `684b87b417a5ac452640401286ca937f158a5ec99e783d932b0c637a824a58e9`.

Direkt startbare entpackte Fassung: `dist/Lutra/Lutra.exe`. Benötigte DLLs liegen daneben. Lokale Rohprotokolle liegen in `startup-logs/`, `qa-artifacts/` und den ignorierten Build-Logs; sie sind nicht Teil des Windows-Pakets.
