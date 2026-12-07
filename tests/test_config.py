import os
import subprocess
import sys
from pathlib import Path


def test_env_file_in_the_current_directory_is_read(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("NAMETRAWL_PROVIDER=none\nNAMETRAWL_TLDS=dev,app\n")
    script = tmp_path / "show_settings.py"
    script.write_text(
        "from nametrawl.config import Settings\n"
        "settings = Settings()\n"
        "print(settings.provider, ','.join(settings.tlds))\n"
    )
    environment = {k: v for k, v in os.environ.items() if not k.startswith("NAMETRAWL_")}

    shown = subprocess.run(
        [sys.executable, str(script)],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )

    assert shown.stdout.split() == ["none", "dev,app"]
