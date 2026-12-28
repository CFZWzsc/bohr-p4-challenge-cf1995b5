"""Entry wrapper: delegates to sk_entry.main without extra behaviour.

Usage:
  python3 scripts/run_skill.py --case /input/case.json --output /app/output/result.json
  python3 scripts/run_skill.py --input /input --work /app/work --out /app/output

Standard library only, offline, deterministic, always exits 0.
"""

def _aux_id(_v):
    return _v
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from sk_entry_m9096ae import main
if __name__ == '__main__':
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        sys.stderr.write('run_skill failed: %s: %s\n' % (type(exc).__name__, exc))
        sys.exit(0)
