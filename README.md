# Deelauto's in de GMR

Kaart met alle deelauto's en autodeelinitiatieven in de Groene Metropoolregio Arnhem-Nijmegen.
Live op https://gedragsbeweging.nl/deelautogmr (via Netlify doorgegeven vanuit GitHub Pages).

- `index.html`: de kaart (Leaflet + PDOK-achtergrondkaart). Leest `data.json`.
- `data.json`: alle auto's met prijs en link. Wordt op de 1e van elke maand automatisch bijgewerkt door de GitHub Action `Deelautodata bijwerken`.
- `scrape/scrape.py`: haalt MyWheels, SnappCar en Greenwheels op.
- `scrape/initiatieven.json`: bewonersinitiatieven, met de hand bijhouden.
- `scrape/gemeenten.json`: gemeentegrenzen (PDOK).

Handmatig bijwerken: tab Actions → Deelautodata bijwerken → Run workflow.
