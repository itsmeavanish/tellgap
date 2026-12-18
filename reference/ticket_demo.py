"""A local event-pass pipeline. All tables are in memory and no mail leaves the process."""
import sqlite3
from collections import defaultdict
import json
from pathlib import Path

CASES = {
    'healthy': 'Delivered once',
    'outbox_missing': 'Outbox write skipped',
    'publish_paused': 'Relay paused after reading',
    'queue_stalled': 'No worker claimed the task',
    'render_failed': 'Worker failed before sending',
    'provider_busy': 'Provider returned 429',
    'provider_down': 'Provider returned 503',
    'outbox_duplicate': 'Two outbox entries',
    'publish_retried': 'Relay published twice',
    'queue_redelivery': 'Queue redelivered the job',
    'send_retried': 'Client retried after a lost reply',
    'inbox_duplicate': 'Provider delivered twice',
}

def exercise(case):
    if case not in CASES:
        raise ValueError(case)
    db = sqlite3.connect(':memory:', isolation_level=None)
    log = defaultdict(list)
    def emit(service, event):
        log[service].append({'eventName': event, 'severityNumber': 9})
    def put(table, parent):
        return db.execute(f'INSERT INTO {table}(parent) VALUES (?)', (parent,)).lastrowid
    for name in ('outbox','queue','leases','requests','inbox'):
        db.execute(f'CREATE TABLE {name} (id INTEGER PRIMARY KEY, parent INTEGER)')

    def provider(request):
        emit('provider','received')
        if case=='provider_busy':
            return 429
        if case=='provider_down':
            return 503
        for _ in range(2 if case=='inbox_duplicate' else 1):
            put('inbox',request)
            emit('provider','committed')
        return 200

    def send(job):
        request=put('requests',job)
        emit('mail','attempt')
        result=provider(request)
        # The simulated reply disappears AFTER the row has been committed.
        if case=='send_retried' and request==1:
            raise TimeoutError('reply dropped')
        return result

    def handle(job):
        lease=put('leases',job)
        emit('queue','lease')
        emit('worker','started')
        if case=='render_failed':
            return
        try:
            send(lease)
        except TimeoutError:
            send(lease)

    emit('api','accepted')
    if case!='outbox_missing':
        for _ in range(2 if case=='outbox_duplicate' else 1):
            put('outbox',1)
            emit('db','outbox')
    for row, in db.execute('SELECT id FROM outbox'):
        emit('relay','loaded')
        if case=='publish_paused':
            continue
        for _ in range(2 if case=='publish_retried' else 1):
            put('queue',row)
            emit('relay','published')
    for job, in db.execute('SELECT id FROM queue'):
        emit('queue','available')
        if case=='queue_stalled':
            continue
        handle(job)
        if case=='queue_redelivery':
            handle(job)
    rows=list(db.execute('SELECT id FROM inbox'))
    for _ in rows:
        emit('inbox','delivered')
    db.close()
    # Scenario names, IDs and ground truth never enter the telemetry.
    export={'resourceLogs':[
        {'resource':{'attributes':[{'key':'service.name','value':{'stringValue':service}}]},
         'scopeLogs':[{'scope':{'name':'ticket-lab'},'logRecords':events}]}
        for service,events in log.items()]}
    return export,len(rows)


def generate(target):
    for case in CASES:
        data,_=exercise(case)
        folder=Path(target)/case
        folder.mkdir(exist_ok=True,parents=True)
        (folder/'run.jsonl').write_text(json.dumps(data,separators=(',',':'))+'\n',encoding='utf-8')

if __name__=='__main__':
    generate('cases')
