"""Normalize Slang AST/CST module boundaries without parsing SystemVerilog text."""
from __future__ import annotations

from typing import Any


def _syntax_text(node) -> str:
    """Reconstruct Slang CST tokens, excluding comments and preprocessor trivia."""
    if isinstance(node, list):
        return "".join(_syntax_text(item) for item in node)
    if not isinstance(node, dict):
        return ""
    if "text" in node:
        return (" " if node.get("trivia") else "") + node["text"]
    return "".join(_syntax_text(value) for key, value in node.items()
                   if key not in {"kind", "trivia"})


def module_boundary(cst: dict, name: str, ports: list[dict]) -> dict[str, Any]:
    """Retain authored symbolic declarations and elaborated port identity.

    Top generation uses the original port declarations. A testbench uses the
    local types and dimensions without port directions or initializers. Neither
    consumer evaluates parameter expressions or infers HDL syntax from names.
    """
    matches = []
    for tree in cst.get("syntaxTrees", []):
        root = tree.get("root", {})
        members = root.get("members", []) if root.get("kind") == "CompilationUnit" else [root]
        for member in members:
            header = member.get("header", {})
            if member.get("kind") == "ModuleDeclaration" and header.get("name", {}).get("text") == name:
                matches.append(header)
    if len(matches) != 1:
        raise ValueError(f"Slang CST has no unique module header for {name}")
    header = matches[0]
    imports = [_syntax_text(item).strip() for item in header.get("imports", [])]
    declarations = header.get("parameters", {}).get("declarations", [])
    parameters = ",\n  ".join(_syntax_text(item).strip() for item in declarations
                              if item.get("kind") != "Comma")
    names = []
    local = False
    for declaration in declarations:
        if declaration.get("kind") not in {"ParameterDeclaration", "TypeParameterDeclaration"}:
            continue
        keyword = declaration.get("keyword", {}).get("text")
        if keyword:
            local = keyword == "localparam"
        if not local:
            names.extend(item["name"]["text"] for item in declaration.get("declarators", []) if "name" in item)
    if len(names) != len(set(names)):
        raise ValueError("duplicate public parameters in Slang CST")
    native = {port["name"]: port for port in ports}
    directions = {label: {"In": "input", "Out": "output", "InOut": "inout"}.get(port.get("direction"))
                  for label, port in native.items()}
    if (len(native) != len(ports) or not all(directions.values()) or
            any(not isinstance(port.get("type"), str) or not port["type"].strip() for port in ports)):
        raise ValueError("unsupported or duplicate Slang AST port")
    result = {}
    authored_ports = header.get("ports", {})
    if authored_ports.get("kind") != "AnsiPortList":
        # A non-ANSI boundary may contain parameter-dependent body declarations.
        # Do not freeze those types into a parameterized wrapper.
        if names:
            raise ValueError("parameterized non-ANSI boundary is not supported; use ANSI port declarations")
        for label, port in native.items():
            datatype = port["type"]
            result[label] = {"declaration": f"{directions[label]} {datatype} {label}",
                             "datatype": ("wire " + datatype) if directions[label] == "inout" else datatype,
                             "dimensions": "", "resolved_type": datatype}
    else:
        inherited = ""
        datatype = ""
        for port in authored_ports.get("ports", []):
            if port.get("kind") == "Comma":
                continue
            if port.get("kind") != "ImplicitAnsiPort":
                raise ValueError("unsupported explicit or interface port declaration")
            declarator = port.get("declarator", {})
            label = declarator.get("name", {}).get("text")
            direction = directions.get(label)
            if not direction or label in result:
                raise ValueError(f"Slang CST/AST port mismatch: {label}")
            port_header = port.get("header", {})
            text = _syntax_text(port_header).strip()
            if text:
                inherited = text if port_header.get("direction", {}).get("text") else f"{direction} {text}"
                # Slang exposes the data type independently of direction, net
                # kind and variable qualifiers. Empty data types are implicit.
                if port_header.get("kind") == "InterfacePortHeader":
                    raise ValueError(f"interface port requires an authored wrapper: {label}")
                type_node = port_header.get("dataType", {})
                datatype = _syntax_text(type_node).strip()
                if not datatype or type_node.get("kind") == "ImplicitType":
                    datatype = ("logic " + datatype).rstrip()
            if not inherited or not datatype:
                raise ValueError(f"cannot preserve authored port type: {label}")
            suffix = _syntax_text(declarator.get("dimensions", [])).strip()
            default = _syntax_text(declarator.get("initializer", {})).strip() if direction == "input" else ""
            result[label] = {"declaration": " ".join(part for part in (inherited, label + suffix, default) if part),
                             "datatype": ("wire " + datatype) if direction == "inout" else datatype,
                             "dimensions": suffix, "resolved_type": native[label]["type"]}
    if result.keys() != directions.keys():
        raise ValueError("Slang CST/AST port inventory mismatch")
    return {"parameters": parameters, "parameter_names": names, "imports": imports, "ports": result}
