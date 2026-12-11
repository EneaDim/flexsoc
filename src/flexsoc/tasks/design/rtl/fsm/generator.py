"""Original FSM RTL and Chinese Postman generator, adapted for FlexSoC."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import ast
import json
from typing import List, Dict, Set
from collections import defaultdict
from collections import deque
import math
import re
import itertools

import numpy as np
from scipy.optimize import linear_sum_assignment


@dataclass
class Transition:
    """Transition of FSM: source, destination and condition."""
    src: str
    dst: str
    cond: str


class Interface:
    """Generate registered Moore RTL and transition patterns from TXT and CSV."""

    def __init__(
        self,
        name: str,
        *,
        inputs_dir: Path,
        outputs_dir: Path,
    ) -> None:
        """Initialize generator with explicit input and output directories."""
        self.name: str = name
        self.fsm_name: str | None = None
        # Signals used in each transition
        self._signals: Set[str] = set()
        # States
        self.states: List[str] = []
        # Output names
        self.output_names: List[str] = []
        # Output values in each state
        self.outputs_by_state: Dict[str, Dict[str, str]] = {}
        # Dict of transitions: src, dst, cond
        self.transitions_from: Dict[str, List[Transition]] = defaultdict(list)
        # Map src -> next_states
        self.graph: Dict[str, List[str]] = defaultdict(list)
        # Complete cycle-level DV patterns, independent of the simulator.
        self.patterns: list[dict] = []
        self.inputs_dir = Path(inputs_dir)
        self.outputs_dir = Path(outputs_dir)

    # Helper properties

    @property
    def signals(self) -> List[str]:
        """Return sorted input signals."""
        return sorted(self._signals)

    @property
    def transitions(self) -> List[Transition]:
        """Return transitions in source priority order."""
        all_t: List[Transition] = []
        for lst in self.transitions_from.values():
            all_t.extend(lst)
        return all_t

    # Public API

    def read_inputs(self, fsm_name: str) -> None:
        """Load the authored TXT and CSV and validate their shared model."""
        self.fsm_name = fsm_name

        txt_path = self.inputs_dir / f"{fsm_name}.txt"
        csv_path = self.inputs_dir / f"{fsm_name}.csv"

        if not txt_path.is_file():
            raise FileNotFoundError(f"FSM transition file not found: {txt_path}")
        if not csv_path.is_file():
            raise FileNotFoundError(f"FSM CSV file not found: {csv_path}")

        # Reset parsed data
        self._signals.clear()
        self.states.clear()
        self.output_names.clear()
        self.outputs_by_state.clear()
        self.transitions_from.clear()
        self.graph.clear()
        self.patterns.clear()

        # 1) Transitions and input signals
        self._parse_txt_file(txt_path)

        # 2) States and outputs
        self._parse_csv_file(csv_path)

        # 3) Directed adjacency
        self._build_graph()
        self.validate()

    # TXT/CSV parsing

    @staticmethod
    def _normalize_condition(raw_cond: str) -> str:
        """Normalize supported boolean operators and whitespace."""
        cond = raw_cond.strip()

        cond = re.sub(r"\bnot\b", "~", cond)
        cond = re.sub(r"\band\b", "&", cond)
        cond = re.sub(r"\bor\b", "|", cond)
        if re.search(r"\b(?:nand|nor)\b", cond):
            raise ValueError("Use explicit negation and parentheses for NAND/NOR")
        cond = re.sub(r"\bxor\b", "^", cond)

        cond = re.sub(r"!\s*", "~", cond)

        for ch in "()[]":
            cond = cond.replace(ch, f" {ch} ")

        for op in ["&", "|", "~", "%", "*", "^"]:
            cond = cond.replace(op, f" {op} ")

        tokens = cond.split()
        cond = " ".join(tokens)
        cond = cond.replace("~ ", "~")

        return cond

    def _parse_txt_file(self, txt_path: Path) -> None:
        """Parse transition declarations and collect guard signals."""
        line_re = re.compile(
            r"""^\s*
                (?P<src>\w+)
                \s*->\s*
                (?P<dst>\w+)
                \s*:\s*
                " (?P<cond> .*? ) "
                \s*;?\s*$
            """,
            re.X,
        )

        identifier_re = re.compile(r"[A-Za-z_]\w*")
        forbidden_tokens = {"not", "and", "or", "nand", "nor", "xor"}

        with txt_path.open("r", encoding="utf-8") as f:
            for line in f:
                stripped = line.strip()
                if not stripped:
                    continue
                if stripped.startswith("#") or stripped.startswith("//"):
                    continue

                m = line_re.match(stripped)
                if not m:
                    raise ValueError(f"Invalid transition line in {txt_path}: {line!r}")
                src = m.group("src")
                dst = m.group("dst")
                raw_cond = m.group("cond")

                cond = self._normalize_condition(raw_cond)

                t = Transition(src=src, dst=dst, cond=cond)
                self.transitions_from[src].append(t)

                for token in identifier_re.findall(cond):
                    if token in forbidden_tokens:
                        continue
                    self._signals.add(token)

    def _parse_csv_file(self, csv_path: Path) -> None:
        """Parse ordered states and their single-bit outputs."""
        raw_lines: List[List[str]] = []

        with csv_path.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    raw_lines.append([p.strip() for p in re.split(r",|;", line.strip())])

        if not raw_lines:
            raise ValueError(f"CSV file appears to be empty: {csv_path}")

        if raw_lines[0][0] != "StateName":
            raise ValueError("CSV first column must be StateName")
        self.output_names = raw_lines[0][1:]

        for row in raw_lines[1:]:
            state_name = row[0]
            out_vals = row[1:]

            if len(out_vals) != len(self.output_names):
                raise ValueError(
                    f"Row for state '{state_name}' has "
                    f"{len(out_vals)} outputs but header has "
                    f"{len(self.output_names)}"
                )

            if state_name in self.outputs_by_state:
                raise ValueError(f"Duplicate state: {state_name}")
            self.states.append(state_name)
            self.outputs_by_state[state_name] = {
                name: val for name, val in zip(self.output_names, out_vals)
            }

    def _build_graph(self) -> None:
        """Build deterministic adjacency, preserving parallel transitions."""
        self.graph.clear()
        for state in self.states:
            self.graph[state] = sorted(t.dst for t in self.transitions_from.get(state, []))

    def validate(self) -> None:
        """Reject invalid specifications and transitions the closed tour cannot exercise."""
        if not self.states or not self.transitions:
            raise ValueError("FSM requires at least one state and transition")
        names = [*self.states, *self.signals, *self.output_names,
                 *(f"{name}_d" for name in self.output_names),
                 "clk_i", "rst_ni", "state_o", "state_fsm", "current_state", "next_state"]
        if any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) for name in names):
            raise ValueError("FSM names must be simple SystemVerilog identifiers")
        if len(set(names)) != len(names):
            raise ValueError("Duplicate or reserved FSM identifier")
        if any(value not in {"0", "1"} for row in self.outputs_by_state.values()
               for value in row.values()):
            raise ValueError("FSM output values must be 0 or 1")
        for transition in self.transitions:
            if transition.src not in self.states or transition.dst not in self.states:
                raise ValueError(f"Unknown state in transition: {transition}")
            self.guard(transition.cond)
        for state in self.states:
            outgoing = self.transitions_from.get(state, [])
            if any(t.cond == "1" for t in outgoing) and len(outgoing) != 1:
                raise ValueError(f"Unconditional transition shadows other transitions from {state}")
            distances, _ = self.bfs(state)
            if any(distance == float("inf") for distance in distances.values()):
                raise ValueError(f"Chinese Postman requires a strongly connected FSM: {state}")
        # A declared transition must be selectable under the RTL priority order.
        for idx, transition in enumerate(self.transitions):
            self.set_inputs(idx, [i for i, t in enumerate(self.transitions[:idx])
                                  if t.src == transition.src])

    # SystemVerilog generation

    def write_sv(self) -> None:
        """Emit the original registered-state and registered-output RTL."""
        if self.fsm_name is None:
            raise RuntimeError("read_inputs() must be called before write_sv().")

        self.outputs_dir.mkdir(parents=True, exist_ok=True)
        sv_path = self.outputs_dir / f"{self.fsm_name}.sv"
        sv_path_pkg = self.outputs_dir / f"{self.fsm_name}_pkg.sv"

        num_states = max(1, len(self.states))
        dim = max(1, math.ceil(math.log2(num_states)))
        msb_index = dim - 1

        lines: List[str] = []

        lines.append(f"package {self.fsm_name}_pkg;")
        lines.append("")
        lines.append(f"typedef enum logic [{msb_index}:0] ")
        lines.append("{")

        for i, state in enumerate(self.states):
            dim_format = "0" + str(dim) + "b"
            myformat = format(i, dim_format)
            sep = "," if i != len(self.states) - 1 else ""
            lines.append(f"  {state} = {dim}'b{myformat}{sep}")

        lines.append("} state_fsm;")
        lines.append("")
        lines.append("endpackage;")
        lines.append("")

        sv_path_pkg.write_text("\n".join(lines), encoding="utf-8")

        lines = []
        lines.append(f"module {self.fsm_name} import {self.fsm_name}_pkg::*; (")
        lines.append("  input  logic clk_i,")

        if "rst_ni" not in self.signals:
            lines.append("  input  logic rst_ni,")

        for sig in self.signals:
            if sig != "1":
                lines.append(f"  input  logic {sig},")

        for out_name in self.output_names:
            lines.append(f"  output logic {out_name},")
        lines.append("  output state_fsm state_o")
        lines.append(");")
        lines.append("")

        for out_name in self.output_names:
            lines.append(f"  logic {out_name}_d;")
        lines.append("")

        lines.append("  state_fsm current_state, next_state;")
        lines.append("")
        lines.append("  assign state_o = current_state;")
        lines.append("")

        reset_state = self.states[0]

        lines.append("  // STATE LATCHING")
        lines.append("  always_ff @(posedge clk_i or negedge rst_ni)")
        lines.append("    begin: state_latching")
        lines.append("      if (~rst_ni) begin")
        lines.append(f"        current_state <= {reset_state};")
        lines.append("      end else begin")
        lines.append("        current_state <= next_state;")
        lines.append("      end")
        lines.append("    end")
        lines.append("")

        lines.append("  // OUTPUT LATCHING")
        lines.append("  always_ff @(posedge clk_i or negedge rst_ni)")
        lines.append("    begin: output_latching")
        lines.append("      if (~rst_ni) begin")

        reset_outputs = self.outputs_by_state[reset_state]
        for out_name in self.output_names:
            reset_val = reset_outputs[out_name]
            lines.append(f"        {out_name} <= 1'b{reset_val};")

        lines.append("      end else begin")
        for out_name in self.output_names:
            lines.append(f"        {out_name} <= {out_name}_d;")
        lines.append("      end")
        lines.append("    end")
        lines.append("")

        lines.append("  // STATE TRANSITION AND OUTPUT DEFINITION")
        lines.append("  always_comb begin")
        lines.append("    next_state = current_state;")

        for out_name in self.output_names:
            lines.append(f"    {out_name}_d = 1'b0; // overwritten below per-state")

        lines.append("    unique case (current_state)")

        for state in self.states:
            lines.append(f"      {state}: begin")

            t_list = self.transitions_from.get(state, [])
            current_outputs = self.outputs_by_state[state]

            if not t_list:
                lines.append(f"        next_state = {state};")
                for out_name in self.output_names:
                    val = current_outputs[out_name]
                    lines.append(f"        {out_name}_d = 1'b{val};")
                lines.append("      end")
                continue

            unconditional = None
            conditional_list: List[Transition] = []
            for t in t_list:
                if t.cond == "1" and unconditional is None:
                    unconditional = t
                else:
                    conditional_list.append(t)

            if unconditional is not None:
                dst = unconditional.dst
                dst_outputs = self.outputs_by_state[dst]
                lines.append(f"        next_state = {dst};")
                for out_name in self.output_names:
                    val = dst_outputs[out_name]
                    lines.append(f"        {out_name}_d = 1'b{val};")
                lines.append("      end")
                continue

            first = True
            for t in conditional_list:
                dst = t.dst
                dst_outputs = self.outputs_by_state[dst]
                # Keep literals single-bit so bitwise guards match the truth table.
                cond = re.sub(r"\b[01]\b", lambda match: f"1'b{match[0]}", t.cond)

                if first:
                    lines.append(f"        if ({cond}) begin")
                else:
                    lines.append(f"        else if ({cond}) begin")

                lines.append(f"          next_state = {dst};")
                for out_name in self.output_names:
                    val = dst_outputs[out_name]
                    lines.append(f"          {out_name}_d = 1'b{val};")
                lines.append("        end")
                first = False

            lines.append("        else begin")
            lines.append(f"          next_state = {state};")
            for out_name in self.output_names:
                val = current_outputs[out_name]
                lines.append(f"          {out_name}_d = 1'b{val};")
            lines.append("        end")
            lines.append("      end")

        lines.append("      default: begin")
        lines.append(f"        next_state = {reset_state};")
        reset_outputs = self.outputs_by_state[reset_state]
        for out_name in self.output_names:
            val = reset_outputs[out_name]
            lines.append(f"        {out_name}_d = 1'b{val};")
        lines.append("      end")
        lines.append("    endcase")
        lines.append("  end")
        lines.append("")
        lines.append("endmodule")
        lines.append("")

        sv_path.write_text("\n".join(lines), encoding="utf-8")

    def write_patterns(self) -> None:
        """Write generated patterns as data for the native FlexSoC DV scenario."""
        path = self.outputs_dir / f"{self.fsm_name}_patterns.json"
        path.write_text(json.dumps(self.patterns, indent=2) + "\n", encoding="utf-8")

    # Graphviz DOT generation

    def write_gv(self) -> None:
        """Emit the transition graph as Graphviz DOT."""
        if self.fsm_name is None:
            raise RuntimeError("read_inputs() must be called before write_gv().")

        self.outputs_dir.mkdir(parents=True, exist_ok=True)
        gv_path = self.outputs_dir / f"{self.fsm_name}.gv"

        lines: List[str] = []
        # DOT keywords must be quoted even when they are valid RTL identifiers.
        keywords = {"strict", "graph", "digraph", "node", "edge", "subgraph"}
        graph_name = f'"{self.fsm_name}"' if self.fsm_name.lower() in keywords else self.fsm_name
        lines.append(f"digraph {graph_name} ")
        lines.append("{\n")

        for src, t_list in self.transitions_from.items():
            for t in t_list:
                label = t.cond.replace('"', '\\"')
                source = f'"{src}"' if src.lower() in keywords else src
                target = f'"{t.dst}"' if t.dst.lower() in keywords else t.dst
                lines.append(f'  {source} -> {target} [ label = "{label}" ];\n')

        lines.append("}\n")
        gv_path.write_text("".join(lines), encoding="utf-8")

    # ATPG

    def extract_signals(self, expr: str) -> list[str]:
        """Return sorted identifiers referenced by the guard."""
        tokens = re.findall(r"\b[a-zA-Z_]\w*\b", expr)
        return sorted(set(tokens))

    @staticmethod
    def guard(expr: str) -> ast.expr:
        """Parse only single-bit boolean operators with SystemVerilog precedence."""
        if (not re.fullmatch(r"[A-Za-z0-9_~&|^() ]+", expr)
                or any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*|[01]", token)
                       for token in re.findall(r"\w+", expr))):
            raise ValueError(f"Unsupported boolean guard: {expr}")
        try:
            node = ast.parse(expr, mode="eval").body
        except SyntaxError as exc:
            raise ValueError(f"Invalid guard: {expr}") from exc
        allowed = (ast.Name, ast.Load, ast.Constant, ast.UnaryOp, ast.Invert,
                   ast.BinOp, ast.BitAnd, ast.BitOr, ast.BitXor)
        for item in ast.walk(node):
            if not isinstance(item, allowed) or (isinstance(item, ast.Constant)
                    and (type(item.value) is not int or item.value not in (0, 1))):
                raise ValueError(f"Unsupported boolean guard: {expr}")
        return node

    @staticmethod
    def evaluate(node: ast.expr, env: dict[str, bool]) -> bool:
        """Evaluate a validated guard without executing arbitrary Python."""
        if isinstance(node, ast.Name):
            return env[node.id]
        if isinstance(node, ast.Constant):
            return bool(node.value)
        if isinstance(node, ast.UnaryOp):
            return not Interface.evaluate(node.operand, env)
        left = Interface.evaluate(node.left, env)
        right = Interface.evaluate(node.right, env)
        if isinstance(node.op, ast.BitAnd):
            return left and right
        if isinstance(node.op, ast.BitOr):
            return left or right
        return left != right

    def truth_table(self, expr: str, want_true: bool):
        """Return the first satisfying row, or reject an impossible condition."""
        node = self.guard(expr)
        signals = self.extract_signals(expr)
        for combo in itertools.product([False, True], repeat=len(signals)):
            env = dict(zip(signals, combo))
            if self.evaluate(node, env) == want_true:
                return signals, ["1" if env[s] else "0" for s in signals]
        raise ValueError(f"No truth-table solution for {expr!r} = {want_true}")

    def set_inputs(self, idx: int, idxs: list[int]) -> dict[str, int]:
        """Find a joint truth-table row selecting the target before higher priorities."""
        expr = self.transitions[idx].cond
        for i in idxs:
            expr = f"({expr}) & ~({self.transitions[i].cond})"
        signals, values = self.truth_table(expr, True)
        selected = dict(zip(signals, map(int, values)))
        return {signal: selected.get(signal, 0) for signal in self.signals}

    def append_func_tb(self, sig_dict: dict, idx: int) -> None:
        """Store the chosen transition, complete inputs and registered expectations."""
        t = self.transitions[idx]
        self.patterns.append({"from": t.src, "to": t.dst, "condition": t.cond,
                              "inputs": sig_dict,
                              "expected": {"state_o": self.states.index(t.dst),
                                           **{name: int(value) for name, value in
                                              self.outputs_by_state[t.dst].items()}}})

    def eulerian_tour(self, adj, start):
        """Traverse every edge of the balanced directed multigraph."""
        local = {u: list(vs) for u, vs in adj.items()}
        stack = [start]
        circuit = []
        while stack:
            v = stack[-1]
            if local[v]:
                u = local[v].pop()
                stack.append(u)
            else:
                circuit.append(stack.pop())

        circuit.reverse()
        return circuit

    def reconstruct_path(self, src, dst, parent):
        """Reconstruct the shortest path from BFS predecessors."""
        if src == dst:
            return [src]
        if parent[dst] is None:
            raise ValueError(f"No path from {src} to {dst}")

        path = [dst]
        v = dst
        while v != src:
            v = parent[v]
            if v is None:
                raise ValueError(f"No path from {src} to {dst}")
            path.append(v)

        path.reverse()
        return path

    def bfs(self, src):
        """Compute shortest directed distances and predecessors."""
        dist = {v: float("inf") for v in self.states}
        parent = {v: None for v in self.states}
        dist[src] = 0
        q = deque([src])
        while q:
            u = q.popleft()
            for v in self.graph[u]:
                if dist[v] == float("inf"):
                    dist[v] = dist[u] + 1
                    parent[v] = u
                    q.append(v)
        return dist, parent

    def chineese_postman(self, start_state):
        """Balance the graph by minimum-cost assignment and construct the tour."""
        outdeg = {v: len(self.graph.get(v, ())) for v in self.states}

        indeg = defaultdict(int)
        for u, targets in self.graph.items():
            for v in targets:
                indeg[v] += 1

        b = {v: indeg[v] - outdeg[v] for v in self.states}
        P = [v for v in self.states if b[v] > 0]
        N = [v for v in self.states if b[v] < 0]

        cost = {}
        parents = {}
        for p in P:
            dist, parent = self.bfs(p)
            parents[p] = parent
            for n in N:
                cost[(p, n)] = dist[n]

        pos_units = []
        for s in P:
            for _ in range(0, abs(b[s])):
                pos_units.append(s)

        neg_units = []
        for s in N:
            for _ in range(0, abs(b[s])):
                neg_units.append(s)

        assert len(pos_units) == len(neg_units)

        cost_matrix = np.zeros((len(pos_units), len(neg_units)), dtype=int)
        for i, p in enumerate(pos_units):
            for j, n in enumerate(neg_units):
                cost_matrix[i, j] = cost[(p, n)]

        row_ind, col_ind = linear_sum_assignment(cost_matrix)

        assignments = []
        for i, j in zip(row_ind, col_ind):
            p = pos_units[i]
            n = neg_units[j]
            assignments.append((p, n))

        edges_mult = defaultdict(int)
        for u in self.states:
            for v in self.graph[u]:
                edges_mult[(u, v)] += 1

        for p, n in assignments:
            parent = parents[p]
            path = self.reconstruct_path(p, n, parent)
            for u, v in zip(path, path[1:]):
                edges_mult[(u, v)] += 1

        multi_adj = defaultdict(list)
        for (u, v), k in edges_mult.items():
            multi_adj[u].extend([v] * k)

        self.tour = self.eulerian_tour(multi_adj, start=start_state)

    def states_walkthrough(self) -> None:
        """Exercise each declared edge, including parallel edges, in the closed tour."""
        self.patterns.clear()
        self.chineese_postman(self.states[0])
        remaining = set(range(len(self.transitions)))
        for actual_state, next_state in zip(self.tour, self.tour[1:]):
            candidates = [i for i, t in enumerate(self.transitions)
                          if t.src == actual_state and t.dst == next_state]
            idx = next((i for i in candidates if i in remaining), candidates[0])
            prior = [i for i, t in enumerate(self.transitions[:idx]) if t.src == actual_state]
            self.append_func_tb(self.set_inputs(idx, prior), idx)
            remaining.discard(idx)
        if remaining:
            raise RuntimeError("Chinese Postman did not cover every declared transition")
