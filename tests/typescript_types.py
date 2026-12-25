"""Reads the field names of the object types that a TypeScript file declares."""

import re
from pathlib import Path

DECLARATION = re.compile(r"^(?:export )?type (\w+) = ", re.MULTILINE)
MEMBER = re.compile(r"^(\w+)\??: (.+)$", re.DOTALL)
GENERIC = re.compile(r"^(Omit|Pick)<(.+)>$", re.DOTALL)
OPENERS = "{<[("
CLOSERS = "}>])"
Members = dict[str, str]


class TypeScriptTypes:
    def __init__(self, path: Path) -> None:
        source = path.read_text()
        self._expressions = {
            found.group(1): _statement_from(source, found.end())
            for found in DECLARATION.finditer(source)
        }

    def fields(self, reference: str) -> set[str]:
        """Field names of a declared type, or of a member's type as in Deal.cheaper_nearby."""
        return set(self._members(self._expression(reference)))

    def _expression(self, reference: str) -> str:
        name, *path = reference.split(".")
        expression = self._expressions[name]
        for member in path:
            expression = _value_type(self._members(expression)[member])
        return expression

    def _members(self, expression: str) -> Members:
        members: Members = {}
        for part in _split(expression, "&"):
            members |= self._part_members(part)
        return members

    def _part_members(self, part: str) -> Members:
        if part.startswith("{"):
            return _literal_members(part)
        generic = GENERIC.match(part)
        if generic is None:
            return self._members(self._expressions[part])
        operator, arguments = generic.groups()
        target, keys = _split(arguments, ",")
        named = set(re.findall(r"'(\w+)'", keys))
        members = self._members(target)
        kept = named if operator == "Pick" else members.keys() - named
        return {name: members[name] for name in kept}


def _statement_from(source: str, start: int) -> str:
    """The text from start up to the semicolon that closes the declaration."""
    depth = 0
    for position in range(start, len(source)):
        character = source[position]
        if character == ";" and depth == 0:
            return source[start:position].strip()
        depth += _depth_change(character)
    raise ValueError("a type declaration has no closing semicolon")


def _depth_change(character: str) -> int:
    if character in OPENERS:
        return 1
    if character in CLOSERS:
        return -1
    return 0


def _split(expression: str, separator: str) -> list[str]:
    """The parts between separators that stand outside every bracket."""
    parts = []
    depth = 0
    start = 0
    for position, character in enumerate(expression):
        depth += _depth_change(character)
        if character == separator and depth == 0:
            parts.append(expression[start:position])
            start = position + 1
    parts.append(expression[start:])
    return [part.strip() for part in parts if part.strip()]


def _literal_members(literal: str) -> Members:
    inside = literal.strip()[1:-1]
    matched = [MEMBER.match(member) for member in _split(inside, ";")]
    return {member.group(1): member.group(2) for member in matched}


def _value_type(member_type: str) -> str:
    """The object type behind a member that may be null or a list."""
    not_null = [option for option in _split(member_type, "|") if option != "null"]
    (value_type,) = not_null
    return value_type.removesuffix("[]")
