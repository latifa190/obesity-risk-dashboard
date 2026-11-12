"""Regression: both binary BMI categories must have defined colours."""
import ast
from pathlib import Path


def test_binary_outcomes_have_distinct_colors():
    tree = ast.parse((Path(__file__).resolve().parents[1] / 'ui.py').read_text(encoding='utf-8'))
    group_colors = next(ast.literal_eval(node.value) for node in tree.body
                        if isinstance(node, ast.Assign)
                        and any(isinstance(target, ast.Name) and target.id == 'GROUP_COLOR'
                                for target in node.targets))
    assert group_colors['BMI_25_plus'] == '#B54735'
    assert group_colors['BMI_below_25'] == '#2F6B4F'
