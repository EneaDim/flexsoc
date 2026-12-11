# Worked project: generated FSM controller

This CSR-free IP uses the original ten-state example, an independent Python
model, and two native Cocotb scenarios. See the [fixture](../../../tests/fixtures/fsm/README.md)
and [FSM command reference](../../design/rtl/fsm/readme.md). The common IP
lifecycle is explained in the [main IP tutorial](../../tutorials/ip.md).

Run from the repository root in an activated, pinned environment. Stop on
unexpected failure; use a disposable workspace and private package library.

## 1. Qualify the independent model (L1)

```bash
FIXTURE="$PWD/tests/fixtures/fsm"
LAB=$(mktemp -d)
export FLEXSOC_WS="$LAB/authored"
fx config --init --name fsm_ip --version 1.0.0
cp "$FIXTURE/config/settings.json" "$FLEXSOC_WS/.flexsoc/settings.json"
mkdir -p "$FLEXSOC_WS/design" "$FLEXSOC_WS/dv"
cp -r "$FIXTURE/spec" "$FLEXSOC_WS/"
cp -r "$FIXTURE/design/model" "$FLEXSOC_WS/design/"
cp -r "$FIXTURE/dv/model" "$FLEXSOC_WS/dv/"
fx config --validate
fx spec --validate
fx model --validate
fx mtest --validate
fx mtest --run
fx trace --run --level L1
fx qualify --run --level L1 --itf reg_iface
fx package --save --level L1 --itf reg_iface --library "$LAB/library"
export FLEXSOC_WS="$LAB/restored"
fx package --load "$LAB/library/fsm_ip/1.0.0" --level L1 --itf reg_iface
```

Expect three passing independent Model Tests and a qualified L1 round-trip.
The model does not read the FSM specification or generated patterns.

## 2. Generate RTL and verification patterns

```bash
fx fsm --setup --name controller
cp "$FIXTURE/design/rtl/fsm/controller/"{controller.txt,controller.csv} \
    "$FLEXSOC_WS/design/rtl/fsm/controller/"
mkdir -p "$FLEXSOC_WS/dv/rtl/functional/scenarios"
cp "$FIXTURE/dv/rtl/functional/scenarios/"*.py \
    "$FLEXSOC_WS/dv/rtl/functional/scenarios/"
fx fsm --validate --name controller
fx fsm --run --name controller --publish-rtl --publish-dv
fx fsm --summary --name controller
```

Expect 28 transition steps covering 16 declared edges. TXT/CSV are the only
FSM inputs; the SV, GV and JSON are generated. Optional plot:

```bash
dot -Tsvg "$FLEXSOC_WS/design/rtl/fsm/controller/controller.gv" \
    -o "$LAB/controller.svg"
```

## 3. Elaborate and verify RTL

```bash
fx rtl --validate
fx rtl --top --itf reg_iface
fx flist --run --itf reg_iface
fx flist --validate --itf reg_iface
fx graph --run --itf reg_iface
fx graph --validate --itf reg_iface
fx sdc --run --itf reg_iface
fx sdc --validate --itf reg_iface
fx lint --run --tool slang --itf reg_iface
fx lint --validate --tool slang --itf reg_iface
fx cdc --run --itf reg_iface
fx cdc --validate --itf reg_iface
fx rdc --run --itf reg_iface
fx rdc --validate --itf reg_iface
fx tb --setup --itf reg_iface
fx tb --validate --itf reg_iface
fx rtest --validate
for TEST in fsm_controller_transitions controller_contract; do
    fx rtest --run --itf reg_iface --test "$TEST" --coverage || exit 1
    fx rtest --show --itf reg_iface --test "$TEST" || exit 1
done
fx trace --run --level L2 --itf reg_iface
fx coverage --run --itf reg_iface
fx coverage --validate --itf reg_iface
fx coverage --summary --itf reg_iface
```

The generated scenario checks reset, every planned transition and feasible
implicit holds; the independent scenario checks priority and reset from an
active state. Require real nonzero checks and no failures. Planned transition
coverage is not a substitute for the simulator's measured coverage database.
The external reset-release obligation requires engineering review (RDC-005);
inspect the actual CDC/RDC report, not a blanket acceptance.

## 4. Inspect the L2 boundary

```bash
fx formal --setup
fx formal --validate
fx formal --summary --scope csr --itf reg_iface
fx qualify --run --level L2 --itf reg_iface
```

The last command is currently expected to fail: L2 requires eligible CSR
formal targets even for a CSR-free core. Open crossing reviews are additional
blockers. Do not invent a CSR, proof result or waiver to obtain qualification.
L1 is an independent valid checkpoint. L2 package publication for this
fixture requires a separately approved policy change and real native closure.

Regression for the full lab:

```bash
python -m pytest -v -rs --require-eda tests/e2e/ip/l2/test_fsm_workflow.py
```
