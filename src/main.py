"""Translator for the educational configuration language."""

import argparse
import ast
import math
import operator
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


NUMBER_PATTERN = re.compile(r"\d+\.?\d*[eE][+-]?\d+")
NAME_PATTERN = re.compile(r"[A-Z]+")
BINARY_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
UNARY_OPERATORS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
SYMBOLS = {
    "$[": "DICT_START",
    "<-": "ASSIGN",
    ":": "COLON",
    ",": "COMMA",
    "]": "RBRACKET",
    ";": "SEMICOLON",
    "+": "PLUS",
    "-": "MINUS",
    "*": "STAR",
    "/": "SLASH",
    "(": "LPAREN",
    ")": "RPAREN",
}
ZERO = 0
ONE = 1


ConfigError = ValueError


def make_token(kind, value, line, column):
    """Create a token represented by a dictionary."""
    return {
        "kind": kind,
        "value": value,
        "line": line,
        "column": column,
    }


def advance_position(source, position, line, column, end):
    """Update source position after consuming a source fragment."""
    fragment = source[position:end]
    line += fragment.count("\n")
    if "\n" in fragment:
        column = len(fragment.rsplit("\n", 1)[-1]) + 1
    else:
        column += len(fragment)
    return end, line, column


def scan_string(source, position, line, column):
    """Read a quoted string and return its token and next position."""
    start_line, start_column = line, column
    position += 1
    column += 1
    chars = []
    escapes = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
    while position < len(source):
        char = source[position]
        if char == '"':
            token = make_token("STRING", "".join(chars),
                               start_line, start_column)
            return token, position + 1, line, column + 1
        if char == "\\":
            position += 1
            column += 1
            if position >= len(source) or source[position] not in escapes:
                raise ConfigError(
                    f"Некорректная escape-последовательность "
                    f"(строка {line}, столбец {column})"
                )
            chars.append(escapes[source[position]])
        else:
            chars.append(char)
        position += 1
        if char == "\n":
            line += 1
            column = 1
        else:
            column += 1
    raise ConfigError(
        f"Незакрытая строка (строка {start_line}, "
        f"столбец {start_column})"
    )


def scan_expression(source, position, line, column):
    """Read expression text up to its closing brace."""
    start_line, start_column = line, column
    start = position + 2
    end = source.find("}", start)
    if end < ZERO:
        raise ConfigError(
            f"Не закрыто выражение (строка {start_line}, "
            f"столбец {start_column})"
        )
    value = source[start:end]
    token = make_token("EXPRESSION", value, start_line, start_column)
    position, line, column = advance_position(
        source, position, line, column, end + 1
    )
    return token, position, line, column


def skip_comment(source, position, line, column):
    """Skip a complete multiline comment."""
    end = source.find("--}}", position + len("{{--"))
    if end < ZERO:
        raise ConfigError(
            f"Незакрытый комментарий (строка {line}, "
            f"столбец {column})"
        )
    return advance_position(source, position, line, column, end + 4)


def scan_regular_token(source, position, line, column):
    """Read a number, name, or punctuation token."""
    for pattern, kind in ((NUMBER_PATTERN, "NUMBER"),
                          (NAME_PATTERN, "NAME")):
        match = pattern.match(source, position)
        if match:
            token = make_token(kind, match.group(), line, column)
            state = advance_position(
                source, position, line, column, match.end()
            )
            return token, *state
    for symbol in sorted(SYMBOLS, key=len, reverse=True):
        if source.startswith(symbol, position):
            token = make_token(SYMBOLS[symbol], symbol, line, column)
            state = advance_position(
                source, position, line, column, position + len(symbol)
            )
            return token, *state
    raise ConfigError(
        f"Недопустимый символ {source[position]!r} "
        f"(строка {line}, столбец {column})"
    )


def scan_next(source, position, line, column):
    """Dispatch the next source fragment to its scanner."""
    if source[position].isspace():
        state = advance_position(
            source, position, line, column, position + 1
        )
        return None, *state
    if source.startswith("{{--", position):
        return None, *skip_comment(source, position, line, column)
    if source.startswith("?{", position):
        return scan_expression(source, position, line, column)
    if source[position] == '"':
        return scan_string(source, position, line, column)
    return scan_regular_token(source, position, line, column)


def scan_comment(source, position, line, column):
    """Skip a multiline comment and return the updated position."""
    end = source.find("--}}", position + 4)
    if end < ZERO:
        raise ConfigError(
            f"Незакрытый комментарий (строка {line}, "
            f"столбец {column})"
        )
    return advance_position(source, position, line, column, end + 4)


def scan_pattern(source, position, line, column):
    """Recognize a number or a name at the current position."""
    for kind, pattern in (
        ("NUMBER", NUMBER_PATTERN),
        ("NAME", NAME_PATTERN),
    ):
        match = pattern.match(source, position)
        if match:
            token = make_token(kind, match.group(), line, column)
            next_position = advance_position(
                source, position, line, column, match.end()
            )
            return token, next_position
    return None


def scan_symbol(source, position, line, column):
    """Recognize a punctuation or operator token."""
    for symbol in sorted(SYMBOLS, key=len, reverse=True):
        if source.startswith(symbol, position):
            token = make_token(SYMBOLS[symbol], symbol, line, column)
            next_position = advance_position(
                source, position, line, column, position + len(symbol)
            )
            return token, next_position
    char = source[position]
    raise ConfigError(
        f"Недопустимый символ {char!r} "
        f"(строка {line}, столбец {column})"
    )


def scan_token(source, position, line, column):
    """Read one non-whitespace token from the source."""
    if source.startswith("?{", position):
        return scan_expression(source, position, line, column)
    if source[position] == '"':
        return scan_string(source, position, line, column)
    result = scan_pattern(source, position, line, column)
    if result is None:
        result = scan_symbol(source, position, line, column)
    token, next_position = result
    return token, *next_position


def tokenize(source):
    """Convert source text into tokens."""
    tokens = []
    position, line, column = 0, 1, 1
    while position < len(source):
        if source[position].isspace():
            position, line, column = advance_position(
                source, position, line, column, position + 1
            )
        elif source.startswith("{{--", position):
            position, line, column = scan_comment(
                source, position, line, column
            )
        else:
            token, position, line, column = scan_token(
                source, position, line, column
            )
            tokens.append(token)
    tokens.append(make_token("EOF", "", line, column))
    return tokens


def evaluate_constant(node):
    """Validate a numeric AST literal."""
    value = node.value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError("В выражении допустимы только числа")
    return value


def evaluate_name(node, constants):
    """Resolve a previously declared numeric constant."""
    if node.id not in constants:
        raise ConfigError(f"Неизвестная константа: {node.id}")
    value = constants[node.id]
    if not isinstance(value, (int, float)):
        raise ConfigError(f"Константа {node.id} не является числом")
    return value


def evaluate_binary(node, constants):
    """Evaluate an allowed binary arithmetic operation."""
    operation = BINARY_OPERATORS.get(type(node.op))
    if operation is None:
        raise ConfigError("Недопустимая операция")
    return operation(
        evaluate_node(node.left, constants),
        evaluate_node(node.right, constants),
    )


def evaluate_unary(node, constants):
    """Evaluate an allowed unary arithmetic operation."""
    operation = UNARY_OPERATORS.get(type(node.op))
    if operation is None:
        raise ConfigError("Недопустимая унарная операция")
    return operation(evaluate_node(node.operand, constants))


def evaluate_node(node, constants):
    """Dispatch an AST node to its safe arithmetic evaluator."""
    if isinstance(node, ast.Constant):
        return evaluate_constant(node)
    if isinstance(node, ast.Name):
        return evaluate_name(node, constants)
    if isinstance(node, ast.BinOp):
        return evaluate_binary(node, constants)
    if isinstance(node, ast.UnaryOp):
        return evaluate_unary(node, constants)
    if isinstance(node, ast.Call):
        return evaluate_sqrt(node, constants)
    raise ConfigError("Недопустимая конструкция выражения")


def evaluate_sqrt(node, constants):
    """Evaluate the only supported function, sqrt()."""
    if not isinstance(node.func, ast.Name) or node.func.id != "sqrt":
        raise ConfigError("Разрешена только функция sqrt()")
    if len(node.args) != ONE or node.keywords:
        raise ConfigError("sqrt() принимает один аргумент")
    value = evaluate_node(node.args[0], constants)
    if value < ZERO:
        raise ConfigError("Нельзя извлечь корень из отрицательного числа")
    return math.sqrt(value)


def evaluate_expression(expression, constants):
    """Safely evaluate an arithmetic expression."""
    try:
        tree = ast.parse(expression, mode="eval")
        result = evaluate_node(tree.body, constants)
    except (SyntaxError, ZeroDivisionError, OverflowError) as error:
        raise ConfigError(f"Ошибка вычисления выражения: {error}") from error
    if isinstance(result, bool) or not isinstance(result, (int, float)):
        raise ConfigError("Выражение должно возвращать число")
    if not math.isfinite(result):
        raise ConfigError("Результат выражения не является конечным")
    return float(result)


def current_token(tokens, position):
    """Return the token at the current parser position."""
    return tokens[position]


def expect_token(tokens, position, kind):
    """Require a token of the specified kind."""
    token = current_token(tokens, position)
    if token["kind"] != kind:
        raise ConfigError(
            f"Ожидался токен {kind} "
            f"(строка {token['line']}, столбец {token['column']})"
        )
    return token, position + 1


def parse_value(tokens, position, constants):
    """Parse one scalar, expression, or dictionary value."""
    token = current_token(tokens, position)
    kind = token["kind"]
    if kind == "NUMBER":
        return float(token["value"]), position + 1
    if kind in ("PLUS", "MINUS"):
        next_token = current_token(tokens, position + 1)
        if next_token["kind"] != "NUMBER":
            raise ConfigError("После знака ожидалось число")
        sign = -1 if kind == "MINUS" else 1
        return sign * float(next_token["value"]), position + 2
    if kind == "STRING":
        return token["value"], position + 1
    if kind == "EXPRESSION":
        value = evaluate_expression(token["value"], constants)
        return value, position + 1
    if kind == "DICT_START":
        return parse_dictionary(tokens, position + 1, constants)
    raise ConfigError(
        f"Ожидалось значение (строка {token['line']}, "
        f"столбец {token['column']})"
    )


def parse_dictionary(tokens, position, constants):
    """Parse a dictionary, including nested dictionaries."""
    result = {}
    if current_token(tokens, position)["kind"] == "RBRACKET":
        return result, position + 1
    while True:
        key, position = expect_token(tokens, position, "NAME")
        position = expect_token(tokens, position, "COLON")[1]
        if key["value"] in result:
            raise ConfigError(f"Повторяющееся имя: {key['value']}")
        value, position = parse_value(tokens, position, constants)
        result[key["value"]] = value
        token = current_token(tokens, position)
        if token["kind"] == "RBRACKET":
            return result, position + 1
        position = expect_token(tokens, position, "COMMA")[1]
        if current_token(tokens, position)["kind"] == "RBRACKET":
            return result, position + 1


def parse_constant(tokens, position, constants):
    """Parse and store one compile-time constant declaration."""
    name, position = expect_token(tokens, position, "NAME")
    position = expect_token(tokens, position, "ASSIGN")[1]
    if name["value"] in constants:
        raise ConfigError(f"Повторное объявление константы: {name['value']}")
    value, position = parse_value(tokens, position, constants)
    position = expect_token(tokens, position, "SEMICOLON")[1]
    constants[name["value"]] = value
    return position


def parse_document(tokens):
    """Parse the full document and return its top-level values."""
    values, constants, position = [], {}, 0
    while current_token(tokens, position)["kind"] != "EOF":
        token = current_token(tokens, position)
        next_kind = current_token(tokens, position + 1)["kind"]
        if token["kind"] == "NAME" and next_kind == "ASSIGN":
            position = parse_constant(tokens, position, constants)
        else:
            value, position = parse_value(tokens, position, constants)
            values.append(value)
    return values


def append_xml_value(parent, name, value):
    """Append a scalar or dictionary to an XML parent."""
    if isinstance(value, dict):
        element = ET.SubElement(parent, "dictionary", {"name": name})
        for key, item in value.items():
            append_xml_value(element, key, item)
        return
    element = ET.SubElement(parent, "entry", {"name": name})
    element.set("type", "string" if isinstance(value, str) else "number")
    element.text = str(value)


def generate_xml(values):
    """Convert parsed values into an XML document."""
    root = ET.Element("config")
    for index, value in enumerate(values, start=1):
        append_xml_value(root, f"value{index}", value)
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="unicode")


def compile_source(source):
    """Translate source text into XML."""
    return generate_xml(parse_document(tokenize(source)))


def run_tests():
    """Run compact built-in checks without additional test modules."""
    cases = [
        ('$[ A: "text" ]', "text"),
        ('$[ A: 1.5e+2 ]', "150.0"),
        ('$[ A: $[ B: "nested" ] ]', "nested"),
        ('{{--comment--}} $[ A: "ok" ]', "ok"),
        ('X <- 2e+0; $[ A: ?{X + 3 * 2} ]', "8.0"),
        ('$[ A: ?{8 - 3}, B: ?{8 * 2}, C: ?{8 / 2} ]', "16.0"),
        ('$[ A: ?{sqrt(9)} ]', "3.0"),
        ('$[ A: ?{(2 + 3) * 4} ]', "20.0"),
        ('$[]', '<dictionary name="value1" />'),
        ('$[ A: "x", ]', 'name="A"'),
        ('$[ A: -1.0e+2 ]', "-100.0"),
    ]
    for source, expected in cases:
        assert expected in compile_source(source)
    invalid = [
        '{{-- unclosed',
        '$[ A: "unclosed ]',
        '$[ A: 12 ]',
        '$[ A "x" ]',
        '$[ A: "x", A: "y" ]',
        '$[ A: ?{UNKNOWN + 1} ]',
        '$[ A: ?{1 / 0} ]',
        '$[ A: ?{sqrt(-1)} ]',
        '$[ A: ?{pow(2, 3)} ]',
        'X <- 2e+0 $[ A: "x" ]',
    ]
    for source in invalid:
        try:
            compile_source(source)
        except ValueError:
            continue
        raise AssertionError(f"Ожидалась ошибка для: {source}")
    print(f"Пройдено тестов: {len(cases) + len(invalid)}")


def main():
    """Run the command-line translator."""
    argument_parser = argparse.ArgumentParser(
        description="Транслятор учебного конфигурационного языка в XML."
    )
    argument_parser.add_argument("input", nargs="?", help="Входной файл")
    argument_parser.add_argument(
        "--test", action="store_true", help="Запустить встроенные тесты"
    )
    arguments = argument_parser.parse_args()
    if arguments.test:
        run_tests()
        return 0
    if not arguments.input:
        argument_parser.error("Не указан путь к входному файлу")
    try:
        source = Path(arguments.input).read_text(encoding="utf-8")
        print(compile_source(source))
    except (OSError, ConfigError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
