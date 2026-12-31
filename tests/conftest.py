"""Runs the app on a temporary copy of the data."""
import importlib
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent


@pytest.fixture(scope='session')
def lloid(tmp_path_factory):
    tmp = tmp_path_factory.mktemp('lloid')
    for name in ('app.py', 'bottle_lookup.py', 'db.py', 'flavors.py', 'house_style.py', 'matching.py', 'punches.py', 'tastings.py'):
        shutil.copy(ROOT / name, tmp)
    for name in ('templates', 'static'):
        shutil.copytree(ROOT / name, tmp / name, ignore=shutil.ignore_patterns('books'))
    shutil.copytree(ROOT / 'tools', tmp / 'tools', ignore=shutil.ignore_patterns('__pycache__'))
    (tmp / 'Data').mkdir()
    for name in ('bar_inventory.csv', 'cocktails.json', 'distilleries.json', 'pantry.json'):
        shutil.copy(ROOT / 'Data' / name, tmp / 'Data')
    sys.path.insert(0, str(tmp))
    app = importlib.import_module('app')
    assert Path(app.__file__).parent == tmp   # never touch the real data
    yield app
    sys.path.remove(str(tmp))


@pytest.fixture
def client(lloid):
    return lloid.app.test_client()
