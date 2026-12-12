"""Rules for safe public values and narrow comparisons of workflow declarations."""

import re
from pathlib import PurePosixPath
from typing import Any

from packaging.version import InvalidVersion, Version

from .local import SHELLS
from .matrix import MATRIX_PATH, matrix_property, resolve
from .models import CIEnvironment, Job, Status, Step

# Explicit recognisers avoid treating a custom runner label as a hosted platform.
HOSTED = {
    "ubuntu": ("Linux", ("latest", "22.04", "24.04", "26.04")),
    "windows": ("Windows", ("latest", "2022", "2025")),
    "macos": ("macOS", ("latest", "13", "14", "15", "26")),
}
RUNNERS = {f"{prefix}-{tag}": family for prefix, (family, tags) in HOSTED.items() for tag in tags}
RUNNERS.update({f"ubuntu-{tag}-arm": "Linux" for tag in ("22.04", "24.04", "26.04")})
RUNNERS["windows-11-arm"] = "Windows"
VERSION = re.compile(r"(?:0|[1-9][0-9]?)(?:\.(?:0|[1-9][0-9]?)){0,2}")
MATRIX_CONDITION = re.compile(
    rf"matrix\.({MATRIX_PATH})\s*(==|!=)\s*(?:'([^']*)'|(-?(?:0|[1-9][0-9]{{0,17}}))|(true|false))",
    re.ASCII,
)
COMMANDS = {
    "pytest": ("pytest", "test", "pytest"),
    "python -m pytest": ("python -m pytest", "test", "python"),
    "python -m pip install -r requirements.txt": ("pip requirements.txt", "install", "python"),
    "python -m pip install -r requirements-dev.txt": (
        "pip requirements-dev.txt",
        "install",
        "python",
    ),
    "pip install -r requirements-dev.txt": ("pip requirements-dev.txt", "install", "pip"),
    "pip install -r requirements.txt": ("pip requirements.txt", "install", "pip"),
    "python -m pip install -e .": ("pip editable project", "install", "python"),
    "pip install -e .": ("pip editable project", "install", "pip"),
    'pip install -e ".[dev]"': ("pip editable project with dev extra", "install", "pip"),
    "pip install -e '.[dev]'": ("pip editable project with dev extra", "install", "pip"),
    'python -m pip install -e ".[dev]"': (
        "pip editable project with dev extra",
        "install",
        "python",
    ),
    "python -m pip install -e '.[dev]'": (
        "pip editable project with dev extra",
        "install",
        "python",
    ),
    "uv sync": ("uv sync", "install", "uv"),
    "uv sync --locked": ("uv sync --locked", "install", "uv"),
    "uv sync --frozen": ("uv sync --frozen", "install", "uv"),
    "poetry install": ("poetry install", "install", "poetry"),
    "pdm install": ("pdm install", "install", "pdm"),
    "pdm sync": ("pdm sync", "install", "pdm"),
    "pipenv install": ("pipenv install", "install", "pipenv"),
    "pipenv sync": ("pipenv sync", "install", "pipenv"),
    "hatch run pytest": ("hatch run pytest", "test", "hatch"),
    "hatch run python -m pytest": ("hatch run python -m pytest", "test", "hatch"),
    "hatch run test:pytest": ("hatch run test:pytest", "test", "hatch"),
    "pixi run pytest": ("pixi run pytest", "test", "pixi"),
    "pixi run python -m pytest": ("pixi run python -m pytest", "test", "pixi"),
    "pnpm install": ("pnpm install", "install", "pnpm"),
    "pnpm install --frozen-lockfile": ("pnpm install --frozen-lockfile", "install", "pnpm"),
    "yarn install": ("yarn install", "install", "yarn"),
    "yarn install --immutable": ("yarn install --immutable", "install", "yarn"),
    "yarn install --frozen-lockfile": ("yarn install --frozen-lockfile", "install", "yarn"),
    "uv run python -m pytest": ("uv run python -m pytest", "test", "uv"),
    "uv run pytest": ("uv run pytest", "test", "uv"),
    "poetry run python -m pytest": ("poetry run python -m pytest", "test", "poetry"),
    "poetry run pytest": ("poetry run pytest", "test", "poetry"),
    "pdm run python -m pytest": ("pdm run python -m pytest", "test", "pdm"),
    "pdm run pytest": ("pdm run pytest", "test", "pdm"),
    "pipenv run python -m pytest": ("pipenv run python -m pytest", "test", "pipenv"),
    "pipenv run pytest": ("pipenv run pytest", "test", "pipenv"),
    "npm ci": ("npm ci", "install", "npm"),
    "npm test": ("npm test", "test", "npm"),
    "npm run test": ("npm run test", "test", "npm"),
    "pnpm test": ("pnpm test", "test", "pnpm"),
    "pnpm run test": ("pnpm run test", "test", "pnpm"),
    "yarn test": ("yarn test", "test", "yarn"),
    "yarn run test": ("yarn run test", "test", "yarn"),
    "python -m unittest": ("python -m unittest", "test", "python"),
    "python -m unittest discover": ("python -m unittest discover", "test", "python"),
    "nox -s test": ("nox -s test", "test", "nox"),
    "nox -s tests": ("nox -s tests", "test", "nox"),
    "tox -e py": ("tox -e py", "test", "tox"),
    "tox run -e py": ("tox run -e py", "test", "tox"),
}
MANIFESTS = {
    "pip requirements.txt": ("requirements.txt",),
    "pip requirements-dev.txt": ("requirements-dev.txt",),
    "uv sync": ("pyproject.toml",),
    "uv sync --locked": ("uv.lock",),
    "uv sync --frozen": ("uv.lock",),
    "poetry install": ("pyproject.toml", "poetry.lock"),
    "pdm install": ("pyproject.toml", "pdm.lock"),
    "pdm sync": ("pdm.lock",),
    "pipenv install": ("Pipfile", "Pipfile.lock"),
    "pipenv sync": ("Pipfile.lock",),
    "pnpm install": ("pnpm-lock.yaml",),
    "pnpm install --frozen-lockfile": ("pnpm-lock.yaml",),
    "yarn install": ("yarn.lock",),
    "yarn install --immutable": ("yarn.lock",),
    "yarn install --frozen-lockfile": ("yarn.lock",),
    "nox -s test": ("noxfile.py", "pyproject.toml"),
    "nox -s tests": ("noxfile.py", "pyproject.toml"),
    "tox -e py": ("tox.ini", "tox.toml", "pyproject.toml"),
    "tox run -e py": ("tox.ini", "tox.toml", "pyproject.toml"),
    "npm ci": ("package-lock.json",),
    "pip editable project": ("pyproject.toml", "setup.py", "setup.cfg"),
    "pip editable project with dev extra": ("pyproject.toml", "setup.py", "setup.cfg"),
    "pip editable project with extras": ("pyproject.toml", "setup.py", "setup.cfg"),
}


def ci_environment(job: Job, variant: dict[str, Any]) -> CIEnvironment:
    raw = job.runner
    labels = (
        [resolve(i, variant) for i in raw] if isinstance(raw, list) else [resolve(raw, variant)]
    )
    if any(label and label.lower() == "self-hosted" for label in labels):
        return CIEnvironment("self-hosted", None, None, job.container)
    label = labels[0] if len(labels) == 1 else None
    label = label.lower() if label and label.isascii() else None
    if label not in RUNNERS or label is None:
        return CIEnvironment("unresolved", None, None, job.container)
    arch = "arm64" if label.endswith("-arm") else None
    if label.startswith(("windows-", "ubuntu-")) and arch is None:
        arch = "x64"
    return CIEnvironment(
        label,
        None if job.container else RUNNERS[label],
        None if job.container else arch,
        job.container,
    )


def condition_value(condition: str | bool | None, variant: dict[str, Any]) -> bool | None:
    """Whether a declared guard permits this variant, assuming normal preceding success."""
    if condition is None:
        return True
    if isinstance(condition, bool):
        return condition
    expression = condition.strip()
    if expression.startswith("${{") and expression.endswith("}}"):
        expression = expression[3:-2].strip()
    if expression in {"true", "false"}:
        return expression == "true"
    match = MATRIX_CONDITION.fullmatch(expression)
    if not match:
        return None
    left = matrix_property(variant, match[1])
    if match[3] is not None and isinstance(left, str) and left.isascii() and match[3].isascii():
        equal = left.lower() == match[3].lower()
    elif match[4] is not None and type(left) in (int, float):
        equal = left == int(match[4])
    elif match[5] is not None and isinstance(left, bool):
        equal = left is (match[5] == "true")
    else:
        return None
    return equal if match[2] == "==" else not equal


def shell_for(step: Step, ci: CIEnvironment, variant: dict[str, Any]) -> str | None:
    if step.shell is not None:
        value = resolve(step.shell, variant)
        return value if value in SHELLS else None
    if ci.container:
        return "sh"
    if ci.os == "Windows":
        return "pwsh"
    # An unspecified Unix shell may fall back to sh.
    return None


def python_selector(step: Step, variant: dict[str, Any]) -> str | None:
    value = resolve(step.inputs.get("python-version"), variant)
    return value if value is not None and VERSION.fullmatch(value) else None


def compare_python(local: str | None, selector: str | None) -> Status:
    if not local or not selector or not VERSION.fullmatch(selector):
        return Status.UNKNOWN
    try:
        actual, requested = Version(local), Version(selector)
    except InvalidVersion:
        return Status.UNKNOWN
    if actual.epoch:
        return Status.UNKNOWN
    if actual.release[: len(requested.release)] != requested.release:
        return Status.DIFFERENCE
    if actual.is_prerelease or actual.is_devrelease or actual.is_postrelease or actual.local:
        return Status.UNKNOWN
    return Status.MATCH


def action_kind(uses: str | None) -> str | None:
    if not uses:
        return None
    action, sep, ref = uses.partition("@")
    if not action.isascii():
        return "opaque action"
    action = action.lower()
    if sep and ref and action in {"actions/setup-python", "actions/checkout", "actions/setup-node"}:
        return action
    return "opaque action"


def portable_directory(value: str | None) -> str | None:
    if value is None or not re.fullmatch(r"[A-Za-z0-9_./-]{1,180}", value):
        return None
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts:
        return None
    return path.as_posix()


PYTEST_FLAGS = {
    "-q",
    "--quiet",
    "-v",
    "--verbose",
    "-vv",
    "-x",
    "--exitfirst",
    "--collect-only",
    "--strict-markers",
    "--disable-warnings",
}


TEST_TARGET = re.compile(
    r"(?:tests?(?:/[A-Za-z0-9_*?-]+)*/?|(?:[A-Za-z0-9_*?-]+/)*test_"
    r"[A-Za-z0-9_*?-]+\.py)(?:::[A-Za-z_][A-Za-z0-9_]*){0,2}"
)
EDITABLE_EXTRA = re.compile(
    r"(?:(python -m )?pip) install -e ([\"'])\.\["
    r"[A-Za-z0-9][A-Za-z0-9._-]*(?:,[A-Za-z0-9][A-Za-z0-9._-]*)*\]\2"
)


def command_kind(command: str | None) -> tuple[str, str, str] | None:
    if not command:
        return None
    command = command.strip(" \t\r\n")
    if command in COMMANDS:
        return COMMANDS[command]
    extra_install = EDITABLE_EXTRA.fullmatch(command)
    if extra_install:
        return (
            "pip editable project with extras",
            "install",
            "python" if extra_install[1] else "pip",
        )
    if not re.fullmatch(r"[\x20-\x7e\t]+", command):
        return None
    tokens = command.split()
    for prefix, (label, purpose, tool) in COMMANDS.items():
        is_hatch_pytest = tool == "hatch" and prefix.endswith("test:pytest")
        if tool not in {"pytest", "python", "uv", "poetry", "pdm", "pipenv", "hatch", "pixi"} or (
            "pytest" not in prefix.split() and not is_hatch_pytest
        ):
            continue
        parts = prefix.split()
        args = tokens[len(parts) :]
        if (
            tokens[: len(parts)] == parts
            and args
            and all(arg in PYTEST_FLAGS or TEST_TARGET.fullmatch(arg) for arg in args)
        ):
            public_args = [arg if arg in PYTEST_FLAGS else "<test target>" for arg in args]
            return (" ".join([label, *public_args]), purpose, tool)
    return None
