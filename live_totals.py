"""Lightweight committed-count snapshot, independent of historical report work."""
from contextlib import closing
import sqlite3,time
from datetime import datetime,timedelta

def snapshot(db,source,now):
    begun=time.monotonic()
    start=now.replace(hour=5,minute=0,second=0,microsecond=0)
    end=now.replace(hour=17,minute=5,second=0,microsecond=0)
    stop=min(max(now,start),end)
    # Weekends have no scheduled production window; any live counts then are overtime.
    if now.weekday() >= 5:
        stop=start
    hour=now.replace(minute=0,second=0,microsecond=0)
    types={};hour_count=0
    out_of_shift_today=0
    day_start=now.replace(hour=0,minute=0,second=0,microsecond=0)
    query_end=min(now,day_start+timedelta(days=1))
    with closing(sqlite3.connect(db,timeout=3)) as con:
        con.execute('BEGIN')
        all_time, first_epoch, last_epoch, first_legacy, last_legacy = con.execute(
            """SELECT COUNT(*), MIN(metric_utc), MAX(metric_utc),
                      MIN(CASE WHEN metric_utc IS NULL THEN date(substr(ts, 1, 10)) END),
                      MAX(CASE WHEN metric_utc IS NULL THEN date(substr(ts, 1, 10)) END)
               FROM counts WHERE source=?""", (source,)
        ).fetchone()
        dates = [day for day in (first_legacy, last_legacy) if day]
        for epoch in (first_epoch, last_epoch):
            if epoch is not None:
                dates.append(datetime.fromtimestamp(epoch, now.tzinfo).date().isoformat())
        # Count out-of-shift tyres separately in Brisbane local time: weekdays
        # outside 05:00–17:05, plus every weekend hour.
        rows=con.execute('SELECT metric_utc FROM counts WHERE source=? AND metric_utc>=? AND metric_utc<=?',
            (source,day_start.timestamp(),query_end.timestamp()))
        for (epoch,) in rows:
            event=datetime.fromtimestamp(epoch,now.tzinfo)
            minute=event.hour*60+event.minute
            scheduled=(event.weekday()<5 and 300<=minute<1025)
            if event.date()==now.date() and not scheduled:
                out_of_shift_today+=1
        # Legacy rows without epoch timestamps need the same local-day classification.
        rows=con.execute('SELECT ts FROM counts WHERE source=? AND metric_utc IS NULL AND substr(ts,1,10)=?',
            (source,now.date().isoformat()))
        for (ts,) in rows:
            try:
                event=datetime.fromisoformat(ts)
                if event.tzinfo is None:event=event.replace(tzinfo=now.tzinfo)
                event=event.astimezone(now.tzinfo)
                minute=event.hour*60+event.minute
                scheduled=(event.weekday()<5 and 300<=minute<1025)
                if event.date()==now.date() and event<=now and not scheduled:
                    out_of_shift_today+=1
            except (ValueError,TypeError,OverflowError,OSError):continue
        # Return one row per class, not every tyre in today's production history.
        rows=con.execute('SELECT tyre_type,COUNT(*),SUM(CASE WHEN metric_utc>=? THEN 1 ELSE 0 END) FROM counts WHERE source=? AND metric_utc>=? AND metric_utc<? GROUP BY tyre_type',
            (hour.timestamp(),source,start.timestamp(),stop.timestamp()))
        for kind,count,hour_n in rows:
            types[kind]=count
            if now<end:hour_count+=hour_n
        # Compatibility with old databases without epoch timestamps.
        rows=con.execute('SELECT ts,tyre_type FROM counts WHERE source=? AND metric_utc IS NULL AND ts>=? AND ts<?',
            (source,(start.date()-timedelta(days=1)).isoformat(),(end.date()+timedelta(days=2)).isoformat()))
        for ts,kind in rows:
            try:
                stamp=datetime.fromisoformat(ts)
                if stamp.tzinfo is None:stamp=stamp.replace(tzinfo=now.tzinfo)
                if not start<=stamp<stop:continue
            except (ValueError,TypeError,OverflowError,OSError):continue
            types[kind]=types.get(kind,0)+1
            if hour<=stamp and now<end:hour_count+=1
    ready=time.monotonic()
    return dict(day=now.date().isoformat(),hour=now.hour,daily=sum(types.values()),current_hour=hour_count,
                out_of_shift_today=out_of_shift_today,all_time=all_time,
                all_time_dates=(min(dates),max(dates)) if dates else None,types=types,
                read_ms=(ready-begun)*1000,ready_mono=ready)
