# Regia live

Regia di una gara di rFactor 2 da **un PC e un monitor**: tre **pannelli fluttuanti** sempre sopra
il gioco — Mark a sinistra, Piloti a destra, Comandi in una fascia sotto — spostabili e
ridimensionabili, e il gioco **in finestra** nello spazio che lasciano libero. Nessuna finestra
nera: parte con `pythonw.exe`, i messaggi vanno in `regia.log` nella cartella dei dati.

Camere, replay e **grafiche** li fa il gioco stesso: la regia li comanda come il pannello
ufficiale di rFactor 2 (`localhost:5397/overlays/controlpanel.html`), e le grafiche le disegna il
gioco sulla sua immagine. **OBS cattura il gioco** («Cattura gioco») e trasmette quello.

- **Pannelli** (`desktop.py`): tre finestre di Edge in modalità app (`--app=…?p=mark|piloti|comandi`)
  su un profilo proprio (`edge-pannelli` nella cartella dei dati), trovate per titolo, tenute
  `HWND_TOPMOST`, con posizione e misura salvate in `layout.json`. La pagina è una sola
  (`index.html`): `?p=` sceglie quale parte mostra. Chiudere il pannello Comandi, o «Chiudi la
  regia», chiude tutto. Nella prova senza gioco c'è un quarto pannello, «Gioco simulato».
- **rFactor 2 per la diretta** (`gioco.py`): all'avvio, se il gioco non è aperto, la regia porta
  `VideoResW`/`VideoResH`/`CustomVidRes` a 1920x1080, `WindowedMode=1` e `Borderless=0` in
  `UserData\Config_DX11.ini` (con `Borderless=1` il gioco prende tutto lo schermo e ignora la
  risoluzione),
  `"Max Visible Vehicles"` a 20 in `UserData\player\player.JSON` e accende il plugin
  (`" Enabled":1` alla voce `rF2autocam_x64.dll` di `CustomPluginVariables.JSON`, aggiunta se
  manca). Solo quelle voci, a testo, con copia `.bak-` di ogni file e valori di prima in
  `ripristino.json`; poi `steam://rungameid/365960`. Valori in `config.json` (`game_width`,
  `game_height`, `visible_cars`). Quando rFactor 2 si chiude (il gioco riscrive i file uscendo)
  la regia rimette i valori di prima e spegne il plugin, senza chiedere; se si chiude prima la
  regia, aspetta la chiusura del gioco. Con le finestre fluttuanti la finestra del gioco va
  ancora nel 16:9 tra i pannelli. Sul PC del server (`rFactor2 Dedicated.exe` acceso) la regia
  non parte, salvo la prova senza gioco.
- **Modalità OBS** (`--obs`, `avvia-obs.bat`): nessuna finestra Edge; il programma gira in sottofondo e i tre pannelli sono «Pannelli browser
  personalizzati» di OBS (`http://127.0.0.1:8097/?p=mark|piloti|comandi`), con l'anteprima di OBS
  come monitor. Si chiude con «Chiudi la regia» nel pannello Comandi. **DA VERIFICARE**: che
  «Cattura gioco» riprenda rFactor 2 anche coperto dalla finestra di OBS.
  Avvio in ordine (`start_with_obs`): file di rFactor 2, pannelli in OBS (`obs.py`: voce
  `[BasicWindow] ExtraBrowserDocks` di `%APPDATA%\obs-studio\user.ini`, `global.ini` per OBS 30,
  solo con OBS chiuso, copia `.bak-`, pannelli esistenti tenuti), OBS aperto e 10 s di attesa,
  controllo del plugin, rFactor 2. Un passo che non va apre un messaggio e aspetta OK. Se OBS è
  già aperto i pannelli non si toccano. All'avvio (`obs.doubled_graphics`, sola lettura) la regia cerca nelle
  raccolte di scene di OBS (`basic\scenes\*.json`) una fonte Browser visibile con le grafiche di
  rFactor 2 (`:5397/…overlay…`): le disegnerebbe una seconda volta sopra «Cattura gioco»
  (grafiche doppie, «HTTP ERROR 404» se carica prima del gioco) e lo dice con un messaggio. Che i pannelli aggiunti compaiano già agganciati e
  visibili è **DA VERIFICARE**. In `config.json`: `obs_launch`, `obs_path`, `obs_wait_s`.
- **Sessione e sipario** (`director._follow_session`): la regia legge la sessione (prove,
  qualifica, gara). Con «Grafiche auto» a ogni sessione accende `BY_SESSION` di `rf2gfx.py`
  (proposta da confermare). Il **sipario** (`/sipario`, fonte Browser di OBS 1920x1080 sopra la
  cattura del gioco, trasparente) scende quando il gioco smette di rispondere per 1,5 s o la
  sessione cambia, e si alza 6 s dopo che il gioco risponde nella sessione nuova; a mano dal
  pulsante «Sipario». Che il client spettatore smetta di rispondere durante il caricamento è
  **DA VERIFICARE**.

- **Portale piloti e schermate per OBS** (`portal.py`, `screens.py`): la regia legge i dati
  pubblici del sito dei piloti (`regia.json`, contratto `docs/site-regia.md` del portale,
  versione 1) dall'indirizzo `portal_url` di `config.json` (predefinito
  `https://www.mds-portal.com/regia.json`; vuoto = funzione spenta), ogni `portal_every_s`
  secondi (180) con `portal_timeout_s` (6) di attesa massima, in un thread. L'ultima lettura
  valida resta in `portale.json` nella cartella dei dati e si ricarica all'avvio; se il sito
  non risponde resta quella, con l'ora. Campi `null` o sconosciuti non fermano nulla; una
  `version` diversa da 1 dà un avviso e i dati nuovi non si usano. Le immagini sono solo URL
  `http(s)`; una che manca o non si carica lascia le iniziali o la griglia scura.
  - **Schermate** (1920x1080, sfondo trasparente, misure in `vh`): Prossimi eventi,
    Classifica di una competizione, Classifica piloti (DR, SR, TA), Prima della gara,
    Risultati con podio, Riepilogo della stagione. Le chiavi: `prossimi`, `riepilogo`,
    `classifica:<id>|auto`, `piloti:dr|sr|ta`, `evento:<id>|auto`, `risultati:<id>|ultimo`;
    `cartello` è il logo con il titolo del sipario.
  - **OBS:** una sola fonte Browser `http://127.0.0.1:8097/schermo` mostra quello che si
    manda in onda; per fonti separate `/schermo/prossimi`, `/schermo/riepilogo`,
    `/schermo/classifica?id=…`, `/schermo/piloti?id=dr`, `/schermo/evento?id=…`,
    `/schermo/risultati?id=…` (senza `id`: in corso o prossimo, o l'ultimo concluso).
  - **Pannello schermate** (`/portale`, una pagina a parte, anche su un secondo schermo):
    elenco delle schermate generato dai dati, anteprima, contenuto di ognuna (righe, tipi di
    evento, avatar, team), «In onda», «Togli», **scalette** (liste ordinate di schermate con
    durata: si creano, rinominano, riordinano, eliminano; si mandano in onda in rotazione) e
    la scaletta del sipario. Tutto in `scelte.json` nella cartella dei dati; la prima volta
    «Pre-diretta» e «Pausa». Nel pannello Comandi il riquadro «Portale» ha lo stato della
    lettura, le scalette da mandare in onda con un clic, «Togli» e il link al pannello.
  - **Sipario:** quando scende scorre la scaletta scelta per il sipario (predefinita
    «Pre-diretta»), dal primo elemento; senza dati, o con «Solo il cartello», resta come prima.
  - API: `GET /api/portale` (stato, schermate, scelte, in onda), `GET /api/portale/schermata?key=`,
    `GET /api/portale/onda`, `GET /api/portale/scaletta[?id=]`; `POST /api/portale/aggiorna`,
    `/onda` (`{key}` o `{lineup}`, vuoto = togli), `/opzioni`, `/scalette`.
  - Le pagine delle schermate e il sipario accettano immagini `https:` e l'incorniciatura
    dalla regia stessa (anteprima); le altre pagine restano come prima.

- **Impostazioni** (`/impostazioni`, pagina sorella di `/portale`; `app_studio.py`, `studio.py`):
  tutto quello che si configura, senza aprire `config.json`.
  - **Generali:** ogni chiave di `config.json` con nome italiano, limiti e controllo
    (`FIELDS` in `config.py`). Si salva subito nel file; le chiavi del Portale piloti
    (`portal_url`, `portal_every_s`, `portal_timeout_s`, `site_url`) valgono subito, le altre
    con «serve riavviare la regia».
  - **Transizioni** (`grafiche.json`): tendina del replay nel gioco (almeno 0,7 s; salvarla
    riscrive le durate in `<rFactor 2>\overlays\MDS\custom.css`, con copia `.bak-`, e la regia
    taglia a `0,12 × durata + 0,5 s`); sipario entrata, uscita e cambio schermata; schermo
    (entrata, uscita, cambio); logo in angolo; conto alla rovescia; pop-up entrata e uscita
    (predefinite delle schede). Durata pronta (0,3-2 s) o a mano, tipo dove ha senso (taglio,
    dissolvenza, tendina, scorrimento, dall'alto, dal basso). Le pagine di OBS le leggono da
    `/api/state` e `/api/livelli` (`transizioni.js`, Web Animations).
  - **Conto alla rovescia** della pre-diretta: durata, testo sopra, testo alla fine,
    posizione, quanto resta a zero; Avvia, Pausa, Ferma (anche dal pannello Comandi). Su
    `/schermo` e da solo su `/countdown`. A richiesta la durata si scrive anche in
    `countdownSeconds` delle grafiche MDS del gioco (con copia `.bak-`).
  - **Pop-up:** schede sponsor, prossimo evento (dal Portale piloti: il prossimo o uno
    scelto), funzioni del portale (link `site_url` o quello del sito), canale (YouTube,
    Twitch, social). Posizione, secondi a schermo, entrata e uscita. Uno alla volta, gli altri
    in coda; «Manda ora», «Togli» (svuota la coda), rotazione ogni N minuti di un gruppo di
    schede. Su `/schermo` e da solo su `/popup`. Niente QR: l'indirizzo è scritto.
  - **Grafiche:** PNG, JPG o WebP fino a 5 MB (tipo letto dai primi byte, nome ripulito,
    file con nome dato dalla regia) in `immagini` nella cartella dei dati, servite da
    `/media/<file>`; si usano nei pop-up, a schermo intero o come logo in un angolo.
  - Prima apertura: schede «Prossimo evento» e «Canale YouTube» (indirizzo vuoto).

Si appoggia al plugin **rF2autocam** (2015) per la camera automatica, con un ini che spegne i suoi
replay (`lowinc`/`highinc` = 40000). Gira solo su `127.0.0.1`, senza password.

Stato: provato in simulazione. **DA VERIFICARE** con il client spettatore in una gara vera.

- **Pannello Comandi:** Camera, Grafiche, Replay, Regia in quest'ordine; in colonna sotto i 1100
  pixel di larghezza (pannello di OBS in verticale). Le grafiche sono a righe (`ROWS` in
  `rf2gfx.py`), con accanto a Box pilota e Qualifica le opzioni del box pilota: «Dati
  dell'auto» (`showCarData`) e i nomi (`entryInfo`: pilota e squadra, pilota e descrizione,
  squadra e descrizione), che valgono anche per duello, qualifica e risultati.

## Come funziona
- **Camera:** il plugin sceglie da solo. Clic su un pilota → `PUT /rest/watch/focus/{slot}` e il
  plugin viene spento con Ctrl+A (`keys.py`, `keybd_event`) finché il regista non ridà la camera
  automatica. Il pulsante Ctrl+A rimette d'accordo spia e plugin se si sfasano.
- **Mark** (`marks.py`): dai dati del gioco (posizione laterale e bordo pista, velocità, distanza
  tra le auto) il programma riconosce uscite di pista, testacoda e contatti; dal `Watcher` arrivano
  sorpassi, nuovo leader, ritiri e arrivo. Ogni fatto diventa un mark 10 s prima (regolabile), sulla
  linea del tempo e nell'elenco; fatti vicini sugli stessi piloti si fondono.
- **Replay** (`director.py`): clic sul mark → `replay/toggleActive`, `replayTime/{inizio}`,
  focus sul pilota, `VCRCOMMAND_PLAY` (o `SLOW`); finita la durata, o con Esc, si torna in diretta
  sul pilota scelto. Con «Automatici» partono da soli i mark sopra una soglia, freschi (4–40 s),
  con una pausa tra uno e l'altro.
- **Grafiche nel gioco** (`rf2gfx.py`): lo stato di tutte le grafiche del gioco è un oggetto solo,
  letto da `GET /webdata/overlays` e riscritto intero con `POST /webdata/overlays` (text/plain),
  come fa il pannello ufficiale. Partenza: `rf2_overlays.json`, copia di
  `getDefaultElementConfig()` del pannello. «Accese» = `ingameOverlay` visibile: il gioco le
  disegna sulla sua immagine. I pulsanti (Torre, Sessione, Box pilota, Duello, Gruppo,
  Qualifica, Banner, Griglia, Classifica, Risultati, Intro, Evento, Countdown,
  Campionato, Video…) seguono le stesse regole del pannello: accenderne una spegne prima quelle
  con cui si scontra, poi dopo 1 s accende la nuova. Le impostazioni fini (testi, classi,
  pagine della torre) restano nel pannello di rFactor 2, linkato sotto i pulsanti.
- **Replay e grafiche:** prima del salto indietro la regia accende «Show replay» (la tendina del
  gioco) e salta dopo 1,2 s, quando la tendina copre lo schermo; nel replay restano solo le grafiche
  di replay, box pilota e tempi. Al ritorno la tendina parte prima e la regia torna in diretta dopo
  0,9 s, poi riaccende le grafiche di prima.
- **Tendina MDS** (`package/overlay-MDS/custom.css`): la transizione del gioco
  (`src/components/replaytransitionoverlay` in `Bin\Bundles\net.rfactor2.overlay.jar`) dura 7 s
  all'andata e 5 al ritorno; la nostra 0,8 s in entrambi i versi, con il logo MDS (contorno sfumato) sopra
  la scritta REPLAY (al ritorno solo il logo). Se cambiano quei tempi vanno cambiati `WIPE_S` e
  `LIVE_WIPE_S` in `rf2gfx.py`. Il gioco tiene montata la tendina 5 s comunque (è nel suo codice):
  finita l'animazione resta trasparente.
- **Grafiche personalizzate (MDS):** cartella `<rFactor 2>\overlays\<Nome>` con `config.json`,
  `custom.css`, `images/`, scelta in `UserData\player\overlays-config.json`
  (`"customConfig": "<Nome>"`). La regia la legge e la imposta come `selectedCustomOverlay`.
  Guida: https://docs.studio-397.com/display/UG/Broadcast+Overlays
- **Installatore** (`plugin.py`): DLL e ini del plugin, più `Active Sleep Time` -1 e
  `Pause If Focus Lost` false in `player.json` (consiglio Studio 397), cambiando solo quei valori e
  con copia `.bak-`; le grafiche `package/overlay-MDS` in `<rFactor 2>\overlays\MDS` e
  `"customConfig": "MDS"` in `UserData\player\overlays-config.json` (copie `.bak-`). Si rifiuta se
  sul PC gira `rFactor2 Dedicated.exe`.
- **Grafiche MDS** (`package/overlay-MDS`): `config.json` nel formato di Studio 397 (partito da
  quello delle grafiche predefinite del gioco) con nome, colore e logo MDS; le voci da riempire
  sono marcate «DA COMPILARE». `images/logo-mds.png` è il logo, `custom.css` la tendina del replay.
- **Tasti:** Esc diretta, A camera automatica, R ultimo mark (nel pannello che ha il fuoco).

## DA VERIFICARE con il gioco vero
- che il client spettatore in una gara online accetti focus e comandi di replay della WebUI;
- che Ctrl+A simulato arrivi al plugin con la finestra della regia davanti;
- il formato di `carVelocity` e le soglie dei mark (`marks.py`);
- quanto indietro arriva il replay istantaneo (i mark oltre 3 minuti hanno una clessidra);
- che i pannelli restino sopra il gioco in finestra senza bordi, e che il gioco non scatti
  quando un pannello prende il fuoco;
- che Ctrl+A arrivi al plugin anche con un pannello davanti (il plugin legge la tastiera con
  `GetAsyncKeyState`: in teoria sì);
- cosa fanno `WindowedMode` e `Borderless` insieme, e che Steam avvii il gioco da `steam://`;
- dove il gioco cerca `overlays\MDS` e `overlays-config.json` (guida: cartella `overlays`
  dell'installazione), e che logo e colore compaiano nelle grafiche;
- che il client spettatore accetti `POST /webdata/overlays` e disegni le grafiche nel gioco;
- che `overlays/overlays-config.json` e `overlays-list.json` si leggano a quegli indirizzi;
- se le grafiche dentro il gioco danno scatti (Studio 397 lo segnala su alcuni PC).

Con un solo client il replay va subito in onda: un'anteprima privata richiederebbe un secondo client.

## Pacchetto
`tools/build-package.ps1` crea `MDS-Regia-<data>.zip` con Python incluso, `avvia.bat`,
`prova-senza-gioco.bat` (entrambi con `pythonw.exe`), `installa-plugin.bat` (plugin, opzioni di
`player.json` e grafiche MDS, con copie `.bak-`), `overlay-MDS/`, `LEGGIMI.txt` e
`GUIDA-RAPIDA.pdf` (da `package-src/guida-rapida.html`).
La cartella `package/plugin-rF2autocam/` (file del plugin, di terzi) non è in git e dal 2026-12-19
non va nel pacchetto, che è pubblico su GitHub: le impostazioni delle camere sono le nostre in
`package/impostazioni-camere/rF2autocam.ini`; il plugin si scarica dalla pagina dell'autore
(https://forum.studio-397.com/index.php?threads/rfactor-2-automated-camera-plugin.49441/).
`build-package.ps1 -ConPlugin` lo rimette, solo per un pacchetto passato a mano.

## Sviluppo
```
python -m regia_live --simulate                    # gioco finto, i pannelli sullo schermo
python -m regia_live --simulate --senza-pannelli   # solo la pagina: http://127.0.0.1:8097/
python -m pytest -q
```
Dati finti del Portale piloti, scritti secondo il contratto: `tests/data/regia-esempio.json`
(per provarli, servirli con `python -m http.server` e mettere quell'indirizzo in `portal_url`).
Impostazioni in `%LOCALAPPDATA%\MDS-Regia` (o `REGIA_DATA`).
