"""Replay policies on labelled examples and compute distinguishability under record loss."""
import argparse
import re
from collections import Counter
from dataclasses import dataclass
from itertools import combinations
import json
from pathlib import Path
import sys

@dataclass
class Sample:
    label: str
    run: str
    counts: Counter
    bytes: Counter


def sample(label,run,exports):
    counts,costs=Counter(),Counter()
    for doc in exports:
        if not isinstance(doc,dict) or not isinstance(doc.get('resourceLogs'),list):
            raise ValueError('Expected OTLP JSON resourceLogs')
        for resource in doc['resourceLogs']:
            attributes=resource.get('resource',{}).get('attributes',[])
            names=[kv['value']['stringValue'] for kv in attributes if kv.get('key')=='service.name']
            if len(names)!=1 or not isinstance(names[0],str) or not names[0] or '/' in names[0]:
                raise ValueError('Provide one service.name per resource without a slash')
            for scope in resource.get('scopeLogs',[]):
                for rec in scope.get('logRecords',[]):
                    event=rec.get('eventName')
                    if not event or not isinstance(event,str):
                        raise ValueError('Expected named log events')
                    key=names[0]+'/'+event
                    counts[key]+=1
                    costs[key]+=len(json.dumps(rec,sort_keys=True,separators=(',',':'),
                                              ensure_ascii=False).encode('utf-8'))
    return Sample(label,run,counts,costs)


def read_cases(root):
    samples=[]
    for folder in sorted(p for p in Path(root).iterdir() if p.is_dir()):
        files=sorted(folder.glob('*.jsonl'))
        if not files:
            raise ValueError(f'No .jsonl files in {folder}')
        for f in files:
            docs=[json.loads(s) for s in f.read_text(encoding='utf8').splitlines() if s.strip()]
            if not docs:
                raise ValueError(f'Empty fixture {f}')
            samples.append(sample(folder.name,f.name,docs))
    if len({s.label for s in samples})<2:
        raise ValueError('Need two or more labelled folders')
    return samples


def distance(a,b,keys):
    """Smallest equal deletion allowance per run that lets both yield one common vector."""
    left=right=0
    for k in keys:
        v=a.counts[k]-b.counts[k]
        left+=max(v,0)
        right+=max(-v,0)
    return max(left,right)


def audit(samples,drop,loss=0):
    if loss<0:
        raise ValueError('Loss must be nonnegative')
    costs=sum((s.bytes for s in samples),Counter())
    allkeys=set(costs)
    if not allkeys:
        raise ValueError('No events in this corpus')
    if set(drop)-allkeys:
        raise ValueError('Policy contains unknown event names')
    keep=sorted(allkeys-set(drop))
    pairs=[(a,b) for a,b in combinations(samples,2) if a.label!=b.label]
    gaps,old=[],[]
    def desc(a,b):
        return [a.label+'/'+a.run,b.label+'/'+b.run]
    for a,b in pairs:
        if distance(a,b,allkeys)<=loss:
            old.append(desc(a,b))
        elif distance(a,b,keep)<=loss:
            gaps.append((a,b))
    useful=sorted(k for k in drop if any(a.counts[k]!=b.counts[k] for a,b in gaps))
    if len(useful)>18:
        raise ValueError('Exact search capped at 18 relevant removed event types')
    best=None
    for n in range(len(useful)+1):
        for patch in combinations(useful,n):
            rank=(sum(costs[k] for k in patch),n,patch)
            if best is not None and rank>=best:
                continue
            if all(distance(a,b,keep+list(patch))>loss for a,b in gaps):
                best=rank
    witnesses=[]
    for a,b in gaps:
        common={k:min(a.counts[k],b.counts[k]) for k in keep}
        witnesses.append({'pair':desc(a,b),'common_counts':common,
                          'removed_differences':{k:[a.counts[k],b.counts[k]] for k in useful
                                                if a.counts[k]!=b.counts[k]}})
    return {'case_files':len(samples),'cross_label_pairs':len(pairs),'loss_per_run':loss,
            'base_blind_pairs':old,'new_blind_pairs':witnesses,'retain':list(best[2]),
            'extra_record_bytes':best[0],'event_record_bytes':dict(sorted(costs.items())),
            'policy_after_repair':{'drop':sorted(set(drop)-set(best[2]))}}


def review(result):
    """Make a compact Markdown summary suitable for a GitHub Actions job."""
    def token(value):
        return "`"+re.sub(r"[^A-Za-z0-9_./-]", "_", value)+"`"
    gaps=result['new_blind_pairs']
    lines=['## TraceGap · '+('Review logging policy' if gaps else 'No new ambiguity'), '',
        f"Compared {result['cross_label_pairs']} pairs. The filter introduces ambiguity in {len(gaps)}. "
        f"The full logs already left {len(result['base_blind_pairs'])} unresolved. "
        f"Allowed record loss per run is {result['loss_per_run']}.", '']
    for witness in gaps[:5]:
        a,b=witness['pair']
        lines.extend([f"### {token(a)} vs {token(b)}", '',
            'A possible shared observation is '+(', '.join(f"{token(k)} × {v}" for k,v in witness['common_counts'].items()) or 'an empty event set')+'.', '',
            'The filter removes these differences.', ''])
        for k,(x,y) in witness['removed_differences'].items():
            lines.append(f'- {token(k)} appears {x} vs {y} times.')
        lines.append('')
    if len(gaps)>5:
        lines.extend([f"See the JSON output for {len(gaps)-5} more pairs.",''])
    if gaps:
        lines.extend(['### Suggested change','',
            'Retain '+', '.join(map(token,result['retain']))+
            f" to restore the baseline distinctions at a cost of {result['extra_record_bytes']} extra log record bytes across these runs.",''])
    lines.append('Scope is limited to event counts in the supplied runs. Byte totals exclude export envelopes.')
    return '\n'.join(lines)+'\n'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cases',type=Path)
    parser.add_argument('policy',type=Path)
    parser.add_argument('--loss',default=0,type=int)
    parser.add_argument('--summary',type=Path,help='Append a Markdown job summary to this path')
    args=parser.parse_args()
    try:
        raw=json.loads(args.policy.read_text(encoding='utf8'))
        if not isinstance(raw,dict) or set(raw)!={'drop'} or not isinstance(raw['drop'],list) or not all(isinstance(x,str) for x in raw['drop']):
            raise ValueError('Policy must contain a drop list of event names')
        result=audit(read_cases(args.cases),set(raw['drop']),args.loss)
        if args.summary:
            with args.summary.open('a',encoding='utf8') as f:
                f.write(review(result))
    except (OSError,ValueError,KeyError,TypeError,AttributeError) as err:
        print(str(err),file=sys.stderr)
        return 2
    print(json.dumps(result,indent=2))
    return int(bool(result['new_blind_pairs']))

if __name__=='__main__':
    sys.exit(main())
