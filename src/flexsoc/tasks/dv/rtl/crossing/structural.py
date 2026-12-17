"""Conservative dependencies from the persisted Slang AST.

Resolve static packed wiring exactly; retain whole-signal dependencies for
opaque expressions. This is not a general SystemVerilog evaluator or signoff.
"""
from collections import defaultdict
from dataclasses import replace
import json
import re
from typing import Iterator

from flexsoc.tasks.design.rtl.graph.analysis import (
    _direct_signal, _nodes, _symbol,
)
from flexsoc.tasks.design.rtl.graph.io_cones import _targets


from .design import BitRef, Guard, MAX_PACKED_WIDTH, DataWrite, Design, Register, _scalar, _packed_indices


def _integer(expression: object) -> int | None:
    """Read an elaborated decimal selector, without interpreting SV text."""
    if not isinstance(expression, dict):
        return None
    value = str(expression.get("constant", expression.get("value", "")))
    return int(value) if re.fullmatch(r"-?\d+", value) else None


def _ordered_bits(expression: object) -> list[BitRef | None] | None:
    """Return exact packed bit references in expression order when supported.

    Constants occupy lanes but have no signal dependency. Unknown selects,
    width-changing conversions, unpacked types and computation are opaque.
    """
    if not isinstance(expression, dict) or expression.get("opaqueSelection"):
        return None
    kind = expression.get("kind")
    indices = _packed_indices(expression.get("type"))
    if kind == "NamedValue":
        symbol = _symbol(expression)
        if not symbol or indices is None:
            return None
        if "constant" in expression:
            return [None] * len(indices)
        return [(symbol, bit) for bit in indices]
    if kind in {"IntegerLiteral", "UnbasedUnsizedIntegerLiteral"}:
        return [None] * len(indices) if indices is not None else None
    if kind == "Conversion":
        bits = _ordered_bits(expression.get("operand"))
        if bits is not None and indices is not None and len(bits) == len(indices):
            return bits
    if kind == "Concatenation":
        parts = [_ordered_bits(part) for part in expression.get("operands", ())]
        if parts and all(part is not None for part in parts):
            bits = [bit for part in parts for bit in part]
            return bits if len(bits) <= MAX_PACKED_WIDTH else None
    if kind in {"ElementSelect", "RangeSelect"}:
        value = expression.get("value", {})
        value_indices = _packed_indices(value.get("type")) if isinstance(value, dict) else None
        bits = _ordered_bits(value)
        if bits is None or value_indices is None or len(bits) != len(value_indices):
            return None
        mapping = dict(zip(value_indices, bits))
        if kind == "ElementSelect":
            selector = _integer(expression.get("selector"))
            return [mapping[selector]] if selector is not None and selector in mapping else None
        left, right = _integer(expression.get("left")), _integer(expression.get("right"))
        if left is None or right is None:
            return None
        selection = expression.get("selectionKind", "Simple")
        if selection == "Simple":
            step = 1 if left <= right else -1
            if abs(left - right) + 1 > MAX_PACKED_WIDTH:
                return None
            selected = range(left, right + step, step)
        elif selection in {"IndexedUp", "IndexedDown"} and 0 < right <= MAX_PACKED_WIDTH:
            lower, upper = (left, left + right - 1) if selection == "IndexedUp" else (left - right + 1, left)
            selected = [bit for bit in value_indices if bit is not None and lower <= bit <= upper]
            if len(selected) != right:
                return None
        else:
            return None
        if all(bit in mapping for bit in selected):
            return [mapping[bit] for bit in selected]
    return None


def _read_bits(expression: object) -> set[BitRef]:
    """Collect precise select dependencies and conservative opaque fan-in."""
    if isinstance(expression, list):
        return {bit for child in expression for bit in _read_bits(child)}
    if not isinstance(expression, dict):
        return set()
    if "constant" in expression:
        return set()
    kind = expression.get("kind")
    if kind == "NamedValue":
        symbol = _symbol(expression)
        return {(symbol, None)} if symbol and "constant" not in expression else set()
    if kind in {"ElementSelect", "RangeSelect", "Concatenation", "Conversion"}:
        bits = _ordered_bits(expression)
        if bits is not None:
            return {bit for bit in bits if bit is not None}
    return {bit for child in expression.values() for bit in _read_bits(child)}


def _lvalue_controls(expression: object) -> set[BitRef]:
    """Include dynamic indices of written slices, not the written signal itself."""
    if not isinstance(expression, dict):
        return set()
    kind = expression.get("kind")
    if kind in {"ElementSelect", "RangeSelect"}:
        return (_read_bits(expression.get("selector")) | _read_bits(expression.get("left"))
                | _read_bits(expression.get("right")) | _lvalue_controls(expression.get("value")))
    if kind in {"Conversion", "MemberAccess"}:
        return _lvalue_controls(expression.get("operand") or expression.get("value"))
    if kind in {"Concatenation", "StreamingConcatenation"}:
        return {bit for part in expression.get("operands", ()) for bit in _lvalue_controls(part)}
    return set()


def _write_regions(left: object, right: object, controls: set[BitRef]) -> dict[BitRef, set[BitRef]]:
    """Pair equal-width static wiring lane by lane; otherwise retain all fan-in."""
    targets, sources = _ordered_bits(left), _ordered_bits(right)
    controls = controls | _lvalue_controls(left)
    regions: dict[BitRef, set[BitRef]] = defaultdict(set)
    if targets is not None and all(target is not None for target in targets):
        if sources is not None and len(sources) == len(targets):
            for target, source in zip(targets, sources):
                regions[target].update(controls | ({source} if source is not None else set()))
            return dict(regions)
        reads = _read_bits(right) | controls
        for target in targets:
            regions[target].update(reads)
    else:
        reads = _read_bits(right) | controls
        for target in _targets(left):
            regions[(target, None)].update(reads)
    return dict(regions)


def _event_signal(expression: object) -> str:
    """Resolve direct signals or an exact selected lane to a stable local event key."""
    direct = _direct_signal(expression)
    if direct:
        return direct
    bits = _ordered_bits(expression)
    if bits and len(bits) == 1 and bits[0] is not None:
        signal, lane = bits[0]
        if lane is not None:
            return f"@event:{signal}:{lane}"
        return signal
    return ""


def _guard_level(expression: object, truth: bool | None) -> tuple[str, int] | None:
    """Resolve a simple scalar Boolean guard and the level enabling its branch."""
    if truth is None or not isinstance(expression, dict) or not _scalar(expression.get("type")):
        return None
    inverted = expression.get("kind") == "UnaryOp" and expression.get("op") in {"LogicalNot", "BitwiseNot"}
    operand = expression.get("operand") if inverted else expression
    if not isinstance(operand, dict) or not _scalar(operand.get("type")):
        return None
    signal = _event_signal(operand)
    return (signal, int(truth) ^ int(inverted)) if signal else None


def _mux_controls(expression: object) -> set[BitRef]:
    """Collect explicit selectors of conditional data expressions."""
    return {bit for node in _nodes(expression) if node.get("kind") == "ConditionalOp"
            for condition in node.get("conditions", ()) for bit in _read_bits(condition.get("expr"))}


def _guard_signature(guards: tuple[Guard, ...]) -> tuple[tuple[str, bool | None], ...]:
    """Compare elaborated guard expressions without their source positions."""
    def semantic(value):
        """Retain symbols, operations and constants, not source coordinates."""
        if isinstance(value, dict):
            return {key: semantic(child) for key, child in value.items() if not key.startswith("source_")}
        if isinstance(value, list):
            return [semantic(child) for child in value]
        return value
    return tuple((json.dumps(semantic(expr), sort_keys=True), truth) for expr, truth in guards)


def _guard_comparisons(guards: tuple[Guard, ...]) -> frozenset[tuple[str, str, str]]:
    """Extract required direct scalar equality/inequality conjuncts only."""
    comparisons = set()
    pending = list(guards)
    while pending:
        expr, truth = pending.pop()
        if not isinstance(expr, dict) or truth is None or expr.get("kind") != "BinaryOp":
            continue
        op = expr.get("op")
        if op == "LogicalAnd" and truth:
            pending.extend((expr.get(side), True) for side in ("left", "right"))
        elif op in {"Equality", "Inequality"}:
            left, right = (expr.get(side, {}) for side in ("left", "right"))
            a, b = _direct_signal(left), _direct_signal(right)
            if a and b and a != b and _scalar(left.get("type")) and _scalar(right.get("type")):
                comparisons.add((*sorted((a, b)), "eq" if (op == "Equality") == truth else "ne"))
    return frozenset(comparisons)


def _writes(statement: object, guards: tuple[Guard, ...] = ()) -> Iterator[tuple[dict, tuple[Guard, ...]]]:
    """Yield individual assignments and their enclosing control expressions.

    Only simple branches expose a known Boolean level. Case and procedural
    loop conditions contribute dependencies but not a proven blocking level.
    """
    if isinstance(statement, list):
        for child in statement:
            yield from _writes(child, guards)
        return
    if not isinstance(statement, dict):
        return
    kind = statement.get("kind")
    if kind == "Assignment":
        yield statement, guards
        return
    if kind == "Conditional":
        conditions = tuple(c.get("expr") for c in statement.get("conditions", ()))
        if not conditions:
            conditions = (statement.get("condition"),)
        constant = _constant_bit(conditions[0]) if len(conditions) == 1 else None
        for branch, truth in (("ifTrue", True), ("ifFalse", False)):
            if constant is not None and bool(constant) != truth:
                continue
            branch_guards = tuple((expr, truth if len(conditions) == 1 else None) for expr in conditions if constant is None)
            yield from _writes(statement.get(branch), guards + branch_guards)
        return
    if kind in {"Case", "CaseStatement"}:
        items = statement.get("items", ())
        conditions = ((statement.get("expr"), None),) + tuple(
            (expr, None) for item in items for expr in item.get("expressions", ()))
        for item in items:
            yield from _writes(item.get("stmt"), guards + conditions)
        yield from _writes(statement.get("defaultCase"), guards + conditions)
        return
    if kind in {"ForLoop", "WhileLoop", "DoWhileLoop", "RepeatLoop", "ForeachLoop"}:
        conditions = tuple((statement.get(key), None) for key in ("stopExpr", "cond", "condition", "count"))
        yield from _writes(statement.get("body"), guards + conditions)
        return
    for key, child in statement.items():
        if key not in {"type", "timing", "definition", "sourceRange"}:
            yield from _writes(child, guards)


def _constant_bit(expression: object) -> int | None:
    """Accept only exact elaborated two-state scalar constants."""
    if not isinstance(expression, dict):
        return None
    value = str(expression.get("constant", expression.get("value", ""))).lower()
    if value in {"0", "1'b0", "1'd0", "'0"}:
        return 0
    if value in {"1", "1'b1", "1'd1", "'1"}:
        return 1
    return None



def _literal_value(expression: object, width: int) -> int | None:
    """Read an elaborated two-state constant fitting the requested packed width."""
    if not isinstance(expression, dict):
        return None
    text = str(expression.get("constant", expression.get("value", ""))).lower().replace("_", "")
    if text in {"'0", "'1"}:
        return 0 if text == "'0" else (1 << width) - 1
    match = re.fullmatch(r"(\d+)'s?([bdho])([0-9a-f]+)", text)
    try:
        if match and int(match[1]) == width:
            value = int(match[3], {"b": 2, "d": 10, "h": 16, "o": 8}[match[2]])
        elif re.fullmatch(r"\d+", text):
            value = int(text)
        else:
            return None
    except ValueError:
        return None
    return value if 0 <= value < (1 << width) else None


def _packed_reset_shift(target: str, typ: str, reset_branch: object, release_branch: object) -> tuple[int, tuple[int, ...]] | None:
    """Recognize a full packed constant-assertion, constant-injecting shift chain.

    Return lanes in release propagation order, not numeric index order. Reject
    conditional writes, partial writes and computed or ambiguous shift inputs.
    """
    indices = _packed_indices(typ)
    if indices is None or len(indices) < 2 or None in indices:
        return None
    expressions = []
    for branch in (reset_branch, release_branch):
        writes = [(a, g) for a, g in _writes(branch) if target in _targets(a.get("left"))]
        if len(writes) != 1:
            return None
        assignment, guards = writes[0]
        if guards or _direct_signal(assignment.get("left")) != target or assignment.get("isNonBlocking") is False:
            return None
        expressions.append(assignment.get("right"))
    reset, release = expressions
    width = len(indices)
    value = _literal_value(reset, width)
    if value not in (0, (1 << width) - 1):
        return None
    asserted = int(value != 0)
    if not isinstance(release, dict) or release.get("kind") != "Concatenation":
        return None
    operands = release.get("operands", ())
    if len(operands) != 2:
        return None
    # The injected bit must be the deasserted value. The other operand must
    # be an exact slice of the same register, without arithmetic or guards.
    for order, constant, tail in ((indices, operands[0], operands[1]),
                                  (tuple(reversed(indices)), operands[1], operands[0])):
        shifted_lanes = order[:-1] if order == indices else tuple(reversed(order[:-1]))
        if (_scalar(constant.get("type")) and _constant_bit(constant) == 1 - asserted
                and _ordered_bits(tail) == [(target, bit) for bit in shifted_lanes]):
            return asserted, tuple(order)
    return None


def _increment_source(expression: object) -> str:
    """Recognize a full-width modular increment by one, not arbitrary arithmetic."""
    if not isinstance(expression, dict) or expression.get("kind") != "BinaryOp" or expression.get("op") != "Add":
        return ""
    width = _packed_indices(expression.get("type"))
    left, right = expression.get("left", {}), expression.get("right", {})
    if width and _packed_indices(left.get("type")) == width and _literal_value(right, len(width)) == 1:
        return _direct_signal(left)
    return ""


def _gray_source(expression: object) -> str:
    """Recognize only a width-preserving binary XOR logical right shift by one."""
    if not isinstance(expression, dict) or expression.get("kind") != "BinaryOp" or expression.get("op") != "BinaryXor":
        return ""
    indices = _packed_indices(expression.get("type"))
    if indices is None or len(indices) < 2:
        return ""
    for direct, shifted in ((expression.get("left"), expression.get("right")),
                            (expression.get("right"), expression.get("left"))):
        source = _direct_signal(direct)
        if (source and isinstance(shifted, dict) and shifted.get("kind") == "BinaryOp"
                and shifted.get("op") == "LogicalShiftRight" and (_integer(shifted.get("right")) == 1 or _literal_value(shifted.get("right"), len(indices)) == 1)
                and _direct_signal(shifted.get("left")) == source
                and all(_packed_indices(node.get("type")) is not None
                        and len(_packed_indices(node.get("type"))) == len(indices)
                        for node in (direct, shifted, shifted["left"]))):
            return source
    return ""


def _gray_function(subroutine: dict) -> int | None:
    """Recognize an automatic one-input Gray function with an optional local increment.

    Only straight-line return or local assignment plus return is supported;
    other writes, calls, conditional execution and nonlocal data are rejected.
    """
    args = subroutine.get("arguments", ())
    width = _packed_indices(subroutine.get("returnType"))
    if (subroutine.get("subroutineKind") != "Function" or subroutine.get("defaultLifetime") != "Automatic"
            or len(args) != 1 or args[0].get("direction") != "In" or width is None or len(width) < 2
            or _packed_indices(args[0].get("type")) != width):
        return None
    argument = str(args[0].get("addr", ""))
    body = subroutine.get("body", {})
    if not isinstance(body, dict):
        return None
    if body.get("kind") == "Block" and body.get("blockKind") == "Sequential":
        body = body.get("body", {})
    statements = body.get("list", ()) if body.get("kind") == "List" else [body]
    local = {str(m.get("addr")): m for m in subroutine.get("members", ())
             if m.get("kind") == "Variable" and m.get("lifetime") == "Automatic"
             and not m.get("initializer") and _packed_indices(m.get("type")) == width
             and m.get("flags") != "compiler_generated"}
    if any(stmt.get("kind") == "VariableDeclaration" and _symbol(stmt) not in local for stmt in statements):
        return None
    statements = [stmt for stmt in statements if stmt.get("kind") != "VariableDeclaration"]
    if not argument or not statements or statements[-1].get("kind") != "Return":
        return None
    encoded = _gray_source(statements[-1].get("expr"))
    if encoded == argument and len(statements) == 1:
        return len(width)
    if len(statements) != 2 or statements[0].get("kind") != "ExpressionStatement" or encoded not in local:
        return None
    assignment = statements[0].get("expr", {})
    rhs = assignment.get("right", {})
    if (assignment.get("kind") == "Assignment" and assignment.get("isNonBlocking") is not True
            and _direct_signal(assignment.get("left")) == encoded
            and rhs.get("kind") == "BinaryOp" and rhs.get("op") == "Add"
            and _direct_signal(rhs.get("left")) == argument
            and _packed_indices(rhs.get("type")) == width and _literal_value(rhs.get("right"), len(width)) == 1):
        return len(width)
    return None


def _bounded_gray_function(subroutine: dict) -> int | None:
    """Exhaustively check a small pure two-state combinational Gray encoder.

    This is deliberately not a SystemVerilog interpreter. Only straight-line
    blocking local assignments, fixed zero-based unsigned packed types and
    a small expression subset are evaluated. Unsupported semantics fail closed.
    The complete cyclic input space must encode bijectively with one-bit steps.
    Pointer update/hold, reset and timing are separate obligations.
    """
    args = subroutine.get("arguments", ())
    indices = _packed_indices(subroutine.get("returnType"))
    if (subroutine.get("subroutineKind") != "Function" or subroutine.get("defaultLifetime") != "Automatic"
            or len(args) != 1 or args[0].get("direction") != "In" or indices is None
            or not 2 <= len(indices) <= 8 or _packed_indices(args[0].get("type")) != indices):
        return None
    argument = str(args[0].get("addr", ""))
    locals_ = {str(n["addr"]): n for n in subroutine.get("members", ())
               if n.get("kind") == "Variable" and n.get("lifetime") == "Automatic"
               and "addr" in n and "initializer" not in n}
    returns = [key for key, n in locals_.items() if n.get("flags") == "compiler_generated"]
    if len(returns) != 1 or not argument:
        return None
    body = subroutine.get("body", {})
    if body.get("kind") == "Block" and body.get("blockKind") == "Sequential":
        body = body.get("body", {})
    statements = body.get("list", ()) if body.get("kind") == "List" else [body]
    if len(statements) > 32:
        return None

    def width(node):
        """Reject noncanonical or signed packed values except folded constants."""
        typ = node.get("type", "")
        lanes = _packed_indices(typ)
        if lanes is None or lanes not in ((None,), tuple(range(len(lanes) - 1, -1, -1))):
            raise ValueError("unsupported type")
        if " signed" in typ and "constant" not in node and node.get("kind") != "IntegerLiteral":
            raise ValueError("unsupported signed operation")
        return len(lanes)

    def evaluate(node, values, previous=None):
        """Evaluate only side-effect-free, width-bounded two-state expressions."""
        bits = width(node)
        mask = (1 << bits) - 1
        kind = node.get("kind")
        if "constant" in node or kind == "IntegerLiteral":
            value = _literal_value(node, bits)
            if value is None:
                raise ValueError("unknown constant")
            return value
        if kind == "NamedValue":
            return values[_symbol(node)] & mask
        if kind == "LValueReference" and previous is not None:
            return previous & mask
        if kind == "Conversion":
            operand = node["operand"]
            value = evaluate(operand, values, previous)
            if " signed" in operand.get("type", "") and bits > width(operand) and value & (1 << (width(operand) - 1)):
                raise ValueError("unsupported signed extension")
            return value & mask
        if kind == "BinaryOp":
            a = evaluate(node["left"], values, previous)
            b = evaluate(node["right"], values, previous)
            op = node.get("op")
            if op == "LogicalShiftRight":
                return (a >> b) & mask if b < width(node["left"]) else 0
            if op not in {"Add", "Subtract", "BinaryXor", "BinaryAnd", "BinaryOr"}:
                raise ValueError("unsupported binary operation")
            return {"Add": a + b, "Subtract": a - b, "BinaryXor": a ^ b,
                    "BinaryAnd": a & b, "BinaryOr": a | b}[op] & mask
        if kind == "ConditionalOp" and len(node.get("conditions", ())) == 1:
            cond = evaluate(node["conditions"][0]["expr"], values, previous)
            return evaluate(node["left" if cond else "right"], values, previous) & mask
        if kind in {"ElementSelect", "RangeSelect"}:
            base = node["value"]
            if kind == "ElementSelect":
                low = high = evaluate(node["selector"], values, previous)
            elif node.get("selectionKind") == "Simple":
                high, low = (evaluate(node[key], values, previous) for key in ("left", "right"))
            else:
                raise ValueError("unsupported selection")
            if not 0 <= low <= high < width(base) or high - low + 1 != bits:
                raise ValueError("invalid selection")
            return (evaluate(base, values, previous) >> low) & mask
        if kind == "Concatenation":
            value = 0
            for operand in node["operands"]:
                value = (value << width(operand)) | evaluate(operand, values, previous)
            return value & mask
        raise ValueError("unsupported expression")

    outputs = []
    try:
        for value in range(1 << len(indices)):
            values = {argument: value}
            for stmt in statements:
                if stmt.get("kind") == "VariableDeclaration" and _symbol(stmt) in locals_:
                    continue
                assign = stmt.get("expr", {})
                if stmt.get("kind") != "ExpressionStatement" or assign.get("kind") != "Assignment" or assign.get("isNonBlocking") is not False:
                    return None
                left = assign["left"]
                if left.get("kind") == "NamedValue" and _symbol(left) in locals_:
                    target = _symbol(left)
                    # Slang represents a compound assignment using an explicit
                    # LValueReference in its RHS. Bind it only to this local.
                    values[target] = evaluate(assign["right"], values, values.get(target)) & ((1 << width(left)) - 1)
                elif left.get("kind") == "ElementSelect" and left["value"].get("kind") == "NamedValue" and _symbol(left["value"]) in locals_:
                    target = _symbol(left["value"])
                    bit = evaluate(left["selector"], values)
                    if bit >= width(left["value"]) or width(left) != 1:
                        return None
                    values[target] = (values[target] & ~(1 << bit)) | (evaluate(assign["right"], values) << bit)
                else:
                    return None
            outputs.append(values[returns[0]])
    except (ValueError, KeyError, TypeError, IndexError):
        return None
    return len(indices) if (outputs[0] == 0 and len(set(outputs)) == len(outputs)
                            and all((a ^ b).bit_count() == 1 for a, b in zip(outputs, outputs[1:] + outputs[:1]))) else None


def _gray_data_source(expression: dict, functions: dict[str, int]) -> str:
    """Return a direct encoding source or a recognized pure Gray function argument."""
    direct = _gray_source(expression)
    if direct:
        return direct
    if not isinstance(expression, dict) or expression.get("kind") != "Call":
        return ""
    width = functions.get(_symbol(expression.get("subroutine")))
    args = expression.get("arguments", ())
    indices = _packed_indices(expression.get("type"))
    if width and indices is not None and len(indices) == width and len(args) == 1:
        arg_indices = _packed_indices(args[0].get("type"))
        if arg_indices is not None and len(arg_indices) == width:
            return _direct_signal(args[0])
    return ""


def _scope(body: dict, path: str) -> Iterator[tuple[dict, str]]:
    """Visit active generated scopes without flattening away their names."""
    for member in body.get("members", ()):
        if not isinstance(member, dict) or member.get("isUninstantiated"):
            continue
        kind = member.get("kind")
        if kind in {"GenerateBlock", "GenerateBlockArray"}:
            name = member.get("name") or f"[{member.get('constructIndex', '?')}]"
            child_path = f"{path}{name}" if name.startswith("[") else f"{path}.{name}"
            yield from _scope(member, child_path)
        elif kind == "StatementBlock":
            yield from _scope(member, path)
        else:
            yield member, path


def _reset_branches(statement: dict, reset: str) -> tuple[str, object, object]:
    """Identify a simple first reset branch and its data-release branch."""
    if not reset:
        return "", None, None
    stmt = statement.get("stmt")
    while isinstance(stmt, dict) and stmt.get("kind") in {"Block", "StatementList"}:
        stmt = stmt.get("body")
        if isinstance(stmt, list):
            if len(stmt) != 1:
                return "", None, None
            stmt = stmt[0]
    if not isinstance(stmt, dict) or stmt.get("kind") != "Conditional":
        return "", None, None
    conditions = stmt.get("conditions", [])
    if len(conditions) != 1:
        return "", None, None
    expr = conditions[0].get("expr", {})
    edge = "posedge"
    if expr.get("kind") == "UnaryOp" and expr.get("op") in {"LogicalNot", "BitwiseNot"}:
        edge = "negedge"
        expr = expr.get("operand", {})
    if not _scalar(expr.get("type")) or _event_signal(expr) != reset:
        return "", None, None
    return edge, stmt.get("ifTrue"), stmt.get("ifFalse")


def _branch_value(branch: object, target: str) -> int | None:
    """Recognize one unconditional constant write in a simple branch."""
    writes = [node for node in _nodes(branch) if node.get("kind") == "Assignment"
              and target in _targets(node.get("left"))]
    if (len(writes) != 1 or _direct_signal(writes[0].get("left")) != target
            or any(node.get("kind") in {"Conditional", "Case", "ForLoop", "Call"}
                   for node in _nodes(branch))):
        return None
    indices = _packed_indices(writes[0].get("left", {}).get("type"))
    return (_literal_value(writes[0].get("right"), len(indices)) if indices is not None
            else _constant_bit(writes[0].get("right")))


def _normalize_types(ast: dict, *, consume_ast: bool = False) -> dict:
    """Resolve Slang type aliases and flatten supported packed record fields.

    Use elaborated type identities, never a field name alone. The returned
    in-memory tree leaves the persisted AST untouched. A caller that owns a
    freshly parsed tree may explicitly consume it to avoid a full deep copy.
    Unknown types, unions, and unsupported layouts remain opaque.
    """
    aliases = {str(n["addr"]): n.get("target" if n["kind"] == "TypeAlias" else "baseType")
               for n in _nodes(ast) if n.get("kind") in {"TypeAlias", "EnumType"} and "addr" in n}
    parameters = {str(n["addr"]): n.get("value") for n in _nodes(ast)
                  if n.get("kind") in {"Parameter", "EnumValue"} and "addr" in n
                  and isinstance(n.get("value"), str)}
    layouts = {}
    arrays = {}

    def resolve(typ, seen=frozenset()):
        """Resolve an alias or bounded packed structure to a type and field map."""
        if not isinstance(typ, str) or typ in seen:
            return typ, {}
        if typ in layouts:
            return layouts[typ]
        ref = typ.split(" ", 1)[0]
        if ref in aliases and not any(ch in typ for ch in "[]{}"):
            target = aliases[ref]
            result = resolve(target, seen | {typ})
            if isinstance(target, str) and target in arrays:
                arrays[typ] = arrays[target]
        elif (array := re.fullmatch(r"(logic|bit|reg)( signed| unsigned)?((?:\[-?\d+:-?\d+\])+)?\$((?:\[-?\d+:-?\d+\])+)", typ)) or (
                array := re.fullmatch(r"(logic|bit|reg)( signed| unsigned)?()((?:\[-?\d+:-?\d+\]){2,})", typ)):
            # Slang writes unpacked dimensions after '$'. Packed dimensions
            # are MSB-first; an unpacked array uses its declared index order.
            dims = [tuple(map(int, pair)) for pair in re.findall(r"\[(-?\d+):(-?\d+)\]", array[4])]
            inner = [tuple(map(int, pair)) for pair in re.findall(r"\[(-?\d+):(-?\d+)\]", array[3] or "")]
            width = 1
            for left, right in dims + inner:
                width *= abs(left - right) + 1
            if width <= MAX_PACKED_WIDTH:
                outer = dims[0]
                stride = width // (abs(outer[0] - outer[1]) + 1)
                arrays[typ] = (outer, stride)
                result = f"{array[1]}[{width-1}:0]", {}
            else:
                result = typ, {}
        elif typ.startswith("struct packed{"):
            start = len("struct packed{")
            depth, end, fields, cursor = 0, None, [], start
            for i in range(start, len(typ)):
                char = typ[i]
                if char == "{":
                    depth += 1
                elif char == "}":
                    if depth == 0:
                        end = i
                        break
                    depth -= 1
                elif char == ";" and depth == 0:
                    fields.append(typ[cursor:i].strip())
                    cursor = i + 1
            result = typ, {}
            if (end is not None and not typ[cursor:end].strip() and fields
                    and not any(ch in typ[end+1:] for ch in "[]{}")):
                parsed = []
                for field_text in fields:
                    field_type, sep, name = field_text.rpartition(" ")
                    canonical, _ = resolve(field_type, seen | {typ})
                    indices = _packed_indices(canonical)
                    if not sep or not re.fullmatch(r"[A-Za-z_$][\w$]*", name) or indices is None:
                        break
                    parsed.append((name, len(indices)))
                else:
                    width = sum(w for _, w in parsed)
                    if width <= MAX_PACKED_WIDTH and len({n for n, _ in parsed}) == len(parsed):
                        offset, field_map = width, {}
                        for name, size in parsed:
                            field_map[name] = (offset - 1, offset - size)
                            offset -= size
                        result = f"logic[{width-1}:0]", field_map
        else:
            # Slang serializes the standard integer atom types by name.
            atom = re.fullmatch(r"(byte|shortint|int|integer|longint|time)(?: signed| unsigned)?", typ)
            if atom:
                width = {"byte": 8, "shortint": 16, "int": 32, "integer": 32, "longint": 64, "time": 64}[atom[1]]
                signed = "" if typ.endswith(" unsigned") or atom[1] == "time" else " signed"
                result = f"logic{signed}[{width-1}:0]", {}
            else:
                result = typ, {}
        layouts[typ] = result
        return result

    def normalize(node):
        """Rewrite only resolved type and field expressions, preserving locations."""
        if isinstance(node, list):
            if consume_ast:
                for index, child in enumerate(node):
                    node[index] = normalize(child)
                return node
            return [normalize(child) for child in node]
        if not isinstance(node, dict):
            return node
        # Preserve the original expression metadata before visiting children:
        # packed-field and array selection use the declared, not flattened, type.
        kind = node.get("kind")
        value = node.get("value")
        value_type = value.get("type") if isinstance(value, dict) else None
        selector_index = _integer(node.get("selector")) if kind == "ElementSelect" else None
        types = {key: node[key] for key in ("type", "returnType") if key in node}
        if consume_ast:
            result = node
            for key, child in node.items():
                result[key] = normalize(child)
        else:
            result = {key: normalize(child) for key, child in node.items()}
        for key, declared in types.items():
            result[key] = resolve(declared)[0]
        # References to elaborated parameters do not always carry a constant
        # field (e.g. a parameter passed into a generic flop). Use the resolved
        # symbol's value, not its initializer or its spelling.
        if kind == "NamedValue" and "constant" not in result:
            value = parameters.get(_symbol(node))
            width = _packed_indices(result.get("type"))
            if value is not None and width is not None and _literal_value({"value": value}, len(width)) is not None:
                result["constant"] = value
        if kind == "MemberAccess" and isinstance(value, dict):
            _, fields = resolve(value_type)
            field_name = str(node.get("member", "")).split(" ", 1)[-1]
            field_range = fields.get(field_name)
            indices = _packed_indices(result.get("type"))
            if field_range and indices is not None and len(indices) == field_range[0] - field_range[1] + 1:
                # Preserve the field's own indexing direction in its result type.
                result.update(kind="RangeSelect", selectionKind="Simple",
                              left={"kind": "IntegerLiteral", "constant": str(field_range[0])},
                              right={"kind": "IntegerLiteral", "constant": str(field_range[1])})
                result.pop("member", None)
        if kind in {"ElementSelect", "RangeSelect"} and isinstance(value, dict):
            layout = arrays.get(value_type) if isinstance(value_type, str) else None
            if layout:
                (left, right), stride = layout
                index = selector_index
                indices = _packed_indices(result.get("type"))
                if (kind == "ElementSelect" and index is not None
                        and min(left, right) <= index <= max(left, right)
                        and indices is not None and len(indices) == stride):
                    offset = abs(index - right) * stride
                    result.update(kind="RangeSelect", selectionKind="Simple",
                                  left={"kind": "IntegerLiteral", "constant": str(offset + stride - 1)},
                                  right={"kind": "IntegerLiteral", "constant": str(offset)})
                    result.pop("selector", None)
                else:
                    result["opaqueSelection"] = True
        return result

    tree = normalize(ast)
    # Propagate conservative external function reads to their call sites.
    # Calls still remain a coverage gap: side effects, arbitrary control flow
    # and exact output-bit dependencies are not certified by this summary.
    functions = {str(n["addr"]): n for n in _nodes(tree)
                 if n.get("kind") == "Subroutine" and n.get("subroutineKind") == "Function" and "addr" in n}
    reads, dependencies = {}, {}
    for key, function in functions.items():
        locals_ = {str(n["addr"]) for n in _nodes(function.get("members", []))
                   if n.get("kind") in {"Variable", "FormalArgument", "Net"} and "addr" in n}
        locals_.update(str(n["addr"]) for n in function.get("arguments", ()) if "addr" in n)
        body = [function.get("body"), function.get("members", [])]
        reads[key] = {_symbol(n): {"kind": "NamedValue", "symbol": n.get("symbol"), "type": n.get("type")}
                      for n in _nodes(body) if n.get("kind") == "NamedValue" and "constant" not in n
                      and _symbol(n) and _symbol(n) not in locals_}
        dependencies[key] = {_symbol(n.get("subroutine")) for n in _nodes(body) if n.get("kind") == "Call"}
    # A monotonic union handles nested calls and recursion without evaluating Tcl,
    # SV functions, or any other user-authored code.
    changed = True
    while changed:
        changed = False
        for key, callees in dependencies.items():
            previous = len(reads[key])
            for callee in callees & functions.keys():
                reads[key].update(reads[callee])
            changed |= previous != len(reads[key])
    for node in list(_nodes(tree)):
        if node.get("kind") == "Call" and (external := reads.get(_symbol(node.get("subroutine")))):
            node["externalReads"] = list(external.values())
    return tree


def load_design(ast: dict, top: str, config: dict | None = None, *,
                consume_ast: bool = False, clockless_candidate: bool = False) -> Design:
    """Collect hierarchical assignments and edge-triggered register endpoints.

    A caller screening explicit clockless intent may omit the generic missing
    register diagnostic after the AST gate. It must still check the extracted
    structure with clockless_structure_issue before accepting that intent.
    """
    aliases = {str(n["addr"]): n.get("target") for n in _nodes(ast)
               if n.get("kind") == "TypeAlias" and "addr" in n}

    def unpacked_array(typ: object) -> bool:
        """Identify a declared fixed unpacked array without guessing a memory name."""
        seen = set()
        while isinstance(typ, str) and typ not in seen:
            if re.search(r"\$\[-?\d+:-?\d+\]", typ):
                return True
            seen.add(typ)
            typ = aliases.get(typ.split(" ", 1)[0])
        return False

    memory_signals = {str(n["addr"]) for n in _nodes(ast)
                      if n.get("kind") in {"Variable", "Net"} and "addr" in n
                      and unpacked_array(n.get("type"))}
    ast = _normalize_types(ast, consume_ast=consume_ast)
    roots = [n for n in ast["design"]["members"]
             if n.get("kind") == "Instance" and n.get("name") == top]
    if len(roots) != 1 or not isinstance(roots[0].get("body"), dict):
        raise ValueError(f"missing unique elaborated top: {top}")
    design = Design(memory_signals=memory_signals)
    synchronous_candidates = {}
    synchronous_overrides = {}
    gray_wires = {}
    gray_register_inputs = {}
    increment_wires = {}
    updates = {}
    functions = {str(node["addr"]): width for node in _nodes(ast)
                 if node.get("kind") == "Subroutine" and "addr" in node
                 and (width := (_gray_function(node) or _bounded_gray_function(node))) is not None}
    increment_functions = {str(node["addr"]) for node in _nodes(ast)
                           if node.get("kind") == "Subroutine" and "addr" in node
                           and _gray_function(node) and any(n.get("kind") == "BinaryOp" and n.get("op") == "Add"
                                                            for n in _nodes(node.get("body")))}
    root = roots[0]
    for port, _ in _scope(root["body"], top):
        if port.get("kind") == "Port" and (not _symbol(port) or port.get("direction") not in {"In", "Out"}):
            design.limitations.add(f"Unsupported boundary port: {port.get('name', '?')}")
            continue
        if port.get("kind") == "Port":
            design.boundary_names[_symbol(port)] = port["name"]
        if port.get("kind") == "Port" and port.get("direction") == "In":
            design.inputs[_symbol(port)] = port["name"]
            if port.get("type"):
                design.types[_symbol(port)] = port["type"]
        elif port.get("kind") == "Port" and port.get("direction") == "Out":
            design.outputs.add(_symbol(port))

    def connect(left: object, right: object, controls: set[BitRef], transparent: bool,
                location: object = None, role: str = "combinational_assignment") -> None:
        """Record precise data lanes and conservative clock/reset alias facts."""
        regions = _write_regions(left, right, controls)
        targets = {target for target, _ in regions}
        sources = {source for source, _ in _read_bits(right) | controls | _lvalue_controls(left)}
        expr = right if isinstance(right, dict) else {}
        left_indices = _packed_indices(left.get("type")) if isinstance(left, dict) else None
        right_indices = _packed_indices(expr.get("type"))
        direct = (transparent and bool(_direct_signal(left)) and bool(_direct_signal(expr))
                  and (left_indices is None or right_indices is None or len(left_indices) == len(right_indices)))
        invert = (transparent and bool(_direct_signal(left)) and expr.get("kind") == "UnaryOp"
                  and expr.get("op") in {"BitwiseNot", "LogicalNot"}
                  and _scalar(expr.get("type")) and _scalar(expr.get("operand", {}).get("type"))
                  and bool(_direct_signal(expr.get("operand"))))
        left_bits, right_bits = _ordered_bits(left), _ordered_bits(right)
        static_wiring = (left_bits is not None and right_bits is not None
                         and len(left_bits) == len(right_bits) and not controls and not _lvalue_controls(left))
        data_logic = not invert and not direct and not (transparent and static_wiring) and _constant_bit(expr) is None
        for (target, bit), reads in regions.items():
            design.bit_links[target][bit].update(reads)
            if data_logic:
                design.combinational_regions.add((target, bit))
        for dst in targets:
            design.locate(dst, location, role)
            lanes = {bit for target, bit in regions if target == dst}
            previous = design.connected_regions[dst]
            # Disjoint static drivers of packed lanes are not a conflict.
            # Whole/unknown writes or overlapping lanes remain ambiguous.
            if previous and (None in previous or None in lanes or previous & lanes):
                design.ambiguous_event_wires.add(dst)
            previous.update(lanes)
            design.links[dst].update(sources)
            if (direct or invert) and len(targets) == len(sources) == 1:
                source = next(iter(sources))
                if source in design.aliases[dst] and ((dst, source) in design.inverted) != invert:
                    design.aliases[dst].add("")
                design.aliases[dst].add(source)
                if invert:
                    design.inverted.add((dst, source))
            else:
                design.aliases[dst].add("")
                if data_logic:
                    design.combinational.add(dst)
        if transparent and static_wiring:
            for left_lane, right_lane in zip(left_bits, right_bits):
                if left_lane is not None and right_lane is not None:
                    design.event_wires[left_lane] = right_lane
        if transparent and len(targets) == 1 and _scalar(expr.get("type")) and _direct_signal(left):
            target = _direct_signal(left)
            if expr.get("kind") == "ConditionalOp":
                design.event_logic[target] = "MUX"
                # Record only exact scalar muxes; keep all observed data dependencies.
                conditions = expr.get("conditions", ())
                if (not controls and _scalar(left.get("type")) and len(conditions) == 1
                        and not conditions[0].get("pattern")):
                    guard = _guard_level(conditions[0].get("expr"), True)
                    branches = (expr.get("left"), expr.get("right"))
                    if guard and all(isinstance(branch, dict) and _scalar(branch.get("type"))
                                     and _direct_signal(branch) for branch in branches):
                        design.event_muxes[target] = (*guard, *map(_direct_signal, branches))
            elif expr.get("kind") == "BinaryOp" and expr.get("op") in {"BinaryAnd", "BinaryOr", "LogicalAnd", "LogicalOr"}:
                design.event_logic[target] = "GATE"
        if transparent and len(targets) == 1 and _scalar(expr.get("type")) and expr.get("kind") == "BinaryOp" and expr.get("op") == "BinaryXor":
            lhs, rhs = (_direct_signal(expr.get(side)) for side in ("left", "right"))
            target = _direct_signal(left)
            if target and lhs and rhs and lhs != rhs:
                design.xor_outputs[target] = (lhs, rhs)
        if (transparent and not controls and _direct_signal(left) and len(targets) == 1
                and left_indices is not None and right_indices is not None and len(left_indices) == len(right_indices)):
            encoded = _gray_data_source(expr, functions)
            if encoded and _symbol(expr.get("subroutine")) not in increment_functions:
                gray_wires[_direct_signal(left)] = encoded
            increment = _increment_source(expr)
            if increment:
                increment_wires[_direct_signal(left)] = increment
        if not targets:
            design.limitations.add("Unresolved assignment target")

    def indexed_memory_accesses(expr: object) -> dict[str, set[BitRef]]:
        """Collect address dependencies of observed dynamic unpacked-array accesses."""
        accesses = defaultdict(set)
        for node in _nodes(expr):
            if node.get("kind") != "ElementSelect":
                continue
            memory = _direct_signal(node.get("value"))
            if memory in design.memory_signals:
                indices = _read_bits(node.get("selector"))
                if indices:
                    accesses[memory].update(indices)
        return dict(accesses)

    def visit(instance: dict, path: str) -> None:
        """Walk elaborated instances without guessing unresolved bindings."""
        body = instance.get("body")
        if not isinstance(body, dict):
            design.limitations.add(f"Opaque instance: {path}")
            return
        members = list(_scope(body, path))
        # Resolve declarations before traversing procedural blocks.
        for member, member_path in members:
            if member.get("kind") in {"Variable", "Net"}:
                ident = str(member.get("addr", ""))
                design.names[ident] = f"{member_path}.{member.get('name', '?')}"
                design.types[ident] = member.get("type", "")
                design.locate(ident, member, "declaration")
            elif member.get("kind") == "Port":
                design.locate(_symbol(member), member, "port_declaration")
        for member, path in members:
            kind = member.get("kind")
            initializer = member.get("initializer")
            net_type = member.get("netType")
            if (kind == "Net" and isinstance(initializer, dict) and member.get("addr")
                    and isinstance(net_type, dict) and net_type.get("name") in {"wire", "uwire"}
                    and not any(key in member for key in ("delay", "driveStrength0", "driveStrength1", "chargeStrength"))):
                # Slang stores a net declaration assignment on the Net symbol.
                # It is continuous wiring, unlike a variable's initial value.
                # Reuse the normal continuous-assignment path, including driver
                # ambiguity, lane dependencies, event muxes and source tracing.
                member = {**member, "kind": "ContinuousAssign", "assignment": {
                    "kind": "Assignment",
                    "left": {"kind": "NamedValue", "symbol": str(member["addr"]),
                             "type": member.get("type")},
                    "right": initializer,
                    **{key: value for key, value in member.items() if key.startswith("source_")},
                }}
                kind = "ContinuousAssign"
            if kind in {"Variable", "Net"}:
                ident = str(member.get("addr", ""))
                if initializer:
                    design.limitations.add(f"Declaration initializer: {design.names[ident]}")
            elif kind == "Instance":
                child = member.get("body")
                if not isinstance(child, dict):
                    design.limitations.add(f"Opaque child of {path}")
                    continue
                ports = {p["name"]: p for p, _ in _scope(child, path) if p.get("kind") == "Port"}
                for binding in member.get("connections", ()):
                    port = ports.get(binding.get("port", {}).get("name"), {})
                    ident = _symbol(port)
                    expr = binding.get("expr")
                    if not ident or not isinstance(expr, dict):
                        design.limitations.add(f"Unresolved port binding in {path}")
                        continue
                    if any(n.get("kind") in {"Call", "MemberAccess", "HierarchicalValue", "StreamingConcatenation"}
                           or n.get("kind") in {"ElementSelect", "RangeSelect"} and _ordered_bits(n) is None
                           for n in _nodes(expr)):
                        design.limitations.add(f"Opaque or whole-signal port binding in {path}")
                    internal = {"kind": "NamedValue", "symbol": ident, "type": port.get("type")}
                    if port.get("direction") == "In":
                        connect(internal, expr, set(), True, expr, "port_binding")
                        design.locate(ident, member, "instance_site")
                    elif port.get("direction") == "Out":
                        left = expr.get("left") if expr.get("kind") == "Assignment" else expr
                        connect(left, internal, set(), True, expr, "port_binding")
                        for target in _targets(left):
                            design.locate(target, member, "instance_site")
                    else:
                        design.limitations.add(f"Unsupported port direction in {path}")
                visit(member, f"{path}.{member.get('name', '?')}")
            elif kind in {"ContinuousAssign", "ProceduralBlock"}:
                statement = member.get("assignment") if kind == "ContinuousAssign" else member.get("body", {})
                nodes = list(_nodes(statement))
                if any(n.get("kind") in {"Call", "MemberAccess", "ForLoop", "HierarchicalValue",
                                         "WhileLoop", "DoWhileLoop", "RepeatLoop", "ForeachLoop",
                                         "StreamingConcatenation"}
                       or n.get("kind") in {"ElementSelect", "RangeSelect"} and _ordered_bits(n) is None
                       for n in nodes):
                    design.limitations.add(f"Opaque or whole-signal expression at {path}:{member.get('source_line', 0)}")
                assignments = list(_writes(statement))
                timing = statement.get("timing", {}) if isinstance(statement, dict) else {}
                raw_edges = [n for n in _nodes(timing) if n.get("kind") in {"SignalEvent", "SignalEventControl"}
                             and ("pos" in str(n.get("edge", "")).lower() or
                                  "neg" in str(n.get("edge", "")).lower())]
                edges = []
                for event in raw_edges:
                    expr = event.get("expr")
                    signal = _event_signal(expr)
                    if not signal:
                        continue
                    if signal.startswith("@event:"):
                        lane = _ordered_bits(expr)[0]
                        design.event_wires[(signal, None)] = lane
                        design.bit_links[signal][None].add(lane)
                        design.links[signal].add(lane[0])
                        design.types[signal] = "logic"
                    edge = "negedge" if "neg" in str(event.get("edge", "")).lower() else "posedge"
                    if (signal, edge) not in edges:
                        edges.append((signal, edge))
                sequential = bool(raw_edges) or member.get("procedureKind") == "AlwaysFF"
                if sequential:
                    if any(a.get("isNonBlocking") is False for a, _ in assignments):
                        design.limitations.add(f"Sequential blocking assignment dataflow at {path}:{member.get('source_line', 0)}")
                    resets = [(s, e) for s, e in edges if _reset_branches(statement, s)[0]] if len(edges) > 1 else []
                    clocks = [(s, e) for s, e in edges if (s, e) not in resets]
                    all_events = [n for n in _nodes(timing) if n.get("kind") in {"SignalEvent", "SignalEventControl"}]
                    complete_events = (len(raw_edges) == len(edges) == len(all_events)
                                       and len(clocks) == 1 and len(resets) <= 1)
                    clock, edge = clocks[0] if complete_events else ("", "")
                    reset, reset_edge = resets[0] if complete_events and resets else ("", "")
                    guard_edge, reset_branch, release_branch = _reset_branches(statement, reset)
                    reset_assignments = {id(a) for a, _ in _writes(reset_branch)} if guard_edge else set()
                    reads: dict[str, set[BitRef]] = defaultdict(set)
                    lane_reads = defaultdict(lambda: defaultdict(set))
                    controls_by_target: dict[str, set[BitRef]] = defaultdict(set)
                    written: dict[str, set[int | None]] = defaultdict(set)
                    writes_by_target: dict[str, list[tuple[dict, tuple[Guard, ...]]]] = defaultdict(list)
                    data_writes: dict[str, list[DataWrite]] = defaultdict(list)
                    for assignment, controls in assignments:
                        # Remove only the proven top-level async reset guard.
                        # Explicit reset data reads and nested guards survive.
                        data_guards = controls[1:] if guard_edge and controls else controls
                        control_bits = (_read_bits([expr for expr, _ in data_guards])
                                        | _lvalue_controls(assignment.get("left"))
                                        | _mux_controls(assignment.get("right")))
                        regions = _write_regions(assignment.get("left"), assignment.get("right"), control_bits)
                        if not regions:
                            design.limitations.add(f"Unresolved sequential assignment target at {path}:{member.get('source_line', 0)}")
                        for (target, bit), dependencies in regions.items():
                            reads[target].update(dependencies)
                            lane_reads[target][bit].update(dependencies)
                            controls_by_target[target].update(control_bits)
                            written[target].add(bit)
                        for target in {signal for signal, _ in regions}:
                            writes_by_target[target].append((assignment, data_guards))
                            # Keep the conditions of each RHS separate: a guard
                            # on an unrelated write cannot prove data blocking.
                            data_writes[target].append(DataWrite(
                                frozenset(_read_bits(assignment.get("right"))),
                                tuple(level for expr, truth in controls if (level := _guard_level(expr, truth)) is not None),
                                frozenset(control_bits), _guard_signature(data_guards),
                                _guard_comparisons(data_guards), _direct_signal(assignment.get("right")),
                                id(assignment) in reset_assignments,
                                _direct_signal(assignment.get("left")) == target
                                and assignment.get("isNonBlocking") is not False))
                    if not reads or not clock:
                        design.limitations.add(f"Unresolved sequential process at {path}:{member.get('source_line', 0)}")
                    # A synchronous reset is identified only from explicit reset
                    # intent and a constant first branch, never from a signal name.
                    sync_guard = None
                    if complete_events and not reset:
                        if assignments and assignments[0][1]:
                            expr, truth = assignments[0][1][0]
                            level = _guard_level(expr, truth)
                            if level and truth is True:
                                signal, _ = level
                                sync_edge, sync_branch, sync_release = _reset_branches(statement, signal)
                                if sync_edge:
                                    sync_guard = (signal, sync_edge, sync_branch, sync_release)
                    # A final unconditional if-reset override is common in
                    # next-state style RTL. Only a known reset event can qualify
                    # it; a random constant data enable must not become a reset.
                    final_guard = None
                    if complete_events and not reset:
                        stmt = statement.get("stmt", {})
                        while isinstance(stmt, dict) and stmt.get("kind") == "Block":
                            stmt = stmt.get("body", {})
                        if isinstance(stmt, dict) and stmt.get("kind") == "List":
                            sequence = stmt.get("list", ())
                            if sequence and sequence[-1].get("kind") == "Conditional":
                                tail = sequence[-1]
                                conditions = tail.get("conditions", ())
                                if len(conditions) == 1 and not tail.get("ifFalse"):
                                    level = _guard_level(conditions[0].get("expr"), True)
                                    if level:
                                        final_guard = (level[0], "posedge" if level[1] else "negedge", tail.get("ifTrue"))
                    for target, dependencies in reads.items():
                        previous = design.register_regions[target]
                        endpoint = target if not previous else f"{target}@{len(previous) + 1}"
                        if previous:
                            design.limitations.add(f"Multiple sequential processes write {design.names.get(target, target)}")
                        previous[endpoint] = written[target]
                        design.locate(endpoint, member, "process_start")
                        design.locate(endpoint, statement, "process_body")
                        for assignment, guards in writes_by_target[target]:
                            design.locate(endpoint, assignment, "register_assignment")
                            for guard, _ in guards:
                                design.locate(endpoint, guard, "write_guard")
                        for event in raw_edges:
                            design.locate(endpoint, event.get("expr"), "clock_reset_event")
                        if sync_guard and _branch_value(sync_guard[2], target) is not None:
                            # Derive a direct release-stage candidate only if
                            # synchronous-reset intent is later confirmed.
                            data_writes_sync = [(a, g) for a, g in _writes(sync_guard[3])
                                                if target in _targets(a.get("left"))]
                            sync_data = ""
                            if len(data_writes_sync) == 1:
                                write, guards = data_writes_sync[0]
                                if (not guards and _direct_signal(write.get("left")) == target
                                        and write.get("isNonBlocking") is not False):
                                    sync_data = _direct_signal(write.get("right"))
                            synchronous_candidates[endpoint] = (*sync_guard[:2], sync_data)
                        if (final_guard and _branch_value(final_guard[2], target) is not None
                                and all(a.get("isNonBlocking") is True for a, _ in writes_by_target[target])):
                            synchronous_overrides[endpoint] = final_guard[:2]
                        design.register_reads[endpoint] = dependencies
                        design.register_lane_reads[endpoint] = dict(lane_reads[target])
                        for assignment, _ in writes_by_target[target]:
                            # Only an actual selected LHS establishes an observed
                            # memory write; index-expression reads are not writes.
                            for memory, indices in indexed_memory_accesses(assignment.get("left")).items():
                                if memory == target:
                                    design.memory_write_indices.setdefault((endpoint, memory), set()).update(indices)
                            for memory, indices in indexed_memory_accesses(assignment.get("right")).items():
                                design.memory_read_indices.setdefault((endpoint, memory), set()).update(indices)
                        design.register_controls[endpoint] = controls_by_target[target]
                        design.register_writes[endpoint] = data_writes[target]
                        direct = ""
                        # A candidate scalar stage has one unconditional data
                        # write, or one direct write in a simple reset release.
                        candidates = writes_by_target[target]
                        if guard_edge:
                            candidates = [(a, g) for a, g in _writes(release_branch)
                                          if target in _targets(a.get("left"))]
                        if len(candidates) == 1:
                            assignment, controls = candidates[0]
                            if (not controls and _direct_signal(assignment.get("left")) == target
                                    and assignment.get("isNonBlocking") is not False
                                    and (not reset or _branch_value(reset_branch, target) is not None)):
                                direct = _direct_signal(assignment.get("right"))
                        # A guarded source Gray write is allowed: the guard can
                        # hold the register, but all data updates must encode
                        # the same source. This does not prove one-bit steps.
                        if (len(candidates) == 1 and complete_events and reset and guard_edge == reset_edge
                                and _branch_value(reset_branch, target) == 0):
                            update, guards = candidates[0]
                            if (_direct_signal(update.get("left")) == target
                                    and update.get("isNonBlocking") is not False and all(truth is not None for _, truth in guards)
                                    and not any(n.get("kind") in {"Call", "Assignment", "UnaryOp"} and n.get("op") not in {"LogicalNot", "BitwiseNot"}
                                                for expr, _ in guards for n in _nodes(expr))):
                                updates[endpoint] = (update.get("right", {}), _guard_signature(guards))
                        gray_sources = set()
                        for assignment, _ in candidates:
                            rhs = assignment.get("right", {})
                            left_width = _packed_indices(design.types.get(target))
                            right_width = _packed_indices(rhs.get("type"))
                            gray = (_gray_data_source(rhs, functions) if _direct_signal(assignment.get("left")) == target
                                    and assignment.get("isNonBlocking") is not False and left_width is not None
                                    and right_width is not None and len(left_width) == len(right_width) else "")
                            gray_sources.add(gray)
                        if candidates and _scalar(design.types.get(target)):
                            # Only direct self-inversion updates qualify. A guard
                            # can encode a pulse, but pulse spacing remains unproven.
                            if all(_direct_signal(a.get("left")) == target
                                   and a.get("isNonBlocking") is not False
                                   and a.get("right", {}).get("kind") == "UnaryOp"
                                   and a["right"].get("op") in {"BitwiseNot", "LogicalNot"}
                                   and _direct_signal(a["right"].get("operand")) == target
                                   for a, _ in candidates):
                                design.toggle_registers.add(endpoint)
                        direct_sources = {_direct_signal(a.get("right")) for a, _ in candidates
                                          if _direct_signal(a.get("left")) == target
                                          and a.get("isNonBlocking") is not False
                                          and _packed_indices(a.get("left", {}).get("type")) == _packed_indices(a.get("right", {}).get("type"))}
                        if candidates and len(direct_sources) == 1 and "" not in direct_sources and all(
                                _direct_signal(a.get("right")) in direct_sources and _direct_signal(a.get("left")) == target
                                and a.get("isNonBlocking") is not False for a, _ in candidates):
                            gray_register_inputs[endpoint] = next(iter(direct_sources))
                        if len(gray_sources) == 1 and "" not in gray_sources:
                            design.gray_encodings[endpoint] = next(iter(gray_sources))
                        if complete_events and reset and guard_edge == reset_edge:
                            shift = _packed_reset_shift(target, design.types.get(target, ""), reset_branch, release_branch)
                            if shift:
                                design.reset_shifts[endpoint] = shift
                        design.registers[endpoint] = Register(
                            design.names.get(target, f"{path}.{target}"), clock, reset, edge, reset_edge,
                            member.get("source_file", ""), member.get("source_line", 0),
                            frozenset(source for source, _ in dependencies),
                            _scalar(design.types.get(target)), direct, guard_edge,
                            _branch_value(reset_branch, target), _branch_value(release_branch, target), complete_events)
                elif member.get("procedureKind") in {"Initial", "Final"}:
                    design.limitations.add(f"Unsupported process at {path}:{member.get('source_line', 0)}")
                else:
                    if member.get("procedureKind") == "AlwaysLatch":
                        # Preserve potential launch paths through latch data and
                        # enable, without claiming transparency or latch timing.
                        design.limitations.add(f"Latch dataflow is conservative at {path}:{member.get('source_line', 0)}")
                    # Only one plain blocking assignment in an always_comb
                    # block is eligible for transparent wiring. No scheduling,
                    # branches, side effects or procedural temporaries are inferred.
                    simple = statement
                    while isinstance(simple, dict) and simple.get("kind") in {"Block", "List", "ExpressionStatement"}:
                        if simple["kind"] == "List":
                            items = simple.get("list", [])
                            simple = items[0] if len(items) == 1 else None
                        else:
                            simple = simple.get("body" if simple["kind"] == "Block" else "expr")
                    single_comb = (member.get("procedureKind") == "AlwaysComb" and len(assignments) == 1
                                   and simple is assignments[0][0] and not assignments[0][1]
                                   and simple.get("isNonBlocking") is not True
                                   and not any(n.get("kind") in {"Call", "Assignment"} and n is not simple for n in nodes))
                    for assignment, guards in assignments:
                        connect(assignment.get("left"), assignment.get("right"),
                                _read_bits([expr for expr, _ in guards]), kind == "ContinuousAssign" or single_comb,
                                assignment)
                        if kind == "ContinuousAssign" or single_comb:
                            # Keep the actual read address attached to its wire.
                            # A later consumer must trace that wire and pointer.
                            for memory, indices in indexed_memory_accesses(assignment.get("right")).items():
                                target = _direct_signal(assignment.get("left"))
                                if target:
                                    design.combinational_memory_reads.setdefault((target, memory), set()).update(indices)
            elif kind in {"InstanceArray", "PrimitiveInstance", "InterfacePort"}:
                design.limitations.add(f"Unsupported structural member {kind} in {path}")

    visit(root, top)
    declared_resets = {d.get("reset") for d in (config or {}).get("clock_domains", ()) if d.get("reset")}
    observed_resets = {design.domain(r.reset, r.reset_edge) for r in design.registers.values()
                       if r.reset and r.events_complete and design.domain(r.reset, r.reset_edge)[0]}
    for endpoint, (signal, edge, direct) in synchronous_candidates.items():
        if design.origin(signal) in declared_resets or (not design.origin(signal) and design.domain(signal, edge) in observed_resets):
            design.registers[endpoint] = replace(design.registers[endpoint], synchronous_reset=signal,
                                                 synchronous_reset_edge=edge, direct_data=direct)
    for endpoint, (signal, edge) in synchronous_overrides.items():
        if design.origin(signal) in declared_resets or (not design.origin(signal) and design.domain(signal, edge) in observed_resets):
            design.registers[endpoint] = replace(design.registers[endpoint], synchronous_reset=signal,
                                                 synchronous_reset_edge=edge)
    for endpoint, wire in gray_register_inputs.items():
        # Walk only unique transparent aliases to the encoder output. A
        # recognized function behind a mux or multiple driver is not enough.
        seen = set()
        while wire and wire not in seen and wire not in design.ambiguous_event_wires:
            seen.add(wire)
            if wire in gray_wires:
                registers, inputs = design.frontier({(gray_wires[wire], None)})
                if len(registers) == 1 and not inputs and endpoint not in registers:
                    binary = next(iter(registers))
                    if (design.crossing_width(binary, {None}) == design.crossing_width(endpoint, {None})
                            and design.domain(design.registers[binary].clock, design.registers[binary].edge)
                            == design.domain(design.registers[endpoint].clock, design.registers[endpoint].edge)):
                        design.gray_encodings[endpoint] = binary
                break
            aliases = design.aliases.get(wire, set())
            if len(aliases) != 1 or design.links.get(wire) != aliases:
                break
            nxt = next(iter(aliases))
            if (wire, nxt) in design.inverted:
                break
            wire = nxt
    for endpoint, binary in design.gray_encodings.items():
        if endpoint not in updates or binary not in updates:
            continue
        gray_rhs, gray_guards = updates[endpoint]
        binary_rhs, binary_guards = updates[binary]
        gray_reg, bin_reg = design.registers[endpoint], design.registers[binary]
        if (gray_guards != binary_guards or not design.same_reset(gray_reg, bin_reg)
                or design.domain(gray_reg.clock, gray_reg.edge) != design.domain(bin_reg.clock, bin_reg.edge)
                or design.crossing_width(endpoint, {None}) != design.crossing_width(binary, {None})):
            continue
        binary_wire = _direct_signal(binary_rhs)
        gray_wire = _direct_signal(gray_rhs)
        # Both registered encodings must update on the same guard, from the
        # same next pointer (or an explicitly recognized increment function).
        direct_increment = (_increment_source(binary_rhs) == binary
                            and gray_rhs.get("kind") == "Call"
                            and _symbol(gray_rhs.get("subroutine")) in increment_functions
                            and _gray_data_source(gray_rhs, functions) == binary)
        wired_increment = (binary_wire and gray_wire and gray_wires.get(gray_wire) == binary_wire
                           and increment_wires.get(binary_wire) == binary
                           and not {binary_wire, gray_wire} & design.ambiguous_event_wires
                           and not {binary_wire, gray_wire} & design.registers.keys())
        if direct_increment or wired_increment:
            design.gray_sequences.add(endpoint)
    for writers in design.register_regions.values():
        if len(writers) > 1:
            for endpoint in writers:
                design.registers[endpoint] = replace(design.registers[endpoint], direct_data="")
                design.gray_encodings.pop(endpoint, None)
                design.gray_sequences.discard(endpoint)
                design.reset_shifts.pop(endpoint, None)
                design.toggle_registers.discard(endpoint)
    for ident in design.register_regions.keys() & design.links.keys():
        design.limitations.add(f"Both sequential and combinational drivers: {design.names.get(ident, ident)}")
        for endpoint in design.register_regions[ident]:
            design.registers[endpoint] = replace(design.registers[endpoint], direct_data="")
            design.gray_encodings.pop(endpoint, None)
            design.gray_sequences.discard(endpoint)
            design.reset_shifts.pop(endpoint, None)
            design.toggle_registers.discard(endpoint)
    design.gray_sequences = {endpoint for endpoint in design.gray_sequences
                             if endpoint in design.gray_encodings and design.gray_encodings[endpoint] in design.registers
                             and len(design.register_regions.get(design.gray_encodings[endpoint], {})) == 1
                             and design.gray_encodings[endpoint] not in design.links}
    # Resolve each receiving frontier once for all observed memory reads.
    # Keep only candidate memory/reader pairs, not the full launch-bit maps.
    memory_wires = defaultdict(dict)
    for (wire, memory), indices in design.combinational_memory_reads.items():
        if wire not in design.ambiguous_event_wires and wire not in design.registers:
            memory_wires[memory][wire] = indices
    if memory_wires:
        for reader in design.registers:
            candidates = memory_wires.keys() & design.launch_bits(reader).keys()
            if not candidates:
                continue
            wires = defaultdict(list)
            for memory in candidates:
                for wire, indices in memory_wires[memory].items():
                    wires[wire].append((memory, indices))
            # The original wire search stops at sequential and input roots,
            # unlike frontier(), so retain this separate reachability proof.
            pending = set(design.register_reads.get(reader, ()))
            seen = set(pending)
            while pending and wires:
                signal, lane = pending.pop()
                for memory, indices in wires.pop(signal, ()):
                    design.memory_read_indices.setdefault((reader, memory), set()).update(indices)
                if signal in design.registers or signal in design.inputs:
                    continue
                lanes = design.bit_links.get(signal, {})
                incoming = lanes.values() if lane is None else (lanes.get(lane, ()), lanes.get(None, ()))
                for refs in incoming:
                    unseen = set(refs) - seen
                    seen.update(unseen)
                    pending.update(unseen)
    for signal in design.ambiguous_event_wires | design.registers.keys():
        design.xor_outputs.pop(signal, None)
        design.event_logic.pop(signal, None)
        design.event_muxes.pop(signal, None)
    if not design.registers and not clockless_candidate:
        design.limitations.add("No sequential register endpoints observed; complete coverage not established")
    return design
