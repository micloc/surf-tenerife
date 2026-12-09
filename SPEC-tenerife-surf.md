# Tenerife Surf Finder — specifica per Claude Code

> Come usarla: crea un repository GitHub vuoto, copia questo file come `SPEC.md`, apri Claude Code nella cartella e scrivi:
> **"Leggi SPEC.md e costruisci il progetto. Prima di scrivere codice verifica sulle docs di Open-Meteo i nomi dei modelli e delle variabili, poi fammi vedere il piano."**

---

## 1. Obiettivo

Un sito statico, leggibile dal telefono, che ogni 2 ore scarica le previsioni per Tenerife da più fonti, le incrocia con vento e marea e mi dice **dove surfare ora per ora**:

- i **10 spot migliori adesso**, ciascuno con voto e una nota che spiega il voto
- una **griglia ora per ora** (spot × ore di luce) per oggi, domani e i giorni successivi
- gli **orari delle maree** (alta e bassa) e la curva della giornata
- un indicatore di **affidabilità** quando i modelli non concordano

Utente: un surfista intermedio-avanzato in viaggio a Tenerife per un periodo breve (dicembre). La lingua dell'interfaccia è l'italiano. Tutti gli orari sono nel fuso **Atlantic/Canary**.

### Cosa NON fare
- Niente scraping di surf-forecast, Windguru, Surfline o Magicseaweed: i loro termini lo vietano e lo scraping si rompe.
- Niente backend, login o database: solo GitHub Actions e GitHub Pages.
- Niente chiamate a modelli AI a runtime: le note si generano dalle regole.

### Cosa renderebbe il progetto un fallimento anche se funziona
- Mostrare numeri falsamente precisi senza dire quando i modelli divergono.
- Una pagina con dati vecchi che sembrano freschi: se l'ultimo aggiornamento ha più di 3 ore, deve comparire un avviso ben visibile.
- Consigliare spot di notte o con onda fuori scala per lo spot.

---

## 2. Architettura

```
.github/workflows/update.yml   cron ogni 2h + workflow_dispatch
src/
  spots.yaml                   database degli spot (sezione 4)
  fetch.py                     scarica onda, vento, marea, alba e tramonto (con cache e retry)
  score.py                     calcola il voto ora per ora (sezione 5)
  tides.py                     estrae alta e bassa marea dalla serie oraria
  render.py                    genera site/index.html e site/data.json (Jinja2)
  templates/index.html.j2
tests/                         test su score, tides e parsing (con dati JSON di esempio salvati)
site/                          output, pubblicato con actions/deploy-pages
```

- Python 3.12, dipendenze minime: `requests`, `pyyaml`, `jinja2` e `pytest` per i test.
- Workflow: `schedule: cron "7 */2 * * *"` (in UTC; il minuto 7 evita il picco del minuto 0) più `workflow_dispatch`. Deploy con `actions/upload-pages-artifact` e `actions/deploy-pages`, senza commit dell'output.
- Ritardi di GitHub cron: possono arrivare a 10–30 minuti. Va bene, ma la pagina mostra sempre l'orario di generazione.
- Se una fonte fallisce, il run continua con le altre e la pagina mostra quali fonti mancano. Se falliscono tutte le fonti d'onda, il run non sovrascrive la pagina precedente.

---

## 3. Fonti dati (tutte gratuite e senza chiave)

**Verifica i nomi esatti di modelli e variabili sulle docs prima di usarli.** Quelli qui sotto sono indicativi.

### 3.1 Onda: Open-Meteo Marine API
`https://marine-api.open-meteo.com/v1/marine`

- Variabili orarie: `wave_height`, `wave_direction`, `wave_period`, `swell_wave_height`, `swell_wave_direction`, `swell_wave_period`, `swell_wave_peak_period`, `secondary_swell_wave_*`, `wind_wave_height`, `sea_level_height_msl`, `sea_surface_temperature`
- **Più modelli in parallelo**: `models=ecmwf_wam025,meteofrance_wave,ncep_gfswave025,dwd_ewam` (controlla i nomi). Lo script calcola la mediana tra i modelli e la dispersione, usata per l'affidabilità.
- `timezone=Atlantic/Canary`, `forecast_days=7`
- **Attenzione**: con la griglia di 5–25 km, i punti sulla costa possono restituire `null`. Per questo ogni spot ha un `model_point` **in mare aperto, 3–8 km al largo** nella direzione in cui guarda lo spot. Se un modello restituisce `null`, lo script lo esclude per quel punto. Raggruppa gli spot vicini sullo stesso `model_point` per ridurre le chiamate.

### 3.2 Vento: Open-Meteo Forecast API
`https://api.open-meteo.com/v1/forecast`

- `wind_speed_10m`, `wind_direction_10m`, `wind_gusts_10m`, `weather_code`, più `sunrise` e `sunset` giornalieri
- Più modelli: per esempio `ecmwf_ifs025`, `icon_seamless`, `gfs_seamless` e `meteofrance_seamless` (verifica quali coprono le Canarie). Usa la mediana e la dispersione.
- Il vento si prende sul **punto dello spot vicino alla costa**, non al largo: gli alisei sono deviati dal rilievo.
- Nota: sulle coste esposte di Tenerife i modelli tendono a sottostimare gli alisei da NE accelerati dal rilievo. Aggiungi un'avvertenza nelle note quando il vento da NE supera 20 km/h.

### 3.3 Marea
- Usa `sea_level_height_msl` dalla Marine API sul punto di Puerto de la Cruz (nord) e su quello di Los Cristianos (sud). Ricava alta e bassa marea (sezione 5.4).
- Facoltativo: confronto con le tabelle di marea di Puertos del Estado per Santa Cruz de Tenerife, se esiste un endpoint pubblico stabile. Altrimenti salta.

### 3.4 Dati reali dalle boe (facoltativo, se non si blocca)
- Puertos del Estado / PORTUS: boa di Tenerife Sud e boa di Gran Canaria. Se esiste un endpoint JSON accessibile senza chiave, mostra nella sezione "Adesso" altezza, periodo e direzione misurati, e un confronto con il modello ("il modello sovrastima di ~20%").
- Se non è facilmente accessibile, documentalo nel README e salta. Non bloccare il progetto per questo.

### 3.5 Avvisi (facoltativo)
- AEMET OpenData richiede una chiave API gratuita. Se la configuro come secret `AEMET_API_KEY`, mostra gli avvisi costieri attivi per Tenerife. Senza chiave, salta.

---

## 4. Database degli spot (`spots.yaml`)

**Coordinate ed esposizioni sono approssimative: verificale su una mappa e correggile.** Campi per ogni spot:

```yaml
- id: socorro
  name: Playa del Socorro
  area: Nord-ovest · Los Realejos
  lat: 28.388
  lon: -16.610
  model_point: [28.43, -16.64]   # al largo
  faces: 315                     # gradi: dove guarda lo spot (verso il mare)
  swell_window: [270, 30]        # direzioni dell'onda (da dove arriva) che entrano, in senso orario
  offshore_dir: 135              # direzione DA CUI soffia il vento ideale
  size_m: [0.8, 2.5]             # altezza dell'onda al largo con cui lavora (min, max)
  min_period: 9
  tide: mid                      # low | mid | high | any, oppure lista es. [low, mid]
  bottom: beach-reef             # beach | reef | point | beach-reef
  level: int-adv                 # beg | int | adv | int-adv | all
  notes: "Beach break potente con rocce, onde veloci e cave. Corrente forte con mareggiata grossa."
```

Spot di partenza (valori da verificare e calibrare):

| id | Nome | Zona | lat, lon (circa) | Guarda | Offshore da | Onda (m) | Marea | Fondo | Livello |
|---|---|---|---|---|---|---|---|---|---|
| almaciga | La Derecha de Almáciga | Nord-est · Anaga | 28.573, -16.205 | N 0° | S 180° | 0.8–2.5 | mid-high | reef | int-adv |
| benijo | Benijo | Nord-est · Anaga | 28.575, -16.188 | N 10° | S 190° | 0.6–2.0 | mid | beach-reef | int |
| roque | El Roque (Taganana) | Nord-est · Anaga | 28.570, -16.222 | N 350° | S 170° | 0.6–1.8 | mid | sandbar | int |
| bajamar | Bajamar (El Lobo / El Charco) | Nord-est · La Laguna | 28.553, -16.346 | NW 330° | SE 150° | 1.0–3.0 | mid-high | point/reef | adv |
| hidalgo | Punta del Hidalgo | Nord-est · La Laguna | 28.573, -16.330 | N 345° | S 165° | 1.0–3.0 | mid | point | adv |
| martianez | Playa de Martiánez | Nord · Puerto de la Cruz | 28.415, -16.540 | N 0° | S 180° | 0.6–2.0 | mid | beach-reef | all |
| jardin | Playa Jardín / Punta Brava | Nord · Puerto de la Cruz | 28.415, -16.560 | NW 330° | SE 150° | 0.6–2.0 | low-mid | beach | int |
| socorro | Playa del Socorro | Nord-ovest · Los Realejos | 28.388, -16.610 | NW 315° | SE 135° | 0.8–2.5 | mid | beach-reef | int-adv |
| chalet | El Chalet | Ovest · Alcalá (Guía de Isora) | 28.205, -16.830 | W 280° | E 100° | 0.8–2.5 | mid-high | reef | int-adv |
| puntablanca | Punta Blanca (K16) | Ovest · Alcalá | 28.190, -16.825 | W 265° | E 85° | 0.8–2.5 | mid | reef | int-adv |
| gigantes | Los Gigantes | Ovest | 28.244, -16.842 | W 270° | E 90° | 0.5–1.5 | mid | beach | int |
| izquierda | La Izquierda (Spanish Left) | Sud-ovest · Las Américas | 28.062, -16.733 | SW 225° | NE 45° | 0.8–2.5 | mid-high | reef | adv |
| cartel | La Derecha del Cartel | Sud-ovest · Las Américas | 28.065, -16.736 | SW 230° | NE 50° | 0.8–2.2 | mid | reef | int-adv |
| conquistador | El Conquistador / Playa de Troya | Sud-ovest · Las Américas | 28.071, -16.735 | SW 240° | NE 60° | 0.4–1.5 | mid | beach-reef | beg-int |
| palmeras | Las Palmeras | Sud-ovest · Las Américas | 28.068, -16.734 | SW 235° | NE 55° | 0.5–1.8 | mid | reef | int |
| fitenia | La Fitenia | Sud-ovest · Las Américas | 28.057, -16.729 | S 200° | N 20° | 0.6–2.0 | mid | reef | int-adv |
| galletas | Las Galletas | Sud · Arona | 28.007, -16.660 | S 180° | N 0° | 0.5–1.8 | mid | reef | int |
| medano | El Médano | Sud-est · Granadilla | 28.045, -16.535 | SE 135° | NW 315° | 0.5–1.8 | any | beach-reef | int |
| poris | Poris de Abona | Est · Arico | 28.160, -16.430 | E 100° | W 280° | 0.5–1.5 | mid | beach | int |
| igueste | Igueste de San Andrés | Est · Santa Cruz | 28.530, -16.155 | E 80° | W 260° | 0.6–2.0 | mid | reef | int-adv |

Altri spot presenti su surf-forecast e da localizzare prima di aggiungerli: Fuero de la Bajeta, La Machacona, Las Conchas, Los dos Hermanos, Derecha de la Caleta, El Arenal. Aggiungili solo dopo aver verificato posizione ed esposizione.

**Regole sulla direzione dell'onda (importante):**
- Il sud-ovest (Las Américas, Fitenia) in inverno riceve le mareggiate da **NW/W che girano attorno all'isola**: l'esposizione effettiva è più ampia di quella geometrica, ma l'onda arriva più piccola. Modella questo con `swell_window` ampia e un fattore di riduzione (`wrap_factor: 0.5–0.7`) per le direzioni ai bordi della finestra.
- Mareggiate da S/SSW (onde lunghe dall'Atlantico del Sud): entrano piene a sud e sud-ovest, quasi nulle a nord.

---

## 5. Algoritmo di voto (`score.py`)

Per ogni spot e ogni ora di luce (da alba − 30 min a tramonto + 15 min) calcola un voto **0–10** come prodotto di fattori tra 0 e 1, più un bonus legato al periodo. Tutti i parametri vanno messi in un `config.yaml` per calibrarli facilmente.

### 5.1 Onda efficace allo spot
Per ogni componente (swell primario, swell secondario, onda da vento):
- `dir_factor`: 1 se la direzione è dentro la finestra centrale (±30° da `faces`), poi scende linearmente fino a `wrap_factor` sui bordi di `swell_window`, 0 fuori finestra.
- `H_eff = sqrt(Σ (H_i · dir_factor_i)²)`
- Il periodo pesa sull'energia: `energy = H_eff² · T`. Mostra l'energia ma usa `H_eff` per il confronto con `size_m`.
- L'onda da vento con periodo < 7 s pesa la metà: è disordinata.

### 5.2 Fattore misura
- 0 sotto `size_m.min · 0.6`, rampa fino a 1 tra il minimo e il centro dell'intervallo, 1 fino al massimo, poi scende a 0 a `size_m.max · 1.4` ("fuori scala").
- Se `T < min_period`, moltiplica per 0.6.

### 5.3 Fattore vento
- `Δ` = differenza angolare tra la direzione da cui viene il vento e `offshore_dir`.
- Velocità < 6 km/h → **glassy**: 1.0 qualunque sia la direzione.
- Offshore (Δ < 45°): 1.0 fino a 25 km/h, poi cala (troppo forte, difficile entrare nell'onda).
- Cross-offshore (45–80°): 0.85. Cross (80–110°): da 0.6 a 0.3 al crescere della velocità.
- Onshore (Δ > 110°): 0.5 sotto 10 km/h, 0.2 sopra 20 km/h.
- Raffiche > 1.6 × velocità media: −10%.

### 5.4 Marea
- `tides.py`: dalla serie oraria `sea_level_height_msl` interpola con una spline (o una parabola sui 3 punti attorno all'estremo) per trovare **orario e altezza** di alta e bassa marea al minuto.
- Fase normalizzata 0–1 tra la bassa e l'alta del ciclo in corso, più la tendenza (salente o calante).
- `low` = fase < 0.33, `mid` = 0.33–0.66, `high` = > 0.66. Fattore 1.0 se la fase corrisponde a quella preferita dallo spot, 0.75 se è adiacente, 0.5 se opposta. `any` = 1.0.
- Marea salente su spot di reef: bonus +5%.

### 5.5 Voto finale e affidabilità
- `score = 10 · size · wind · tide · dir_quality`, con `dir_quality` = media pesata dei `dir_factor` e bonus periodo `min(1.15, 0.85 + T/60)`. Limita il risultato a 10.
- **Affidabilità**: coefficiente di variazione tra i modelli d'onda (e d'intervallo per il vento). Alta (< 15%), media (15–30%), bassa (> 30%). Con affidabilità bassa mostra un'icona e non alzare il voto.
- Filtro di livello: in alto nella pagina un selettore (tutti / principiante / intermedio / avanzato), salvato in `localStorage`. Il ranking si ricalcola lato client da `data.json`.

### 5.6 Note generate
Per ogni spot e ora, una frase breve costruita dai fattori, per esempio:
> "1,4 m a 14 s da NW, piena esposizione · vento E 12 km/h offshore · marea media salente (alta alle 15:42). Modelli concordi."

Avvertenze automatiche:
- "fuori scala per lo spot" se l'onda supera il massimo
- "solo esperti, reef basso con bassa marea" per i reef con preferenza `high` quando la marea è bassa
- "possibili alisei più forti del previsto" quando il vento da NE supera 20 km/h
- "modelli in disaccordo" quando l'affidabilità è bassa

Più la nota fissa dello spot presa da `spots.yaml`.

---

## 6. Pagina (`index.html`)

Mobile first (360–430 px), un solo file con CSS e JS inline, nessuna libreria esterna obbligatoria. Tema chiaro e scuro con `prefers-color-scheme`. Il JS legge `data.json` dallo stesso sito.

Ordine delle sezioni:
1. **Testata**: "Surf Tenerife", orario dell'ultimo aggiornamento ("aggiornato 14:07, prossimo ~16:07") e **avviso rosso se ha più di 3 ore**. Selettore del livello.
2. **Adesso**: classifica dei **10 spot migliori** per l'ora corrente. Ogni riga ha nome, zona, barra del voto, onda (m / s / direzione con freccia), vento (km/h, freccia, etichetta offshore/cross/onshore), fase di marea, affidabilità e nota. Tocca una riga per espanderla e vedere la nota fissa e un link a Google Maps (`https://maps.google.com/?q=lat,lon`).
3. **Il piano di oggi**: per ogni fascia di 2 ore (alba–9, 9–11, 11–13, 13–15, 15–17, 17–tramonto), lo spot consigliato e due alternative. È la risposta veloce alla domanda "dove vado e quando".
4. **Griglia ora per ora**: righe = spot (ordinati per voto massimo del giorno), colonne = ore di luce, celle colorate per voto, con il numero dentro. Schede per Oggi, Domani e i giorni successivi fino a 6. Scorrimento orizzontale con la prima colonna fissa.
5. **Maree**: curva della giornata in SVG con alte e basse etichettate (ora e altezza), nord e sud separati se differiscono di più di 15 minuti.
6. **Situazione generale**: mareggiate principali (altezza, periodo, direzione, mediana dei modelli), vento, temperatura dell'acqua, dati delle boe se disponibili.
7. **Fonti e note**: elenco delle fonti usate in questo run (con quelle fallite), metodo in due righe e disclaimer ("stima automatica, verifica sempre in spiaggia").

Aggiungi `manifest.json` e un'icona, così la pagina si può aggiungere alla schermata home come app.

---

## 7. Test e accettazione

- Test unitari su: differenza angolare (casi attorno a 0°/360°), `dir_factor`, estrazione delle maree (serie sinusoidale sintetica con estremi noti al minuto), fattore vento, gestione dei `null` di un modello.
- Fixture: salva una risposta reale di ciascuna API in `tests/fixtures/` e fai girare tutta la pipeline offline.
- **Controllo di plausibilità** prima del deploy: con un'onda da NW di 1,2 m a 14 s e vento da E, nella top 5 devono comparire spot dell'ovest o del nord-ovest (El Chalet, Punta Blanca, Socorro). Con un'onda da SSW di 0,7 m a 16 s, la top 5 deve stare a Las Américas o al sud. Scrivili come test.
- Accettazione: il workflow gira manualmente con successo, la pagina si apre su GitHub Pages da telefono, il ranking ha senso confrontato con surf-forecast per 2–3 giorni, e i parametri si possono calibrare solo da `config.yaml`.

## 8. Cosa lascio decidere a chi costruisce
- Struttura interna del codice, nomi delle funzioni, aspetto grafico (sobrio, leggibile al sole, contrasto alto).
- Scelta dei modelli disponibili se alcuni nomi non esistono più.
- Come raggruppare i `model_point`.

## 9. README
Spiega: come avviare un run manuale, come aggiungere o correggere uno spot, come calibrare i parametri, quali fonti sono attive, e che i cron di GitHub si disattivano dopo 60 giorni senza attività sul repo (basta un commit o un run manuale per riattivarli).
