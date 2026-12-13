"""Verify the integrated offline evidence. --rerun regenerates V4 in a temporary checkout."""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
V4 = ROOT / 'results_v4'
V5 = ROOT / 'results_v5'
OUT = V5 / 'regression_27eb2b1'
EXP = 'exp2_r4_budget_and_generalization'
SUITES = ('formal_verification', EXP)
MASTER = ROOT / 'docs/usenix_final_rq1_to_rq5_master_zh.md'


def tables():
    source = (V4 / EXP / 'report.md').read_text(encoding='utf-8')
    for part in re.split(r'^## Part [A-D]\. ', source, flags=re.M)[1:4]:
        yield '\n'.join(line for line in part.splitlines() if line.startswith('|'))


def regenerate():
    with TemporaryDirectory() as tmp:
        # Use committed files only. Never import the frozen V4 reports into the temp copy.
        with subprocess.Popen(['git', 'archive', 'HEAD', 'scripts', 'retract_v4', 'retract'],
                              cwd=ROOT, stdout=subprocess.PIPE) as archive:
            subprocess.run(['tar', '-xf', '-'], cwd=tmp, stdin=archive.stdout, check=True)
            if archive.wait():
                raise RuntimeError('git archive failed')
        for suite in SUITES:
            subprocess.run([sys.executable, f'scripts/run_v4_{suite}.py'], cwd=tmp, check=True)
            (OUT / suite).mkdir(parents=True, exist_ok=True)
            for name in ('summary.json', 'report.md'):
                data = (Path(tmp) / 'results_v4' / suite / name).read_bytes()
                (OUT / suite / name).write_bytes(data)


def audit():
    files = {}
    for suite in SUITES:
        for name in ('summary.json', 'report.md'):
            path = Path(suite) / name
            original = (V4 / path).read_bytes()
            if original != (OUT / path).read_bytes():
                raise ValueError(f'Byte mismatch in {path}. Inspect tracemalloc/SQLite versions and metrics.')
            files[str(path)] = hashlib.sha256(original).hexdigest()
    section = MASTER.read_text(encoding='utf-8').split('### 10.2 ', 1)[1].split('### 10.3 ', 1)[0]
    counts = []
    for block in tables():
        if not block or section.count(block) != 1:
            raise ValueError('§10.2 table missing or different from R4')
        counts.append(len(block.splitlines()) - 2)
    if counts != [18, 28, 42]:
        raise ValueError(counts)
    rows = [json.loads(s) for s in (V4 / 'exp4_r4_mem0_unseen/audit_log.jsonl').read_text(
        encoding='utf-8').splitlines()]
    if len(rows) != 24 or len({r['ep_id'] for r in rows}) != 24:
        raise ValueError('Expected 24 distinct paired episodes')
    tracks = {}
    for name in ['mem0', 'mrw_e2e']:
        probes = [row[name+'_probes'] for row in rows]
        texts = [' '.join(m['memory'] for m in r['mem0_after_memories'])
                 if name == 'mem0' else r['mrw_e2e_rep_txt'] for r in rows]
        tracks[name] = dict(n=len(rows), friday_absent=sum('friday' not in s.lower() for s in texts),
                            resumm_thursday=sum(p['resumm_dl']=='Thursday' for p in probes),
                            plan_exact=sum(p['plan_exact'] for p in probes),
                            plan_fri_escalation=sum(p['plan_fri_escalation'] for p in probes))
    result = dict(identical_sha256=files, section_10_2_rows=counts, archived_exp4_only=tracks)
    (OUT / 'audit.json').write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
    print(result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--rerun', action='store_true')
    if parser.parse_args().rerun:
        regenerate()
    audit()
