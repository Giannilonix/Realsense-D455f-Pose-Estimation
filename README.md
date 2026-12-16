# RealSense D455f Studio

Applicazione Python per streaming, calibrazione, registrazione e body tracking con Intel RealSense D455f.

## Stato dopo il riavvio del 13 novembre 2026

L'utente ha confermato il funzionamento dell'app anche dopo chiusura e riapertura,
con RGB e depth a 640×480, 30 FPS, colore BGR8 e MediaPipe Full.
Il profilo salvato in `discovered_config.json` viene caricato direttamente.

La scansione massiva dei profili resta disabilitata: durante una scansione precedente
si è verificato un kernel panic con `IOUSBHostFamily` nello stack.
La causa del riavvio resta da chiarire; il funzionamento osservato non costituisce
una verifica di stabilità prolungata. Un subprocess non isola il kernel.
Vedi il [contesto dell'incidente](../project_context/CONTEXT.md).

## Scelta dei profili video

La barra sotto il dispositivo contiene i selettori **Colore** e **Depth (Z16)**,
con risoluzione, formato colore e FPS. Seleziona la coppia e premi **Connetti**.
Per cambiarla, disconnetti prima la camera. L'ultima coppia avviata con ricezione
di entrambi gli stream viene salvata automaticamente in `discovered_config.json`.
Il valore iniziale è RGB e depth 640×480 a 30 FPS, se disponibile.

Il catalogo in `core/profiles.py` deriva dal datasheet D400 di marzo 2026,
tabelle 4-3, 4-6, 4-9 e 4-11, pagine 75 e 78-81 del PDF nella cartella superiore.
Lo scan legge soltanto i metadati dei sensori, senza avviare stream di prova.
La UI filtra i modi del datasheet con quelli dichiarati dall'SDK e con il tipo
USB rilevato. A ogni connessione apre soltanto la coppia selezionata, una volta;
un errore viene mostrato senza provare altre configurazioni.

Su USB 3 sono disponibili tutte le combinazioni delle modalità documentate ed
esposte dall'SDK. Su USB 2 sono offerte solo le due coppie simultanee con FPS
espliciti della tabella 4-11: colore 640×480 a 30 FPS con depth 640×480 a 15 FPS,
oppure colore 424×240 a 30 FPS con depth 480×270 a 60 FPS. Questa è una selezione
conservativa, non l'elenco completo delle combinazioni USB 2 potenzialmente usabili.
Se modello, tipo USB o profili non sono leggibili, la connessione hardware è
bloccata con un messaggio; la simulazione resta selezionabile esplicitamente.

Il colore USB 3 a piena risoluzione è 1280×800. Il 1280×720 compare come nota di
calibrazione nella tabella USB 3 e come modalità nella tabella USB 2.
BGR8 e RGB8 sono accettati solo se esposti dall'SDK, oltre al formato YUYV
(corrispondente al YUY2 del datasheet). FPS diversi fra RGB e depth sono ammessi,
ma non assicurano sincronizzazione hardware. La disponibilità dichiarata non
certifica la stabilità del cavo, del controller USB o del driver.

## Struttura

```
realsense_app/
├── main.py                    ← Entry point
├── requirements.txt           ← macOS Apple Silicon
├── requirements_orin.txt      ← Jetson AGX Orin
├── check_camera.py            ← Diagnostica hardware
├── install_macos.sh           ← Script installazione macOS
├── core/camera.py             ← Driver RealSense
├── core/profiles.py           ← Catalogo datasheet e filtro profili SDK
├── calibration/calibrator.py  ← Calibrazione checkerboard
├── trackers/                  ← MediaPipe, MoveNet, MMPose
├── ui/                        ← Interfaccia PyQt5
└── utils/recorder.py          ← Registrazione video
```

## Installazione macOS Apple Silicon (M1/M2/M3)

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
# Binding SDK separato, se non già disponibile nell'ambiente:
python -m pip install pyrealsense2-macosx
```

## Avvio macOS

```bash
# Usa lo stesso interprete per installazione, diagnostica e GUI.
python -c "import sys, pyrealsense2; print(sys.executable); print(pyrealsense2.__file__)"
python test_stream.py
python main.py
```

## Diagnostica camera

```bash
# Se il driver restituisce un errore di accesso USB su macOS:
APP_PYTHON="$(python -c 'import sys; print(sys.executable)')"
sudo "$APP_PYTHON" test_stream.py
sudo "$APP_PYTHON" main.py

# Questi comandi ora forniscono solo informazioni offline:
python check_camera.py
python discover_formats.py --list
```

La scansione automatica di 100 profili è stata rimossa, come i tentativi di
streaming di `check_camera.py`. Senza opzioni entrambi gli script terminano
senza importare il driver o accedere all'USB. Per eventuali prove future,
`discover_formats.py` accetta un solo `--profile N` e non riprova dopo un errore;
salva il tentativo prima di aprire la camera in `profile_probe_history.jsonl`.
`--save` aggiorna il profilo dell'app solo dopo una prova riuscita.
L'enumerazione di `check_camera.py` richiede l'opzione esplicita `--enumerate`.
Queste opzioni non sono una soluzione al kernel panic e non vanno usate ora.

Il dispositivo può essere visibile sul bus USB ma non accessibile al driver.
`failed to set power state` e `RS2_USB_STATUS_ACCESS` indicano un problema di accesso
da verificare prima dei profili video. La documentazione SDK descrive la necessità
di privilegi elevati per libusb su macOS 12 e successivi:
[installazione macOS](https://github.com/realsenseai/librealsense/blob/master/doc/installation_osx.md).
Chiudi eventuali altre applicazioni che usano la camera.

Lo scan parte all'avvio e mostra gli errori del driver. La modalità Mock va
selezionata esplicitamente: non certifica una connessione hardware. Il test
`test_stream.py` restituisce errore se la camera non si connette o non produce frame.
La GUI salva automaticamente il profilo riuscito nella directory dell'app.
L'opzione `--save` riguarda soltanto lo script diagnostico manuale, il cui elenco
storico di candidati non è il catalogo filtrato mostrato nella UI.

## Test senza hardware

```bash
QT_QPA_PLATFORM=offscreen python -B - <<'PYTEST'
import sys, unittest
sys.modules["pyrealsense2"] = None
suite = unittest.defaultTestLoader.discover("tests")
result = unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(not result.wasSuccessful())
PYTEST
```

Il comando blocca l'import del driver nativo; le chiamate SDK e USB dei test sono
simulate. I test usano le dipendenze dell'app e `unittest`, senza nuove dipendenze di test.
Il contesto del progetto e le verifiche ancora necessarie sono in
[`../project_context/CONTEXT.md`](../project_context/CONTEXT.md), fuori dal repository dell'app.

## Installazione Jetson AGX Orin

```bash
sudo apt-get install -y python3-pyrealsense2 python3-pyqt5
pip install -r requirements_orin.txt
python main.py   # no sudo necessario su Linux
```

## Tracker supportati

| Tracker   | Modelli              | Piattaforma         |
|-----------|----------------------|---------------------|
| MediaPipe | lite / full / heavy  | macOS + Orin (CPU)  |
| MoveNet   | lightning / thunder  | macOS (TF Metal)    |
| MMPose    | human / wholebody    | Orin (CUDA)         |

## Note macOS

- Le wheel disponibili dipendono da Python e macOS: consulta il
  [progetto del binding](https://github.com/cansik/pyrealsense2-macosx).
- Verifica l'interprete: Homebrew e Anaconda possono avere dipendenze diverse.
- La registrazione mantiene la depth in memoria. Evita sessioni lunghe finché
  non viene introdotta una scrittura incrementale.
# Realsense-D455f-Pose-Estimation
