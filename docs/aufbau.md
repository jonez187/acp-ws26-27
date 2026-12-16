# Aufbau

Das Frontend (React) zeigt an, das Backend (FastAPI) rechnet und speichert in SQLite.

```mermaid
flowchart LR
    Datei[Datei] --> Import
    Garmin[Garmin Connect] --> Import
    Import --> DB[(SQLite)]
    DB --> Einordnung["Einordnung: locker, hart, lang"]
    Einordnung --> Regeln
    Regeln --> Heute["Seite Heute"]
    Regeln -. Zusammenfassung .-> KI["KI (optional)"]
    KI -. Erklärung oder Wahl .-> Heute
```

1. **Import** ([activity_import/](../backend/app/activity_import)): liest die Datei aus, erkennt Duplikate an der Startzeit und speichert den Lauf mit seinen Messpunkten. Läufe von Garmin nehmen denselben Weg.
2. **Einordnung** ([training.py](../backend/app/coach/training.py)): bestimmt bei jedem Aufruf neu, ob ein Lauf locker, hart oder lang war. Grundlage sind Intervalle, Puls, Pace und Dauer.
3. **Regeln** ([rules.py](../backend/app/coach/rules.py)): werden von oben geprüft, die erste passende ergibt die Empfehlung. Gleiche Daten führen immer zur gleichen Empfehlung.
4. **KI** ([explanation.py](../backend/app/coach/explanation.py), [note_ai.py](../backend/app/coach/note_ai.py)): erklärt die Empfehlung oder wählt nach einem Hinweis an den Coach eine Einheit, die die Regeln erlauben. Ohne KI oder bei einem Fehler gilt das Ergebnis der Regeln.

Details stehen im Wiki: [Trainingslogik](../../../wiki/Trainingslogik) und [KI im Coach](../../../wiki/KI-im-Coach). Alle Endpunkte zeigt die laufende App unter http://127.0.0.1:8000/docs.
