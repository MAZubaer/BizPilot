"""calculator tool: a tiny arithmetic parser. No eval/exec, so no code can ever run.

Allowed: numbers (Indian 5,00,000 or international 500,000 grouping, decimals),
+ - * / and ( ). Percentages must be written as decimals ("15% of X" is "0.15 * X"),
so "%" is rejected with a message saying exactly that.
Everything else (letters, names, function calls, attributes, **, //) is rejected.

Grammar (recursive descent):
    expr    := term   (("+" | "-") term)*
    term    := factor (("*" | "/") factor)*
    factor  := ("+" | "-") factor | primary
    primary := NUMBER | "(" expr ")"
"""

import re
from decimal import Decimal, DecimalException, localcontext

from app import config
from app.tools.common import ToolError

TOKEN_RE = re.compile(r"\s*(?:(?P<num>\d[\d,]*(?:\.\d+)?|\.\d+)|(?P<op>[-+*/()]))")
NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
MAX_RESULT = Decimal("1e18")
PERCENT_MESSAGE = "Write percentages as decimals, e.g. 0.15 * 500000"


def calculate(expression: str) -> int | float:
    """Evaluate a simple arithmetic expression safely and return the number."""
    if not isinstance(expression, str) or not expression.strip():
        raise ToolError("The expression is empty. Example: '0.15 * 5,00,000'.")
    if len(expression) > config.CALC_MAX_LENGTH:
        raise ToolError(f"The expression is too long (max {config.CALC_MAX_LENGTH} characters).")
    if "**" in expression:
        raise ToolError("Powers (**) are not supported. Only + - * / and ( ) are allowed.")
    if "%" in expression:
        raise ToolError(PERCENT_MESSAGE)

    with localcontext() as ctx:
        ctx.prec = 28
        try:
            parser = _Parser(_tokenize(expression))
            value = parser.expr()
            if parser.peek() is not None:
                raise ToolError(f"Unexpected '{parser.peek()}' after a complete expression.")
        except DecimalException:
            raise ToolError("The calculation failed (division by zero or a number out of range).") from None
    if abs(value) > MAX_RESULT:
        raise ToolError("The result is too large.")
    return int(value) if value == value.to_integral_value() else float(value)


def _tokenize(text: str) -> list:
    text = text.strip()
    tokens, pos = [], 0
    while pos < len(text):
        match = TOKEN_RE.match(text, pos)
        if not match or match.end() == pos:
            rest = text[pos:].lstrip()
            name = NAME_RE.match(rest)
            if name:
                raise ToolError(f"Names, functions and attributes are not allowed (found "
                                f"'{name.group()}'). Use only numbers and + - * / ( ).")
            raise ToolError(f"Character '{rest[0]}' is not allowed. Use only numbers and + - * / ( ).")
        if match.group("num"):
            tokens.append(_number(match.group("num")))
        else:
            tokens.append(match.group("op"))
        pos = match.end()
    return tokens


def _number(text: str) -> Decimal:
    """Parse '5,00,000', '500,000', '1234.5'. Commas must form Indian or international groups."""
    whole, _, _decimals = text.partition(".")
    if "," in whole:
        groups = whole.split(",")
        first, middle, last = groups[0], groups[1:-1], groups[-1]
        indian = len(first) <= 2 and all(len(g) == 2 for g in middle)
        international = len(first) <= 3 and all(len(g) == 3 for g in middle)
        if len(last) != 3 or not first or not (indian or international):
            raise ToolError(f"'{text}' is not a valid number. Use 5,00,000 or 500,000 or 500000.")
    return Decimal(text.replace(",", ""))


class _Parser:
    def __init__(self, tokens: list):
        self.tokens, self.pos, self.depth = tokens, 0, 0

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self):
        token = self.peek()
        self.pos += 1
        return token

    def expr(self) -> Decimal:
        value = self.term()
        while self.peek() in ("+", "-"):
            op, rhs = self.take(), self.term()
            value = value + rhs if op == "+" else value - rhs
        return value

    def term(self) -> Decimal:
        value = self.factor()
        while self.peek() in ("*", "/"):
            op, rhs = self.take(), self.factor()
            if op == "/" and rhs == 0:
                raise ToolError("Division by zero.")
            value = value * rhs if op == "*" else value / rhs
        return value

    def factor(self) -> Decimal:
        self.depth += 1
        if self.depth > config.CALC_MAX_DEPTH:
            raise ToolError(f"Too many nested brackets or signs (max {config.CALC_MAX_DEPTH}).")
        if self.peek() in ("+", "-"):
            sign = self.take()
            value = self.factor()
            value = -value if sign == "-" else value
        else:
            value = self.primary()
        self.depth -= 1
        return value

    def primary(self) -> Decimal:
        token = self.take()
        if isinstance(token, Decimal):
            return token
        if token == "(":
            value = self.expr()
            if self.take() != ")":
                raise ToolError("Missing closing bracket ')'.")
            return value
        if token is None:
            raise ToolError("The expression ends too early; a number is missing.")
        raise ToolError(f"Unexpected '{token}'. Write numbers between the operators.")
