import json
import re
from pathlib import Path
from typing import Any

from google.protobuf.descriptor import FileDescriptor

PACKAGE_RE = re.compile(r"^platform\.v\d+$")
PASCAL_RE = re.compile(r"^[A-Z][A-Za-z0-9]*$")
SNAKE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
UPPER_SNAKE_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")


def extract_schema_snapshot(file_descriptors: list[FileDescriptor]) -> dict[str, Any]:
    services: dict[str, dict[str, Any]] = {}
    messages: dict[str, dict[str, Any]] = {}
    enums: dict[str, dict[str, str]] = {}

    for fd in sorted(file_descriptors, key=lambda d: d.name):
        for svc in sorted(fd.services_by_name.values(), key=lambda s: s.full_name):
            methods: dict[str, Any] = {}
            for method in sorted(svc.methods, key=lambda m: m.name):
                methods[method.name] = {
                    "input_type": method.input_type.full_name,
                    "output_type": method.output_type.full_name,
                    "client_streaming": bool(method.client_streaming),
                    "server_streaming": bool(method.server_streaming),
                }
            services[svc.full_name] = methods

        for msg in sorted(fd.message_types_by_name.values(), key=lambda m: m.full_name):
            fields: dict[str, Any] = {}
            for field in sorted(msg.fields, key=lambda f: f.number):
                fields[str(field.number)] = {
                    "name": field.name,
                    "type": field.type,
                    "label": field.label,
                    "type_name": (
                        field.message_type.full_name
                        if field.message_type is not None
                        else (field.enum_type.full_name if field.enum_type is not None else "")
                    ),
                }
            messages[msg.full_name] = fields

        for enum in sorted(fd.enum_types_by_name.values(), key=lambda e: e.full_name):
            enums[enum.full_name] = {
                str(val.number): val.name for val in sorted(enum.values, key=lambda v: v.number)
            }

    return {"services": services, "messages": messages, "enums": enums}


def find_breaking_changes(baseline: dict[str, Any], current: dict[str, Any]) -> list[str]:
    violations: list[str] = []

    for svc_name, base_methods in baseline.get("services", {}).items():
        cur_methods = current.get("services", {}).get(svc_name)
        if cur_methods is None:
            violations.append(f"Removed service: {svc_name}")
            continue
        for method_name, base_sig in base_methods.items():
            cur_sig = cur_methods.get(method_name)
            if cur_sig is None:
                violations.append(f"Removed RPC: {svc_name}.{method_name}")
                continue
            for key in ("input_type", "output_type", "client_streaming", "server_streaming"):
                if base_sig[key] != cur_sig[key]:
                    violations.append(
                        f"Changed {key} on {svc_name}.{method_name}: "
                        f"{base_sig[key]} -> {cur_sig[key]}"
                    )

    for msg_name, base_fields in baseline.get("messages", {}).items():
        cur_fields = current.get("messages", {}).get(msg_name)
        if cur_fields is None:
            violations.append(f"Removed message: {msg_name}")
            continue
        for fnum, base_field in base_fields.items():
            cur_field = cur_fields.get(fnum)
            if cur_field is None:
                violations.append(f"Removed field #{fnum} ({base_field['name']}) from {msg_name}")
                continue
            for key in ("type", "label", "type_name"):
                if base_field[key] != cur_field[key]:
                    violations.append(
                        f"Changed field #{fnum} {key} on {msg_name}: "
                        f"{base_field[key]} -> {cur_field[key]}"
                    )

    for enum_name, base_vals in baseline.get("enums", {}).items():
        cur_vals = current.get("enums", {}).get(enum_name)
        if cur_vals is None:
            violations.append(f"Removed enum: {enum_name}")
            continue
        for vnum, vname in base_vals.items():
            if cur_vals.get(vnum) != vname:
                violations.append(
                    f"Changed/removed enum value {vnum} ({vname}) on {enum_name}: "
                    f"got {cur_vals.get(vnum)}"
                )

    return violations


def lint_descriptors(file_descriptors: list[FileDescriptor]) -> list[str]:
    issues: list[str] = []
    for fd in file_descriptors:
        if not PACKAGE_RE.match(fd.package):
            issues.append(f"{fd.name}: package '{fd.package}' does not match platform.vN")
        for svc in fd.services_by_name.values():
            if not PASCAL_RE.match(svc.name):
                issues.append(f"{fd.name}: service '{svc.name}' must be PascalCase")
            for method in svc.methods:
                if not PASCAL_RE.match(method.name):
                    issues.append(f"{svc.full_name}.{method.name}: RPC name must be PascalCase")
        for msg in fd.message_types_by_name.values():
            if not PASCAL_RE.match(msg.name):
                issues.append(f"{fd.name}: message '{msg.name}' must be PascalCase")
            for field in msg.fields:
                if not SNAKE_RE.match(field.name):
                    issues.append(f"{msg.full_name}.{field.name}: field name must be snake_case")
        for enum in fd.enum_types_by_name.values():
            if not PASCAL_RE.match(enum.name):
                issues.append(f"{fd.name}: enum '{enum.name}' must be PascalCase")
            zero_val = enum.values_by_number.get(0)
            if zero_val is None or not zero_val.name.endswith("_UNSPECIFIED"):
                issues.append(f"{enum.full_name}: zero value must end with _UNSPECIFIED")
            for val in enum.values:
                if not UPPER_SNAKE_RE.match(val.name):
                    issues.append(
                        f"{enum.full_name}.{val.name}: enum value must be UPPER_SNAKE_CASE"
                    )
    return issues


def load_baseline(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))
