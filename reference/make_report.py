"""Build an interactive local report from the bundled teaching scenarios."""
from pathlib import Path
from tracegap import read_cases, audit
from ticket_demo import CASES
import json

def build():
    samples = read_cases('cases')
    if len(samples)!=len(CASES) or {s.label for s in samples}!=set(CASES):
        raise ValueError('This report expects one run per ticket demo scenario. Use the CLI for other datasets.')
    proposal = json.loads(Path('proposed.json').read_text())['drop']
    report = audit(samples,set(proposal))
    data = dict(labels=CASES, cost=report['event_record_bytes'], drop=proposal,
                runs={s.label:dict(s.counts) for s in samples})
    template = Path('report-template.html').read_text(encoding='utf-8')
    Path('TraceGap.html').write_text(template.replace('REPORT_DATA_HERE',
       json.dumps(data,ensure_ascii=True).replace('<',r'\u003c')),encoding='utf-8')

if __name__=='__main__':
    build()
