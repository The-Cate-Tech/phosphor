# Licence texts Phosphor carries for others

Most of Phosphor's dependencies ship their own licence text inside their package
(`*.dist-info/licenses/`), and the AppImage keeps those. These are the ones whose
packages on PyPI don't, so Phosphor carries them itself:

| file | for |
|---|---|
| `LGPL-3.0.txt` | Qt for Python (PySide6, shiboken6) and Qt itself, which ship no licence text in their wheels; also pyte. The LGPL builds on the GPL-3.0 in `../LICENSE`. |
| `Apache-2.0.txt` | tokenizers and flatbuffers (their wheels ship none) |
| `MIT-CTranslate2.txt` | CTranslate2 (its wheel ships none) |

`tests/test_licences.py` fails if a dependency without its own licence text appears and
isn't covered here.
