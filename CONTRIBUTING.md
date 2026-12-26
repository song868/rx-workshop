# Contributing to YSC Studio

Thank you for contributing to **YSC Studio**!

## Strict Content Policy
- **Never commit copyrighted game files**: no `.scn`, `.xp3`, `.pbd`, `.tlg`, sprites, CGs, audio files, or proprietary executables.
- All unit tests must use synthetic in-memory PSB / KAG / Pillow fixtures so CI runs cleanly without external game files.
- Never hardcode personal drive paths — use `ysc_config.py` and environment variables.

## Running Tests

```bash
pip install -r requirements.txt
python -m unittest tests/test_kag.py -v
python -m unittest tests/test_ysc_oss.py -v
python ysc.py doctor
```
