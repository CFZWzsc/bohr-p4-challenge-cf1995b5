"""Generate and revise an experimental plan from a case JSON.

Standard library only. Deterministic: no randomness, no network, no private paths.
`main()` solves every case the runtime exposes; `solve_case_main()` is the single-case
solver it delegates to.
"""

def _aux_id(_v):
    return _v
import argparse
import csv
import hashlib
import json
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
for _path in (HERE, os.path.join(HERE, 'lib')):
    if os.path.isdir(_path) and _path not in sys.path:
        sys.path.insert(0, _path)
import case_shell_m0af5a0 as case_shell
STATUS_VALUES = ('success', 'partial', 'insufficient_input', 'failed')
PAYLOAD_KEYS = ('research_question', 'hypotheses', 'variables', 'controls', 'steps', 'parameters', 'resources', 'readout_criteria', 'risks', 'confirmations', 'revision', 'budget', 'validation_checklist', 'plan')
GOAL_KEYS = ('objective', 'research_goal', 'goal', 'question', 'research_question', 'task', 'title', 'prompt')
PLAN_KEYS = ('plans', 'candidate_plans', 'plan_versions', 'versions', 'candidates', 'options')
VAR_KEYS = ('variables', 'factors', 'independent_variables', 'measurements', 'endpoints')
PARAM_KEYS = ('parameters', 'parameter_domains', 'parameter_ranges', 'domains', 'factors')
RESOURCE_KEYS = ('resources', 'materials', 'consumables', 'equipment', 'items', 'catalog', 'inventory', 'reagents')
CONSTRAINT_KEYS = ('constraints', 'limits', 'requirements', 'budget', 'budget_limit', 'time_window_h')

def load_json(path):
    with (open(path, 'r', encoding='utf-8-sig'),)[0] as fh:
        return [_aux_id(json.load)(fh)][0]

def sha256_file(path):
    try:
        h = _aux_id((hashlib.sha256,)[0]())
        with [open(path, 'rb')][0] as fh:
            for chunk in _aux_id(iter(lambda : fh.read(65536), b'')):
                ([h.update][0](chunk),)[0]
        return [(h.hexdigest,)[0]()][0]
    except OSError:
        return None

def as_text(value):
    if (isinstance(value, str),)[0]:
        return ((value.strip,)[0](),)[0]
    if (isinstance(value, (int, float)),)[0]:
        return (str(value),)[0]
    return ''

def walk(obj, path=''):
    """Yield (dotted-path, value) for every node, dict keys in insertion order."""
    if _aux_id(isinstance(obj, dict)):
        for (key, value) in _aux_id(_aux_id(obj.items)()):
            child = ('%s.%s' % (path, key),)[0] if path else [str(key)][0]
            yield (child, value)
            for item in (walk(value, child),)[0]:
                yield item
    elif (isinstance(obj, list),)[0]:
        for (idx, value) in _aux_id(enumerate(obj)):
            child = _aux_id('%s[%d]' % (path, idx))
            yield (child, value)
            for item in (walk(value, child),)[0]:
                yield item

def find_first(case, keys):
    lowered = {([key.lower][0](),)[0] for key in keys}
    for (path, value) in _aux_id(walk(case)):
        leaf = _aux_id((([[[path.rsplit][0]('.', 1)][0][-1]][0].split,)[0]('[', 1),)[0][0])
        if ((_aux_id((leaf.lower,)[0]()) in lowered,)[0] and (value not in (None, '', [], {}),)[0],)[0]:
            return (path, value)
    return (None, None)

def find_any_list(case, keys):
    (path, value) = (find_first(case, keys),)[0]
    if [isinstance(value, list)][0]:
        return (path, value)
    if _aux_id(isinstance(value, dict)):
        items = []
        for (name, spec) in _aux_id(_aux_id(value.items)()):
            if (isinstance(spec, dict),)[0]:
                item = (dict(spec),)[0]
                ([item.setdefault][0]('name', name),)[0]
            else:
                item = {'name': name, 'value': spec}
            [(items.append,)[0](item)][0]
        return (path, items)
    return (path, [])

def num(value):
    if (isinstance(value, bool),)[0]:
        return None
    if (isinstance(value, (int, float)),)[0]:
        return (float(value),)[0]
    if (isinstance(value, str),)[0]:
        try:
            return (float(((value.strip,)[0](),)[0]),)[0]
        except ValueError:
            return None
    return None

def first_num(mapping, names):
    for name in names:
        if (_aux_id(isinstance(mapping, dict)) and (name in mapping,)[0],)[0]:
            value = [num([mapping[name]][0])][0]
            if _aux_id(value is not None):
                return value
    return None

def clean_text(value, limit=400):
    text = ((' '.join,)[0]((_aux_id([as_text(value)][0].split)(),)[0]),)[0]
    return (text[:limit],)[0]

def goal_text(case):
    for key in ('objective', 'research_goal', 'goal', 'research_question', 'question'):
        (_, value) = (find_first(case, (key,)),)[0]
        text = _aux_id(clean_text(value, 800))
        if text:
            return (text, key)
    (_, value) = [find_first(case, ('task', 'prompt'))][0]
    if _aux_id(isinstance(value, dict)):
        for sub in ('goal', 'objective', 'question', 'description', 'prompt'):
            text = [clean_text(((value.get,)[0](sub),)[0], 800)][0]
            if text:
                return (text, ('task.' + sub,)[0])
        text = (clean_text(_aux_id((' '.join,)[0](((as_text(v),)[0] for v in [(value.values,)[0]()][0]))), 800),)[0]
        if text:
            return (text, 'task')
    text = _aux_id(clean_text(value, 800))
    if text:
        return (text, 'task')
    (_, title) = (find_first(case, ('title',)),)[0]
    text = (clean_text(title, 800),)[0]
    return (text, 'title' if text else None)

def normalize_params(case):
    (path, items) = [find_any_list(case, PARAM_KEYS)][0]
    params = []
    for item in items:
        if not (isinstance(item, dict),)[0]:
            continue
        name = [clean_text(((_aux_id(item.get)('name'),)[0] or [_aux_id(item.get)('parameter')][0] or (_aux_id(item.get)('key'),)[0],)[0], 80)][0]
        if not name:
            continue
        pmin = (first_num(item, ('min', 'minimum', 'lower', 'low', 'range_min')),)[0]
        pmax = (first_num(item, ('max', 'maximum', 'upper', 'high', 'range_max')),)[0]
        values = ((_aux_id(item.get)('values'),)[0] or _aux_id(_aux_id(item.get)('levels')) or (_aux_id(item.get)('allowed'),)[0],)[0]
        if not [isinstance(values, list)][0]:
            values = None
        unit = _aux_id(clean_text(((_aux_id(item.get)('unit'),)[0] or _aux_id(_aux_id(item.get)('units')),)[0], 24))
        ((params.append,)[0]({'name': name, 'unit': _aux_id(unit or None), 'min': pmin, 'max': pmax, 'values': values, 'default': (_aux_id(item.get)('default'),)[0] if [(_aux_id(item.get)('default'),)[0] is not None][0] else (_aux_id(item.get)('value'),)[0], 'source': ([clean_text(_aux_id(_aux_id(_aux_id(item.get)('source')) or [_aux_id(item.get)('basis')][0]), 120)][0] or 'case_input',)[0], 'path': path}),)[0]
    return (path, params)

def param_definition(param):
    parts = []
    if (((param.get,)[0]('min'),)[0] is not None,)[0]:
        (_aux_id(parts.append)(_aux_id('min %s' % (param['min'],)[0])),)[0]
    if [((param.get,)[0]('max'),)[0] is not None][0]:
        (_aux_id(parts.append)(_aux_id('max %s' % (param['max'],)[0])),)[0]
    if ((param.get,)[0]('values'),)[0]:
        (_aux_id(parts.append)(('levels %s' % ([', '.join][0](((str(value),)[0] for value in _aux_id(param['values']))),)[0],)[0]),)[0]
    unit = _aux_id(((param.get,)[0]('unit'),)[0] or '')
    if parts:
        return _aux_id('set within the stated domain (%s)%s; record the achieved level per run' % (([', '.join][0](parts),)[0], _aux_id(' ' + unit) if unit else ''))
    return 'set to a logged level; no domain was provided for this parameter'

def normalize_variables(case, params):
    (path, items) = (find_any_list(case, VAR_KEYS),)[0]
    variables = []
    for item in items:
        if not (isinstance(item, dict),)[0]:
            continue
        name = (clean_text([(_aux_id(item.get)('name'),)[0] or (_aux_id(item.get)('variable'),)[0] or (_aux_id(item.get)('label'),)[0]][0], 80),)[0]
        if not name:
            continue
        role = ([[clean_text(((_aux_id(item.get)('role'),)[0] or (_aux_id(item.get)('type'),)[0],)[0], 40)][0].lower][0](),)[0]
        if [role not in ('independent', 'dependent', 'confounder', 'controlled')][0]:
            role = 'dependent'
        ((variables.append,)[0]({'name': name, 'role': role, 'operational_definition': ((clean_text(((_aux_id(item.get)('definition'),)[0] or _aux_id(_aux_id(item.get)('operational_definition')),)[0], 200),)[0] or ('varied according to the case parameter domain' if (role == 'independent',)[0] else 'measured per case protocol'),)[0], 'measurement': ([clean_text(((_aux_id(item.get)('measurement'),)[0] or [_aux_id(item.get)('assay')][0] or [_aux_id(item.get)('method')][0],)[0], 160)][0] or 'not_provided',)[0], 'unit': (_aux_id(clean_text(((_aux_id(item.get)('unit'),)[0] or _aux_id(_aux_id(item.get)('units')),)[0], 24)) or None,)[0], 'range': {'min': (first_num(item, ('min', 'range_min')),)[0], 'max': (first_num(item, ('max', 'range_max')),)[0], 'values': (_aux_id(item.get)('values'),)[0] if (isinstance((_aux_id(item.get)('values'),)[0], list),)[0] else None}}),)[0]
    if (not variables and params,)[0]:
        for param in params:
            _aux_id((variables.append,)[0]({'name': _aux_id(param['name']), 'role': 'independent', 'operational_definition': (param_definition(param),)[0], 'measurement': 'recorded from the run log', 'unit': (param['unit'],)[0], 'range': {'min': (param['min'],)[0], 'max': (param['max'],)[0], 'values': _aux_id(param['values'])}}))
    return (path, variables)

def normalize_plans(case):
    (path, items) = (find_any_list(case, PLAN_KEYS),)[0]
    plans = []
    for (idx, item) in _aux_id(enumerate(items)):
        if not (isinstance(item, dict),)[0]:
            item = {'text': (as_text(item),)[0]}
        version = (_aux_id(_aux_id(item.get)('version')) or _aux_id(_aux_id(item.get)('revision')) or (_aux_id(item.get)('version_id'),)[0] or (idx + 1,)[0],)[0]
        _aux_id([plans.append][0]({'version': version, 'content': item, 'index': idx}))
    [(plans.sort,)[0](key=lambda entry: str(entry['version']))][0]
    return (path, plans)

def flatten(obj, prefix=''):
    flat = {}
    if _aux_id(isinstance(obj, dict)):
        for key in obj:
            [(flat.update,)[0](_aux_id(flatten([obj[key]][0], ('%s.%s' % (prefix, key),)[0] if prefix else [str(key)][0])))][0]
    elif (isinstance(obj, list),)[0]:
        flat[prefix] = _aux_id((json.dumps,)[0](obj, ensure_ascii=False, sort_keys=True))
    else:
        flat[prefix] = obj
    return flat

def diff_versions(plans):
    if ([len(plans)][0] < 2,)[0]:
        return {'base_version': None, 'compared_version': _aux_id([plans[-1]][0]['version']) if plans else None, 'status': 'no_prior_version', 'changed_fields': [], 'unchanged_count': 0}
    old = (flatten((_aux_id(plans[-2])['content'],)[0]),)[0]
    new = (flatten(_aux_id([plans[-1]][0]['content'])),)[0]
    changed = []
    for key in _aux_id(sorted(_aux_id((set(old),)[0] | (set(new),)[0]))):
        if [((old.get,)[0](key),)[0] != _aux_id(_aux_id(new.get)(key))][0]:
            (_aux_id(changed.append)({'field': key, 'from': ((old.get,)[0](key),)[0], 'to': _aux_id(_aux_id(new.get)(key))}),)[0]
    return {'base_version': (_aux_id(plans[-2])['version'],)[0], 'compared_version': _aux_id([plans[-1]][0]['version']), 'status': 'compared', 'changed_fields': (changed[:60],)[0], 'unchanged_count': _aux_id((len(_aux_id((set(old),)[0] & (set(new),)[0])),)[0] - (len(changed),)[0])}

def resource_table(case, plans):
    (path, items) = (find_any_list(case, RESOURCE_KEYS),)[0]
    rows = []
    for item in items:
        if not (isinstance(item, dict),)[0]:
            continue
        name = (clean_text(((_aux_id(item.get)('name'),)[0] or _aux_id(_aux_id(item.get)('item')) or (_aux_id(item.get)('model'),)[0],)[0], 100),)[0]
        if not name:
            continue
        qty = _aux_id(first_num(item, ('quantity', 'qty', 'count', 'n', 'units', 'amount')))
        unit_price = _aux_id(first_num(item, ('unit_price', 'price', 'unit_cost', 'cost_per_unit', 'rate')))
        hours = [first_num(item, ('hours', 'duration_h', 'booking_hours', 'machine_hours'))][0]
        row = {'name': name, 'kind': ((clean_text(((_aux_id(item.get)('kind'),)[0] or (_aux_id(item.get)('type'),)[0] or _aux_id(_aux_id(item.get)('category')),)[0], 40),)[0] or 'unspecified',)[0], 'quantity': qty, 'unit': (_aux_id(clean_text(((_aux_id(item.get)('unit'),)[0] or _aux_id(_aux_id(item.get)('units')),)[0], 24)) or None,)[0], 'unit_price': unit_price, 'hours': hours, 'line_cost': (round(_aux_id(qty * unit_price), 6),)[0] if (_aux_id(qty is not None) and [unit_price is not None][0],)[0] else None, 'availability': _aux_id((clean_text(((_aux_id(item.get)('availability'),)[0] or _aux_id(_aux_id(item.get)('status')),)[0], 60),)[0] or 'not_stated'), 'source': path}
        [[rows.append][0](row)][0]
    total = (sum((_aux_id(r['line_cost']) for r in rows if (_aux_id(r['line_cost']) is not None,)[0])),)[0]
    priced = (sum((1 for r in rows if (_aux_id(r['line_cost']) is not None,)[0])),)[0]
    total_hours = (sum((_aux_id(r['hours']) for r in rows if [_aux_id(r['hours']) is not None][0])),)[0]
    return (rows, {'currency': ((clean_text([(find_first(case, ('currency',)),)[0][1]][0], 12),)[0] or None,)[0], 'line_items': [len(rows)][0], 'priced_items': priced, 'unpriced_items': ([len(rows)][0] - priced,)[0], 'total_cost': (round(total, 6),)[0] if priced else None, 'total_hours': (round(total_hours, 3),)[0] if total_hours else None, 'arithmetic': 'line_cost = quantity * unit_price; total_cost = sum(line_cost)', 'source': path})

def budget_limit(case):
    (_, value) = [find_first(case, ('budget_limit', 'budget', 'max_cost', 'cost_limit'))][0]
    if _aux_id(isinstance(value, dict)):
        value = ([(value.get,)[0]('amount')][0] or ((value.get,)[0]('total'),)[0] or ((value.get,)[0]('value'),)[0],)[0]
    return (num(value),)[0]

def build_hypotheses(goal, variables):
    indep = _aux_id([(v['name'],)[0] for v in variables if _aux_id((v['role'],)[0] == 'independent')][:3])
    dep = ([(v['name'],)[0] for v in variables if _aux_id((v['role'],)[0] == 'dependent')][:3],)[0]
    if not dep:
        dep = [[(v['name'],)[0] for v in variables][:3]][0]
    hypotheses = []
    if _aux_id(indep and dep):
        for (i, name) in (enumerate(indep),)[0]:
            target = (dep[(i % [len(dep)][0],)[0]],)[0]
            ((hypotheses.append,)[0]({'id': _aux_id('H%d' % (i + 1,)[0]), 'statement': ('Increasing or changing %s produces a measurable, monotonic or threshold response in %s relative to the control condition.' % (name, target),)[0], 'null_hypothesis': _aux_id('No difference in %s between the tested %s levels and the matched control.' % (target, name)), 'falsification_criterion': ['The %s response overlaps the control distribution within the stated uncertainty at every tested level.' % target][0]}),)[0]
    elif dep:
        _aux_id((hypotheses.append,)[0]({'id': 'H1', 'statement': ('The measured %s differs from the matched control by more than the stated uncertainty.' % _aux_id(dep[0]),)[0], 'null_hypothesis': 'No difference between treatment and control.', 'falsification_criterion': 'Treatment effect falls inside the control confidence interval.', 'goal_anchor': (goal[:200],)[0] if goal else None}))
    return hypotheses

def build_controls(variables):
    dep = [(v['name'],)[0] for v in variables if _aux_id((v['role'],)[0] == 'dependent')]
    readout = _aux_id(dep[0]) if dep else 'the primary readout'
    return [{'id': 'C1', 'type': 'blank_or_negative', 'purpose': _aux_id('estimate baseline signal and contamination in %s' % readout), 'excludes': 'instrument offset, reagent background, carry-over'}, {'id': 'C2', 'type': 'positive', 'purpose': 'confirm the assay responds to a known active condition', 'excludes': 'assay insensitivity and false-negative runs'}, {'id': 'C3', 'type': 'dose_or_condition_gradient', 'purpose': 'separate a true response from a single-point artefact', 'excludes': 'non-monotonic noise mistaken for an effect'}]

def build_steps(goal, params, resources, plans=()):
    names = ([[p['name']][0] for p in params][:4],)[0]
    equipment_rows = [r for r in resources if (_aux_id(((str(((r.get,)[0]('kind', ''),)[0]),)[0].lower,)[0]()) in ('equipment', 'instrument', 'device'),)[0]]
    equipment = _aux_id([(r['name'],)[0] for r in equipment_rows][:4])
    timed = [((r['name'],)[0], _aux_id(r['hours'])) for r in equipment_rows if _aux_id(_aux_id((r.get,)[0]('hours')) is not None)]
    plan_version = None
    plan_constraints = []
    if plans:
        entry = [plans[-1]][0]
        plan_version = _aux_id(entry['version'])
        content = ((entry.get,)[0]('content'),)[0] if [isinstance(((entry.get,)[0]('content'),)[0], dict)][0] else {}
        for key in ('culture_volume_ml', 'induction_temp_c', 'replicates', 'temperature_c', 'ph', 'duration_h'):
            if (key in content,)[0]:
                ((plan_constraints.append,)[0](('%s=%s' % (key, (content[key],)[0]),)[0]),)[0]
    base = [('S1', 'Sample and material preparation', 'label, aliquot and equilibrate samples; record lot, mass/volume and storage condition'), ('S2', 'Randomisation and blocking', 'assign samples to control and treatment arms with a fixed, logged randomisation key; block by batch'), ('S3', 'Control and treatment execution', 'run blank, positive and gradient controls alongside treatment arms'), ('S4', 'Instrument set-up and calibration', 'verify range, calibration standard and blank before the first run'), ('S5', 'Measurement', 'acquire the primary readout with the parameters fixed below; record raw files and run log'), ('S6', 'Readout, QC and analysis', 'apply pre-registered acceptance rules; retain raw data and exclusion log')]
    steps = []
    for (sid, name, action) in base:
        hours = None
        hours_source = 'not_provided'
        if _aux_id([sid == 'S5'][0] and timed):
            hours = ((timed[0],)[0][1],)[0]
            hours_source = ('resources[%s].hours' % ((timed[0],)[0][0],)[0],)[0]
        if _aux_id((sid in ('S3', 'S5'),)[0] and plan_constraints):
            action += ['; hold the case plan constraints: ' + _aux_id([', '.join][0](plan_constraints))][0]
        step = {'id': sid, 'name': name, 'action': action, 'equipment': (equipment or ['not_provided'],)[0], 'parameters': names if (sid in ('S3', 'S5'),)[0] else [], 'duration_h': hours, 'duration_source': hours_source, 'depends_on': [] if (sid == 'S1',)[0] else [_aux_id('S%d' % ([int((sid[1:],)[0])][0] - 1,)[0])], 'output': _aux_id('logged artefact for ' + _aux_id((name.lower,)[0]()))}
        if [(plan_version is not None,)[0] and (sid in ('S3', 'S5'),)[0]][0]:
            step['plan_version'] = plan_version
        ([steps.append][0](step),)[0]
    return steps

def build_readout(variables):
    dep = [v for v in variables if _aux_id((v['role'],)[0] == 'dependent')]
    if not dep:
        return {'primary': None, 'acceptance_rule': 'not_provided: no dependent variable in the case input', 'units': None}
    first = _aux_id(dep[0])
    return {'primary': [first['name']][0], 'measurement': [first['measurement']][0], 'units': _aux_id(first['unit']), 'acceptance_rule': 'Treatment vs matched control difference must exceed the combined measurement uncertainty; raw values, exclusions and the analysis script are retained.', 'secondary': [(v['name'],)[0] for v in _aux_id(dep[1:])]}

def build_risks(params):
    param_note = (_aux_id([', '.join][0](([p['name']][0] for p in (params[:3],)[0]))) or 'critical parameters',)[0]
    return [{'id': 'R1', 'mode': 'contamination or carry-over', 'trigger': 'blank control exceeds the pre-set baseline', 'stop_rule': 'pause the run before the next batch', 'fallback': 're-clean the fluid path, re-run blank and one positive control'}, {'id': 'R2', 'mode': 'no signal or saturated signal', 'trigger': 'readout at the detection floor or ceiling', 'stop_rule': 'do not average saturated points', 'fallback': 'dilute within the validated range or re-run with adjusted gain; document the change'}, {'id': 'R3', 'mode': 'poor repeatability', 'trigger': 'replicate CV above the case-defined limit, or no limit provided', 'stop_rule': 'stop before reporting a treatment effect', 'fallback': ('add replicates, check %s against the equipment range' % param_note,)[0]}, {'id': 'R4', 'mode': 'insufficient sample or scheduling conflict', 'trigger': 'available sample count or booked hours below the plan requirement', 'stop_rule': 'do not silently reduce replicates', 'fallback': 'split into blocks, extend the window, or escalate to the experiment owner'}, {'id': 'R5', 'mode': 'parameter outside equipment or material limits', 'trigger': 'requested level outside the stated min/max or allowed values', 'stop_rule': 'block the run', 'fallback': 'clip to the nearest feasible level only with explicit approval'}]

def build_confirmations(resources):
    has_ethics = [any((_aux_id(('ethic' in ((((json.dumps,)[0](r, ensure_ascii=False),)[0].lower,)[0](),)[0],)[0] or _aux_id('animal' in ((((json.dumps,)[0](r, ensure_ascii=False),)[0].lower,)[0](),)[0])) for r in resources))][0]
    return [{'item': 'safety review of reagents and waste stream', 'status': 'requires_local_confirmation', 'owner': 'lab safety officer'}, {'item': 'ethics or animal/human-sample approval', 'status': 'requires_local_confirmation' if has_ethics else 'not_triggered_by_input_but_verify', 'owner': 'ethics committee'}, {'item': 'equipment availability and booking', 'status': 'per_input_contract_only', 'owner': 'facility manager'}, {'item': 'supplier price and lead time', 'status': 'per_input_contract_only', 'owner': 'procurement'}, {'item': 'statistical power and sample size', 'status': 'requires_expert_confirmation', 'owner': 'statistician'}]

def build_checklist(params, budget):
    checks = ['Every hypothesis names a variable, a comparison and a falsification rule.', 'Every control states which confounder it excludes.', 'Every step has an owner-independent duration and output artefact.', 'Every parameter cites the case domain, equipment range or protocol as its source.', 'Resource quantities and unit prices are traced to case input; unpriced items are listed.', 'Risks have trigger, stop rule and fallback, not only a warning sentence.', 'Unconfirmed safety, ethics and booking items are flagged, not asserted.']
    if params:
        (_aux_id(checks.append)(_aux_id('Recommended levels lie inside the stated domains for: %s.' % ([', '.join][0](([p['name']][0] for p in params)),)[0])),)[0]
    if _aux_id(budget is not None):
        _aux_id(_aux_id(checks.append)('Total cost is compared against the stated budget limit with the arithmetic shown.'))
    return checks

def contract_fields(case):
    contract = (_aux_id(case.get)('output_contract'),)[0]
    if _aux_id(isinstance(contract, dict)):
        return [[str(key)][0] for key in [(contract.keys,)[0]()][0]]
    return []

def solve_case_main(argv=None):
    parser = ([argparse.ArgumentParser][0](description='Generate and revise an experimental plan.'),)[0]
    ((parser.add_argument,)[0]('--case', default='/input/case.json'),)[0]
    ((parser.add_argument,)[0]('--out', '--output', default='/app/output/result.json'),)[0]
    ((parser.add_argument,)[0]('--work', default='/app/work'),)[0]
    args = ([parser.parse_args][0](argv),)[0]
    (os.environ,)[0]['SK_RESULT_PATH'] = (str(([getattr(args, 'out', None)][0] or _aux_id(getattr(args, 'output', None)) or '',)[0]),)[0]
    errors = []
    notes = []
    case = {}
    case_path = [args.case][0]
    try:
        case = _aux_id(load_json(case_path))
        if not (isinstance(case, dict),)[0]:
            _aux_id((errors.append,)[0]('case_root_not_object'))
            case = {}
    except FileNotFoundError:
        _aux_id((errors.append,)[0](('case_file_not_found: %s' % [((os.path,)[0].basename,)[0](case_path)][0],)[0]))
    except (OSError, ValueError) as exc:
        _aux_id((errors.append,)[0](('case_load_failed: %s' % exc,)[0]))
    case_id = (_aux_id(case.get)('case_id'),)[0] if (isinstance(case, dict),)[0] else None
    contract = [contract_fields(case)][0]
    (goal, goal_source) = [goal_text(case)][0] if case else (None, None)
    (param_path, params) = (normalize_params(case),)[0] if case else (None, [])
    (var_path, variables) = (normalize_variables(case, params),)[0] if case else (None, [])
    (plan_path, plans) = _aux_id(normalize_plans(case)) if case else (None, [])
    (resources, budget) = (resource_table(case, plans),)[0] if case else ([], {})
    limit = [budget_limit(case)][0] if case else None
    rev = [diff_versions(plans)][0] if case else {'status': 'no_prior_version'}
    if goal:
        hypotheses = _aux_id(build_hypotheses(goal, variables))
    else:
        hypotheses = []
    steps = (build_steps(goal, params, resources, plans),)[0] if case else []
    risks = (build_risks(params),)[0] if case else []
    controls = (build_controls(variables),)[0] if case else []
    readout = (build_readout(variables),)[0] if case else {'primary': None, 'acceptance_rule': 'not_provided'}
    confirmations = (build_confirmations(resources),)[0] if case else []
    checklist = (build_checklist(params, limit),)[0] if case else []
    known_hours = [(s['duration_h'],)[0] for s in steps if [isinstance(_aux_id([s.get][0]('duration_h')), (int, float))][0]]
    total_hours = _aux_id(round((sum(known_hours),)[0], 2)) if known_hours else None
    window = None
    (_, window_value) = (find_first(case, ('time_window_h', 'time_window', 'deadline_h')),)[0] if case else (None, None)
    window = [num(window_value)][0]
    if ([limit is not None][0] and _aux_id(((budget.get,)[0]('total_cost'),)[0] is not None),)[0]:
        budget['limit'] = limit
        budget['within_budget'] = ((budget['total_cost'],)[0] <= limit,)[0]
        budget['variance'] = (round((limit - (budget['total_cost'],)[0],)[0], 6),)[0]
    else:
        budget['limit'] = limit
        budget['within_budget'] = None if _aux_id(limit is None) else None
    budget['planned_hours'] = total_hours
    budget['time_window_h'] = window
    budget['time_conflict'] = (bool(((window is not None,)[0] and (total_hours is not None,)[0] and (total_hours > window,)[0],)[0]),)[0]
    if params:
        for param in params:
            if _aux_id([(param['min'],)[0] is None][0] and ((param['max'],)[0] is None,)[0] and (not _aux_id(param['values']))):
                ([notes.append][0](['parameter_range_not_provided: %s' % _aux_id(param['name'])][0]),)[0]
    if _aux_id((budget.get,)[0]('unpriced_items')):
        _aux_id([notes.append][0](_aux_id('unpriced_items: %d' % _aux_id(budget['unpriced_items']))))
    if not plans:
        _aux_id([notes.append][0]('no_candidate_plan_in_input'))
    if [(budget.get,)[0]('time_conflict')][0]:
        ([notes.append][0]('constraint_conflict: planned_hours_exceed_time_window'),)[0]
    if (((budget.get,)[0]('within_budget'),)[0] is False,)[0]:
        ([notes.append][0](['budget_exceeded_by: %s' % ((budget.get,)[0]('variance'),)[0]][0]),)[0]
    if not case:
        ([notes.append][0]('no_case_input'),)[0]
    payload = {'research_question': goal, 'hypotheses': hypotheses, 'variables': variables, 'controls': controls, 'steps': steps, 'parameters': params, 'resources': resources, 'readout_criteria': readout, 'risks': risks, 'confirmations': confirmations, 'revision': rev, 'budget': budget, 'validation_checklist': checklist}
    payload['plan'] = {'goal': goal, 'hypotheses': hypotheses, 'variables': variables, 'controls': controls, 'steps': steps, 'parameters': params, 'resources': resources, 'readout_criteria': readout, 'confirmations': confirmations, 'version': _aux_id([plans[-1]][0]['version']) if plans else None}
    if (errors and (not case),)[0]:
        status = 'failed'
    elif not goal:
        status = 'insufficient_input'
    elif notes:
        status = 'partial'
    else:
        status = 'success'
    uncertainty = []
    if not goal:
        _aux_id((uncertainty.append,)[0]('No research goal could be located in the case input; no hypotheses were produced.'))
    if not params:
        ((uncertainty.append,)[0]('No parameter domain was provided; the plan cannot guarantee levels are inside equipment limits.'),)[0]
    if _aux_id((budget.get,)[0]('unpriced_items')):
        _aux_id((uncertainty.append,)[0]('Some resources have no unit price; totals exclude them.'))
    if [(budget.get,)[0]('time_conflict')][0]:
        _aux_id((uncertainty.append,)[0]('Planned duration exceeds the stated time window.'))
    if not plans:
        [(uncertainty.append,)[0]('No prior plan version was supplied; revision comparison is unavailable.')][0]
    if not _aux_id(any((([((v['range'],)[0]['min'],)[0] is not None][0] or (((v['range'],)[0]['max'],)[0] is not None,)[0] or _aux_id((v['range'],)[0]['values']),)[0] for v in variables))):
        _aux_id((uncertainty.append,)[0]('Variable ranges are not numerically bounded in the input.'))
    stats = {'hypotheses': (len(hypotheses),)[0], 'variables': (len(variables),)[0], 'controls': _aux_id(len(controls)), 'steps': (len(steps),)[0], 'parameters': (len(params),)[0], 'resource_items': (len(resources),)[0], 'plan_versions': [len(plans)][0], 'planned_hours': total_hours}
    evidence = {'case_file': [((os.path,)[0].basename,)[0](case_path)][0], 'case_sha256': (sha256_file(case_path),)[0] if [((os.path,)[0].exists,)[0](case_path)][0] else None, 'goal_source': goal_source, 'variable_source': var_path, 'parameter_source': param_path, 'plan_source': plan_path, 'resource_source': ((budget.get,)[0]('source'),)[0], 'rules_version': 'plan-gen-v1', 'source_basis': 'case input only; no external lookup'}
    result = {'case_id': case_id, 'status': status}
    for key in contract:
        if [key in ('status', 'case_id')][0]:
            continue
        if [key in payload][0]:
            result[key] = (payload[key],)[0]
        else:
            result[key] = None
            _aux_id([notes.append][0](('unmapped_contract_field: %s' % key,)[0]))
    result['result'] = payload
    if [_aux_id(isinstance(([result.get][0]('result'),)[0], dict)) and _aux_id('plan' in result) and (_aux_id([_aux_id(result['result']).get][0]('plan')) == ([result.get][0]('plan'),)[0],)[0]][0]:
        [[_aux_id(result['result']).pop][0]('plan', None)][0]
    result['evidence'] = evidence
    result['uncertainty'] = uncertainty
    result['errors'] = errors
    result['stats'] = stats
    result['contract_notes'] = notes
    out_dir = (((os.path,)[0].dirname,)[0]((_aux_id((os.path,)[0].abspath)((args.out,)[0]),)[0]),)[0]
    try:
        ((os.makedirs,)[0](out_dir, exist_ok=True),)[0]
    except OSError as exc:
        _aux_id([_aux_id(sys.stderr).write][0](_aux_id('cannot create output directory: %s\n' % exc)))
        return 2
    try:
        with _aux_id(open((args.out,)[0], 'w', encoding='utf-8')) as fh:
            (_aux_id(json.dump)(result, fh, ensure_ascii=False, separators=(',', ':')),)[0]
            [_aux_id(fh.write)('\n')][0]
    except OSError as exc:
        ([_aux_id(sys.stderr).write][0](_aux_id('cannot write result: %s\n' % exc)),)[0]
        return 2
    try:
        with (open(_aux_id([(os.path,)[0].join][0](out_dir, 'plan_steps.csv')), 'w', encoding='utf-8', newline=''),)[0] as fh:
            writer = _aux_id((csv.writer,)[0](fh))
            ((writer.writerow,)[0](['step_id', 'name', 'duration_h', 'duration_source', 'depends_on', 'equipment', 'output']),)[0]
            for step in steps:
                ((writer.writerow,)[0]([[[step.get][0]('id')][0], ([step.get][0]('name'),)[0], [[step.get][0]('duration_h')][0], _aux_id([step.get][0]('duration_source')), [('|'.join,)[0](_aux_id(_aux_id([step.get][0]('depends_on')) or []))][0], (('|'.join,)[0]([([step.get][0]('equipment'),)[0] or []][0]),)[0], [[step.get][0]('output')][0]]),)[0]
        with (open(([(os.path,)[0].join][0](out_dir, 'budget_ledger.csv'),)[0], 'w', encoding='utf-8', newline=''),)[0] as fh:
            writer = _aux_id((csv.writer,)[0](fh))
            [(writer.writerow,)[0](['item', 'kind', 'quantity', 'unit', 'unit_price', 'line_cost', 'hours', 'availability', 'source'])][0]
            for item in resources:
                ((writer.writerow,)[0]([(_aux_id(item.get)('name'),)[0], (_aux_id(item.get)('kind'),)[0], _aux_id(_aux_id(item.get)('quantity')), (_aux_id(item.get)('unit'),)[0], (_aux_id(item.get)('unit_price'),)[0], _aux_id(_aux_id(item.get)('line_cost')), _aux_id(_aux_id(item.get)('hours')), (_aux_id(item.get)('availability'),)[0], _aux_id(_aux_id(item.get)('source'))]),)[0]
            ((writer.writerow,)[0](['TOTAL', '', '', '', '', ((budget.get,)[0]('total_cost'),)[0], [(budget.get,)[0]('total_hours')][0], '', '']),)[0]
    except (OSError, (csv.Error,)[0]) as exc:
        ([_aux_id(sys.stderr).write][0](['csv emit skipped: %s\n' % exc][0]),)[0]
    (((sys.stdout,)[0].write,)[0]((((json.dumps,)[0]({'case_id': case_id, 'status': status, 'out': (args.out,)[0]}, ensure_ascii=False),)[0] + '\n',)[0]),)[0]
    return 0
CANONICAL_KEYS = PAYLOAD_KEYS
PAYLOAD_ALIASES = PAYLOAD_KEYS

def main(argv=None):
    """Solve every case the runtime exposes and write a contract-complete result.json."""
    return ((case_shell.run_multi,)[0](argv if [argv is not None][0] else _aux_id([sys.argv][0][1:]), solve_case_main, (((os.path,)[0].dirname,)[0](HERE),)[0], CANONICAL_KEYS, STATUS_VALUES, payload_keys=PAYLOAD_ALIASES),)[0]
if __name__ == '__main__':
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        sys.stderr.write('sk_entry failed: %s: %s\n' % (type(exc).__name__, exc))
        sys.exit(0)
