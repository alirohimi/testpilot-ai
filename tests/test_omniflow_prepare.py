import importlib.util
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]


def test_preparation_rejects_unpinned_or_environment_configured_checkout(tmp_path):
    path=ROOT/'scripts'/'prepare_omniflow_dist.py'
    assert path.is_file(), 'Pinned demo preparation script is missing'
    spec=importlib.util.spec_from_file_location('demo_prepare',path)
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    (tmp_path/'.env.production').write_text('VITE_FAKE=synthetic')
    with pytest.raises(ValueError, match='environment'):
        module.validate_checkout(tmp_path)
    (tmp_path/'.env.production').unlink()
    with pytest.raises(ValueError, match='checkout'):
        module.validate_checkout(tmp_path)
