"""Unit tests for the configuration language translator."""

import unittest
import xml.etree.ElementTree as ET

from src.main import (
    ConfigError,
    compile_source,
    evaluate_expression,
    generate_xml,
    tokenize,
)


class LexerTests(unittest.TestCase):
    """Test lexical analysis of language tokens."""

    def test_scientific_number(self):
        tokens = tokenize("1.25e+2")
        self.assertEqual(tokens[0]["kind"], "NUMBER")
        self.assertEqual(tokens[0]["value"], "1.25e+2")

    def test_uppercase_name(self):
        token = tokenize("SERVER")[0]
        self.assertEqual(token["kind"], "NAME")
        self.assertEqual(token["value"], "SERVER")

    def test_multiline_comment(self):
        tokens = tokenize("{{-- first\nsecond --}} $[")
        self.assertEqual(tokens[0]["kind"], "DICT_START")

    def test_string_escapes(self):
        token = tokenize(r'"line\nnext\t\"quoted\""')[0]
        self.assertEqual(token["value"], 'line\nnext\t"quoted"')

    def test_expression_token(self):
        token = tokenize("?{2 + 3}")[0]
        self.assertEqual(token["kind"], "EXPRESSION")
        self.assertEqual(token["value"], "2 + 3")

    def test_unclosed_comment(self):
        with self.assertRaises(ConfigError):
            tokenize("{{-- comment")

    def test_unclosed_string(self):
        with self.assertRaises(ConfigError):
            tokenize('"unfinished')

    def test_unclosed_expression(self):
        with self.assertRaises(ConfigError):
            tokenize("?{1 + 2")

    def test_invalid_character(self):
        with self.assertRaises(ConfigError):
            tokenize("$@")


class ExpressionTests(unittest.TestCase):
    """Test arithmetic evaluation and constant resolution."""

    def test_addition(self):
        self.assertEqual(evaluate_expression("2 + 3", {}), 5.0)

    def test_subtraction(self):
        self.assertEqual(evaluate_expression("7 - 2", {}), 5.0)

    def test_multiplication(self):
        self.assertEqual(evaluate_expression("3 * 4", {}), 12.0)

    def test_division(self):
        self.assertEqual(evaluate_expression("8 / 2", {}), 4.0)

    def test_operator_precedence(self):
        self.assertEqual(evaluate_expression("2 + 3 * 4", {}), 14.0)

    def test_parentheses(self):
        self.assertEqual(evaluate_expression("(2 + 3) * 4", {}), 20.0)

    def test_sqrt(self):
        self.assertEqual(evaluate_expression("sqrt(81)", {}), 9.0)

    def test_constant_reference(self):
        self.assertEqual(evaluate_expression("RATE * 2", {"RATE": 5}), 10.0)

    def test_unknown_constant(self):
        with self.assertRaises(ConfigError):
            evaluate_expression("UNKNOWN + 1", {})

    def test_division_by_zero(self):
        with self.assertRaises(ConfigError):
            evaluate_expression("1 / 0", {})

    def test_negative_square_root(self):
        with self.assertRaises(ConfigError):
            evaluate_expression("sqrt(-1)", {})

    def test_unsupported_function(self):
        with self.assertRaises(ConfigError):
            evaluate_expression("pow(2, 3)", {})


class ParserAndCompilerTests(unittest.TestCase):
    """Test parsing, nested values, constants, and XML output."""

    def test_string_value(self):
        xml = compile_source('$[ TITLE: "Example" ]')
        self.assertIn("Example", xml)

    def test_number_value(self):
        xml = compile_source("$[ RATE: 1.5e+2 ]")
        self.assertIn("150.0", xml)

    def test_negative_number(self):
        xml = compile_source("$[ OFFSET: -1.0e+2 ]")
        self.assertIn("-100.0", xml)

    def test_empty_dictionary(self):
        xml = compile_source("$[]")
        self.assertIn('<dictionary name="value1" />', xml)

    def test_nested_dictionary(self):
        source = '$[ OUTER: $[ INNER: "value" ] ]'
        root = ET.fromstring(compile_source(source))
        inner = root.find("./dictionary/dictionary/entry")
        self.assertEqual(inner.text, "value")

    def test_trailing_comma(self):
        xml = compile_source('$[ NAME: "value", ]')
        self.assertIn("value", xml)

    def test_compile_time_constant(self):
        source = 'LIMIT <- 5.0e+1; $[ MAX: ?{LIMIT} ]'
        xml = compile_source(source)
        self.assertIn("50.0", xml)
        self.assertNotIn("LIMIT", xml)

    def test_string_constant(self):
        source = 'TITLE <- "hidden"; $[ NAME: "visible" ]'
        xml = compile_source(source)
        self.assertNotIn("hidden", xml)

    def test_constant_must_be_declared_first(self):
        source = '$[ VALUE: ?{LIMIT} ] LIMIT <- 1.0e+1;'
        with self.assertRaises(ConfigError):
            compile_source(source)

    def test_duplicate_dictionary_key(self):
        with self.assertRaises(ConfigError):
            compile_source('$[ A: "one", A: "two" ]')

    def test_duplicate_constant(self):
        source = 'A <- 1.0e+0; A <- 2.0e+0; $[]'
        with self.assertRaises(ConfigError):
            compile_source(source)

    def test_missing_dictionary_colon(self):
        with self.assertRaises(ConfigError):
            compile_source('$[ NAME "value" ]')

    def test_missing_constant_semicolon(self):
        with self.assertRaises(ConfigError):
            compile_source('A <- 1.0e+0 $[]')

    def test_invalid_number_format(self):
        with self.assertRaises(ConfigError):
            compile_source("$[ VALUE: 123 ]")

    def test_xml_escaping(self):
        xml = generate_xml([{"TEXT": "<tag>&"}])
        self.assertIn("&lt;tag&gt;&amp;", xml)

    def test_multiple_top_level_values(self):
        root = ET.fromstring(compile_source('"first" "second"'))
        self.assertEqual(len(root), 2)


if __name__ == "__main__":
    unittest.main()
