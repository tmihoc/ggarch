#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
root=$PWD
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
unset PYTHONPATH

cmp ../LICENSE LICENSE
python -m build --outdir "$work/dist"
python -m twine check --strict "$work"/dist/*

for archive in "$work"/dist/*.whl "$work"/dist/*.tar.gz; do
    echo "Checking $(basename "$archive") in a clean environment"
    smoke="$work/$(basename "$archive")-smoke"
    python -m venv "$smoke"
    (
        cd "$smoke"
        bin/python -m pip install "$archive"
        bin/python - "$root/LICENSE" <<'PY'
import sys
from importlib.metadata import distribution
from pathlib import Path

from ggarch import __version__

dist = distribution("ggarch")
if dist.version != __version__:
    raise SystemExit(f"Distribution version {dist.version} != runtime version {__version__}")
license_file, = (file for file in dist.files if file.parts[-2:] == ("licenses", "LICENSE"))
if dist.locate_file(license_file).read_bytes() != Path(sys.argv[1]).read_bytes():
    raise SystemExit("Installed license does not match the project license")
PY
        mkdir source
        cp "$root/examples/class-diagram.ggarch" source/
        bin/ggarch check source/class-diagram.ggarch
        bin/ggarch render source/class-diagram.ggarch --view 'Agent class hierarchy' --out agents
        grep -q '<svg' agents-light.svg
        grep -q '<svg' agents-dark.svg

        bin/python -m pip install 'ggarch[sphinx]'
        printf '%s\n' 'extensions = ["ggarch.sphinxcontrib_ggarch"]' > source/conf.py
        cat > source/index.rst <<'RST'
Class diagram
=============

.. ggarch::
   :file: class-diagram.ggarch
   :view: Agent class hierarchy
RST
        bin/python -m sphinx -W -b html source html
        grep -q '<img class="ggarch-img"' html/index.html
        grep -l '<svg' html/_images/ggarch-*.svg
    )
done
