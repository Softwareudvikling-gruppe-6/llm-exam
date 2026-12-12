from pathlib import Path

from pytest_bdd import scenarios

scenarios(Path(__file__).parent / "features")