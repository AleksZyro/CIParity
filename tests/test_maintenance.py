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


@pytest.mark.parametrize("quote", ["'", '"'])
def test_dev_extra_install_is_classified(quote):
    command = f"python -m pip install -e {quote}.[dev]{quote}"
    assert command_kind(command) == ("pip editable project with dev extra", "install", "python")
    command = f"pip install -e {quote}.[dev]{quote}"
    assert command_kind(command) == ("pip editable project with dev extra", "install", "pip")


def test_bare_pip_editable_install_is_classified():
    assert command_kind("pip install -e .") == ("pip editable project", "install", "pip")


@pytest.mark.parametrize(
    ("installer", "tool"),
    [("pip", "pip"), ("python -m pip", "python")],
)
def test_quoted_project_extras_are_recognized_without_exposing_names(installer, tool):
    from ciparity.semantics import MANIFESTS

    command = f'{installer} install -e ".[test,lint]"'
    assert command_kind(command) == ("pip editable project with extras", "install", tool)
    assert MANIFESTS["pip editable project with extras"] == (
        "pyproject.toml",
        "setup.py",
        "setup.cfg",
    )
    assert command_kind(f'{installer} install -e ".[test,,private]"') is None


def test_unrecognised_editable_source_stays_opaque():
    assert command_kind('python -m pip install -e "somewhere[dev]"') is None


@pytest.mark.parametrize(
    ("command", "tool"),
    [
        ("npm test", "npm"),
        ("npm run test", "npm"),
        ("python -m unittest", "python"),
        ("python -m unittest discover", "python"),
        ("poetry run pytest", "poetry"),
        ("poetry run python -m pytest -q", "poetry"),
        ("pdm run pytest", "pdm"),
        ("pdm run python -m pytest -q", "pdm"),
        ("pipenv run pytest", "pipenv"),
        ("pipenv run python -m pytest -x", "pipenv"),
        ("hatch run pytest", "hatch"),
        ("hatch run python -m pytest -q", "hatch"),
        ("hatch run test:pytest -q", "hatch"),
        ("pixi run pytest", "pixi"),
        ("pixi run python -m pytest -q", "pixi"),
        ("pnpm test", "pnpm"),
        ("pnpm run test", "pnpm"),
        ("yarn test", "yarn"),
        ("yarn run test", "yarn"),
        ("nox -s tests", "nox"),
        ("tox -e py", "tox"),
        ("tox run -e py", "tox"),
    ],
)
def test_additional_static_test_invocations(command, tool):
    assert command_kind(command) == (command, "test", tool)


@pytest.mark.parametrize("command", ["npm test -- -q", "python -m unittest tests"])
def test_non_pytest_invocations_do_not_use_pytest_argument_rules(command):
    assert command_kind(command) is None


@pytest.mark.parametrize(
    ("uses", "kind"),
    [
        ("Actions/Setup-Python@v6", "actions/setup-python"),
        ("ACTIONS/checkout@v4", "actions/checkout"),
        ("actions/setup-node@", "opaque action"),
        ("other/setup-python@v6", "opaque action"),
        ("actionſ/checkout@v4", "opaque action"),
    ],
)
def test_action_names_are_canonicalised_only_for_allowlisted_ascii(uses, kind):
    from ciparity.semantics import action_kind

    assert action_kind(uses) == kind


@pytest.mark.parametrize("events", ["[]", "{}", "''", "['push', ' ']"])
def test_workflow_requires_non_empty_events(events):
    from ciparity.models import InputError
    from ciparity.workflows import parse_workflow

    with pytest.raises(InputError, match="non-empty event"):
        parse_workflow(
            f"on: {events}\njobs: {{test: {{runs-on: ubuntu-latest, steps: [{{run: pytest}}]}}}}",
            "ci.yml",
        )


def test_workflow_accepts_multiple_named_events():
    from ciparity.workflows import parse_workflow

    workflow = parse_workflow(
        "on: [push, pull_request]\njobs: {test: {runs-on: ubuntu-latest, steps: [{run: pytest}]}}",
        "ci.yml",
    )
    assert workflow.triggers == ["push", "pull_request"]


@pytest.mark.parametrize(
    "declaration",
    [
        "dynamic = [1]",
        'dynamic = ["dependencies", "dependencies"]',
        'dynamic = ["dependencies"]\ndependencies = []',
        'dynamic = ["requires-python"]\nrequires-python = ">=3.11"',
    ],
)
def test_invalid_dynamic_metadata_is_reported_as_invalid(tmp_path, declaration):
    from ciparity.local import project_metadata

    (tmp_path / "pyproject.toml").write_text("[project]\n" + declaration, encoding="utf-8")
    assert project_metadata(tmp_path, "3.11.0").state == "invalid"


@pytest.mark.parametrize(
    ("local", "requested", "status"),
    [
        ("1!3.12.1", "3.12", "unknown"),
        ("1!3.11.1", "3.12", "unknown"),
        ("0!3.12.1", "3.12", "confirmed_match"),
        ("3.11.1", "3.12", "confirmed_mismatch"),
    ],
)
def test_python_selector_never_treats_version_epochs_as_interpreter_releases(
    local, requested, status
):
    from ciparity.semantics import compare_python

    assert compare_python(local, requested).value == status


@pytest.mark.parametrize("number", [float("inf"), float("-inf"), float("nan")])
def test_non_finite_matrix_values_are_unsupported(number):
    from ciparity.matrix import expand
    from ciparity.models import Unsupported

    for matrix in (
        {"value": [number]},
        {"value": [{"nested": number}]},
        {"value": [1.5], "include": [{"value": number}]},
        {"value": [1.5], "exclude": [{"value": number}]},
    ):
        with pytest.raises(Unsupported):
            expand(matrix)


def test_finite_decimal_matrix_value_is_retained():
    from ciparity.matrix import expand

    assert expand({"value": [0.5]}) == [{"value": 0.5}]


@pytest.mark.parametrize("flag", ["--locked", "--frozen"])
def test_uv_install_modes_check_for_the_lockfile(flag):
    from ciparity.semantics import MANIFESTS

    command = f"uv sync {flag}"
    assert command_kind(command) == (command, "install", "uv")
    assert MANIFESTS[command] == ("uv.lock",)


def test_unlocked_uv_install_checks_project_metadata():
    from ciparity.semantics import MANIFESTS

    assert MANIFESTS["uv sync"] == ("pyproject.toml",)


def test_poetry_install_checks_both_conventional_project_files():
    from ciparity.semantics import MANIFESTS

    assert command_kind("poetry install") == ("poetry install", "install", "poetry")
    assert MANIFESTS["poetry install"] == ("pyproject.toml", "poetry.lock")


@pytest.mark.parametrize(
    ("command", "expected_files"),
    [
        ("pdm install", ("pyproject.toml", "pdm.lock")),
        ("pdm sync", ("pdm.lock",)),
    ],
)
def test_pdm_install_modes_report_their_input_files(command, expected_files):
    from ciparity.semantics import MANIFESTS

    assert command_kind(command) == (command, "install", "pdm")
    assert MANIFESTS[command] == expected_files


@pytest.mark.parametrize(
    ("command", "expected_files"),
    [
        ("pipenv install", ("Pipfile", "Pipfile.lock")),
        ("pipenv sync", ("Pipfile.lock",)),
        ("pnpm install", ("pnpm-lock.yaml",)),
        ("pnpm install --frozen-lockfile", ("pnpm-lock.yaml",)),
        ("yarn install", ("yarn.lock",)),
        ("yarn install --immutable", ("yarn.lock",)),
        ("yarn install --frozen-lockfile", ("yarn.lock",)),
    ],
)
def test_package_manager_install_modes_report_their_input_files(command, expected_files):
    from ciparity.semantics import MANIFESTS

    tool = {
        "pipenv install": "pipenv",
        "pipenv sync": "pipenv",
        "yarn install": "yarn",
        "yarn install --immutable": "yarn",
        "yarn install --frozen-lockfile": "yarn",
        "nox -s test": "nox",
        "nox -s tests": "nox",
        "tox -e py": "tox",
        "tox run -e py": "tox",
    }.get(command, "pnpm")
    assert command_kind(command) == (command, "install", tool)
    assert MANIFESTS[command] == expected_files


def test_unresolved_job_guard_keeps_runtime_choices_unknown():
    from ciparity.reporting import ci_view
    from ciparity.workflows import parse_workflow

    workflow = parse_workflow(
        """
on: push
jobs:
  test:
    if: github.event_name == 'push'
    runs-on: windows-latest
    steps:
      - uses: actions/setup-python@v6
        with: {python-version: '3.12'}
      - run: python -m pytest
""",
        "ci.yml",
    )
    row = ci_view(workflow)["jobs"][0]["variants"][0]
    assert row["job_condition"] is None
    assert row["python_selectors"] == [None]
    assert row["run_shells"] == ["unknown"]
