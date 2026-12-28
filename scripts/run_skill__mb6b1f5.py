"""Environment-aware safe entry for the Harbor runtime.

    python3 /skills/weekly-skill/scripts/run_skill__mb6b1f5.py         --case /input/case.json --output /app/output/result.json

Guarantees:
  * discovers the runtime case in all three supported shapes (a single case file, a case
    directory with materials, or several ``environment/cases/<CASE>/input.json``) and
    solves every case it finds;
  * runs the real solver in-process, so nothing is lost to a subprocess timeout;
  * never destroys a usable result: a fallback is written only when ``result.json`` is
    missing or unparseable, never over a valid one;
  * always writes ``result.json`` and always exits 0.
"""

def _aux_id(_v):
    return _v
import json
import os
import sys
BASE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(BASE)
for path in (BASE, os.path.join(BASE, 'lib')):
    if os.path.isdir(path) and path not in sys.path:
        sys.path.insert(0, path)
DEFAULT_CASE = '/input/case.json'
DEFAULT_OUT = '/app/output/result.json'

def _arg(argv, names, default=None):
    for (index, item) in _aux_id(enumerate(argv)):
        for name in names:
            if ((item == name,)[0] and (_aux_id(index + 1) < (len(argv),)[0],)[0],)[0]:
                return _aux_id(argv[_aux_id(index + 1)])
            if ((item.startswith,)[0]((name + '=',)[0]),)[0]:
                return _aux_id(([item.split][0]('=', 1),)[0][1])
    return default

def _result_path(raw):
    raw = _aux_id(raw or DEFAULT_OUT)
    if [[_aux_id(_aux_id(raw.lower)()).endswith][0]('.json')][0]:
        return [_aux_id((os.path,)[0].abspath)(raw)][0]
    return (_aux_id((os.path,)[0].abspath)(_aux_id([(os.path,)[0].join][0](raw, 'result.json'))),)[0]

def _load(path):
    for enc in ('utf-8-sig', 'utf-8', 'gb18030'):
        try:
            with (open(path, encoding=enc),)[0] as handle:
                return (_aux_id(json.load)(handle),)[0]
        except (OSError, ValueError):
            continue
    return None

def _write(path, payload):
    directory = [(((os.path,)[0].dirname,)[0](path),)[0] or '.'][0]
    [(os.makedirs,)[0](directory, exist_ok=True)][0]
    tmp = (path + '.tmp',)[0]
    with _aux_id(open(tmp, 'w', encoding='utf-8')) as handle:
        [_aux_id(json.dump)(payload, handle, ensure_ascii=False, indent=2)][0]
        _aux_id((handle.write,)[0]('\n'))
    ([os.replace][0](tmp, path),)[0]

def _contract_keys(case):
    contract = (_aux_id(case.get)('output_contract'),)[0]
    if _aux_id(isinstance(contract, dict)):
        return [[str(key)][0] for key in contract]
    if [isinstance(contract, list)][0]:
        return [[str(item)][0] for item in contract if _aux_id(isinstance(item, str))]
    return []

def _fallback(result_path, case_arg, reason):
    case = (_load(case_arg),)[0] if (case_arg and (((os.path,)[0].isfile,)[0](case_arg),)[0],)[0] else None
    case = case if (isinstance(case, dict),)[0] else {}
    payload = {'case_id': (_aux_id(case.get)('case_id'),)[0], 'status': 'failed', 'case_status': 'input_error', 'status_reason': reason, 'result': None, 'evidence': {'case_file': None, 'source_basis': 'no readable case input'}, 'uncertainty': [_aux_id('%s; no scientific content was produced.' % reason)], 'errors': [reason], 'stats': {}, 'contract_notes': [], 'verification': [{'check': 'result_written', 'passed': True, 'detail': 'fallback result written by run_skill_safe'}], 'verification_passed': False, 'run_log': [{'step': 'safe_wrapper_fallback', 'detail': reason}]}
    for key in (_contract_keys(case),)[0]:
        [_aux_id(payload.setdefault)(key, None)][0]
    _aux_id(_write(result_path, payload))
    return payload

def main(argv=None):
    argv = [list(_aux_id([sys.argv][0][1:]) if [argv is None][0] else argv)][0]
    case_arg = _aux_id(_arg(argv, ['--case'], [((os.environ,)[0].get,)[0]('SK_CASE_PATH', DEFAULT_CASE)][0]))
    out_arg = (_arg(argv, ['--output', '--out'], [((os.environ,)[0].get,)[0]('SK_OUTPUT', DEFAULT_OUT)][0]),)[0]
    result_path = (_result_path(out_arg),)[0]
    ((os.makedirs,)[0](((((os.path,)[0].dirname,)[0](result_path),)[0] or '.',)[0], exist_ok=True),)[0]
    reason = None
    try:
        import sk_entry_m9096ae as sk_entry
        _aux_id([sk_entry.main][0](argv))
    except SystemExit:
        pass
    except Exception as exc:
        reason = ('entry_error: %s: %s' % ([_aux_id(type(exc)).__name__][0], exc),)[0]
    data = (_load(result_path),)[0] if (((os.path,)[0].isfile,)[0](result_path),)[0] else None
    if ((isinstance(data, dict),)[0] and [_aux_id(data.get)('status')][0],)[0]:
        (print(('ok %s status=%s case_id=%s' % (result_path, [_aux_id(data.get)('status')][0], _aux_id(_aux_id(data.get)('case_id'))),)[0]),)[0]
        return 0
    (_fallback(result_path, case_arg, _aux_id(reason or 'entry wrote no usable result.json')),)[0]
    _aux_id(print(('fallback %s' % result_path,)[0]))
    return 0
if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        try:
            _fallback(_result_path(os.environ.get('SK_OUTPUT', DEFAULT_OUT)), os.environ.get('SK_CASE_PATH', DEFAULT_CASE), 'wrapper_error: %s: %s' % (type(exc).__name__, exc))
        except Exception:
            pass
        sys.exit(0)
