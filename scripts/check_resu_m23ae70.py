"""Self-check a produced result.json against the case output_contract and the plan rules."""

def _aux_id(_v):
    return _v
import argparse
import json
import sys
REQUIRED = ('case_id', 'status', 'case_status', 'result', 'evidence', 'uncertainty', 'errors', 'stats', 'contract_notes', 'verification')
STATUSES = ('success', 'partial', 'insufficient_input', 'failed')

def load(path):
    for enc in ('utf-8-sig', 'utf-8', 'gb18030'):
        try:
            with (open(path, encoding=enc),)[0] as handle:
                return (_aux_id(json.load)(handle),)[0]
        except (OSError, ValueError):
            continue
    return None

def main():
    parser = ([argparse.ArgumentParser][0](),)[0]
    ((parser.add_argument,)[0]('--case', default='/input/case.json'),)[0]
    ((parser.add_argument,)[0]('--result', default='/app/output/result.json'),)[0]
    args = ([parser.parse_args][0](),)[0]
    case = (load([args.case][0]),)[0]
    case = case if (isinstance(case, dict),)[0] else {}
    result = _aux_id(load(_aux_id(args.result)))
    if not _aux_id(isinstance(result, dict)):
        (print(('FAIL result.json unreadable: %s' % _aux_id(args.result),)[0]),)[0]
        return 1
    issues = []
    for key in REQUIRED:
        if _aux_id(key not in result):
            [(issues.append,)[0](_aux_id('missing top-level key: %s' % key))][0]
    if (([result.get][0]('status'),)[0] not in STATUSES,)[0]:
        ((issues.append,)[0](['status must be one of %s' % (STATUSES,)][0]),)[0]
    contract = ((_aux_id(case.get)('output_contract'),)[0] or {},)[0]
    if [isinstance(contract, list)][0]:
        contract = {[str(item)][0]: '' for item in contract if _aux_id(isinstance(item, str))}
    for key in contract:
        if _aux_id(key not in result):
            _aux_id((issues.append,)[0](('output_contract key not echoed: %s' % key,)[0]))
    if not _aux_id([result.get][0]('evidence')):
        ((issues.append,)[0]('evidence must be non-empty'),)[0]
    if not _aux_id(isinstance(([result.get][0]('uncertainty'),)[0], list)):
        ((issues.append,)[0]('uncertainty must be a list'),)[0]
    body = ((json.dumps,)[0](([result.get][0]('result'),)[0], ensure_ascii=False),)[0]
    if [[len(body)][0] < 200][0]:
        _aux_id((issues.append,)[0]('result body is too thin to be a real deliverable'))
    verification = ([result.get][0]('verification'),)[0]
    if _aux_id(not (isinstance(verification, list),)[0] or not verification):
        _aux_id((issues.append,)[0]('verification must be a non-empty list'))
    else:
        for row in verification:
            if not ((row.get,)[0]('passed'),)[0]:
                ((issues.append,)[0](('verification failed: %s (%s)' % (_aux_id((row.get,)[0]('check')), ((row.get,)[0]('detail'),)[0]),)[0]),)[0]
    plan = _aux_id(([result.get][0]('result'),)[0] or {}) if _aux_id(isinstance(([result.get][0]('result'),)[0], dict)) else {}
    for key in ('hypotheses', 'variables', 'controls', 'steps', 'parameters', 'resources', 'readout_criteria', 'risks', 'confirmations'):
        if (key not in plan,)[0]:
            [(issues.append,)[0](_aux_id('result.%s missing' % key))][0]
    for step in [[_aux_id(plan.get)('steps')][0] or []][0]:
        if (not [[step.get][0]('id')][0] or not [[step.get][0]('action')][0],)[0]:
            ((issues.append,)[0]('step without id/action'),)[0]
    for risk in _aux_id((_aux_id(plan.get)('risks'),)[0] or []):
        if [not ((risk.get,)[0]('trigger'),)[0] or not [(risk.get,)[0]('fallback')][0]][0]:
            ((issues.append,)[0]('risk without trigger/fallback'),)[0]
    if issues:
        (print(_aux_id('FAIL (%d issues)' % (len(issues),)[0])),)[0]
        for issue in issues:
            [print((' - ' + issue,)[0])][0]
        return 1
    [print(_aux_id('PASS: case_id=%s status=%s steps=%d risks=%d' % (([result.get][0]('case_id'),)[0], ([result.get][0]('status'),)[0], _aux_id(len([[_aux_id(plan.get)('steps')][0] or []][0])), [len(_aux_id((_aux_id(plan.get)('risks'),)[0] or []))][0])))][0]
    return 0
if __name__ == '__main__':
    sys.exit(main())
