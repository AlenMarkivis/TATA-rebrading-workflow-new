"""Each delivery gate must block on a deliberately broken input (FINAL-PLAN P1). Uses a finished in-place job.
  python -P -E tests/test_gates.py jobs/<slug> <out.pdf>"""
import json, os, shutil, subprocess, sys, tempfile
import pymupdf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
job, pdf = sys.argv[1], sys.argv[2]


def gate(case, mutate):
    with tempfile.TemporaryDirectory() as t:
        j = os.path.join(t, 'job'); shutil.copytree(job, j, ignore=shutil.ignore_patterns('pages', 'sheet-*.png', '0[3-5]*'))
        out = os.path.join(j, 'out.pdf'); shutil.copy(pdf, out)
        qa = os.path.join(j, '02-inplace', 'qa')
        mutate(j, out, qa)
        r = subprocess.run([sys.executable, '-P', '-E', os.path.join(ROOT, 'tools/gates.py'), j, out, qa], capture_output=True, text=True)
        res = json.load(open(os.path.join(qa, 'gates.json'))) if os.path.exists(os.path.join(qa, 'gates.json')) else {}
        return r.returncode, res


def edit_pdf(out, fn):
    d = pymupdf.open(out); fn(d); d.save(out + '.tmp'); d.close(); os.replace(out + '.tmp', out)


def clean_qa(qa):  # a passing qa.json / portal.json so each case tests one gate only
    json.dump({'checks': [{'name': 'content', 'status': 'pass', 'detail': 'ok'}]}, open(os.path.join(qa, 'qa.json'), 'w'))
    json.dump({'verdict': 'PASS', 'counts': {'BLOCKER': 0, 'MAJOR': 0}, 'blocking': []}, open(os.path.join(qa, 'portal.json'), 'w'))


def add_question(j):
    with open(os.path.join(j, 'approved-change-map.md'), 'a', encoding='utf-8') as f:
        f.write('\n| Q-99 | F-099 | Rename it? | OPEN (default: leave original unchanged) |\n')


def add_sdwan(d): d[0].insert_text((50, 50), 'Our SDWAN service', fontsize=9)


def drop_links(d):
    for l in d[0].get_links(): d[0].delete_link(l)


cases = {
    'baseline passes': (lambda j, o, q: clean_qa(q), 0),
    'qa.json missing': (lambda j, o, q: (clean_qa(q), os.remove(os.path.join(q, 'qa.json'))), 1),
    'failed check': (lambda j, o, q: (clean_qa(q), json.dump({'checks': [{'name': 'content', 'status': 'fail', 'detail': 'x'}]}, open(os.path.join(q, 'qa.json'), 'w'))), 1),
    'portal MAJOR': (lambda j, o, q: (clean_qa(q), json.dump({'verdict': 'FAIL', 'counts': {'BLOCKER': 0, 'MAJOR': 1}, 'blocking': []}, open(os.path.join(q, 'portal.json'), 'w'))), 1),
    'portal not run': (lambda j, o, q: (clean_qa(q), os.remove(os.path.join(q, 'portal.json'))), 1),
    'page missing': (lambda j, o, q: (clean_qa(q), edit_pdf(o, lambda d: d.delete_page(-1))), 1),
    'open flagged question': (lambda j, o, q: (clean_qa(q), add_question(j)), 1),
    'SDWAN left': (lambda j, o, q: (clean_qa(q), edit_pdf(o, add_sdwan)), 1),
}
if any(pymupdf.open(pdf)[0].get_links()): cases['link dropped'] = (lambda j, o, q: (clean_qa(q), edit_pdf(o, drop_links)), 1)
bad = 0
for name, (mut, want) in cases.items():
    code, res = gate(name, mut)
    ok = code == want and (want == 0) == (res.get('internal', {}).get('status') == 'pass' and res.get('portal', {}).get('status') == 'pass')
    bad += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}: exit {code} (want {want})")
sys.exit(1 if bad else 0)
