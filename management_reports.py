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

def feed_summary(r):
    """Weight valid shift scores by their observed target output, not by days."""
    shifts=r.get('feed_oee',[])
    usable=[x for x in shifts if x.get('oee') is not None]
    if not usable:
        if len(shifts)==1:return shifts[0]['status']
        return 'Pending: no shifts with enough usable data' if shifts else 'Not applicable: no weekday shift'
    if not r['weekly']:
        x=usable[0];return f"{x['oee']:.1%} estimated"+(' so far' if x.get('live') else '')
    target=sum((x['elapsed_minutes']-x['unknown_minutes'])*x['ideal']/60 for x in usable)
    if target<=0:return 'Pending: no observed production time'
    value=sum(x['estimated_tonnes'] for x in usable)/target
    return f"{value:.1%} estimated ({len(usable)} of {len(shifts)} shifts measured)"

def commentary(r):
    return (f"{'Final' if r['complete'] else 'So far'}: {r['total']:,} tyres / "
            f"{r['weight']['total_kg']/1000:,.3f} EPU tonnes. "
            f"Conveyor Feed OEE: {feed_summary(r)}.")

def projection_rows(r):
    rows=[['Period','Tyres','EPU tonnes']]
    for key, label in [('day','Today'),('week','This week'),('month','This month')]:
        data=(r.get('production_projections') or {}).get(key)
        if not data or not data.get('ready'):
            rows.append([label,'Not enough data','-'])
        else:
            closed=data['remaining_hours']<=0
            rows.append([label+(' (closed)' if closed else ' (projected)'),f"{data['projected_tyres']:,}",
                         f"{data['projected_tonnes']:,.3f}"])
    return rows

EPU_NOTE = 'EPU tonnes use tyre class weights, not a weighbridge.'
FEED_NOTE = ('Estimated from production versus the target during observed time. Unobserved time is excluded; '
             'below 90% coverage the score stays pending. No feed means no tyres counted for 10+ minutes '
             'while monitoring was working, not proof of a stop. Quality is assumed at 100%.')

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
        from production_support import feed_oee_text
        for item in r.get('feed_oee',[]):
            val=lambda key: item[key] if item.get(key) is not None else ''
            legacy_row(['FEED_OEE_SHIFT',item['day'],item['start'],item['end'],item['tyres'],'','','',
                '',item['estimated_tonnes']*1000,'',safe_csv(feed_oee_text(item)),
                item['estimated_tonnes'],item['feed_minutes']/60,'','','',
                val('availability'),val('performance'),val('quality'),val('oee')])
        for a in r.get('overlap_adjustments',[]):
            row('CONFIRMED_MISSED',start=a['stamp'],count=a['quantity'],types={a['tyre_type']:a['quantity']},details=f"Review {a['id']}; revision {a['revision']}; {a['reviewer']}; {a['notes']}")
        if r.get('automatic_overlap_added'):row('AUTOMATIC_OVERLAP_INCLUDED',r['start'][:10],count=r.get('automatic_overlap_added',0),details='Already included in PERIOD_TOTAL; Overlap correction assumes two tyres, adds one tyre using the passenger weight default. Do not add again.')
        if r.get('confirmed_missed') or r.get('adjustment_error'):row('REVIEWED_TOTAL',r['start'][:10],count=r.get('reviewed_total',''),details='Original recorded total plus confirmed missed adjustments; original counts/forecasts/charts retained. '+(r.get('adjustment_error') or ''))
        from monthly_forecast import forecast_text
        for period,projection in r.get('production_projections',{'month':r.get('monthly_forecast')}).items():
            if projection:
                legacy_row([period.upper()+'LY_PROJECTION' if period=='month' else period.upper()+'_PROJECTION',r['as_of'][:10],'','',projection['projected_tyres'] if projection['ready'] else '', '', '', '', '', round(projection['projected_tonnes']*1000,2) if projection['ready'] else '', '', safe_csv('Closed period: recorded total' if projection['ready'] and projection['remaining_hours']<=0 else forecast_text(projection)),projection['projected_tonnes'] if projection['ready'] else '', '', '', ''])
        for s in r['slots']:
            weight=class_weight_summary(s['types'])
            c=weight['classes']
            details=(f"EPU kg by class: Passenger {c['passenger']['kg']:,}; SUV {c['suv']['kg']:,}; "
                     f"4x4/ute {c['4x4']['kg']:,}; full-size truck {c['truck']['kg']:,}; "
                     f"unclassified passenger default {c['unknown']['kg']:,}. EPU total {weight['total_epu']:g}.")
            row('HOURLY',r['start'][:10],s['start'],s['end'],s['count'],s['types'],details=details,
                clock_rate=s['estimated_tonnes_per_clock_hour'] if s['estimated_tonnes_per_clock_hour'] is not None else '')
        for d in r['weekdays']:row('WEEKDAY',d['date'],count='' if d['future'] else d['count'],types=d['types'],details='Upcoming' if d['future'] else 'Production total')
        for g in r['no_count_gaps']:row('NO_COUNT_GAP',start=g['start'],end=g['end'],details=f"{g['minutes']:.1f} minutes; conveyor/camera availability not inferred")
        for s in r['supervisors']:row('SUPERVISOR',start=s['started_brisbane'],end=s.get('ended_brisbane') or '',details=' | '.join(str(s.get(k) or '') for k in ('incident_id','status','reason','supervisor','comments')))
        for a in r['alarms']:row('FOREIGN_ALERT',start=a['timestamp'],details=f"Foreign object; unconfirmed alert; confidence {a['confidence']:.3f}; {a['snapshot']}")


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
    styles=getSampleStyleSheet();styles.add(ParagraphStyle(name='BriefBody',fontName='Brief',fontSize=9,leading=11.5,textColor=navy,spaceAfter=4))
    styles.add(ParagraphStyle(name='BriefHeading',fontName='BriefBold',fontSize=13,leading=17,textColor=navy,spaceBefore=8,spaceAfter=5))
    def p(text):return Paragraph(escape(str(text)).replace('\n','<br/>'),styles['BriefBody'])
    def heading(text):return Paragraph(escape(text),styles['BriefHeading'])
    width=A4[0]-72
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
    def date_label(day):return datetime.fromisoformat(day).strftime('%a %d %b')
    def mins(x):
        n=round(x)
        return f'{n//60} h {n%60:02d} min' if n>=60 else f'{n} min'
    story=[heading(f"{start:%A %d %B %Y}" if not r['weekly'] else f"Week of {start:%d %B %Y}"),
           p(f"Recorded {start:%d %b %H:%M} to {end:%d %b %H:%M} Brisbane | {'Final' if r['complete'] else 'So far'}")]
    if r.get('demo'):story.insert(0,p('DEMONSTRATION DATA - not site production results.'))
    story += [table([['Tyres counted','EPU tonnes','Conveyor Feed OEE'],
                     [f"{r['total']:,}",f"{r['weight']['total_kg']/1000:,.3f}",feed_summary(r)]],
                    [width*.21,width*.23,width*.56]),p(EPU_NOTE)]
    feed=[['Shift','Feed OEE','Feed time','No feed','No data','Target t/h']]
    for x in r.get('feed_oee',[]):
        value=x.get('oee')
        feed.append([date_label(x['day']),f'{value:.1%}'+(' so far' if x.get('live') else '') if value is not None else x['status'],
                     mins(x['feed_minutes']) if x['elapsed_minutes']>x['unknown_minutes'] else '-',
                     mins(x['no_feed_minutes']) if x['elapsed_minutes']>x['unknown_minutes'] else '-',
                     mins(x['unknown_minutes']),f"{x['ideal']:g}" if x.get('ideal') is not None else '-'])
    story += [heading('Conveyor feed'),table(feed,[width*.14,width*.30,width*.14,width*.14,width*.14,width*.14]),p(FEED_NOTE)]
    week=[['Brisbane day','Tyres counted','EPU tonnes']]
    for x in r['weekdays']:
        week.append([date_label(x['date']),'Upcoming' if x['future'] else f"{x['count']:,}",
                     '-' if x['future'] else f"{totals(x['types'])['total_kg']/1000:,.3f}"])
    week.append(['Week total so far',f"{sum(x['count'] for x in r['weekdays'] if not x['future']):,}",
                 f"{sum(totals(x['types'])['total_kg'] for x in r['weekdays'] if not x['future'])/1000:,.3f}"])
    story += [heading('This week: recorded production'),table(week,[width*.40,width*.30,width*.30]),
              heading('Projections'), table(projection_rows(r),[width*.40,width*.30,width*.30]),
              p('Projected figures use the recorded pace and remaining scheduled time, not confirmed output. Closed periods show totals.')]
    pending=sum(x['status']!='COMPLETED' for x in r.get('supervisors',[]))
    alert_count=len(r.get('alarms',[]))
    story += [heading('What needs attention'),p(f"{pending} no-count {'reason' if pending==1 else 'reasons'} awaiting review | "
             f"{alert_count} {'Foreign object alert' if alert_count==1 else 'Foreign object alerts'} (not confirmed).")]
    confirmed=Counter(str(x.get('reason')).strip() for x in r.get('supervisors',[])
                      if x['status']=='COMPLETED' and x.get('reason'))
    if confirmed:
        story.append(p('Supervisor reasons: '+', '.join(f'{reason} ({count})' for reason,count in confirmed.most_common(3))+'.'))
    if r.get('adjustment_error'):
        story.append(p('Reviewed count unavailable. Recorded production figures above are unchanged.'))
    elif r.get('confirmed_missed'):
        story.append(p(f"Reviewed count: {r['reviewed_total']:,} including {r['confirmed_missed']:,} confirmed missed tyres. "
                       "Tables and forecasts use recorded counts."))
    story.append(p('See the CSV for the tyre-class breakdown, individual count gaps and supervisor notes.'))
    story += [PageBreak(),heading('Hourly production'+(' - combined across the week' if r['weekly'] else ''))]
    if r['weekly']:story.append(p('Each row adds the same time slot across the working week.'))
    hourly=[['Brisbane time','Tyres counted','EPU tonnes']]
    for x in r['slots']:
        if not x['minutes']:continue
        label=x['start']+' to '+x['end']
        if not x['completed']:label+=' (so far)'
        hourly.append([label,f"{x['count']:,}",f"{x['estimated_tonnes']:,.3f}"])
    if len(hourly)>1:
        hourly.append(['Total',f"{r['total']:,}",f"{r['weight']['total_kg']/1000:,.3f}"])
        story.append(table(hourly,[width*.46,width*.27,width*.27]))
    else:story.append(p('No production hours have elapsed in this report.'))
    if r.get('alarms'):
        story += [heading('Foreign object alerts'),p('Camera alerts are not confirmed foreign objects. Brisbane (UTC+10).')]
        for index,alert in enumerate(r['alarms'],1):
            caption=p(f"Alert {index} | {local_stamp(alert['timestamp']).strftime('%d %b %Y %H:%M:%S')} | Foreign object")
            data=alert_snapshot(r,alert)
            if data is None:story.extend([caption,p('Snapshot unavailable (not saved, missing or unreadable).')])
            else:
                picture=Image(data)
                scale=min(width/picture.imageWidth,200/picture.imageHeight)
                picture.drawWidth=picture.imageWidth*scale;picture.drawHeight=picture.imageHeight*scale
                story.append(KeepTogether([caption,picture,Spacer(1,10)]))
    if r.get('unreadable_incidents'):story.append(p(f"{r['unreadable_incidents']} alert records could not be read."))
    doc.build(story,onFirstPage=page,onLaterPages=page)

def export_summary(r):
    result={k:v for k,v in r.items() if k not in ('oee','running_hours')}
    result['alarms']=[dict(a,object='Foreign object') for a in r['alarms']]
    return result

def build_briefing(db,source,output_dir,now=None,weekly=False,incidents_dir=None,recordings_dir=None,logo=None):
    with _LOCK:
        r=collect(db,source,now,weekly,incidents_dir,recordings_dir)
        out=Path(output_dir);out.mkdir(parents=True,exist_ok=True)
        stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        stem=f"TyreTrack_{'Weekly' if weekly else 'Daily'}_{r['start'][:10]}_{stamp}"
        paths={ext:out/(stem+'.'+ext) for ext in ('pdf','csv','json')}
        for ext,writer in [('pdf',lambda path:write_pdf(r,path,logo)),('csv',lambda path:write_csv(r,path)),('json',lambda path:Path(path).write_text(json.dumps(export_summary(r),indent=2),encoding='utf-8'))]:
            tmp=paths[ext].with_suffix('.'+ext+'.tmp')
            try:writer(tmp);os.replace(tmp,paths[ext])
            finally:
                if tmp.exists():tmp.unlink()
        return r,paths

def make_email(settings,r,paths,snapshot=None):
    sender,password,recipient=settings
    msg=EmailMessage();msg['From']=sender;msg['To']=recipient
    msg['Subject']=f"TYRECYCLE / OZCOM | {'Weekly' if r['weekly'] else 'Daily'} production | {r['start'][:10]} | {r['total']:,} tyres"
    proj=projection_rows(r)[1:]
    period='Weekly' if r['weekly'] else 'Daily'
    lines=[f"TYRECYCLE / OZCOM | {period} production",commentary(r),EPU_NOTE,'',
           'Projections (closed periods show totals):',
           *(' | '.join(row) for row in proj), '',
           'The PDF has hourly figures and the week’s totals. CSV has more detail. All times Brisbane.']
    msg.set_content('\n'.join(lines))
    html=('<html><body style="font-family:Arial;color:#10283c">'+
          ''.join(f'<p>{escape(line)}</p>' for line in lines if line)+'</body></html>')
    msg.add_alternative(html,subtype='html')
    for ext,mime in [('pdf',('application','pdf')),('csv',('text','csv'))]:
        msg.add_attachment(Path(paths[ext]).read_bytes(),maintype=mime[0],subtype=mime[1],filename=Path(paths[ext]).name)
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
