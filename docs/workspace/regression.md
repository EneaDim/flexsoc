# 🧪 Regressione dei tre workspace (R023)

La regressione usa soltanto i comandi pubblici `fx config`, `fx spec`, `fx model`,
`fx mtest` e `fx trace`. L'invocazione è riproducibile e non modifica i package
sotto `hw/ips/`.

```bash
python scripts/regress_run_layout.py --output "$HOME/flexsoc-regression-r023"
```

La destinazione **deve essere nuova**: lo script rifiuta workspace esistenti;
non cancella alcun dato. Per rieseguire la regressione specificare una nuova
cartella, per esempio `...-r023-2`.

```mermaid
flowchart LR
    CLI["fx CLI"] --> API["Public API"] --> EX["Executor"] --> TASK["Spec / Model / Model Tests tasks"]
    TASK --> RUN["runs/TOP/regression/"]
    RUN --> SPEC["spec/"]
    RUN --> MODEL["design/model/"]
    RUN --> DV["dv/model/results/"]
```

- **Single**: `single_block`, un clock, 5 test generati, attualmente `NOT_RUN`
  perché richiedono oracle indipendenti, non considerati PASS.
- **Multi**: `multi_block`, due clock, 9 test generati, attualmente `NOT_RUN`
  per lo stesso motivo.
- **Ethernet**: `ethernet`, sorgenti reali della variante `tlul` copiati sotto
  `design/model/` e quattro documenti originali copiati sotto `spec/`.
  I 51 model test sono indipendenti e devono risultare `PASS`.

Ogni run deve riportare traceability `MAPPED`, sigillo dell'evidence valido,
nessuna directory `spec/`, `model/`, `dv/` alla radice del workspace.
I sorgenti sono editabili, mentre stdout, stderr, JUnit, summary e SHA-256
appartengono a `dv/model/results/`. `--validate` legge l'evidence senza
avviare nuovi test e restituisce 2 per gli scaffold `NOT_RUN`.

Il driver non aggiunge alias legacy né implementazioni alternative al core.
I comandi degli stage non ancora migrati non fanno parte di questa regressione.
