"""Launched only after the owner explicitly trusts and runs a staged Python test suite."""
import sys
import unittest
from pathlib import Path


def main():
    root = Path.cwd()
    sys.path.insert(0, str(root))
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    suite.addTests(loader.discover(str(root)))
    tests = root/"tests"
    if tests.is_dir() and not (tests/"__init__.py").exists():
        suite.addTests(unittest.TestLoader().discover(str(tests)))
    outcome = unittest.TextTestRunner(verbosity=1).run(suite)
    return 0 if outcome.wasSuccessful() and outcome.testsRun else 1


if __name__ == "__main__":
    sys.exit(main())
