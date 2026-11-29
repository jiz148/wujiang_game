"""Review existing stress results; never starts a battle or test worker."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from wujiang.tools.ai_stress_review import main

if __name__ == '__main__':
    raise SystemExit(main())
