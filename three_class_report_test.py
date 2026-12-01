"""New class counts reconcile across PDF, CSV, MIME, weights and fractional EPU."""
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
import sqlite3,csv
from datetime import datetime
from management_reports import build_briefing,make_email,class_summary_rows
from hourly_dashboard import BRISBANE
from pypdf import PdfReader
with TemporaryDirectory() as tmp:
 root=Path(tmp);db=root/'fixture.db';now=datetime(2026,12,1,17,5,tzinfo=BRISBANE)
 with closing(sqlite3.connect(db)) as c:
  c.execute('CREATE TABLE counts(ts TEXT,metric_utc REAL,source TEXT,tyre_type TEXT)')
  for key in ('passenger','standard_suv','heavy_4x4','4x4','truck'):
   t=now.replace(hour=8,minute=0);c.execute('INSERT INTO counts VALUES(?,?,?,?)',(t.isoformat(),t.timestamp(),'oak',key))
  c.commit()
 r,paths=build_briefing(db,'oak',root/'reports',now)
 assert r['total']==5 and r['weight']['total_kg']==97 and r['weight']['total_epu']==11.5,r
 rows=class_summary_rows(r)
 assert rows[2]==['Standard SUV','1','20.0%','0.012','12.4%'],rows
 text=''.join(p.extract_text() for p in PdfReader(paths['pdf']).pages)
 assert 'Standard SUV' in text and 'Heavy 4x4' in text and 'Legacy combined' in text
 with paths['csv'].open(encoding='utf-8-sig',newline='') as f:csvrows=list(csv.DictReader(f))
 total=next(x for x in csvrows if x['record_type']=='PERIOD_TOTAL')
 assert total['standard_suv']=='1' and total['heavy_4x4']=='1' and float(total['epu'])==11.5
 classes=[x for x in csvrows if x['record_type']=='CLASS_SUMMARY']
 assert sum(float(x['estimated_kg']) for x in classes)==97
 msg=make_email(('test@example.org','unused','test@example.org'),r,paths)
 assert 'Standard SUV | 1 | 20.0% | 0.012 | 12.4%' in msg.get_body(preferencelist=('plain',)).get_content()
 assert 'Legacy combined' in msg.get_body(preferencelist=('html',)).get_content()
print('PASS three-class PDF/email/CSV totals, fractional EPU, original historical combined and truck values preserved; no SMTP')
