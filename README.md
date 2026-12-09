# Surf Canarie (Tenerife e Fuerteventura)

Sito statico per telefono che ogni 2 ore scarica onda, vento e marea per **Tenerife e Fuerteventura** da più modelli Open-Meteo e dice **dove surfare ora per ora**: i 10 spot migliori adesso (in lista o su mappa con slider orario), il piano di oggi e di domani a fasce di 2 ore, una griglia oraria per 7 giorni, le maree e quanto i modelli concordano. L'isola si sceglie in alto; l'indirizzo `…/#fuerteventura` apre direttamente quell'isola.

Tutto gira su GitHub Actions e GitHub Pages: niente server, niente chiavi API.

## Come metterlo online (una volta)

1. Crea un repository GitHub vuoto e carica questa cartella.
2. In **Settings → Pages**, alla voce *Build and deployment* scegli **Source: GitHub Actions**.
3. In **Actions** apri *Aggiorna previsioni* e premi **Run workflow**. Dopo 1–2 minuti la pagina è su `https://<utente>.github.io/<repo>/`.
4. Dal telefono: apri la pagina e scegli "Aggiungi alla schermata Home".

## Run manuale

- **Su GitHub:** Actions → *Aggiorna previsioni* → *Run workflow*.
- **In locale:**
  ```
  pip install -r requirements.txt
  python -m src.main                 # scarica e genera site/
  python -m http.server 8765 -d site # poi apri http://localhost:8765
  ```
- **Una sola isola:** `python -m src.main --island fuerteventura`
- **Offline**, dai dati salvati: `python -m src.main --offline tests/fixtures`
- **Aggiornare le fixture** con una risposta reale: `python -m src.main --record tests/fixtures`
- **Test:** `python -m pytest -q`

I cron di GitHub hanno ritardi di 10–30 minuti; la pagina mostra sempre l'ora di generazione e un **avviso rosso se i dati hanno più di 3 ore**.

**Attenzione:** GitHub disattiva i workflow pianificati dopo 60 giorni senza attività sul repository. Per riattivarli basta un commit o un run manuale.

## Aggiungere un'isola

In `src/config.yaml`, sotto `islands:`, aggiungi un blocco con `name`, `spots` (file in `src/spots/`), `model_points` (3–8 km al largo, uno per tratto di costa) e due `tide_stations` (`north` e `south`). Poi crea il file degli spot. Il selettore nella pagina e il workflow la prendono in automatico; i test `test_spots_file_is_consistent` e `test_model_points_are_in_front_of_their_spots` controllano la configurazione di ogni isola.

## Aggiungere o correggere uno spot

Gli spot sono in [`src/spots/tenerife.yaml`](src/spots/tenerife.yaml) e [`src/spots/fuerteventura.yaml`](src/spots/fuerteventura.yaml). Campi principali:

| campo | significato |
|---|---|
| `lat`, `lon` | posizione dello spot (link a Google Maps e punto del vento) |
| `coords` | `osm` se presa da OpenStreetMap, `approx` se è una stima da verificare |
| `model_point` | punto al largo da cui si prende l'onda (definiti in `config.yaml`) |
| `faces` | dove guarda lo spot, in gradi verso il mare |
| `swell_window` | direzioni da cui l'onda entra, `[inizio, fine]` in senso orario |
| `wrap_factor` | quanta onda resta ai bordi della finestra (onda che gira attorno all'isola); predefinito 0,4 |
| `offshore_dir` | direzione **da cui** soffia il vento ideale |
| `size_m` | altezza dell'onda (allo spot) con cui lavora: `[min, max]` |
| `min_period` | sotto questo periodo il fattore misura vale ×0,6 |
| `tide` | `low`, `mid`, `high`, `any` oppure una lista, es. `[mid, high]` |
| `bottom`, `level` | fondo (`beach`, `reef`, `point`, `beach-reef`) e livello (`beg`, `int`, `adv`, `int-adv`, `beg-int`, `all`) |

Per uno spot nuovo, se nessun `model_point` esistente sta davanti alla sua costa, aggiungine uno in `config.yaml` 3–8 km al largo. Il test `test_model_points_are_in_front_of_their_spots` controlla che ogni punto sia davanti ai suoi spot.

**Fuerteventura (32 spot):** nord (Corralejo, Lobos, Majanicho), El Cotillo, costa ovest (Esquinzo, Jarugo, Garcey, La Pared), Jandía e la costa est delle dune, da surfmarket.org e thesurfatlas.com; più Rocky Point, Suicides, Mejillones, Mechihonas, Yarro, Spew Pits, Glass Beach, Sotavento e Las Salinas dall'elenco di surf-forecast.com. Non inseriti per posizione incerta: La Concava, La Caleta. Molte coordinate del nord sono stimate (`coords: approx`).

**Tenerife (27 spot):** i 20 della spec iniziale più La Bajeta, Playa del Arenal (Punta del Hidalgo), El Bollullo, Los Patos, La Caleta (Adeje), La Tejita e La Machacona, verificati su surfmarket.org e thesurfatlas.com; più Los Dos Hermanos, Playa de Las Gaviotas e Las Conchas dall'elenco di surf-forecast.com (30 spot).

Il campo `sf` di uno spot è lo slug della sua scheda su surf-forecast.com (`/breaks/<sf>`): la pagina mostra il link "Previsione su surf-forecast" nel dettaglio e sulla mappa. Senza `sf` il link porta alla pagina dell'isola (`surf_forecast` in config.yaml). surf-forecast si legge solo a mano: il programma non scarica nulla da lì.

**Energia:** il riquadro mostra la potenza dell'onda allo spot, P ≈ 0,49 · H² · T in kW per metro di fronte (verde da 8, giallo da 3). È una stima in acqua profonda e non coincide con la scala in kJ di surf-forecast.
**Da localizzare prima di aggiungerli:** Las Conchas, Los dos Hermanos e San Borondón: le fonti non danno una posizione certa.
**Coordinate da verificare** (`coords: approx`): almaciga, bajeta, arenal_hidalgo, martianez, patos, gigantes, chalet, caleta, gli spot di Las Américas, galletas, machacona, medano.

## Calibrare i parametri

Tutti i numeri dell'algoritmo sono in [`src/config.yaml`](src/config.yaml): soglie e fattori di vento, rampa della misura, fattori di marea, bonus periodo, soglie di affidabilità, modelli usati, ore di luce. Non serve toccare il codice. Dopo una modifica fai girare `python -m pytest -q`: i test di plausibilità controllano che il ranking abbia ancora senso.

## Come funziona il voto

Per ogni spot e ogni ora di luce (alba −30 min → tramonto +15 min):

1. **Onda allo spot.** Ogni componente (swell 1, swell 2, mare da vento) viene pesata dall'esposizione: 1 entro ±30° da `faces`, poi scende fino a `wrap_factor` ai bordi della finestra, 0 fuori. Il mare da vento con periodo < 7 s pesa la metà. `H_eff = √Σ(H·fattore)²`.
2. **Misura:** 0 sotto 0,6×min, sale fino a 1 al centro dell'intervallo, 1 fino al massimo, 0 a 1,4×max ("fuori scala").
3. **Vento:** glassy < 6 km/h; offshore 1,0 (cala oltre 25 km/h); cross-offshore 0,85; laterale da 0,6 a 0,3; onshore da 0,5 a 0,2; −10% con raffiche forti.
4. **Marea:** fase 0–1 tra bassa e alta; 1,0 se è quella preferita, 0,75 se adiacente, 0,5 se opposta; +5% su reef con marea salente.
5. **Voto** = 10 × misura × vento × marea × esposizione × bonus periodo, al massimo 10.
6. **Colori dei riquadri:** onda dal fattore misura, periodo da 12 s (verde) / 9 s (giallo), vento dal fattore vento del voto, che combina direzione e velocità (verde ≥ 0,8, giallo ≥ 0,45, rosso sotto).
7. **Affidabilità:** coefficiente di variazione dell'altezza d'onda tra i modelli (alta < 15%, media 15–30%, bassa > 30%) e della velocità del vento. Con affidabilità bassa compare ⚠ e il voto non riceve bonus.

## Fonti

| fonte | uso | stato |
|---|---|---|
| Open-Meteo Marine: `meteofrance_wave`, `ncep_gfswave016`, `ncep_gfswave025`, `dwd_gwam`, `ecmwf_wam025` | onda (mediana e dispersione) | attivo |
| Open-Meteo Marine: `meteofrance_currents` | `sea_level_height_msl` per le maree, temperatura dell'acqua | attivo |
| Open-Meteo Forecast: `ecmwf_ifs`, `icon_seamless`, `gfs_seamless`, `meteofrance_seamless`, `ukmo_seamless` | vento, raffiche, alba e tramonto | attivo |
| Boe Puertos del Estado (PORTUS) | dati misurati | **non attivo**: nessun endpoint JSON pubblico e stabile trovato |
| AEMET OpenData | avvisi costieri | **non attivo**: richiede una chiave e restituisce archivi CAP/XML |

Note dalla verifica dei modelli (dicembre 2026):

- `dwd_ewam` non copre le Canarie (errore 400), quindi non è usato.
- ECMWF WAM dà solo l'onda totale: entra nella mediana dell'altezza, ma la scomposizione in swell viene dagli altri modelli.
- I modelli a 0,25° hanno pochissime celle attorno all'isola. Lo script esclude un modello per un certo punto quando la sua cella cade su un lato diverso dell'isola rispetto agli spot. Per esempio, per Anaga nord GFS e DWD restituiscono una cella sul lato di Santa Cruz. Le esclusioni sono elencate in fondo alla pagina.
- ARPEGE (`meteofrance_seamless`) arriva a circa 4,5 giorni: per i giorni successivi la mediana del vento usa gli altri modelli.
- `knmi_seamless` e `dmi_seamless` restituiscono gli stessi valori di ECMWF a Tenerife: esclusi per non contarlo due volte.
- Il vento si prende circa 1 km al largo di ogni spot a quota 0: le coordinate a terra davano il vento della collina (quota 400 m).

Se una fonte fallisce il run continua con le altre e la pagina elenca le fonti mancanti; una risposta in cache vecchia al massimo 6 ore sostituisce la fonte fallita. Se per un'isola falliscono **tutte** le fonti d'onda, si riprendono i suoi dati già pubblicati (la pagina li segnala come vecchi). Se nessuna isola ha dati, il run esce con errore e resta online la pagina precedente.

## Struttura

```
.github/workflows/update.yml   cron ogni 2 h + run manuale, deploy su Pages
src/config.yaml                parametri di calibrazione e modelli
src/spots/<isola>.yaml         database degli spot per isola
src/fetch.py                   download con retry e cache
src/tides.py                   alte e basse maree al minuto, fase
src/score.py                   fattori, voto, affidabilità, note
src/build.py                   consenso tra modelli e data.json
src/render.py                  index.html, data.json, manifest, icone
src/templates/index.html.j2    pagina (CSS e JS inline, nessuna libreria)
tests/                         unità, pipeline offline su fixture reali, plausibilità
```

Stima automatica: verifica sempre in spiaggia.
