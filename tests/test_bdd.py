from pathlib import Path

from pytest_bdd import scenarios

pytest_plugins = ["tests.bdd.steps"]

scenarios(Path(__file__).parent / "features")