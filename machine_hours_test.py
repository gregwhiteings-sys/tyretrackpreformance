import sqlite3,tempfile,zipfile,io,hashlib
from pathlib import Path
from datetime import datetime
from contextlib import closing
from machine_hours import HoursStore,latest,performance,recorded_tyres,previous_shift,oee_for_day,recorded_out_of_shift_count
from hourly_dashboard import BRISBANE
now=datetime(2026,11,26,18,tzinfo=BRISBANE)
with tempfile.TemporaryDirectory() as t:
 root=Path(t);store=HoursStore(root/'hours');db=root/'counts.db'
 with closing(sqlite3.connect(db)) as c:
  c.execute('CREATE TABLE counts(ts TEXT,source TEXT,metric_utc REAL,track_id INTEGER,tyre_type TEXT DEFAULT "passenger")')
  for stamp,source,epoch,ident in [('2026-11-26T05:00:00+10:00','oak',True,1),('2026-11-26T08:00:00+10:00','oak',True,-1),('2026-11-26T09:00:00','oak',False,2),('2026-11-25T08:00:00+10:00','oak',True,3),('2026-11-21T08:00:00+10:00','oak',True,8),('2026-11-21T09:00:00+10:00','oak',True,9),('2026-11-26T04:59:59+10:00','oak',True,4),('2026-11-26T17:05:00+10:00','oak',True,5),('2026-11-26T08:00:00+10:00','replay',True,6),('2026-11-27T08:00:00+10:00','oak',True,7)]:
   d=datetime.fromisoformat(stamp);c.execute('INSERT INTO counts(ts,source,metric_utc,track_id) VALUES(?,?,?,?)',(stamp,source,d.timestamp() if epoch else None,ident))
  c.commit()
 # Production recording still keeps the camera buffer; only OEE uses the
 # configured weekday shift boundary and keeps per-date overtime separate.
 with closing(sqlite3.connect(db)) as c:
  late=datetime(2026,11,27,17,4,tzinfo=BRISBANE)
  c.execute('INSERT INTO counts(ts,source,metric_utc,track_id) VALUES(?,?,?,?)',(late.isoformat(),'oak',late.timestamp(),8))
  c.commit()
 assert store.oee_settings()==dict(ideal_tonnes_per_hour=None,break_minutes=0,regular_shift_minutes=720)
 assert recorded_out_of_shift_count(db,'oak','2026-11-27')==1
 assert recorded_out_of_shift_count(db,'oak','2026-11-27',730)==0
 fixture=[dict(day='2026-11-27',checked=1,meter=1009.0,opening=1000.0,planned_minutes=None)]
 tomorrow=datetime(2026,11,27,18,tzinfo=BRISBANE)
 store.save_oee_settings(6,0)
 assert 'planned overtime' in oee_for_day(fixture,db,'oak','2026-11-27',store.oee_settings(),tomorrow)['status']
 store.save_oee_settings(6,0,730)
 assert oee_for_day(fixture,db,'oak','2026-11-27',store.oee_settings(),tomorrow)['planned_minutes']==730
 store.save_oee_settings(6,0,720)
 fixture[0]['planned_minutes']=735
 assert oee_for_day(fixture,db,'oak','2026-11-27',store.oee_settings(),tomorrow)['planned_minutes']==735
 before=hashlib.sha256(db.read_bytes()).hexdigest()
 store.save('2026-11-25',1000.0,now=now);assert latest(store.root,db,'oak',now)['hours'] is None
 store.save('2026-11-26',1009.7,now=now);r=latest(store.root,db,'oak',now)
 assert r['hours']==9.7 and r['tyres']==3 and abs(r['rate']-3/9.7)<1e-9,r
 assert r['oee']['tyres']==5 and r['oee']['out_of_shift_tyres']==2
 assert recorded_tyres(db,'oak','2026-11-26',now.replace(hour=7))==1
 assert recorded_tyres(db,'oak','2026-11-27',now) is None
 assert previous_shift('2026-11-23')=='2026-11-20'
 assert recorded_tyres(db,'oak','2026-11-21',now) is None
 store.save('2026-11-21',995,'Saturday overtime',opening=990,now=now,planned_minutes=360)
 store.save_oee_settings(.1,60)
 weekend_oee=oee_for_day(store.rows(),db,'oak','2026-11-21',store.oee_settings(),now)
 assert weekend_oee['oee'] is None and weekend_oee['status']=='Weekend excluded from OEE'
 weekday_oee=oee_for_day([dict(day='2026-11-26',meter=1000,opening=991,checked=1,planned_minutes=665)],db,'oak','2026-11-26',store.oee_settings(),now)
 assert weekday_oee['tyres']==5 and weekday_oee['planned_minutes']==665 and weekday_oee['quality']==1
 assert abs(weekday_oee['oee']-(.04/(.1*(665/60))))<1e-9,weekday_oee
 for day,value in [('2026-11-26',996),('2026-11-26',1040),('2026-11-27',1010),('2026-11-21',6650),('2026-11-26',float('nan'))]:
  try:store.save(day,value,now=now)
  except ValueError:pass
  else:raise AssertionError((day,value))
 assert latest(store.root,db,'oak',now)['meter']==1009.7
 store.save('2026-11-26',10,'Meter replaced; opening confirmed from reset sheet',opening=0,now=now)
 assert latest(store.root,db,'oak',now)['hours']==10
 with store.connect() as c:assert c.execute('SELECT count(*) FROM history').fetchone()[0]==4
 gap=HoursStore(root/'gap');gap.save('2026-11-23',6600,now=now);gap.save('2026-11-26',6620,now=now)
 assert latest(gap.root,db,'oak',now)['hours'] is None
 zpath=root/'photos.zip'
 with zipfile.ZipFile(zpath,'w') as z:
  z.writestr('../IMG-20261126-WA0103.jpg',b'test-photo-bytes')
  z.writestr('meter_readings.csv','day,meter\n2026-11-26,1009.7\n')
 imported=HoursStore(root/'imported');assert imported.import_zip(zpath)==(1,1)
 assert imported.rows()[0]['checked']==0 and imported.rows()[0]['meter']==1009.7
 imported.save('2026-11-26',1010,now=now);imported.import_zip(zpath)
 assert imported.rows()[0]['meter']==1010 and len(imported.documents('2026-11-26'))==1
 assert all((imported.root/d['path']).resolve().is_relative_to(imported.root.resolve()) for d in imported.documents('2026-11-26'))
 assert hashlib.sha256(db.read_bytes()).hexdigest()==before,'Production counts modified'
print('PASS actual running-hour delta, matching Brisbane production counts including +1, test/future/shift exclusion, missing-day/zero/reset validation, audit, local photo import and unchanged production database')

