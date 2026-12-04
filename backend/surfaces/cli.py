"""``cixi`` — the operation registry as a command line (ADR-009).

The command tree is generated from the operations: ``dataset.preview`` becomes
``cixi dataset preview``, arguments come from the operation's JSON Schema, and the same handler the
MCP server calls is invoked here. No surface owns a second copy of a description or a parser.

Exit codes: 0 ok, 2 bad arguments (argparse), 3 named refusal, 4 handler failure.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from capabilities_kernel import operations
from capabilities_kernel.operations import OperationError

from surfaces import product as product_operations
from surfaces import project as project_operations
from surfaces import tool_operations

EXIT_OK = 0
EXIT_REFUSED = 3
EXIT_FAILED = 4
CATALOG = '@catalog'


def _json_arg(value: str):
    """A JSON literal, or ``@path`` for a file; a bare string is not a JSON object by accident."""
    text = str(value or '').strip()
    if text.startswith('@'):
        with open(text[1:], encoding='utf-8') as handle:
            return json.load(handle)
    try:
        return json.loads(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f'not JSON and not @file: {text[:60]!r}') from exc


def _add_argument(parser: argparse.ArgumentParser, name: str, schema: dict, required: bool) -> None:
    kind = str(schema.get('type') or 'string')
    if kind == 'boolean':
        parser.add_argument(f'--{name}', action=argparse.BooleanOptionalAction, default=schema.get('default'))
        return
    options = {'required': required}
    if kind == 'integer':
        options['type'] = int
    elif kind == 'number':
        options['type'] = float
    elif kind in ('object', 'array'):
        options['type'] = _json_arg
    else:
        options['type'] = str
    if 'default' in schema and not required:
        options['default'] = schema['default']
    if required and kind == 'string':
        # A required id reads naturally as a positional: `cixi dataset preview ds-1`.
        options.pop('required', None)
        parser.add_argument(name, metavar=name.replace('_', '-'), **options)
    else:
        parser.add_argument(f'--{name.replace("_", "-")}', dest=name, metavar=name.replace('_', '-'), **options)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='cixi', description='采析绘 operations over a command line.')
    sub = parser.add_subparsers(dest='group', required=True)
    groups: dict[str, argparse.ArgumentParser] = {}
    verbs: dict[str, Any] = {}
    for operation in operations.all_operations():
        if operation.group not in groups:
            groups[operation.group] = sub.add_parser(operation.group, help=f'{operation.group} operations')
            verbs[operation.group] = groups[operation.group].add_subparsers(dest='verb', required=True)
        command_parser = verbs[operation.group].add_parser(
            operation.verb,
            help=operation.title,
            description=operation.description,
        )
        command_parser.add_argument('--json', action='store_true', help='machine-readable JSON output')
        if operation.dry_run:
            command_parser.add_argument('--dry-run', action='store_true', help='preview without writing')
        if operation.approval:
            command_parser.add_argument(
                '--yes',
                action='store_true',
                help='confirm this change or spend (it is the owner’s consent for this one call)',
            )
        command_parser.set_defaults(operation=operation.id)
        required = set(operation.input_schema.get('required') or ())
        for name, schema in (operation.input_schema.get('properties') or {}).items():
            _add_argument(command_parser, name, schema, name in required)
    catalog = sub.add_parser('ops', help='list every operation')
    catalog.add_argument('--json', action='store_true', help='machine-readable JSON output')
    catalog.set_defaults(operation=CATALOG)
    # Consent is the owner's own act and is NOT an operation: a host that speaks MCP must not be able
    # to mint it for itself. `grant` is typed on the machine, after the refusal named the digest.
    approval = sub.add_parser('approval', help='grant one operation call (local human consent)')
    approval_verbs = approval.add_subparsers(dest='approval_command', required=True)
    grant = approval_verbs.add_parser('grant', help='allow the next call with this digest')
    grant.add_argument('digest', metavar='digest')
    grant.add_argument('--json', action='store_true', help='machine-readable JSON output')
    pending = approval_verbs.add_parser('list', help='pending grants')
    pending.add_argument('--json', action='store_true', help='machine-readable JSON output')
    return parser


def _arguments(namespace: argparse.Namespace) -> dict:
    skip = {'group', 'verb', 'json', 'operation', 'yes', 'approval_command'}
    return {key: value for key, value in vars(namespace).items() if key not in skip and value is not None}


def _approval(namespace: argparse.Namespace) -> int:
    """``cixi approval grant|list`` — the owner's consent, typed on this machine."""
    from services import approvals

    if namespace.approval_command == 'grant':
        try:
            entry = approvals.grant(namespace.digest)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return EXIT_REFUSED
        if namespace.json:
            print(json.dumps({'ok': True, **entry}, ensure_ascii=False, indent=2))
        else:
            print(f'granted {entry["digest"]} until {entry["expires"]}')
        return EXIT_OK
    rows = approvals.pending()
    if namespace.json:
        print(json.dumps({'ok': True, 'grants': rows}, ensure_ascii=False, indent=2))
    else:
        print(f'{len(rows)} pending grant(s)')
        for row in rows:
            print(f'  {row["digest"]}  granted {row["granted_at"]}')
    return EXIT_OK


def _print_catalog(as_json: bool) -> None:
    rows = operations.public_catalog()
    if as_json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    for row in rows:
        marks = ','.join(row['surface'])
        print(f'{row["id"]:<24} {row["title"]}  [{marks}]')


def main(argv: list[str] | None = None) -> int:
    tool_operations.register_tool_operations()
    project_operations.register_project_operations()
    product_operations.register_product_operations()
    parser = build_parser()
    namespace = parser.parse_args(argv)
    if getattr(namespace, 'operation', None) == CATALOG:
        _print_catalog(namespace.json)
        return EXIT_OK
    if namespace.group == 'approval':
        return _approval(namespace)
    operation = operations.get(str(getattr(namespace, 'operation', '') or ''))
    if operation is None:
        print(f'{getattr(namespace, "operation", "")}: unknown operation', file=sys.stderr)
        return EXIT_REFUSED
    try:
        result = operations.run(
            operation,
            _arguments(namespace),
            {'caller': 'cli', 'approved': bool(getattr(namespace, 'yes', False))},
        )
    except OperationError as exc:
        print(f'{exc.code}: {exc.message}', file=sys.stderr)
        return EXIT_REFUSED
    except Exception as exc:  # the CLI reports the reason; the caller never sees a bare traceback
        print(f'{type(exc).__name__}: {exc}', file=sys.stderr)
        return EXIT_FAILED
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return EXIT_OK


if __name__ == '__main__':
    raise SystemExit(main())
