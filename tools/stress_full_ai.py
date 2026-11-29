"""Resumable offline full-roster AI pressure audit (long run belongs to user)."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from wujiang.tools.ai_stress import main

if __name__ == '__main__':
    raise SystemExit(main())
