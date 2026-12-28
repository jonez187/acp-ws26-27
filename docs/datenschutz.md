# Daten und Datenschutz

**Lokal:** Alles liegt in einer SQLite-Datei auf dem eigenen Rechner (`backend/data/`, nicht im Repo): Profil, Läufe mit Messpunkten (auch GPS und Puls), Rückmeldungen, Texte der KI und Einstellungen. Die Datei ist nicht verschlüsselt. Importierte Originaldateien werden nicht aufbewahrt. „Fühl mich nicht gut“ speichert nur, von wann bis wann die Pause dauert, nicht den Grund. An die KI geht davon höchstens, dass es eine Pause gab und wie lange, nie warum. Im Profil lassen sich alle Daten löschen.

**KI:** Sie bekommt nur eine Zusammenfassung als Text: Ziel, Empfehlung mit Begründung und den Umfang der Woche. Ein Hinweis an den Coach geht im Wortlaut mit, aber erst nach Einwilligung, und wird nur für seinen Tag gespeichert. Dateien, Messpunkte, Orte und Namen von Läufen gehen nie an die KI. Im Profil lässt sie sich ausschalten. Genaue Liste: [KI im Coach](../../../wiki/KI-im-Coach).

**Karte:** Die Strecke wird normalerweise nur gezeichnet, ohne Dienst von außen. Die echte Karte ist zuerst aus. Erst nach Einwilligung und einem Klick beim Lauf lädt der Browser Kartenkacheln von OpenStreetMap. Der Dienst erfährt dabei die IP-Adresse und die Gegend des Laufs, aber nicht die Strecke selbst. Die Wahl gilt pro Browser und lässt sich im Profil zurücknehmen.

**Garmin:** Der persönliche Schlüssel wird verschlüsselt in der Datenbank gespeichert und nie wieder angezeigt. Der Schlüssel zum Entschlüsseln liegt getrennt davon in `secret.key` neben der Datenbank oder in `RUNNING_COACH_SECRET`. „Trennen“ löscht den Garmin-Schlüssel, die Läufe bleiben.
