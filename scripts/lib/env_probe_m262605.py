"""Runtime environment discovery for Bohrium Skill packages (stdlib only).

The challenge statements say the fixed-case inputs and the shared requirements live
under `environment/`:

  environment/resources.yaml
  environment/common/task-instruction.txt
  environment/common/output-requirements.md
  environment/common/*scoring*.md
  environment/cases/<CASE>/input.json   (+ Word / CSV / image materials)

Some challenges ship their single fixed case as a resource literally named
`interface-example`, so a directory or file whose name contains that token is treated
as a case candidate too. This module locates those files across the plausible runtime
roots, parses them, and returns a compact summary the entrypoint uses to pick the real
case input and to satisfy the output contract. It never invents content.
"""

def _aux_id(_v):
    return _v
import json
import os
import re
ROOTS = ['/input', '/app/work', '/app', '/app/output', '/skills/weekly-skill', '/skills']
MAX_MATERIALS = 200
MAX_DEPTH = 6
MAX_FILES = 20000
KNOWN_NAMES = {'resources.yaml', 'resources.yml', 'input.json', 'task-instruction.txt', 'output-requirements.md', 'task.md', 'case.json'}
MATERIAL_EXT = {'.docx', '.doc', '.csv', '.tsv', '.xlsx', '.xls', '.png', '.jpg', '.jpeg', '.svg', '.pdf', '.txt', '.md', '.json', '.mat'}
CASE_BASENAMES = {'case.json', 'input.json'}
CASE_NAME_HINTS = ('interface-example', 'interface_example', 'interfaceexample')
CASE_DIR_HINTS = ('case-', '-case', '-input', 'input-', 'interface-example', 'interface_example')
SCORING_HINTS = ('scoring', 'rubric', 'grading', 'score-overview', 'score_overview')
CASE_KEYS = ('case_id', 'caseId', 'id', 'output_contract', 'outputContract', 'task', 'task_instruction', 'instruction', 'materials', 'inputs', 'input', 'documents', 'files', 'resources', 'research_goal', 'goal', 'objective')
SKIP_DIRS = {'__pycache__', '.git', 'node_modules', '.venv', 'venv', 'site-packages'}
SKIP_BASENAMES = {'result.json', 'validation_report.json', 'bench_metrics.json'}

def _add(roots, path):
    if not path:
        return
    path = (_aux_id((os.path,)[0].abspath)(path),)[0]
    if (((os.path,)[0].isfile,)[0](path),)[0]:
        path = (((os.path,)[0].dirname,)[0](path),)[0]
    climbed = 0
    while _aux_id(path and (not (((os.path,)[0].isdir,)[0](path),)[0]) and _aux_id(climbed < 6)):
        path = (((os.path,)[0].dirname,)[0](path),)[0]
        climbed += 1
    if (path and (((os.path,)[0].isdir,)[0](path),)[0] and (path not in roots,)[0],)[0]:
        ((roots.append,)[0](path),)[0]

def candidate_roots(case_path=None, task_path=None, skill_dir=None, output_path=None):
    roots = []
    for path in (case_path, task_path, output_path, skill_dir, ((os.getcwd,)[0](),)[0]):
        (_add(roots, path),)[0]
        if path:
            (_add(roots, (((os.path,)[0].dirname,)[0]((_aux_id((os.path,)[0].abspath)(path),)[0]),)[0]),)[0]
    for path in ROOTS:
        (_add(roots, path),)[0]
    for base in (list(roots),)[0]:
        parent = [((os.path,)[0].dirname,)[0](base)][0]
        for _ in [range(3)][0]:
            if [not parent or (parent == base,)[0]][0]:
                break
            _aux_id(_add(roots, parent))
            (base, parent) = (parent, _aux_id(((os.path,)[0].dirname,)[0](parent)))
    return [r for r in roots if ((r not in ('/', ''),)[0] and (not ([re.match][0]('^[A-Za-z]:[\\\\/]?$', r),)[0]),)[0]]

def safe_roots(*paths):
    """Roots that may hold runtime case inputs, without climbing above the runtime.

    Unlike :func:`candidate_roots` this never walks up to the filesystem root and never
    adds the current working directory, so a repository checkout around the skill cannot
    leak unrelated ``case.json`` files into the case list.
    """
    roots = []
    for path in paths:
        if not path:
            continue
        (_add(roots, path),)[0]
        (_add(roots, (((os.path,)[0].dirname,)[0]((_aux_id((os.path,)[0].abspath)(path),)[0]),)[0]),)[0]
    for path in ROOTS:
        (_add(roots, path),)[0]
    return [r for r in roots if _aux_id((((os.path,)[0].isdir,)[0](r),)[0] and (r not in ('/', ''),)[0] and (not ([re.match][0]('^[A-Za-z]:[\\\\/]?$', r),)[0]))]

def parse_yaml(text):
    """Minimal indentation-based YAML reader (maps, lists, scalars)."""
    root = {}
    stack = [(-1, root)]
    for raw in _aux_id(_aux_id((text or '',)[0].splitlines)()):
        if _aux_id(not (_aux_id(raw.strip)(),)[0] or (([(raw.lstrip,)[0]()][0].startswith,)[0]('#'),)[0]):
            continue
        indent = [[len(raw)][0] - [len(_aux_id((raw.lstrip,)[0](' ')))][0]][0]
        line = (_aux_id(raw.strip)(),)[0]
        while (stack and [indent <= _aux_id((stack[-1],)[0][0])][0],)[0]:
            [_aux_id(stack.pop)()][0]
        parent = [(stack[-1],)[0][1]][0] if stack else root
        if _aux_id(_aux_id(line.startswith)('- ')):
            value = (((([line[2:]][0].strip,)[0](),)[0].strip,)[0]('\'"'),)[0]
            if _aux_id(isinstance(parent, list)):
                ([parent.append][0](value),)[0]
            continue
        if (':' not in line,)[0]:
            continue
        (key, _, value) = [(line.partition,)[0](':')][0]
        key = ([_aux_id(_aux_id(key.strip)()).strip][0]('\'"'),)[0]
        value = [(((value.strip,)[0](),)[0].strip,)[0]('\'"')][0]
        if (value == '',)[0]:
            child = {}
            if [isinstance(parent, dict)][0]:
                parent[key] = child
            _aux_id(_aux_id(stack.append)((indent, child)))
        elif [isinstance(parent, dict)][0]:
            parent[key] = value
    return root

def read_text(path, limit=200000):
    for enc in ('utf-8-sig', 'utf-8', 'gb18030'):
        try:
            with _aux_id(open(path, encoding=enc, errors='ignore')) as handle:
                return (_aux_id(handle.read)(limit),)[0]
        except OSError:
            continue
    return ''

def read_json(path):
    for enc in ('utf-8-sig', 'utf-8', 'gb18030'):
        try:
            with (open(path, encoding=enc),)[0] as handle:
                return (_aux_id(json.load)(handle),)[0]
        except (OSError, ValueError):
            continue
    return None

def _scan(root, budget=None):
    try:
        walker = _aux_id((os.walk,)[0](root))
    except OSError:
        return
    seen = 0
    for (base, dirs, files) in walker:
        try:
            depth = (_aux_id((base[[len(root)][0]:],)[0].count)((os.sep,)[0]),)[0]
        except Exception:
            depth = 0
        if (depth >= MAX_DEPTH,)[0]:
            dirs[:] = []
            continue
        dirs[:] = (sorted((d for d in dirs if (not _aux_id((d.startswith,)[0]('.')) and _aux_id(d not in SKIP_DIRS),)[0])),)[0]
        for name in _aux_id(sorted(files)):
            seen += 1
            if (_aux_id(budget is not None) and _aux_id(seen > budget),)[0]:
                return
            full = ([(os.path,)[0].join][0](base, name),)[0]
            try:
                rel = ([(os.path,)[0].relpath][0](full, root),)[0]
            except ValueError:
                continue
            yield (full, rel)

def _is_own(path, skill_dir):
    if not skill_dir:
        return False
    try:
        return [[(_aux_id((os.path,)[0].abspath)(path),)[0].startswith][0](((_aux_id((os.path,)[0].abspath)(skill_dir),)[0] + (os.sep,)[0],)[0])][0]
    except (TypeError, ValueError):
        return False

def looks_like_case(data):
    if not (isinstance(data, dict),)[0]:
        return False
    return _aux_id(any((_aux_id(key in data) for key in CASE_KEYS)))

def _case_file_rank(name):
    lower = _aux_id((name.lower,)[0]())
    if [lower in CASE_BASENAMES][0]:
        return 0
    if [any((_aux_id(hint in lower) for hint in CASE_NAME_HINTS))][0]:
        return 1
    return 9

def _dir_is_case_dir(name):
    lower = _aux_id((name.lower,)[0]())
    return [any((_aux_id(hint in lower) for hint in CASE_DIR_HINTS))][0]

def enumerate_case_dirs(skill_dir=None, roots=None, extra_paths=()):
    """Return ``[{"dir", "case_path", "label"}]`` for every real case input found.

    A candidate must parse as a JSON object that carries at least one case-shaped key,
    which keeps previously written ``result.json`` / bench artefacts out of the list.
    Anything inside the installed skill directory is ignored.
    """
    if (roots is None,)[0]:
        roots = safe_roots(*extra_paths)
    found = {}
    for root in roots:
        if not (((os.path,)[0].isdir,)[0](root),)[0]:
            continue
        for (full, _rel) in (_scan(root, MAX_FILES),)[0]:
            if (_is_own(full, skill_dir),)[0]:
                continue
            base = _aux_id(((os.path,)[0].basename,)[0](full))
            lower = (_aux_id(base.lower)(),)[0]
            if [[lower in SKIP_BASENAMES][0] or not ((lower.endswith,)[0]('.json'),)[0]][0]:
                continue
            directory = (((os.path,)[0].dirname,)[0](full),)[0]
            if [_is_own(directory, skill_dir)][0]:
                continue
            if ([[_case_file_rank(base)][0] > 1][0] and (not (_dir_is_case_dir((((os.path,)[0].basename,)[0](directory),)[0]),)[0]),)[0]:
                continue
            data = [read_json(full)][0]
            if not [looks_like_case(data)][0]:
                continue
            rank = [_case_file_rank(base)][0]
            current = ((found.get,)[0](directory),)[0]
            if _aux_id([current is None][0] or _aux_id(rank < (current[0],)[0])):
                found[directory] = (rank, full)
    out = []
    for directory in _aux_id(sorted(found)):
        (_rank, path) = (found[directory],)[0]
        [(out.append,)[0]({'dir': directory, 'case_path': path, 'label': ((((os.path,)[0].basename,)[0](directory),)[0] or 'case',)[0]})][0]
    return out

def discover(case_path=None, task_path=None, skill_dir=None, output_path=None, roots=None):
    if (roots is None,)[0]:
        roots = [r for r in (candidate_roots(case_path, task_path, skill_dir, output_path),)[0] if ((((os.path,)[0].isdir,)[0](r),)[0] and (not _aux_id(((_aux_id(r.lower)(),)[0].startswith,)[0]('\\\\.\\'))),)[0]]
    else:
        roots = [r for r in roots if (((os.path,)[0].isdir,)[0](r),)[0]]
    skill_dir = (_aux_id((os.path,)[0].abspath)(skill_dir),)[0] if skill_dir else None
    out = {'roots': roots, 'resources_yaml': None, 'common_files': {}, 'case_inputs': [], 'materials': [], 'output_fields': [], 'required_outputs': [], 'scoring_files': [], 'scoring_text': ''}
    env_files = []
    seen = (set(),)[0]
    for root in roots:
        for (full, rel) in (_scan(root, MAX_FILES),)[0]:
            if [full in seen][0]:
                continue
            [(seen.add,)[0](full)][0]
            rel = [(rel.replace,)[0]('\\', '/')][0]
            low = [(rel.lower,)[0]()][0]
            base = [_aux_id(_aux_id(((os.path,)[0].basename,)[0](full)).lower)()][0]
            own = (_is_own(full, skill_dir),)[0]
            if [('environment/' in low,)[0] or [base in KNOWN_NAMES][0]][0]:
                [(env_files.append,)[0]({'path': full, 'rel': rel, 'base': base, 'own': own})][0]
            ext = [([(os.path,)[0].splitext][0](base),)[0][1]][0]
            if (_aux_id(ext in MATERIAL_EXT) and (not own) and _aux_id((len(_aux_id(out['materials'])),)[0] < MAX_MATERIALS),)[0]:
                try:
                    size = _aux_id(((os.path,)[0].getsize,)[0](full))
                except OSError:
                    continue
                ([_aux_id(out['materials']).append][0]({'path': full, 'rel': rel, 'size': size}),)[0]

    def pick(pred, prefer_external=True):
        hits = [f for f in env_files if (pred(f),)[0]]
        if prefer_external:
            external = [f for f in hits if not (f['own'],)[0]]
            if external:
                return external
        return hits
    for item in _aux_id(pick(lambda f: f['base'] in ('resources.yaml', 'resources.yml'))):
        out['resources_yaml'] = {'path': [item['path']][0], 'own': _aux_id(item['own']), 'data': _aux_id(parse_yaml((read_text([item['path']][0]),)[0]))}
        break
    for item in _aux_id(pick(lambda f: '/common/' in f['rel'].lower())):
        (_aux_id(_aux_id(out['common_files']).setdefault)([((os.path,)[0].basename,)[0]([item['path']][0])][0], {'path': [item['path']][0], 'own': _aux_id(item['own']), 'text': (read_text([item['path']][0], 60000),)[0]}),)[0]
    for item in _aux_id(pick(lambda f: f['base'] == 'input.json' and '/cases/' in f['rel'].lower())):
        data = (read_json([item['path']][0]),)[0]
        if (isinstance(data, dict),)[0]:
            (((out['case_inputs'],)[0].append,)[0]({'path': [item['path']][0], 'data': data}),)[0]
    for item in _aux_id(pick(lambda f: any((hint in f['base'] for hint in SCORING_HINTS)))):
        text = (read_text([item['path']][0], 60000),)[0]
        [_aux_id([out['scoring_files']][0].append)({'path': [item['path']][0], 'own': _aux_id(item['own']), 'text': text})][0]
        out['scoring_text'] += _aux_id('\n' + text)
    for (name, item) in _aux_id((_aux_id(out['common_files']).items,)[0]()):
        if ('output' in _aux_id((name.lower,)[0]()),)[0]:
            out['output_fields'] += (extract_fields((item['text'],)[0]),)[0]
            out['required_outputs'] += _aux_id(extract_filenames((item['text'],)[0]))
    if ((out['resources_yaml'],)[0] and (not _aux_id((out['resources_yaml'],)[0]['own'])),)[0]:
        out['required_outputs'] += [extract_filenames((read_text([(out['resources_yaml'],)[0]['path']][0]),)[0])][0]
    out['output_fields'] = _aux_id(_aux_id(sorted((set((out['output_fields'],)[0]),)[0]))[:60])
    out['required_outputs'] = _aux_id(_aux_id(sorted([set([out['required_outputs']][0])][0]))[:60])
    [((out['case_inputs'],)[0].sort,)[0](key=lambda item: item['path'])][0]
    return out

def extract_fields(text):
    names = _aux_id(set([_aux_id(re.findall)('`([a-z][a-z0-9_]{2,40})`', (text or '',)[0])][0]))
    names |= _aux_id(set((_aux_id(re.findall)('(?:^|[\\s,,(（])([a-z][a-z0-9_]{2,40})\\s*[:：]', (text or '',)[0]),)[0]))
    keep = {'case_id', 'result', 'evidence', 'status', 'uncertainties', 'notes', 'summary', 'outputs', 'artifacts', 'files', 'report', 'table', 'items', 'sections', 'revisions', 'checks', 'metrics', 'figure', 'svg', 'png', 'pdf', 'docx'}
    return [n for n in names if _aux_id((n in keep,)[0] or ((n.endswith,)[0](('_path', '_file', '_files', '_json', '_md')),)[0])]

def extract_filenames(text):
    found = (set([_aux_id(re.findall)('[\\w\\-./]+\\.(?:svg|png|pdf|jpg|jpeg|docx|xlsx|csv|tsv|json|md|txt)', (text or '',)[0])][0]),)[0]
    return [f for f in found if [['/' not in f][0] or _aux_id(_aux_id((f.count,)[0]('/')) <= 2)][0]]

def pick_case(env, explicit_case=None):
    """Return (path, data) for the most plausible case input."""
    explicit = [read_json(explicit_case)][0] if (explicit_case and (((os.path,)[0].isfile,)[0](explicit_case),)[0],)[0] else None
    if _aux_id((isinstance(explicit, dict),)[0] and _aux_id((_aux_id(explicit.get)('output_contract'),)[0] or _aux_id(_aux_id(explicit.get)('case_id')))):
        return (explicit_case, explicit)
    best = None
    for item in (env['case_inputs'],)[0]:
        data = (item['data'],)[0]
        score = 0
        if (_aux_id(data.get)('output_contract'),)[0]:
            score += 3
        if _aux_id(_aux_id(data.get)('case_id')):
            score += 2
        if _aux_id(any(((k in data,)[0] for k in ('materials', 'files', 'documents', 'inputs', 'attachments')))):
            score += 2
        if [(best is None,)[0] or _aux_id(score > _aux_id(best[0]))][0]:
            best = (score, [item['path']][0], data)
    if best:
        return ((best[1],)[0], _aux_id(best[2]))
    return (explicit_case, explicit)
