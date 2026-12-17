"""Brisbane production briefings: read-only metrics, vector PDF charts, CSV and MIME.
Report generation is called from background workers. No count/state writes or SMTP
are performed by build_briefing; sending is an explicit separate operation.
"""
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta
from email.message import EmailMessage
from html import escape
from pathlib import Path
import csv, io, json, math, os, sqlite3, threading
from hourly_dashboard import BRISBANE, brisbane_now
from tyre_weight import category, totals, class_weight_summary
_LOCK = threading.RLock()
KINDS=('passenger','4x4','truck','unknown')
LABELS=('Passenger','SUV / 4x4','Truck','Unclassified')
COLOURS=('#119b75','#168aca','#bd8d25','#8192a3')

def local_stamp(ts,epoch=None):
    stamp=datetime.fromtimestamp(epoch,BRISBANE) if epoch is not None else datetime.fromisoformat(ts)
    return stamp.replace(tzinfo=BRISBANE) if stamp.tzinfo is None else stamp.astimezone(BRISBANE)

def previous_workday(day):
    day-=timedelta(days=1)
    while day.weekday()>4:day-=timedelta(days=1)
    return day

def read_events(con,source,start,end,regular_only=True):
    rows=con.execute('SELECT ts,metric_utc,tyre_type FROM counts WHERE source=? AND '
        '((metric_utc>=? AND metric_utc<?) OR (metric_utc IS NULL AND ts>=? AND ts<?))',
        (source,start.timestamp(),end.timestamp(),start.date().isoformat(),(end.date()+timedelta(days=1)).isoformat()))
    events=[]
    for ts,epoch,kind in rows:
        try:
            stamp=local_stamp(ts,epoch)
            if start<=stamp<end and (not regular_only or (stamp.weekday()<5 and (5,0)<=(stamp.hour,stamp.minute)<(17,5))):
                events.append((stamp,'passenger' if category(kind)=='unknown' else category(kind)))
        except (TypeError,ValueError,OverflowError,OSError):pass
    return sorted(events)


def confirmed_overlap_adjustments(db,start,end):
    """Read current absolute corrections without creating/modifying the review DB."""
    path=Path(db).parent/'classification_review'/'reviews.sqlite3'
    if not path.is_file():return [],None
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=5)) as con:
            names={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {'records','overlap_adjustments'}<=names:return [],None
            con.row_factory=sqlite3.Row
            rows=con.execute("SELECT r.id,r.stamp,a.quantity,a.tyre_type,a.reviewer,a.notes,a.revision,a.updated_at FROM records r JOIN overlap_adjustments a ON a.record_id=r.id WHERE r.kind='overlap' AND r.scope='production' AND r.status='confirmed_overlap' AND a.quantity>0 ORDER BY r.stamp").fetchall()
        selected=[]
        for row in rows:
            stamp=local_stamp(row['stamp'])
            if start<=stamp<end and stamp.weekday()<5 and (5,0)<=(stamp.hour,stamp.minute)<(17,5):selected.append(dict(row))
        return selected,None
    except (sqlite3.Error,ValueError,OSError) as exc:return [],str(exc)

def collect(db,source,now=None,weekly=False,incidents_dir=None,recordings_dir=None):
    now=local_stamp((now or brisbane_now()).isoformat())
    monday=now.replace(hour=0,minute=0,second=0,microsecond=0)-timedelta(days=now.weekday())
    start=(monday if weekly else now).replace(hour=5,minute=0,second=0,microsecond=0)
    close=(monday+timedelta(days=4) if weekly else now).replace(hour=17,minute=5,second=0,microsecond=0)
    end=min(now,close);end=max(start,end)
    previous_start=(monday-timedelta(days=7) if weekly else previous_workday(start)).replace(hour=5,minute=0,second=0,microsecond=0)
    previous_end=(previous_start+timedelta(days=4) if weekly else previous_start).replace(hour=17,minute=5)
    with closing(sqlite3.connect(db,timeout=15)) as con:
        con.execute('BEGIN') # One read snapshot across the metrics and incident tables.
        events=read_events(con,source,start,end)
        week_events=read_events(con,source,monday.replace(hour=5),end)
        previous=read_events(con,source,previous_start,previous_end)
        # SQLite aggregation avoids copying the entire count history into Python.
        stamp="CASE WHEN metric_utc IS NOT NULL THEN datetime(metric_utc,'unixepoch','+10 hours') WHEN substr(ts,11) LIKE '%+%' OR substr(ts,11) LIKE '%-%' OR ts LIKE '%Z' THEN datetime(ts,'+10 hours') ELSE datetime(ts) END"
        historical=con.execute(f"WITH e AS (SELECT {stamp} AS stamp FROM counts WHERE source=?) SELECT date(stamp),COUNT(*) FROM e WHERE stamp<? AND time(stamp)>='05:00:00' AND time(stamp)<'17:05:00' AND strftime('%w',stamp) BETWEEN '1' AND '5' GROUP BY date(stamp) ORDER BY COUNT(*) DESC,date(stamp) DESC LIMIT 1",(source,end.replace(tzinfo=None).isoformat(sep=' '))).fetchone()
        from monthly_forecast import all_snapshots
        production_projections=all_snapshots(con,source,now)
        monthly_forecast=production_projections['month']
        all_time=con.execute('SELECT COUNT(*) FROM counts WHERE source=?',(source,)).fetchone()[0]
        has_supervisor=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='supervisor_no_count'").fetchone()
        supervisors=[]
        if has_supervisor:
            con.row_factory=sqlite3.Row
            for row in con.execute('SELECT * FROM supervisor_no_count WHERE started_brisbane>=? AND started_brisbane<? ORDER BY started_brisbane',(start.date().isoformat(),(end.date()+timedelta(days=1)).isoformat())):
                supervisors.append(dict(row))
    adjustments,adjustment_error=confirmed_overlap_adjustments(db,start,end)
    confirmed_missed=sum(a['quantity'] for a in adjustments)
    from overlap_auto import corrections
    auto_overlap=[r for r in corrections(db) if not r['reversed'] and start<=local_stamp(r['stamp'])<end and json.loads(r['payload'])['source']==source]
    kinds=Counter(kind for _,kind in events);weight=totals(kinds)
    weekdays=[]
    for index in range(5):
        day=monday+timedelta(days=index)
        weekdays.append(dict(date=day.date().isoformat(),label=day.strftime('%a'),count=sum(t.date()==day.date() for t,_ in week_events),types=dict(Counter(k for t,k in week_events if t.date()==day.date())),future=day.date()>now.date()))
    slots=[]
    for index in range(13):
        a=start.replace(hour=5)+timedelta(hours=index);b=min(a+timedelta(hours=1),a.replace(hour=17,minute=5))
        selected=[kind for t,kind in events if a.time()<=t.time()<b.time()]
        # Estimate tonnes/hour from existing hourly class counts. Break clock
        # times are not stored, so break subtraction is applied to shift OEE.
        if weekly:
            elapsed=0.;expected=0.
            for i in range(5):
                low=a+timedelta(days=i);high=b+timedelta(days=i);close_day=low.replace(hour=17,minute=5)
                expected+=(high-low).total_seconds()/60
                elapsed+=max(0,(min(high,close_day,end)-low).total_seconds()/60)
            completed=elapsed>=expected
        else:
            elapsed=max(0,(min(b,end)-a).total_seconds()/60);completed=end>=b
        type_counts=dict(Counter(selected));slot_weight=class_weight_summary(type_counts)
        rate=slot_weight['total_kg']/1000/(elapsed/60) if elapsed>0 else None
        slots.append(dict(start=a.strftime('%H:%M'),end=b.strftime('%H:%M'),count=len(selected),types=type_counts,
            minutes=elapsed,elapsed_minutes=elapsed,estimated_tonnes=slot_weight['total_kg']/1000,
            estimated_tonnes_per_clock_hour=rate,completed=completed))
    completed=[s for s in slots if s['completed']];best=max(completed,key=lambda s:s['count']) if completed else None
    # No-count periods are observed count gaps; camera/conveyor availability is unknown.
    gaps=[];minutes=0
    for index in range(5 if weekly else 1):
        begin=start+timedelta(days=index);finish=min(begin.replace(hour=17,minute=5),end)
        if finish<=begin:continue
        minutes+=(finish-begin).total_seconds()/60
        times=[t for t,_ in events if begin<=t<finish]
        for a,b in zip([begin]+times,times+[finish]):
            if (b-a).total_seconds()>=600:gaps.append(dict(start=a.isoformat(),end=b.isoformat(),minutes=(b-a).total_seconds()/60))
    alarms=[];unreadable_incidents=0
    if incidents_dir and Path(incidents_dir).is_dir():
        for path in Path(incidents_dir).glob('*.json'):
            try:
                item=json.loads(path.read_text(encoding='utf-8'));stamp=local_stamp(item.get('timestamp',''))
                if item.get('source_kind')=='oak' and start<=stamp<end:
                    alarms.append(dict(timestamp=stamp.isoformat(),object=str(item.get('object','Unknown')),confidence=float(item.get('confidence',0)),snapshot=Path(str(item.get('snapshot','')).replace('\\','/')).name))
            except (ValueError,TypeError,OSError):unreadable_incidents+=1
    recordings=[]
    if recordings_dir and Path(recordings_dir).is_dir():
        for i in range(5 if weekly else 1):
            day=start+timedelta(days=i)
            candidates=list((Path(recordings_dir)/day.strftime('%Y-%m-%d')).glob('*.mp4'))
            candidates+=list(Path(recordings_dir).glob('OAK_RGB_'+day.strftime('%Y%m%d')+'*.mp4'))
            recordings.extend(path.name for path in candidates)
    from production_support import activity_bins,read_observations
    activity=[]
    for index in range(5 if weekly else 1):
        a=start+timedelta(days=index);b=min(a.replace(hour=17,minute=5),end)
        if a<b and a.weekday()<5:
            activity.extend(activity_bins(events,a,b,read_observations(Path(db).parent/'system_health',a,b)))
    from machine_hours import report_running_hours
    running_hours=report_running_hours(Path(db).parent/'machine_hours',events,start,end,now)
    from machine_hours import report_oee
    # Weekday OEE covers the entire Brisbane date, including overtime after
    # 17:05. Saturday/Sunday output is intentionally excluded from OEE.
    oee=report_oee(Path(db).parent/'machine_hours',db,source,start,now,now)
    from production_support import feed_oee_for_shift
    from machine_hours import HoursStore
    feed_settings=HoursStore(Path(db).parent/'machine_hours').oee_settings()
    feed_oee=[]
    with closing(sqlite3.connect(db,timeout=15)) as con:
        for minute_day in range(5 if weekly else 1):
            day=start+timedelta(days=minute_day)
            if day.date()<=now.date() and day.weekday()<5:
                cutoff=now if day.date()==now.date() else day.replace(hour=23,minute=59)
                feed_oee.append(feed_oee_for_shift(con,db,source,cutoff,feed_settings))
    complete=now>=close and (weekly or now.weekday()<5)
    delta=((len(events)-len(previous))/len(previous)*100) if complete and previous else None
    return dict(oee=oee,feed_oee=feed_oee,running_hours=running_hours,automatic_overlap_added=len(auto_overlap),overlap_adjustments=adjustments,adjustment_error=adjustment_error,confirmed_missed=confirmed_missed,
        reviewed_total=None if adjustment_error else len(events)+confirmed_missed,activity=activity,production_projections=production_projections,monthly_forecast=monthly_forecast,weekly=weekly,source=source,start=start.isoformat(),end=end.isoformat(),as_of=now.isoformat(),complete=complete,
        total=len(events),types=dict(kinds),weight=weight,slots=slots,weekdays=weekdays,best=best,
        average_hour=len(events)*60/minutes if minutes else 0,flow_minute=len(events)/minutes if minutes else 0,
        peak_flow=max((s['count']/s['minutes'] for s in completed if s['minutes']>0),default=0),
        best_day=list(historical) if historical else [None,0],all_time=all_time,
        previous_total=len(previous),previous_label=previous_start.strftime('%d %b %Y'),delta_percent=delta,
        no_count_gaps=gaps,supervisors=supervisors,alarms=sorted(alarms,key=lambda r:r['timestamp']),
        unreadable_incidents=unreadable_incidents,recordings=sorted(recordings),
        incident_image_directory=str(Path(incidents_dir).resolve()) if incidents_dir else None)

def commentary(r):
    name='Week' if r['weekly'] else datetime.fromisoformat(r['start']).strftime('%A')
    text=f"{name} {'closed' if r['complete'] else 'to date'} at {r['total']:,} tyres and {r['weight']['total_kg']:,} estimated kg."
    if r['delta_percent'] is not None:
        value=r['delta_percent'];text+=f" Output was {abs(value):.1f}% {'above' if value>=0 else 'below'} the previous {'working week' if r['weekly'] else 'working day'}."
    if r['best']:
        b=r['best'];text+=f" The strongest {'clock-hour group' if r['weekly'] else 'completed slot'} was {b['start']}-{b['end']} with {b['count']:,} tyres."
    pending=sum(x['status']!='COMPLETED' for x in r['supervisors'])
    text+=f" {len(r['no_count_gaps'])} count {'gap' if len(r['no_count_gaps'])==1 else 'gaps'} of 10+ minutes; {pending} supervisor {'response' if pending==1 else 'responses'} outstanding."
    from machine_hours import running_hours_text
    oee=r.get('oee',{});value=oee.get('oee')
    feed=r.get('feed_oee',[])
    if not r['weekly'] and feed:
        estimate=feed[0].get('oee')
        if estimate is not None:text+=f" Estimated conveyor feed OEE {estimate:.1%}."
        else:text+=' Conveyor feed OEE: '+feed[0]['status']+'.'
    if value is None:text+=' Meter-based shredder OEE pending.'
    else:text+=f" OEE {value:.1%} over {oee['matched_shifts']}/{oee['expected_shifts']} checked shifts, with quality assumed 100%."
    return text+' '+running_hours_text(r.get('running_hours'))

def report_classes(r):
    # All new briefings show the three trial classes, even at zero.
    return [('passenger','Passenger','#119b75'),('standard_suv','Standard SUV','#168aca'),('heavy_4x4','Heavy 4x4 / light truck','#657a8a')]+[(k,label,colour) for k,label,colour in [('4x4','Legacy combined SUV / 4x4','#bd8d25'),('truck','Full-size truck (legacy)','#8192a3')] if r['types'].get(k,0)]

CLASS_WEIGHT_NOTE = ('Estimated weights, not weighbridge measurements: passenger 8 kg; '
    'Standard SUV 12 kg / 1.5 EPU; Heavy 4x4 / light truck 16 kg / 2 EPU. Size classes are provisional: <680 mm, 680–759 mm, >=760 mm on a 1180 mm belt. Unmeasurable tyres default to passenger. Legacy combined SUV / 4x4 stays 16 kg; full-size truck stays 45 kg. Unclassified source records use the passenger default. '
    'Automatic overlap +1 additions are already included using the passenger default; '
    'separate reviewed missed adjustments are shown separately. Classifications require verification.')

def class_summary_rows(r):
    """Use stored class events, never infer classes backwards from estimated weight."""
    values=totals(r['types'],default_passenger=True)
    rows=[['Tyre class','Tyres','% of tyres','Est. tonnes','% of weight']]
    for key,label,_ in report_classes(r):
        count=values['counts'].get(key,0);kg=values['weights'].get(key,0)
        rows.append([label,f'{count:,}',f"{100*count/values['total_count'] if values['total_count'] else 0:.1f}%",
            f'{kg/1000:,.3f}',f"{100*kg/values['total_kg'] if values['total_kg'] else 0:.1f}%"])
    rows.append(['TOTAL',f"{values['total_count']:,}",'100.0%' if values['total_count'] else '0.0%',
        f"{values['total_kg']/1000:,.3f}",'100.0%' if values['total_kg'] else '0.0%'])
    return rows

def class_summary_text(r):
    return ('RECORDED TYRES AND ESTIMATED TONNAGE BY CLASS\n'+
        '\n'.join(' | '.join(row) for row in class_summary_rows(r))+'\n'+CLASS_WEIGHT_NOTE)

def class_summary_html(r):
    rows=class_summary_rows(r)
    return ('<h3>Recorded tyres and estimated tonnage by class</h3>'+
        '<table cellpadding="8" cellspacing="0" style="border-collapse:collapse;width:100%;max-width:760px">'+
        ''.join('<tr style="background:'+('#10283c;color:white' if i==0 else '#edf5f8')+'">'+
            ''.join('<'+('th' if i==0 else 'td')+' style="text-align:left">'+escape(cell)+
                '</'+('th' if i==0 else 'td')+'>' for cell in row)+'</tr>' for i,row in enumerate(rows))+
        '</table><p>'+escape(CLASS_WEIGHT_NOTE)+'</p>')

def safe_csv(value):
    if isinstance(value,str) and value.lstrip().startswith(('=','+','-','@')):return "'"+value
    return value

def write_csv(r,path):
    with Path(path).open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f);w.writerow(['record_type','date','start_brisbane','end_brisbane','tyres','passenger','suv_4x4','truck','unclassified','estimated_kg','passenger_estimated_kg','suv_estimated_kg','4x4_estimated_kg','truck_estimated_kg','unclassified_estimated_kg','epu','details','estimated_tonnes','running_hours','tyres_per_running_hour','estimated_tonnes_per_running_hour','standard_suv','heavy_4x4','availability','performance','quality','oee','estimated_tonnes_per_clock_hour'])
        def legacy_row(values):
            # Older structured rows have total kg at index 9; keep them aligned
            # with the newly added per-class estimated-kg columns.
            values=list(values);values[10:10]=['']*5
            w.writerow(values)
        def row(kind,date='',start='',end='',count='',types=None,details='',hours='',rate='',tonnes_rate='',clock_rate=''):
            types=types or {};v=totals(types);class_kg=class_weight_summary(types)['classes']
            w.writerow([safe_csv(x) for x in [kind,date,start,end,count,*[types.get(k,0) for k in KINDS],v['total_kg'],class_kg['passenger']['kg'],class_kg['suv']['kg'],class_kg['4x4']['kg'],class_kg['truck']['kg'],class_kg['unknown']['kg'],v['total_epu'],details,v['total_kg']/1000,hours,rate,tonnes_rate,types.get('standard_suv',0),types.get('heavy_4x4',0),'','','','',clock_rate]])
        row('PERIOD_TOTAL',r['start'][:10],r['start'],r['end'],r['total'],r['types'],'Estimated class weights; Brisbane UTC+10. '+commentary(r))
        for key,label,_ in report_classes(r):
            values=totals(r['types'],default_passenger=True)
            row('CLASS_SUMMARY',r['start'][:10],count=values['counts'].get(key,0),types={key:values['counts'].get(key,0)},details=label+'; '+CLASS_WEIGHT_NOTE)
        running=r.get('running_hours',{})
        for item in running.get('days',[]):
            # Structured fields report the same matched period as the human-readable summary.
            legacy_row(['SHREDDER_SHIFT',item['day'],'','',item['tyres'],'','','','',item['estimated_kg'],'',safe_csv(item['status']),item['estimated_kg']/1000,item['hours'] if item['hours'] is not None else '',item['rate'] if item['rate'] is not None else '',item['tonnes_rate'] if item['tonnes_rate'] is not None else ''])
        if running:
            legacy_row(['SHREDDER_PERIOD',r['start'][:10],r['start'],r['end'],running['matched_tyres'],'','','','',running['matched_kg'],'',f"{running['matched_shifts']}/{running['expected_shifts']} shifts matched",running['matched_kg']/1000,*[running.get(k) if running.get(k) is not None else '' for k in ('running_hours','tyres_per_running_hour','tonnes_per_running_hour')]])
        oee=r.get('oee',{})
        if oee:
            legacy_row(['OEE_PERIOD',r['start'][:10],r['start'],r['end'],'','','','','','', '',
                safe_csv(f"{oee['matched_shifts']}/{oee['expected_shifts']} shifts; ideal {oee.get('ideal_tonnes_per_hour') or 'unset'} t/h; breaks {oee.get('break_minutes') if oee.get('break_minutes') is not None else 'unset'} min"),
                oee.get('estimated_tonnes') if oee.get('estimated_tonnes') is not None else '',oee.get('running_hours') if oee.get('running_hours') is not None else '',
                '', '', '',oee.get('availability') if oee.get('availability') is not None else '',
                oee.get('performance') if oee.get('performance') is not None else '',
                oee.get('quality') if oee.get('quality') is not None else '',oee.get('oee') if oee.get('oee') is not None else ''])
            for item in oee.get('days',[]):
                legacy_row(['OEE_SHIFT',item['day'],'','',item['tyres'],'','','','','','',safe_csv(item['status']),item['estimated_tonnes'],
                    item['running_hours'] if item['running_hours'] is not None else '', '', '', '',
                    item['availability'] if item['availability'] is not None else '',item['performance'] if item['performance'] is not None else '',
                    item['quality'] if item['quality'] is not None else '',item['oee'] if item['oee'] is not None else ''])
        from production_support import feed_oee_text
        for item in r.get('feed_oee',[]):
            val=lambda key: item[key] if item.get(key) is not None else ''
            legacy_row(['FEED_OEE_SHIFT',item['day'],item['start'],item['end'],item['tyres'],'','','',
                '',item['estimated_tonnes']*1000,'',safe_csv(feed_oee_text(item)),
                item['estimated_tonnes'],item['feed_minutes']/60,'','','',
                val('availability'),val('performance'),val('quality'),val('oee')])
        for a in r.get('overlap_adjustments',[]):
            row('CONFIRMED_MISSED',start=a['stamp'],count=a['quantity'],types={a['tyre_type']:a['quantity']},details=f"Review {a['id']}; revision {a['revision']}; {a['reviewer']}; {a['notes']}")
        row('AUTOMATIC_OVERLAP_INCLUDED',r['start'][:10],count=r.get('automatic_overlap_added',0),details='Already included in PERIOD_TOTAL; Overlap correction assumes two tyres, adds one tyre using the passenger weight default. Do not add again.')
        row('REVIEWED_TOTAL',r['start'][:10],count=r.get('reviewed_total',''),details='Original recorded total plus confirmed missed adjustments; original counts/forecasts/charts retained. '+(r.get('adjustment_error') or ''))
        from monthly_forecast import forecast_text
        for period,projection in r.get('production_projections',{'month':r.get('monthly_forecast')}).items():
            if projection:
                legacy_row([period.upper()+'LY_PROJECTION' if period=='month' else period.upper()+'_PROJECTION',r['as_of'][:10],'','',projection['projected_tyres'] if projection['ready'] else '', '', '', '', '', round(projection['projected_tonnes']*1000,2) if projection['ready'] else '', '', safe_csv(forecast_text(projection)),projection['projected_tonnes'] if projection['ready'] else '', '', '', ''])
        for s in r['slots']:
            weight=class_weight_summary(s['types'])
            c=weight['classes']
            details=(f"EPU kg by class: Passenger {c['passenger']['kg']:,}; SUV {c['suv']['kg']:,}; "
                     f"4x4/ute {c['4x4']['kg']:,}; full-size truck {c['truck']['kg']:,}; "
                     f"unclassified passenger default {c['unknown']['kg']:,}. EPU total {weight['total_epu']:g}.")
            row('HOURLY',r['start'][:10],s['start'],s['end'],s['count'],s['types'],details=details,
                clock_rate=s['estimated_tonnes_per_clock_hour'] if s['estimated_tonnes_per_clock_hour'] is not None else '')
        for d in r['weekdays']:row('WEEKDAY',d['date'],count='' if d['future'] else d['count'],types=d['types'],details='Upcoming' if d['future'] else 'Production total')
        for slot in r.get('activity',[]):row('ACTIVITY',start=slot['start'],end=slot['end'],count=slot['count'],details=slot['state']+'; no-count periods do not establish conveyor downtime')
        for g in r['no_count_gaps']:row('NO_COUNT_GAP',start=g['start'],end=g['end'],details=f"{g['minutes']:.1f} minutes; conveyor/camera availability not inferred")
        for s in r['supervisors']:row('SUPERVISOR',start=s['started_brisbane'],end=s.get('ended_brisbane') or '',details=' | '.join(str(s.get(k) or '') for k in ('incident_id','status','reason','supervisor','comments')))
        for a in r['alarms']:row('FOREIGN_ALERT',start=a['timestamp'],details=f"Trial model: {a['object']}; confidence {a['confidence']:.3f}; {a['snapshot']}")
        for name in r['recordings']:row('RECORDING',details=name)
        for key in ('average_hour','flow_minute','peak_flow','best_day','all_time','previous_total','delta_percent'):
            row('METRIC',details=f'{key}: {r[key]}')


def alert_snapshot(report, alert):
    """Read only local incident-folder images; retain a timestamp in embedded pixels."""
    from PIL import Image, ImageDraw, ImageOps
    folder=report.get('incident_image_directory')
    name=alert.get('snapshot','')
    if not folder or not name:
        return None
    root=Path(folder).resolve();path=(root/name).resolve()
    if path.parent!=root:
        return None
    try:
        with Image.open(path) as original:
            image=ImageOps.exif_transpose(original).convert('RGB')
            image.thumbnail((1200,800))
        stamp=local_stamp(alert['timestamp']).strftime('%d %b %Y %H:%M:%S Brisbane (UTC+10)')
        # Place the timestamp outside the evidence, preserving the detection box.
        framed=Image.new('RGB',(max(400,image.width),image.height+30),'#10283c')
        framed.paste(image,(0,0));ImageDraw.Draw(framed).text((8,image.height+8),stamp,fill='white')
        data=io.BytesIO();framed.save(data,format='JPEG',quality=85);data.seek(0)
        return data
    except (OSError,ValueError,Image.DecompressionBombError):
        return None

def write_pdf(r,path,logo=None):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,PageBreak,Flowable,Image,KeepTogether
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    import reportlab
    fonts=Path(reportlab.__file__).parent/'fonts'
    for name,file in [('Brief','Vera.ttf'),('BriefBold','VeraBd.ttf')]:
        if name not in pdfmetrics.getRegisteredFontNames():pdfmetrics.registerFont(TTFont(name,str(fonts/file)))
    navy=colors.HexColor('#10283c');teal=colors.HexColor('#008b85');muted=colors.HexColor('#526779')
    styles=getSampleStyleSheet();styles.add(ParagraphStyle(name='BriefBody',fontName='Brief',fontSize=8.3,leading=11,textColor=navy,spaceAfter=6))
    styles.add(ParagraphStyle(name='BriefHeading',fontName='BriefBold',fontSize=13,leading=17,textColor=navy,spaceBefore=10,spaceAfter=7))
    def p(text):return Paragraph(escape(str(text)).replace('\n','<br/>'),styles['BriefBody'])
    def heading(text):return Paragraph(escape(text),styles['BriefHeading'])
    width=A4[0]-72
    class Bars(Flowable):
        def __init__(self,labels,values,w=width,h=136):Flowable.__init__(self);self.labels=labels;self.values=values;self.width=w;self.height=h
        def draw(self):
            c=self.canv;top=max([v or 0 for v in self.values]+[1]);n=len(self.labels);step=self.width/n
            c.setStrokeColor(colors.HexColor('#d6e2e9'));c.line(0,24,self.width,24)
            for i,(label,value) in enumerate(zip(self.labels,self.values)):
                x=i*step;h=(self.height-53)*(value or 0)/top
                c.setFillColor(teal);c.roundRect(x+step*.16,24,step*.68,max(h,1),2,fill=1,stroke=0)
                c.setFillColor(navy);c.setFont('BriefBold',7.5);c.drawCentredString(x+step/2,29+h,'-' if value is None else f'{value:,}')
                c.setFont('Brief',7);c.drawCentredString(x+step/2,10,label)
    class Mix(Flowable):
        height=118
        def __init__(self,weight=False):Flowable.__init__(self);self.width=width;self.height=max(118,30*len(report_classes(r)));self.weight=weight
        def draw(self):
            c=self.canv;total=r['weight']['total_kg'] if self.weight else r['total'];angle=90;cx=62;cy=57;radius=43
            for i,(k,name,colour) in enumerate(report_classes(r)):
                val=r['weight']['weights'].get(k,0) if self.weight else r['types'].get(k,0);span=360*val/total if total else 0
                if span:c.setFillColor(colors.HexColor(colour));c.wedge(cx-radius,cy-radius,cx+radius,cy+radius,angle,span,fill=1,stroke=0)
                angle+=span
                y=self.height-22-i*25;c.setFillColor(colors.HexColor(colour));c.rect(139,y-2,8,8,fill=1,stroke=0)
                c.setFillColor(navy);c.setFont('Brief',9);c.drawString(155,y,name);c.setFont('BriefBold',9)
                c.drawRightString(self.width-10,y,f'{val:,}   ({val/total*100 if total else 0:.1f}%)')
            c.setFillColor(colors.white);c.circle(cx,cy,26,fill=1,stroke=0)
            c.setFillColor(navy);c.setFont('BriefBold',10);c.drawCentredString(cx,cy,f'{total:,}');c.setFont('Brief',7);c.drawCentredString(cx,cy-12,'KG' if self.weight else 'TYRES')
            if not total:c.drawString(139,3,'No assigned weight data' if self.weight else 'No counted tyres')
    def table(rows,widths=None):
        header_style=ParagraphStyle(name='TH',parent=styles['BriefBody'],textColor=colors.white,fontName='BriefBold')
        cells=[[Paragraph(escape(str(x)).replace('\n','<br/>'),header_style if i==0 else styles['BriefBody']) for x in row] for i,row in enumerate(rows)]
        t=Table(cells,colWidths=widths,repeatRows=1,hAlign='LEFT')
        t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),navy),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#edf5f8')]),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),7),('RIGHTPADDING',(0,0),(-1,-1),7),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),3)]))
        return t
    def page(c,doc):
        c.saveState()
        c.setFillColor(navy);c.rect(0,A4[1]-63,A4[0],63,fill=1,stroke=0)
        c.setFillColor(colors.white);c.setFont('BriefBold',19);c.drawString(36,A4[1]-30,'TYRECYCLE / OZCOM')
        c.setFont('Brief',8);c.drawString(36,A4[1]-47,'TYRETRACK  |  '+('WEEKLY' if r['weekly'] else 'DAILY')+' PRODUCTION BRIEFING')
        if logo and Path(logo).is_file():c.drawImage(str(logo),A4[0]-112,A4[1]-56,width=74,height=43,preserveAspectRatio=True,mask='auto')
        c.setStrokeColor(colors.HexColor('#d6e2e9'));c.line(36,34,A4[0]-36,34)
        c.setFillColor(muted);c.setFont('Brief',7);c.drawString(36,23,'Brisbane UTC+10 | Class-based weight estimates | Production records only')
        c.drawRightString(A4[0]-36,23,f'{doc.page}')
        c.restoreState()
    doc=SimpleDocTemplate(str(path),pagesize=A4,rightMargin=36,leftMargin=36,topMargin=76,bottomMargin=44,title='Tyrecycle / Ozcom production briefing',author='TyreTrack')
    start=datetime.fromisoformat(r['start']);end=datetime.fromisoformat(r['end'])
    story=[heading(f"{start:%A %d %B %Y}" if not r['weekly'] else f"Week of {start:%d %B %Y}"),p(f"{start:%d %b %H:%M} - {end:%d %b %H:%M} Brisbane | {'FINAL' if r['complete'] else 'PROVISIONAL - shift in progress'}")]
    if r.get('demo'):story.insert(0,p('DEMONSTRATION DATA - layout preview; not site production results.'))
    story += [heading('Recorded tyres and estimated tonnage by class'),table(class_summary_rows(r),[width*.27,width*.15,width*.18,width*.20,width*.20]),p(CLASS_WEIGHT_NOTE)]
    from monthly_forecast import report_text
    projection_text=report_text(r)
    story += [heading('DAILY / WEEKLY / MONTHLY PROJECTIONS'), Paragraph(escape(projection_text).replace('\n','<br/>'),ParagraphStyle(name='Projection',parent=styles['BriefHeading'],fontSize=15,leading=20)),Spacer(1,8)]
    story += [heading('Confirmed missed-tyre adjustments')]
    if r.get('adjustment_error'):
        story.append(p('Reviewed total unavailable: adjustment records could not be read. '+r['adjustment_error']))
    else:
        story.append(p(f"Original recorded count: {r['total']:,} + confirmed missed: {r.get('confirmed_missed',0):,} = reviewed total: {r.get('reviewed_total',r['total']):,}. Original charts, hourly totals, weight estimates and forecasts remain based on recorded counts."))
    if r.get('overlap_adjustments'):
        story.append(table([['Event time (Brisbane)','Missed / class','Reviewer / reason']]+[[local_stamp(a['stamp']).strftime('%d %b %Y %H:%M:%S'),str(a['quantity'])+' / '+a['tyre_type'],a['reviewer']+' | '+a['notes']+' | revision '+str(a['revision'])] for a in r['overlap_adjustments']],[width*.3,width*.2,width*.5]))
    kpis=[('TOTAL TYRES',f"{r['total']:,}"),('ESTIMATED WEIGHT',f"{r['weight']['total_kg']/1000:,.2f} tonnes"),('TOTAL EPU',f"{r['weight']['total_epu']:,}"),('TYRES / SCHEDULED HOUR',f"{r['average_hour']:,.1f}"),('BEST DAY',f"{r['best_day'][1]:,} tyres"),('ALL-TIME OAK COUNTS',f"{r['all_time']:,}")]
    tiles=[]
    for a in (0,3):tiles.append([Paragraph(f'<font size="7" color="#526779">{label}</font><br/><font name="BriefBold" size="17" color="#008b85">{value}</font>',ParagraphStyle(name='KPI',parent=styles['BriefBody'],leading=22)) for label,value in kpis[a:a+3]])
    t=Table(tiles,colWidths=[width/3]*3);t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),colors.HexColor('#edf5f8')),('BOX',(0,0),(-1,-1),.5,colors.HexColor('#d6e2e9')),('TOPPADDING',(0,0),(-1,-1),9),('BOTTOMPADDING',(0,0),(-1,-1),8)]));story +=[t,Spacer(1,9),p(commentary(r)),heading('Hourly production'+(' - combined clock hours' if r['weekly'] else '')),Bars([s['start'][:2] for s in r['slots']],[s['count'] for s in r['slots']]),heading('Monday-Friday production'),Bars([d['label'] for d in r['weekdays']],[None if d['future'] else d['count'] for d in r['weekdays']],h=99),heading('Tyre classifications'),Mix(),p(CLASS_WEIGHT_NOTE),PageBreak(),heading('Estimated weight by tyre class'),Mix(weight=True),p('Weight share uses kilograms, not tyre counts. '+CLASS_WEIGHT_NOTE),p(f"Automatic overlap corrections included in recorded total: +{r.get('automatic_overlap_added',0)} (passenger weight default; assumes two tyres per overlap)."),heading('Production detail')]
    hourly_total_rows=[['Brisbane slot','Tyres','EPU weight kg','Est. tonnes','Est. tonnes / clock h']]
    hourly_class_rows=[['Brisbane slot','Passenger kg','SUV kg','4x4 / ute kg','Truck kg','Other kg']]
    for s in r['slots']:
        weight=class_weight_summary(s['types']);c=weight['classes']
        t_rate=s['estimated_tonnes_per_clock_hour']
        slot=s['start']+'-'+s['end']
        hourly_total_rows.append([slot,f"{s['count']:,}",f"{weight['total_kg']:,}",f"{weight['total_kg']/1000:.3f}",'Pending' if t_rate is None else f'{t_rate:.3f}'])
        hourly_class_rows.append([slot,f"{c['passenger']['kg']:,}",f"{c['suv']['kg']:,}",f"{c['4x4']['kg']:,}",f"{c['truck']['kg']:,}",f"{c['unknown']['kg']:,}"])
    story +=[heading('Hourly totals and EPU weight'),p('Each row shows the hour’s total estimated weight. These EPU weights are class-based estimates, not scale readings. Estimated tonnes/hour is calculated from the hour’s tyre counts and scheduled clock time.'),table(hourly_total_rows,[width*.20,width*.12,width*.17,width*.18,width*.33]),heading('Hourly EPU weight by class'),p('Estimated kilograms for each tyre class by hour; unclassified tyres use the passenger default. Weight values are shown directly so the hourly class comparison is easy to read.'),table(hourly_class_rows,[width*.19,width*.162,width*.162,width*.162,width*.162,width*.162]),p(f"Average flow: {r['flow_minute']:.2f} tyres/min | Best completed-slot flow: {r['peak_flow']:.2f} tyres/min"),p(f"Best day: {r['best_day'][0] or 'No history'} | Previous {'week' if r['weekly'] else 'working day'} ({r['previous_label']}): {r['previous_total']:,} tyres"),heading('No-count review and supervisor responses'),p(f"{len(r['no_count_gaps'])} count {'gap' if len(r['no_count_gaps'])==1 else 'gaps'} of 10+ minutes ({sum(g['minutes'] for g in r['no_count_gaps']):.1f} minutes combined). A count gap does not establish conveyor stoppage or camera availability.")]
    running=r.get('running_hours',{})
    if running:
        from machine_hours import running_hours_text
        story += [heading('Shredder running hours and averages'),p(running_hours_text(running))]
        details=[['Shift date','Running h','Tyres','Est. tonnes','Tyres/run h','Est. t/run h']]
        for item in running['days']:
            fmt=lambda v: 'Pending' if v is None else f'{v:,.2f}'
            details.append([item['day'],fmt(item['hours']),f"{item['tyres']:,}",f"{item['estimated_kg']/1000:,.3f}",fmt(item['rate']),fmt(item['tonnes_rate'])])
        story += [table(details,[width*.19,width*.15,width*.14,width*.17,width*.18,width*.17])]
        story += [p(item['day']+': '+item['status']) for item in running['days'] if not item['matched']]
        if running['average_running_hours_per_shift'] is not None:
            story.append(p(f"Average per matched shift: {running['average_running_hours_per_shift']:.2f} running hours; {running['average_tyres_per_shift']:,.1f} tyres; {('unavailable' if running['average_tonnes_per_shift'] is None else format(running['average_tonnes_per_shift'], ',.3f'))} estimated tonnes. Weekly throughput is total matched output divided by total matched running hours, not the mean of daily rates."))
        story.append(p('Checked closing meter less opening/prior working-shift meter. Missing or unchecked readings and unfinished shifts are not treated as zero. No-count gaps are not running-hour measurements.'))
    oee=r.get('oee',{})
    if oee:
        story.append(heading('Meter-based shredder OEE'))
        story.append(p('OEE uses class-based EPU weight estimates, not scale measurements. Quality is assumed to be 100% because rejects are not recorded. Availability uses checked meter run hours divided by planned production time; regular shift length and breaks come from OEE settings. Weekday overtime requires planned minutes in the shift record. Weekends are excluded from OEE.'))
        pct=lambda n:'Pending' if n is None else f'{n:.1%}'
        story.append(table([['OEE','Availability','Performance','Quality','Ideal t/h','Breaks','Matched shifts'],
            [pct(oee.get('oee')),pct(oee.get('availability')),pct(oee.get('performance')),pct(oee.get('quality')),
             'Unset' if oee.get('ideal_tonnes_per_hour') is None else f"{oee['ideal_tonnes_per_hour']:.3f}",('Unset' if oee.get('break_minutes') is None else str(oee['break_minutes'])+' min'),f"{oee['matched_shifts']}/{oee['expected_shifts']}"]],
            [width*.15,width*.15,width*.15,width*.12,width*.14,width*.13,width*.16]))
        details=[['Shift date','OEE','Availability','Performance','Quality','Est. tonnes','Status']]
        for item in oee.get('days',[]):
            details.append([item['day'],pct(item['oee']),pct(item['availability']),pct(item['performance']),pct(item['quality']),
                f"{item['estimated_tonnes']:.3f}",item['status']])
        if len(details)>1:story.append(table(details,[width*.14,width*.11,width*.14,width*.14,width*.11,width*.14,width*.22]))
    feed=r.get('feed_oee',[])
    if feed:
        from production_support import feed_oee_text
        story += [heading('Estimated conveyor feed OEE'),
            p('No shredder meter required. Deductions are observed no-count gaps of 10 minutes or more. Camera outages, pauses and unobserved minutes are excluded from the estimate; less than 90% coverage leaves OEE pending. No feed does not prove the conveyor stopped.'),
            table([['Date','Feed OEE','Feed h','No feed min','Unknown min']]+[
                [x['day'],'Pending' if x['oee'] is None else f"{x['oee']:.1%}",f"{x['feed_minutes']/60:.2f}",f"{x['no_feed_minutes']:.0f}",f"{x['unknown_minutes']:.0f}"] for x in feed],[width*.22,width*.18,width*.20,width*.20,width*.20])]
        story.extend(p(x['day']+': '+feed_oee_text(x)) for x in feed)
    story += [heading('Daily production weight'),table([['Date','Tyres','Estimated kg','Estimated tonnes']]+[[x['date'],'Upcoming' if x['future'] else x['count'],'—' if x['future'] else totals(x['types'])['total_kg'],'—' if x['future'] else f"{totals(x['types'])['total_kg']/1000:,.3f}"] for x in r['weekdays']],[width*.28,width*.2,width*.26,width*.26])]
    if r.get('activity'):
        story += [heading('Production activity timeline'),p('Green/activity: counts recorded. No counts observed: telemetry exists but no tyres counted. Camera issue: stale preview observed. Unobserved: no health history available. None establishes the reason for conveyor downtime.'),table([['Brisbane period','Tyres','Observation']]+[[slot['start'][:10]+' '+slot['start'][11:16]+'–'+slot['end'][11:16],slot['count'],slot['state']] for slot in r['activity']],[width*.45,width*.15,width*.40])]
    if r['no_count_gaps']:
        story.append(table([['Count gap starts (Brisbane)','Ends','Minutes']]+[[datetime.fromisoformat(g['start']).strftime('%d %b %H:%M:%S'),datetime.fromisoformat(g['end']).strftime('%d %b %H:%M:%S'),f"{g['minutes']:.1f}"] for g in r['no_count_gaps']],[width*.43,width*.42,width*.15]))
    if r['supervisors']:
        rows=[['Incident / Brisbane time','Status / supervisor','Reason / comments']]
        for s in r['supervisors']:rows.append([s['incident_id']+'\n'+s['started_brisbane'],s['status']+'\n'+str(s.get('supervisor') or 'Unassigned'),str(s.get('reason') or 'Awaiting reply')+'\n'+str(s.get('comments') or '')])
        story.append(table(rows,[width*.31,width*.25,width*.44]))
    else:story.append(p('No supervisor incident records for this period.'))
    story +=[heading('Foreign-object alerts - trial model'),p(f"{len(r['alarms'])} recorded live OAK alerts. These are model alerts, not confirmed foreign objects. Test alerts are excluded; zero records do not establish that monitoring was enabled.")]
    if r['alarms']:story.append(table([['Brisbane time','Object','Confidence']]+[[local_stamp(a['timestamp']).strftime('%d %b %Y %H:%M:%S'),a['object'],f"{a['confidence']:.0%}"] for a in r['alarms']],[width*.4,width*.4,width*.2]))
    if r['alarms']:
        story += [PageBreak(),heading('Foreign-alert snapshots'),p('Detection evidence with event timestamps in Brisbane (UTC+10). Alerts may include false detections; use alert reviews to confirm them.')]
        for index,alert in enumerate(r['alarms'],1):
            caption=p(f"Alert {index} | {local_stamp(alert['timestamp']).strftime('%d %b %Y %H:%M:%S')} Brisbane (UTC+10) | {alert['object']} | Confidence {alert['confidence']:.0%}")
            data=alert_snapshot(r,alert)
            if data is None:
                story.extend([caption,p('Snapshot unavailable (not saved, missing or unreadable).')])
            else:
                picture=Image(data)
                scale=min(width/picture.imageWidth,240/picture.imageHeight)
                picture.drawWidth=picture.imageWidth*scale;picture.drawHeight=picture.imageHeight*scale
                story.append(KeepTogether([caption,picture,Spacer(1,12)]))
    if r['unreadable_incidents']:story.append(p(f"{r['unreadable_incidents']} incident files could not be read; review the local incident folder."))
    story +=[heading('Recorded footage and audit trail'),p(f"{len(r['recordings'])} matching timestamped MP4 files found in the recording folder. Use the report times to review the corresponding footage; file presence does not verify continuous coverage."),p('Recording references: '+(', '.join(r['recordings'][:8]) or 'None found.'))]
    if len(r['recordings'])>8:story.append(p('Full recording reference list is included in the CSV.'))
    story.append(p('This report uses stored production counts. Camera uptime is not measured by this report. Review labels and recorded footage to support ongoing model improvements.'))
    doc.build(story,onFirstPage=page,onLaterPages=page)

def build_briefing(db,source,output_dir,now=None,weekly=False,incidents_dir=None,recordings_dir=None,logo=None):
    with _LOCK:
        r=collect(db,source,now,weekly,incidents_dir,recordings_dir)
        out=Path(output_dir);out.mkdir(parents=True,exist_ok=True)
        stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        stem=f"TyreTrack_{'Weekly' if weekly else 'Daily'}_{r['start'][:10]}_{stamp}"
        paths={ext:out/(stem+'.'+ext) for ext in ('pdf','csv','json')}
        for ext,writer in [('pdf',lambda path:write_pdf(r,path,logo)),('csv',lambda path:write_csv(r,path)),('json',lambda path:Path(path).write_text(json.dumps(r,indent=2),encoding='utf-8'))]:
            tmp=paths[ext].with_suffix('.'+ext+'.tmp')
            try:writer(tmp);os.replace(tmp,paths[ext])
            finally:
                if tmp.exists():tmp.unlink()
        return r,paths

def make_email(settings,r,paths,snapshot=None):
    sender,password,recipient=settings
    msg=EmailMessage();msg['From']=sender;msg['To']=recipient
    msg['Subject']=f"TYRECYCLE / OZCOM | {'Weekly' if r['weekly'] else 'Daily'} production | {r['start'][:10]} | {r['total']:,} tyres"
    msg.set_content('TYRECYCLE / OZCOM - TYRETRACK\n\n'+commentary(r)+f"\n\nEstimated weight: {r['weight']['total_kg']:,} kg / {r['weight']['total_kg']/1000:,.3f} tonnes\nEPU: {r['weight']['total_epu']:,}\nScheduled-window average: {r['average_hour']:.1f} tyres/hour\n\nOpen the attached PDF for charts, operational review and timestamped foreign-alert snapshots, or the CSV in Excel.\nWeights are classification estimates. Times are Brisbane UTC+10.")
    html=f'<html><body style="font-family:Arial;color:#10283c"><h1 style="color:#008b85">TYRECYCLE / OZCOM</h1><h2>{"Weekly" if r["weekly"] else "Daily"} production briefing</h2><p>{escape(commentary(r))}</p><table cellpadding="14" style="background:#edf5f8"><tr><td><b>{r["total"]:,}</b><br>TYRES</td><td><b>{r["weight"]["total_kg"]:,} kg / {r["weight"]["total_kg"]/1000:,.3f} t</b><br>ESTIMATED WEIGHT</td><td><b>{r["weight"]["total_epu"]:,}</b><br>EPU</td></tr></table><p><b>Attached:</b> PDF charts, management review and timestamped foreign-alert snapshots; CSV for Excel.</p><p>Brisbane UTC+10. Weights are class-based estimates.</p></body></html>'
    msg.set_content(msg.get_content()+'\n\n'+class_summary_text(r))
    html=html.replace('<p><b>Attached:</b>',class_summary_html(r)+'<p><b>Attached:</b>')
    adjustment_text=('Reviewed total unavailable: adjustment records could not be read.' if r.get('adjustment_error') else f"Original recorded count {r['total']:,} + confirmed missed {r.get('confirmed_missed',0):,} = reviewed total {r.get('reviewed_total',r['total']):,}. See PDF for reviewer and reason.")
    msg.set_content(msg.get_content()+'\n'+adjustment_text)
    html=html.replace('</body>','<p>'+escape(adjustment_text)+'</p></body>')
    from monthly_forecast import report_text
    projection_text=report_text(r)
    msg.set_content(msg.get_content()+'\n\n'+projection_text)
    html=html.replace('</body>', '<div style="background:#102d3b;color:#66eddb;padding:18px;font-size:22px;font-weight:bold">'+escape(projection_text).replace('\n','<br>')+'</div></body>')
    if snapshot and Path(snapshot).is_file():
        captured=datetime.fromtimestamp(Path(snapshot).stat().st_mtime,BRISBANE).strftime('%d %b %Y %H:%M:%S Brisbane')
        html=html.replace('</body>',f'<p>Dashboard captured {captured}:</p><img src="cid:dashboard_snapshot" alt="Dashboard reference" style="width:100%;max-width:900px;height:auto"></body>')
    html=html.replace('</body>', '<p><b>Production activity timeline:</b> included in the attached PDF and CSV. Count gaps alone do not establish conveyor downtime.</p></body>')
    html=html.replace('</body>', '<h3>Estimated weight by tyre class</h3><img src="cid:weight_mix" alt="Estimated weight by class in kilograms" style="width:100%;max-width:620px"><p>Passenger 8 kg / 1 EPU; Standard SUV 12 kg / 1.5 EPU; Heavy 4x4 16 kg / 2 EPU. Historical combined SUV/4x4 and full-size truck records retain their previous factors. Size estimates are provisional.</p></body>')
    msg.add_alternative(html,subtype='html')
    msg.get_body(preferencelist=('html',)).add_related(weight_chart_png(r),maintype='image',subtype='png',cid='<weight_mix>',disposition='inline',filename='Estimated_Weight_By_Class.png')
    for ext,mime in [('pdf',('application','pdf')),('csv',('text','csv'))]:msg.add_attachment(Path(paths[ext]).read_bytes(),maintype=mime[0],subtype=mime[1],filename=Path(paths[ext]).name)
    if snapshot and Path(snapshot).is_file():
        msg.get_body(preferencelist=('html',)).add_related(Path(snapshot).read_bytes(),maintype='image',subtype='png',cid='<dashboard_snapshot>',disposition='inline',filename='TyreTrack_Dashboard.png')
    return msg

def send_briefing(settings,r,paths,snapshot=None,logger=lambda s:None,smtp_factory=None):
    if not settings:return False
    import smtplib
    try:
        msg=make_email(settings,r,paths,snapshot)
        with (smtp_factory or smtplib.SMTP_SSL)('smtp.gmail.com',465,timeout=20) as smtp:
            smtp.login(settings[0],settings[1]);smtp.send_message(msg)
        logger('Gmail accepted management briefing: '+msg['Subject']);return True
    except Exception as exc:logger(f'Management briefing email failed: {type(exc).__name__}: {exc}');return False


def smoke_report():
    """Verify packaged PDF/font support with an isolated empty fixture, no SMTP."""
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        db=Path(folder)/'smoke.db'
        with closing(sqlite3.connect(db)) as con:
            con.execute('CREATE TABLE counts(ts TEXT,metric_utc REAL,source TEXT,tyre_type TEXT)')
            con.commit()
        r,paths=build_briefing(db,'smoke',folder,datetime(2026,10,26,17,5,tzinfo=BRISBANE))
        assert weight_chart_png(r).startswith(b'\x89PNG')
        assert paths['pdf'].read_bytes().startswith(b'%PDF-')
        assert paths['csv'].stat().st_size>0


def weight_chart_png(r):
    """Small dependency-free chart for email, same kg values as PDF/CSV."""
    from PIL import Image, ImageDraw, ImageFont
    import reportlab
    font=ImageFont.truetype(str(Path(reportlab.__file__).parent/"fonts"/"Vera.ttf"),15)
    import io
    image=Image.new('RGB',(740,max(230,55*len(report_classes(r))+35)),'white');d=ImageDraw.Draw(image)
    total=r['weight']['total_kg'];angle=-90
    for i,(key,name,colour) in enumerate(report_classes(r)):
        value=r['weight']['weights'].get(key,0);span=360*value/total if total else 0
        if span:d.pieslice((10,10,220,220),angle,angle+span,fill=colour)
        angle+=span;y=35+i*55
        d.rectangle((245,y,258,y+13),fill=colour)
        d.text((270,y),f"{name}: {value:,} kg ({value/total*100 if total else 0:.1f}%)",fill='#10283c',font=font)
    if not total:d.text((40,110),'No assigned weight',fill='#10283c',font=font)
    d.text((245,image.height-25),f'Total estimated weight: {total:,} kg',fill='#10283c',font=font)
    out=io.BytesIO();image.save(out,format='PNG');return out.getvalue()
