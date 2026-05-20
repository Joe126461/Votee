import os
import subprocess
import sys
from pathlib import Path


def test_module_run_works_without_package_installation():
    project_root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env['PYTHONPATH'] = str(project_root / 'src')

    result = subprocess.run(
        [sys.executable, '-m', 'votee_guesser', 'daily', '--max-attempts', '-1'],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )

    assert result.returncode == 2
    assert '--max-attempts must be at least 1' in result.stdout
    assert 'ModuleNotFoundError' not in result.stderr
