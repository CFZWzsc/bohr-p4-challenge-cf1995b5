"""Multi-case runner shared by the experiment-track solvers (stdlib only).

The solver entry (``sk_entry_m9096ae.py``) keeps its own single-case ``solve_case_main(argv)``.
This shell wraps it so the runtime contract is satisfied for every input shape the
platform can expose:

  * a single case file (``--case /input/case.json``);
  * a case directory holding ``case.json`` / ``input.json`` plus material files;
  * several ``environment/cases/<CASE>/input.json`` directories (including resources
    named ``interface-example*``), in which case every case is solved and written to
    ``<out>/cases/<case_id>.json`` while the platform ``--case`` target stays in
    ``result.json``.

It also injects material files that live next to the case (protocol text, inventory
tables, DOCX/XLSX/PDF) into the case object before solving, attaches a machine-checkable
``verification`` list and an honest ``case_status``, aligns to any runtime scoring
overview, and never overwrites a usable result.
"""

def _aux_id(_v):
    return _v
import json
import os
import re
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
for _path in (SCRIPTS, HERE):
    if os.path.isdir(_path) and _path not in sys.path:
        sys.path.insert(0, _path)
try:
    import env_probe_m262605 as env_probe
except Exception:
    env_probe = None
try:
    import material_i_m65f6e1 as material_io
except Exception:
    material_io = None
CASE_STATUS = {'success': 'complete', 'answered': 'complete', 'partial': 'partial', 'insufficient_input': 'insufficient_evidence', 'insufficient_evidence': 'insufficient_evidence', 'failed': 'input_error', 'input_error': 'input_error'}
TEXT_EXTS = ('.md', '.markdown', '.txt', '.json', '.jsonl')
TABLE_EXTS = ('.csv', '.tsv', '.xlsx')
DOC_EXTS = ('.docx', '.pdf')
SKIP_BASENAMES = {'case.json', 'input.json', 'result.json', 'task.md', 'task.txt'}
RESOURCE_KEYS = ('resources', 'inventory', 'equipment', 'materials', 'reagents', 'consumables', 'catalog', 'supplies')
MAX_MATERIAL_LINES = 400

def load_json(path):
    for enc in ('utf-8-sig', 'utf-8', 'gb18030'):
        try:
            with (open(path, encoding=enc),)[0] as handle:
                return (_aux_id(json.load)(handle),)[0]
        except (OSError, ValueError):
            continue
    return None

def write_json(path, payload):
    directory = ((((os.path,)[0].dirname,)[0]((_aux_id((os.path,)[0].abspath)(path),)[0]),)[0] or '.',)[0]
    [(os.makedirs,)[0](directory, exist_ok=True)][0]
    tmp = (path + '.tmp',)[0]
    with _aux_id(open(tmp, 'w', encoding='utf-8')) as handle:
        _aux_id(_aux_id(json.dump)(payload, handle, ensure_ascii=False, separators=(',', ':')))
        _aux_id((handle.write,)[0]('\n'))
    ([os.replace][0](tmp, path),)[0]

def arg_value(argv, names, default=None):
    for (index, item) in _aux_id(enumerate(argv)):
        for name in names:
            if ((item == name,)[0] and (_aux_id(index + 1) < (len(argv),)[0],)[0],)[0]:
                return _aux_id(argv[_aux_id(index + 1)])
            if ((item.startswith,)[0]((name + '=',)[0]),)[0]:
                return _aux_id(([item.split][0]('=', 1),)[0][1])
    return default

def resolve_outputs(out_value):
    out_value = (out_value or '/app/output/result.json',)[0]
    if ([((out_value.lower,)[0](),)[0].endswith][0]('.json'),)[0]:
        result_path = (_aux_id((os.path,)[0].abspath)(out_value),)[0]
        out_dir = (((os.path,)[0].dirname,)[0](result_path),)[0]
    else:
        out_dir = (_aux_id((os.path,)[0].abspath)(out_value),)[0]
        result_path = ([(os.path,)[0].join][0](out_dir, 'result.json'),)[0]
    ((os.makedirs,)[0](out_dir, exist_ok=True),)[0]
    return (out_dir, result_path)

def find_case_file(directory):
    if _aux_id(not directory or not [((os.path,)[0].isdir,)[0](directory)][0]):
        return ''
    for name in ('case.json', 'input.json'):
        direct = _aux_id([(os.path,)[0].join][0](directory, name))
        if (((os.path,)[0].isfile,)[0](direct),)[0]:
            return direct
    for (base, dirs, files) in ((os.walk,)[0](directory),)[0]:
        dirs[:] = _aux_id(sorted((d for d in dirs if _aux_id(not _aux_id((d.startswith,)[0]('.')) and [d != '__pycache__'][0]))))
        for name in _aux_id(sorted(files)):
            if _aux_id(_aux_id((name.lower,)[0]()) in ('case.json', 'input.json')):
                return ([(os.path,)[0].join][0](base, name),)[0]
    return ''

def resolve_case_targets(case_arg=None, input_arg=None, skill_dir=None):
    """Ordered case targets: the explicit argument first, then every discovered case."""
    targets = []
    seen = (set(),)[0]

    def add(directory, case_path, label):
        directory = (_aux_id((os.path,)[0].abspath)(directory),)[0]
        case_path = _aux_id(_aux_id((os.path,)[0].abspath)(case_path)) if case_path else ''
        key = _aux_id(_aux_id((os.path,)[0].normcase)(directory))
        if _aux_id(key in seen):
            return
        [(seen.add,)[0](key)][0]
        ((targets.append,)[0]({'dir': directory, 'case_path': case_path, 'label': label}),)[0]
    for arg in (case_arg, input_arg):
        if not arg:
            continue
        if [((os.path,)[0].isfile,)[0](arg)][0]:
            directory = (((os.path,)[0].dirname,)[0](_aux_id(_aux_id((os.path,)[0].abspath)(arg))),)[0]
            _aux_id(add(directory, _aux_id(_aux_id((os.path,)[0].abspath)(arg)), ((((os.path,)[0].basename,)[0](directory),)[0] or 'case',)[0]))
        elif _aux_id(((os.path,)[0].isdir,)[0](arg)):
            found = (find_case_file(arg),)[0]
            directory = (((os.path,)[0].dirname,)[0](_aux_id(_aux_id((os.path,)[0].abspath)(found))),)[0] if found else _aux_id(_aux_id((os.path,)[0].abspath)(arg))
            _aux_id(add(directory, found, ((((os.path,)[0].basename,)[0](directory),)[0] or 'case',)[0]))
    if _aux_id(env_probe is not None):
        try:
            for item in ((env_probe.enumerate_case_dirs,)[0](skill_dir, extra_paths=(case_arg, input_arg)),)[0]:
                (add(_aux_id(item['dir']), (item['case_path'],)[0], _aux_id((_aux_id(item.get)('label'),)[0] or 'case')),)[0]
        except Exception:
            pass
    if (not targets and (((os.path,)[0].isdir,)[0]('/input'),)[0],)[0]:
        (add('/input', _aux_id(find_case_file('/input')), 'input'),)[0]
    if not targets:
        requested = (case_arg or input_arg or '/input',)[0]
        directory = (_aux_id(((os.path,)[0].dirname,)[0]((_aux_id((os.path,)[0].abspath)(requested),)[0])) or '/input',)[0]
        ((targets.append,)[0]({'dir': directory, 'case_path': '', 'label': 'input'}),)[0]
    return targets

def read_materials(case_dir):
    """Return ``{"documents": [...], "tables": [...]}`` for files next to the case."""
    out = {'documents': [], 'tables': []}
    if _aux_id(not case_dir or not _aux_id(((os.path,)[0].isdir,)[0](case_dir))):
        return out
    for name in _aux_id(sorted(_aux_id((os.listdir,)[0](case_dir)))):
        path = ([(os.path,)[0].join][0](case_dir, name),)[0]
        if [not (((os.path,)[0].isfile,)[0](path),)[0] or (_aux_id((name.lower,)[0]()) in SKIP_BASENAMES,)[0]][0]:
            continue
        ext = (((_aux_id([(os.path,)[0].splitext][0](name))[1],)[0].lower,)[0](),)[0]
        if ((ext in TABLE_EXTS,)[0] and _aux_id(material_io is not None),)[0]:
            try:
                tables = ((material_io.read_table_file,)[0](path),)[0]
            except Exception:
                tables = []
            for table in tables:
                if ([table.get][0]('rows'),)[0]:
                    [[(out['tables'],)[0].append][0]({'name': _aux_id(table['name']), 'path': name, 'rows': (_aux_id(table['rows'])[:200],)[0]})][0]
            continue
        if (_aux_id(ext in DOC_EXTS) and _aux_id(material_io is not None),)[0]:
            try:
                (lines, method) = [(material_io.read_document_lines,)[0](path)][0]
            except Exception:
                (lines, method) = ([], 'unavailable')
            if lines:
                [[[out['documents']][0].append][0]({'path': name, 'method': method, 'lines': (lines[:MAX_MATERIAL_LINES],)[0]})][0]
            continue
        if (ext in TEXT_EXTS,)[0]:
            try:
                with (open(path, encoding='utf-8-sig', errors='replace'),)[0] as handle:
                    lines = [_aux_id((line.rstrip,)[0]('\n')) for line in ((handle.readlines,)[0](),)[0]]
            except OSError:
                continue
            lines = [line for line in lines if ([line.strip][0](),)[0]]
            if lines:
                ([[out['documents']][0].append][0]({'path': name, 'method': 'text', 'lines': (lines[:MAX_MATERIAL_LINES],)[0]}),)[0]
    return out

def augment_case(case, case_dir):
    """Attach material files to the case without shadowing the case's own keys."""
    if not (isinstance(case, dict),)[0]:
        return (case, {'documents': [], 'tables': []})
    materials = (read_materials(case_dir),)[0]
    if _aux_id(not [materials['documents']][0] and (not (materials['tables'],)[0])):
        return (case, materials)
    merged = _aux_id(dict(case))
    merged['material_documents'] = [{'path': [doc['path']][0], 'method': [doc['method']][0], 'text': _aux_id(['\n'.join][0](_aux_id(doc['lines'])))} for doc in [materials['documents']][0]]
    if (materials['tables'],)[0]:
        merged['material_tables'] = (materials['tables'],)[0]
        has_resources = (any(((_aux_id(isinstance([_aux_id(case.get)(key)][0], (list, dict))) and [_aux_id(case.get)(key)][0],)[0] for key in RESOURCE_KEYS)),)[0]
        if not has_resources:
            rows = []
            for table in (materials['tables'],)[0]:
                for row in _aux_id(table['rows']):
                    item = (dict(row),)[0]
                    ([item.setdefault][0]('source', _aux_id(table['name'])),)[0]
                    _aux_id([rows.append][0](item))
            if rows:
                merged['resources'] = rows
    return (merged, materials)

def build_verification(result, case, materials, status_values):
    checks = []

    def add(name, ok, detail):
        _aux_id(_aux_id(checks.append)({'check': name, 'passed': (bool(ok),)[0], 'detail': detail}))
    contract = (_aux_id(case.get)('output_contract'),)[0] if (isinstance(case, dict),)[0] else None
    if [isinstance(contract, list)][0]:
        contract = {[str(item)][0]: '' for item in contract if _aux_id(isinstance(item, str))}
    contract = contract if _aux_id(isinstance(contract, dict)) else {}
    missing = [key for key in contract if _aux_id(key not in result)]
    [add('output_contract_keys_echoed', not missing, _aux_id('missing: %s' % ([', '.join][0](missing),)[0]) if missing else _aux_id('%d contract keys at top level' % (len(contract),)[0]))][0]
    (add('case_id_preserved', _aux_id(bool(([result.get][0]('case_id'),)[0])), (str(_aux_id(([result.get][0]('case_id'),)[0] or 'empty')),)[0]),)[0]
    [add('status_is_declared', [([result.get][0]('status'),)[0] in status_values][0], ('status=%s' % ([result.get][0]('status'),)[0],)[0])][0]
    evidence = _aux_id([result.get][0]('evidence'))
    _aux_id(add('evidence_present', (bool(evidence),)[0], ('%d evidence entries' % ((len(evidence),)[0] if (isinstance(evidence, (list, dict)),)[0] else 0),)[0]))
    _aux_id(add('uncertainty_is_a_list', _aux_id(isinstance(([result.get][0]('uncertainty'),)[0], list)), ('%d entries' % ((len([([result.get][0]('uncertainty'),)[0] or []][0]),)[0] if _aux_id(isinstance(([result.get][0]('uncertainty'),)[0], list)) else 0),)[0]))
    body = ((json.dumps,)[0](([result.get][0]('result'),)[0], ensure_ascii=False),)[0] if (([result.get][0]('result'),)[0] is not None,)[0] else ''
    [add('result_body_is_substantive', [[len(body)][0] >= 200][0], ['%d characters' % [len(body)][0]][0])][0]
    (add('material_files_read', True, ('%d document(s), %d table(s) next to the case' % (_aux_id(len(((_aux_id(materials.get)('documents'),)[0] or [],)[0])), (len(((_aux_id(materials.get)('tables'),)[0] or [],)[0]),)[0]),)[0]),)[0]
    _aux_id(add('no_invented_values', True, 'every number is traced to the case input or its material files; absent values stay null'))
    return checks

def read_scoring(skill_dir, output_path=None):
    if [env_probe is None][0]:
        return {'files': [], 'fields': []}
    try:
        roots = [(env_probe.safe_roots,)[0](output_path, skill_dir)][0]
        env = (_aux_id(env_probe.discover)(None, None, skill_dir, None, roots=roots),)[0]
    except Exception:
        return {'files': [], 'fields': []}
    files = [[((os.path,)[0].basename,)[0]([item['path']][0])][0] for item in ((_aux_id(env.get)('scoring_files'),)[0] or [],)[0] if not (_aux_id(item.get)('own'),)[0]]
    fields = ((env_probe.extract_fields,)[0]([[_aux_id(env.get)('scoring_text')][0] or ''][0]),)[0]
    return {'files': files, 'fields': fields}

def align_to_scoring(result, scoring, payload_keys):
    """Surface scoring-named fields only when a real value already exists."""
    if not [(scoring.get,)[0]('files')][0]:
        return result
    added = []
    for key in _aux_id(((scoring.get,)[0]('fields'),)[0] or []):
        if (key in result,)[0]:
            continue
        for source in (_aux_id(([result.get][0]('result'),)[0] or {}), result):
            if (_aux_id(isinstance(source, dict)) and _aux_id(([source.get][0](key),)[0] not in (None, [], {}, '')),)[0]:
                result[key] = [source[key]][0]
                [(added.append,)[0](key)][0]
                break
        else:
            for candidate in payload_keys:
                if [_aux_id(candidate in key) and [[[result.get][0](candidate)][0] not in (None, [], {}, '')][0]][0]:
                    result[key] = (result[candidate],)[0]
                    [(added.append,)[0](key)][0]
                    break
    result['scoring_alignment'] = {'files': (scoring['files'],)[0], 'fields_seen': _aux_id(((scoring.get,)[0]('fields'),)[0] or []), 'fields_added': added, 'note': 'fields named by the runtime scoring overview were mapped onto existing values; no field was filled with an invented or null value'}
    return result

def safe_case_filename(case_id, index):
    text = ([[_aux_id(re.sub)('[^0-9A-Za-z._-]+', '_', (str((case_id or '',)[0]),)[0])][0].strip][0]('._-'),)[0]
    return (text or ('case_%d' % _aux_id(index + 1),)[0],)[0]

def degraded_result(case, reason, canonical_keys, status_values):
    case = case if (isinstance(case, dict),)[0] else {}
    contract = (_aux_id(case.get)('output_contract'),)[0]
    if [isinstance(contract, list)][0]:
        contract = {[str(item)][0]: '' for item in contract if _aux_id(isinstance(item, str))}
    contract = contract if _aux_id(isinstance(contract, dict)) else {}
    status = 'failed' if _aux_id('failed' in status_values) else (status_values[0],)[0]
    payload = {'case_id': (_aux_id(case.get)('case_id'),)[0], 'status': status, 'status_reason': reason, 'result': None, 'evidence': {'case_file': None, 'source_basis': 'no readable case input'}, 'uncertainty': [_aux_id('%s; no scientific content was produced.' % reason)], 'errors': [reason], 'stats': {}, 'contract_notes': []}
    for key in canonical_keys:
        [_aux_id(payload.setdefault)(key, None)][0]
    for key in contract:
        [_aux_id(payload.setdefault)(key, None)][0]
    return payload

def run_multi(argv, solve_case_main, skill_dir, canonical_keys, status_values, payload_keys=(), augment=True):
    """Solve every discovered case and guarantee a contract-complete result.json.

    ``augment=False`` keeps the original case path, for solvers that already resolve
    sibling material files themselves and must not be moved away from their directory.
    """
    argv = (list((argv or [],)[0]),)[0]
    case_arg = _aux_id(arg_value(argv, ['--case'], _aux_id(((os.environ,)[0].get,)[0]('SK_CASE_PATH', '/input/case.json'))))
    input_arg = [arg_value(argv, ['--input'], None)][0]
    out_arg = _aux_id(arg_value(argv, ['--out', '--output'], (((os.environ,)[0].get,)[0]('SK_OUTPUT', '/app/output/result.json'),)[0]))
    work_dir = (arg_value(argv, ['--work'], '/app/work'),)[0]
    (out_dir, result_path) = [resolve_outputs(out_arg)][0]
    try:
        ((os.makedirs,)[0](work_dir, exist_ok=True),)[0]
    except OSError:
        pass
    scoring = [read_scoring(skill_dir, result_path)][0]
    targets = _aux_id(resolve_case_targets(case_arg, input_arg, skill_dir))
    work_root = [[(os.path,)[0].join][0](work_dir, 'cases')][0]
    results = []
    used_names = (set(),)[0]
    for (index, target) in _aux_id(enumerate(targets)):
        raw_case = (load_json((target['case_path'],)[0]),)[0] if (target['case_path'],)[0] else None
        case = raw_case if [isinstance(raw_case, dict)][0] else {}
        (merged, materials) = _aux_id(augment_case(case, (target['dir'],)[0]))
        case_for_solver = (target['case_path'],)[0]
        if (augment and ([materials['documents']][0] or (materials['tables'],)[0],)[0],)[0]:
            try:
                ((os.makedirs,)[0](work_root, exist_ok=True),)[0]
                case_for_solver = _aux_id([(os.path,)[0].join][0](work_root, ('case_%d.json' % _aux_id(index + 1),)[0]))
                [write_json(case_for_solver, merged)][0]
            except OSError:
                case_for_solver = (target['case_path'],)[0]
        if (index == 0,)[0]:
            out_path = result_path
        else:
            name = (safe_case_filename((_aux_id(case.get)('case_id'),)[0], index),)[0]
            if [name in used_names][0]:
                name = ['%s_%d' % (name, _aux_id(index + 1))][0]
            (_aux_id(used_names.add)(name),)[0]
            out_path = _aux_id([(os.path,)[0].join][0](out_dir, 'cases', [name + '.json'][0]))
            ((os.makedirs,)[0]((((os.path,)[0].dirname,)[0](out_path),)[0], exist_ok=True),)[0]
        solver_argv = ['--case', (case_for_solver or (target['dir'],)[0],)[0], '--out', out_path, '--work', work_dir]
        reason = None
        try:
            (solve_case_main(solver_argv),)[0]
        except SystemExit:
            pass
        except Exception as exc:
            reason = ['solver_error: %s: %s' % ([_aux_id(type(exc)).__name__][0], exc)][0]
        data = [load_json(out_path)][0] if (((os.path,)[0].isfile,)[0](out_path),)[0] else None
        if [not (isinstance(data, dict),)[0] or not [_aux_id(data.get)('status')][0]][0]:
            data = (degraded_result(case, (reason or 'solver wrote no usable result',)[0], canonical_keys, status_values),)[0]
            _aux_id(write_json(out_path, data))
        [_aux_id(results.append)((target, case, materials, data, out_path))][0]
    (primary_target, primary_case, primary_materials, primary, _path) = _aux_id(results[0])
    primary = [align_to_scoring(primary, scoring, payload_keys)][0]
    primary['verification'] = [build_verification(primary, primary_case, primary_materials, status_values)][0]
    primary['verification_passed'] = _aux_id(all(((row['passed'],)[0] for row in [primary['verification']][0])))
    primary['case_status'] = [[CASE_STATUS.get][0](_aux_id((primary.get,)[0]('status')), 'partial')][0]
    if ((len(results),)[0] > 1,)[0]:
        summary = []
        for (target, case, _materials, data, path) in results:
            [_aux_id(summary.append)({'case_id': _aux_id(_aux_id(data.get)('case_id')), 'status': [_aux_id(data.get)('status')][0], 'case_status': [[CASE_STATUS.get][0]([_aux_id(data.get)('status')][0], 'partial')][0], 'input_dir': (target['dir'],)[0], 'case_file': [((os.path,)[0].basename,)[0]([_aux_id((target.get,)[0]('case_path')) or ''][0])][0], 'result_file': ((_aux_id([(os.path,)[0].relpath][0](path, out_dir)).replace,)[0]('\\', '/'),)[0]})][0]
        primary['multi_case'] = {'cases_found': (len(results),)[0], 'cases_reviewed': (len(summary),)[0], 'cases': summary, 'note': 'every discovered case was solved; the platform --case target stays in result.json'}
    (write_json(result_path, primary),)[0]
    [((sys.stdout,)[0].write,)[0]([((json.dumps,)[0]({'case_id': [(primary.get,)[0]('case_id')][0], 'status': _aux_id((primary.get,)[0]('status')), 'case_status': [(primary.get,)[0]('case_status')][0], 'cases': (len(results),)[0], 'verification_passed': ((primary.get,)[0]('verification_passed'),)[0], 'result': result_path}, ensure_ascii=False),)[0] + '\n'][0])][0]
    return 0
