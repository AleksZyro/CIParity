import pytest

from ciparity.semantics import command_kind


@pytest.mark.parametrize(
    "source",
    ["python -m pytest\n", " \r\npython -m pytest\r\n  ", "\tpytest\n"],
)
def test_single_command_with_block_whitespace(source):
    assert command_kind(source) == (source.strip(), "test", source.strip().split()[0])


def test_block_with_two_commands_remains_unclassified():
    assert command_kind("python -m pytest\npython -m mypy\n") is None
