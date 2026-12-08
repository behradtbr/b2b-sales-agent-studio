import json, sqlite3, time, os
from contextlib import contextmanager
from pathlib import Path
from .models import Configuration

class Store:
    def __init__(self,path):
        self.path=str(path)
        Path(self.path).parent.mkdir(parents=True,exist_ok=True)
        with self.db() as db:
            db.executescript('''
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS config (id INTEGER PRIMARY KEY, body TEXT NOT NULL, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, body TEXT NOT NULL, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS outbox (id TEXT PRIMARY KEY REFERENCES events(id), payload TEXT NOT NULL,
              state TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0, due REAL NOT NULL,
              lease REAL NOT NULL DEFAULT 0, error TEXT, receipt TEXT, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS sandbox (id TEXT PRIMARY KEY, body TEXT NOT NULL, receipt TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS suppressions (email TEXT PRIMARY KEY, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS reviews (id INTEGER PRIMARY KEY, body TEXT NOT NULL, created REAL NOT NULL);
            ''')
            if not db.execute('SELECT 1 FROM config').fetchone():
                db.execute('INSERT INTO config(body,created) VALUES (?,?)',(Configuration().model_dump_json(),time.time()))
        os.chmod(self.path,0o600)
    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=10)
        db.row_factory=sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            with db: yield db
        finally: db.close()
    def config(self):
        with self.db() as db:
            r=db.execute('SELECT * FROM config ORDER BY id DESC LIMIT 1').fetchone()
            return {'version':r['id'],**json.loads(r['body'])}
    def save_config(self,c):
        with self.db() as db: db.execute('INSERT INTO config(body,created) VALUES (?,?)',(c.model_dump_json(),time.time()))
        return self.config()
    def session(self,id):
        with self.db() as db:
            r=db.execute('SELECT body FROM sessions WHERE id=?',(id,)).fetchone()
            return json.loads(r[0]) if r else None
    def save_session(self,s):
        with self.db() as db: db.execute('INSERT INTO sessions VALUES (?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body',(s['id'],json.dumps(s)))
    def accept(self,event,config,session=None):
        raw=event.model_dump_json()
        values={**event.lead.model_dump(),'summary':event.summary,'intent':event.intent,'next_step':event.next_step,'opt_out':str(event.opt_out).lower(),'event_id':event.event_id}
        payload={'properties':{target:values[source] for source,target in config['field_map'].items()},'canonical':event.model_dump(),'config_version':config['version'],'opt_out_field':config['field_map']['opt_out']}
        now=time.time()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT body FROM events WHERE id=?',(event.event_id,)).fetchone()
            if old:
                if old[0]!=raw: raise ValueError('Event ID already exists with different data')
                if session: db.execute('INSERT INTO sessions VALUES (?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body',(session['id'],json.dumps(session)))
                return False
            if event.opt_out: db.execute('INSERT OR IGNORE INTO suppressions VALUES (?,?)',(event.lead.email,now))
            db.execute('INSERT INTO events VALUES (?,?,?)',(event.event_id,raw,now))
            db.execute('INSERT INTO outbox(id,payload,due,created) VALUES (?,?,?,?)',(event.event_id,json.dumps(payload),now,now))
            if session: db.execute('INSERT INTO sessions VALUES (?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body',(session['id'],json.dumps(session)))
        return True
    def claim(self):
        now=time.time()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            r=db.execute("SELECT * FROM outbox WHERE (state='pending' AND due<=?) OR (state='sending' AND lease<?) ORDER BY created LIMIT 1",(now,now)).fetchone()
            if not r: return None
            lease=now+90
            db.execute("UPDATE outbox SET state='sending',lease=?,attempts=attempts+1 WHERE id=?",(lease,r['id']))
            return {**dict(r),'lease':lease,'attempts':r['attempts']+1,'payload':json.loads(r['payload'])}
    def finish(self,row,receipt=None,error=None,permanent=False):
        with self.db() as db:
            if error:
                state='failed' if permanent or row['attempts']>=8 else 'pending'
                db.execute('UPDATE outbox SET state=?,error=?,due=?,lease=0 WHERE id=? AND lease=?',(state,error,time.time()+min(300,2**row['attempts']),row['id'],row['lease']))
            else:
                receipt={**receipt,'delivered_at':time.time(),'acceptance_to_receipt_ms':round((time.time()-row['created'])*1000,3)}
                db.execute("UPDATE outbox SET state='delivered',error=NULL,receipt=?,lease=0 WHERE id=? AND lease=?",(json.dumps(receipt),row['id'],row['lease']))
    def deliveries(self):
        with self.db() as db:
            return [dict(r) for r in db.execute('SELECT id,state,attempts,due,error,receipt,created FROM outbox ORDER BY created DESC LIMIT 200')]
    def retry(self,id):
        with self.db() as db:
            return db.execute("UPDATE outbox SET state='pending',attempts=0,due=?,error=NULL WHERE id=? AND state='failed'",(time.time(),id)).rowcount

    def suppressed(self,email):
        with self.db() as db: return bool(db.execute('SELECT 1 FROM suppressions WHERE email=?',(email,)).fetchone())
    def suppress(self,email):
        with self.db() as db: db.execute('INSERT OR IGNORE INTO suppressions VALUES (?,?)',(email,time.time()))

    def sessions(self):
        with self.db() as db:
            rows=db.execute('SELECT body FROM sessions ORDER BY rowid DESC LIMIT 50').fetchall()
        return [{k:s[k] for k in ['id','lead','state','turns','created']} for s in (json.loads(r[0]) for r in rows)]
