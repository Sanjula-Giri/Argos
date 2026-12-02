"""argos-policy: Cedar-shaped, deny-by-default policy decisions.

Policies live in ``services/policy/policies/*.policy`` in a deliberately small
subset of Cedar syntax:

    permit "id" when <condition>;
    forbid "id" when <condition>;

Conditions can reference ``principal.role``, ``principal.id``, ``action``,
``resource.<field>`` and ``context.<field>`` with string/number/bool literals,
``== != < <= > >=``, ``and``, ``or``, ``not`` and parentheses. There is no
``forbid`` override subtlety: any matching forbid wins, then at least one
permit is required, otherwise the request is denied.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

TOKEN_RE = re.compile(
    r"""
    \s*(?:
        (?P<string>"(?:[^"\\]|\\.)*")
      | (?P<number>-?\d+(?:\.\d+)?)
      | (?P<op>==|!=|<=|>=|<|>)
      | (?P<paren>[()])
      | (?P<word>[A-Za-z_][A-Za-z0-9_.]*)
    )""",
    re.VERBOSE,
)

STATEMENT_RE = re.compile(
    r'^\s*(?P<effect>permit|forbid)\s+"(?P<id>[^"]+)"\s+when\s+(?P<condition>.+?)\s*$',
    re.DOTALL,
)


class PolicySyntaxError(Exception):
    pass


@dataclass(frozen=True)
class Token:
    kind: str
    value: str


def tokenize(expression: str) -> list[Token]:
    tokens: list[Token] = []
    position = 0
    while position < len(expression):
        match = TOKEN_RE.match(expression, position)
        if not match or match.end() == position:
            if expression[position:].strip() == "":
                break
            raise PolicySyntaxError(
                f"unexpected input at {position}: {expression[position : position + 20]!r}"
            )
        position = match.end()
        kind = match.lastgroup or ""
        tokens.append(Token(kind, match.group(kind)))
    return tokens


@dataclass(frozen=True)
class Literal:
    value: Any

    def eval(self, env: dict[str, Any]) -> Any:
        return self.value


@dataclass(frozen=True)
class PathRef:
    path: str

    def eval(self, env: dict[str, Any]) -> Any:
        current: Any = env
        for part in self.path.split("."):
            if not isinstance(current, dict) or part not in current:
                return None
            current = current[part]
        return current


@dataclass(frozen=True)
class NotOp:
    operand: Any

    def eval(self, env: dict[str, Any]) -> bool:
        return not bool(self.operand.eval(env))


@dataclass(frozen=True)
class BoolOp:
    operator: str
    left: Any
    right: Any

    def eval(self, env: dict[str, Any]) -> bool:
        if self.operator == "and":
            return bool(self.left.eval(env)) and bool(self.right.eval(env))
        return bool(self.left.eval(env)) or bool(self.right.eval(env))


@dataclass(frozen=True)
class Compare:
    operator: str
    left: Any
    right: Any

    def eval(self, env: dict[str, Any]) -> bool:
        left = self.left.eval(env)
        right = self.right.eval(env)
        if self.operator == "==":
            return bool(left == right)
        if self.operator == "!=":
            return bool(left != right)
        if left is None or right is None:
            return False
        try:
            if self.operator == "<":
                return bool(left < right)
            if self.operator == "<=":
                return bool(left <= right)
            if self.operator == ">":
                return bool(left > right)
            if self.operator == ">=":
                return bool(left >= right)
        except TypeError:
            return False
        return False


class Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.index = 0

    def peek(self) -> Token | None:
        return self.tokens[self.index] if self.index < len(self.tokens) else None

    def next(self) -> Token:
        token = self.peek()
        if token is None:
            raise PolicySyntaxError("unexpected end of expression")
        self.index += 1
        return token

    def parse(self) -> Any:
        node = self.parse_or()
        if self.peek() is not None:
            raise PolicySyntaxError(f"trailing token: {self.peek()}")
        return node

    def parse_or(self) -> Any:
        node = self.parse_and()
        while (token := self.peek()) and token.kind == "word" and token.value == "or":
            self.next()
            node = BoolOp("or", node, self.parse_and())
        return node

    def parse_and(self) -> Any:
        node = self.parse_not()
        while (token := self.peek()) and token.kind == "word" and token.value == "and":
            self.next()
            node = BoolOp("and", node, self.parse_not())
        return node

    def parse_not(self) -> Any:
        token = self.peek()
        if token and token.kind == "word" and token.value == "not":
            self.next()
            return NotOp(self.parse_not())
        return self.parse_comparison()

    def parse_comparison(self) -> Any:
        left = self.parse_primary()
        token = self.peek()
        if token and token.kind == "op":
            self.next()
            return Compare(token.value, left, self.parse_primary())
        return left

    def parse_primary(self) -> Any:
        token = self.next()
        if token.kind == "paren" and token.value == "(":
            node = self.parse_or()
            closing = self.next()
            if closing.kind != "paren" or closing.value != ")":
                raise PolicySyntaxError("expected ')'")
            return node
        if token.kind == "string":
            return Literal(bytes(token.value[1:-1], "utf-8").decode("unicode_escape"))
        if token.kind == "number":
            return Literal(float(token.value) if "." in token.value else int(token.value))
        if token.kind == "word":
            if token.value == "true":
                return Literal(True)
            if token.value == "false":
                return Literal(False)
            return PathRef(token.value)
        raise PolicySyntaxError(f"unexpected token: {token.value!r}")


@dataclass(frozen=True)
class Policy:
    effect: str
    policy_id: str
    condition: Any

    def matches(self, env: dict[str, Any]) -> bool:
        return bool(self.condition.eval(env))


def parse_policy(source: str) -> list[Policy]:
    policies: list[Policy] = []
    without_comments = "\n".join(line.split("#", 1)[0] for line in source.splitlines())
    for chunk in without_comments.split(";"):
        if not chunk.strip():
            continue
        match = STATEMENT_RE.match(chunk)
        if match is None:
            raise PolicySyntaxError(f"cannot parse policy statement: {chunk.strip()[:80]!r}")
        condition = Parser(tokenize(match.group("condition"))).parse()
        policies.append(
            Policy(
                effect=match.group("effect"),
                policy_id=match.group("id"),
                condition=condition,
            )
        )
    return policies


def load_policies(directory: str | Path) -> list[Policy]:
    path = Path(directory)
    policies: list[Policy] = []
    for file in sorted(path.glob("*.policy")):
        policies.extend(parse_policy(file.read_text(encoding="utf-8")))
    if not policies:
        raise PolicySyntaxError(f"no policies found in {path}")
    return policies


@dataclass(frozen=True)
class Outcome:
    decision: str
    matched: list[str]
    reasons: list[str]


def decide(policies: list[Policy], request: dict[str, Any]) -> Outcome:
    """Deny by default: forbids win, then a permit must match."""
    env = {
        "principal": request.get("principal", {}),
        "action": request.get("action", ""),
        "resource": request.get("resource", {}),
        "context": request.get("context", {}),
    }
    permits = [p for p in policies if p.effect == "permit" and p.matches(env)]
    forbids = [p for p in policies if p.effect == "forbid" and p.matches(env)]
    if forbids:
        return Outcome(
            "deny",
            [p.policy_id for p in forbids],
            [f"forbidden by {p.policy_id}" for p in forbids],
        )
    if permits:
        return Outcome(
            "allow",
            [p.policy_id for p in permits],
            [f"permitted by {p.policy_id}" for p in permits],
        )
    return Outcome("deny", [], ["no permit matched: default deny"])
