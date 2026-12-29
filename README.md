# AI Running Coach

Ein KI-gestützter Running Coach, der absolvierte Laufeinheiten analysiert und individuelle Trainingsempfehlungen für die nächsten Einheiten erstellt.

## Projektziel

Ziel des Projekts ist die Entwicklung eines Prototyps, der Läufer*innen dabei unterstützt, ihr Training besser zu verstehen und auf Basis ihrer tatsächlichen Trainingsaktivitäten anzupassen.

Dazu werden Trainingsdaten importiert, ausgewertet und für individuelle Trainingsempfehlungen verwendet.

## Funktionen

- **Import** von Läufen aus FIT-, GPX- und TCX-Dateien (auch als ZIP oder GZ) oder direkt aus Garmin Connect
- **Heute:** Empfehlung für die nächste Einheit mit Begründung, Rückmeldung zum Tag, Hinweis an den Coach (mit KI) und Vorschau auf die Woche
- **Aktivitäten:** alle Läufe mit Suche und Detailseite (Strecke, auf Wunsch auf einer echten Karte, Verläufe, Splits)
- **Fortschritt:** Trainingsumfang pro Woche und Bestzeiten von 400 m bis 50 km
- **Profil:** Ziel, maximale Herzfrequenz, KI, Garmin und Daten löschen

## Technologie

| Bereich | Technik |
|---|---|
| Frontend | React + TypeScript (Vite) |
| Backend | Python, FastAPI |
| Datenbank | SQLite über SQLAlchemy |
| KI (optional) | Groq mit `gpt-oss-120b`, über eine OpenAI-kompatible Schnittstelle |
| Karte (optional) | Leaflet mit Kacheln von OpenStreetMap |
| Garmin (optional) | Personal API von Garmin Connect |
| Tests | pytest |

## Projektstruktur

```
├── backend/app/
│   ├── activity_import/   liest Dateien aus und speichert Läufe
│   ├── coach/             ordnet Läufe ein und bestimmt die Empfehlung
│   └── routers/           API-Endpunkte
├── frontend/src/          React-Anwendung (pages/, components/, api/)
├── docs/                  technische Dokumentation
└── tests/                 Backend-Tests (pytest)
```

## Lokal starten

**Voraussetzungen:** Python ≥ 3.10, Node.js 20.19+ oder ≥ 22.12

### Einmalig einrichten

```bash
# Backend
cd backend
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env

# Frontend (in einem zweiten Terminal)
cd frontend
npm install
```

Die Datei `backend/.env` muss vorhanden sein, sonst startet das Backend mit dem Befehl unten nicht. Alle Werte darin sind optional, die Datei nie committen:

- `AI_API_KEY`: Schlüssel von Groq. Ohne ihn läuft die App ohne KI, es gilt die Begründung der Regeln.
- `AI_BASE_URL`, `AI_MODEL`: anderer Anbieter oder anderes Modell, z. B. Ollama lokal.
- `RUNNING_COACH_SECRET`: Schlüssel, mit dem der Garmin-Schlüssel verschlüsselt wird. Ohne Angabe legt die App selbst einen an.

Garmin wird nicht hier, sondern in der App unter „Profil“ verbunden.

Nach einem `git pull` mit neuen Abhängigkeiten `pip install -r requirements-dev.txt` bzw. `npm install` erneut ausführen.

### Starten (je ein Befehl, zwei Terminals)

```bash
# Terminal 1 – Backend (im Ordner backend/, virtuelle Umgebung aktiv)
uvicorn app.main:app --reload --env-file .env

# Terminal 2 – Frontend (im Ordner frontend/)
npm run dev
```

Danach http://localhost:5173 öffnen. Ob Backend und Datenbank laufen, zeigt http://127.0.0.1:8000/api/health.

- Das Backend läuft auf http://127.0.0.1:8000, die API-Doku liegt unter http://127.0.0.1:8000/docs.
- Das Frontend leitet alle Anfragen an `/api` an das Backend weiter.
- Die SQLite-Datenbank wird beim ersten Start automatisch unter `backend/data/running_coach.db` angelegt (nicht im Repo). Ein anderer Pfad lässt sich über die Umgebungsvariable `RUNNING_COACH_DB_PATH` setzen.

### Tests

```bash
# Backend: im Hauptverzeichnis, virtuelle Umgebung des Backends aktiv
pytest

# Frontend: im Ordner frontend/
npm run lint
npm run build
```

## Dokumentation

- [Aufbau](docs/aufbau.md): vom Import zur Empfehlung
- [Daten und Datenschutz](docs/datenschutz.md)
- [GitHub Wiki](../../wiki): Vision, Backlog, Sprints, Trainingslogik

## Projektkontext

Das Projekt entsteht im Rahmen des Agile Co-Creation Project (ACP) im Wintersemester 2026/27.
