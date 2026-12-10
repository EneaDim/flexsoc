# 📁 Workspace — layout per TOP e RUN_ID

## Overview

Una cartella workspace contiene la **configurazione di selezione** e
una cartella `runs/` per ciascun TOP/RUN_ID. I documenti editabili e le
evidence prodotte appartengono **al run**, non all'intero workspace.

- **Selettore:** `<ws>/.flexsoc/settings.json` è l'unico file di settings;
  contiene `TOP`, `RUN_ID`, `WORKSPACE`, clock e tecnologia.
- **Run:** `<ws>/runs/<top>/<run-id>/`, risolto da `config/layout.py`.
- **Design:** `spec/` descrive cosa realizzare; `design/model/` contiene
  il modello e gli oracle editabili; `design/rtl/` verrà creato dagli stage RTL.
- **Verifica:** `dv/model/results/` contiene evidence protetta; `dv/rtl/`
  verrà aggiunto per le verifiche RTL.
- **Nessun doppio layout:** non sono presenti fallback a `<ws>/spec` o
  `<ws>/model`, né copie automatiche tra RUN_ID.

```mermaid
flowchart TD
    W["Workspace"] --> C[".flexsoc/settings.json: TOP / RUN_ID"]
    C --> R["runs/TOP/RUN_ID"]
    R --> S["spec: CDS / TDS / requirements / testplan"]
    R --> D["design"]
    D --> M["model: Python editable"]
    D -. future .-> RTL["rtl: csr / ip"]
    R --> DV["dv"]
    DV --> MT["model/results: pytest + sealed evidence"]
    DV -. future .-> RT["rtl: functional / formal / lint / cdc / rdc"]
    R -. future .-> SYN["synthesis"]
    R -. future .-> SG["signoff"]
    R -. future .-> PNR["pnr"]
```

## Albero concreto R022

```text
<workspace>/
├── .flexsoc/
│   └── settings.json                 # configurazione attiva del workspace
└── runs/
    └── <top>/
        └── <run-id>/
            ├── spec/
            │   ├── cds.md            # editabile
            │   ├── tds.md            # editabile
            │   ├── requirements.yaml # editabile
            │   └── testplan.yaml     # editabile
            ├── design/
            │   └── model/
            │       ├── <top>_model.py       # editabile
            │       └── model_setup.json    # provenance generata
            └── dv/
                └── model/
                    ├── scenarios.py         # editabile
                    ├── <top>_model_tests.py # oracle indipendente
                    └── results/
                        ├── summary.json     # generato
                        ├── summary.sha256   # sigillo
                        └── attempts/<id>/
                            ├── junit.xml
                            ├── stdout.log
                            └── stderr.log
```

**Pianificato, non ancora materializzato dagli stage autonomi:**
`design/rtl/csr/`, `design/rtl/ip/`,
`dv/rtl/{functional,formal,lint,cdc,rdc}/`, `synthesis/`, `signoff/`, `pnr/`.
Gli stage EDA precedenti restano nel backend finché migrati e testati; non
spostiamo in questa patch gli output esistenti di PDK/SoC.

## Proprietà e percorsi nel Python

- `config/layout.py`, classe `PDKRunLayout`: **unico luogo** per i path
  `spec_dir`, `model_dir` e `model_results_dir`.
- `tasks/spec/spec.py` e `tasks/design/model/model.py`: leggono il
  layout e renderizzano i template, senza costruire una directory alternativa.
- `tasks/dv/model/tests.py`: usa gli stessi path e registra JUnit/evidence.
- `tasks/core/trace/trace.py`: collega `spec/` e i risultati dello stesso run.
- `interfaces/cli/design/spec/command.py`: risolve lo stesso `spec_dir` se
  non viene scelto esplicitamente `--spec-root`.

## Prova pratica da zero

```bash
WS="$HOME/flexsoc-regression/my_single"
fx config --ws "$WS" --init --top my_single --run-id trial \
  --clock-domains core:clk_i:rst_ni:10:low
fx spec --ws "$WS" --setup
fx model --ws "$WS" --setup
# Completare gli oracle indipendenti prima di eseguire i test.
fx mtest --ws "$WS" --run
fx trace --ws "$WS" --show
find "$WS/runs/my_single/trial" -type f | sort
```

`--summary`, `--show`, `--debug`, `--validate` **non** creano nuovi file.
Cambiare RUN_ID seleziona un nuovo run: ripetere `fx spec --setup` e
`fx model --setup` per creare nuove sorgenti. Prima di rimuovere run vecchi,
effettuare un backup: l'aggiornamento non li cancella.

Per i dettagli degli stage: [Config](../config/readme.md),
[Spec](../spec/readme.md), [Model](../design/model/readme.md),
[Trace](../core/trace/readme.md).
