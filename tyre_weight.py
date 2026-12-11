"""Owner-supplied per-tyre estimates; kilograms are independent of EPU factors."""
FACTORS={'passenger':(1,8),'4x4':(2,16),'truck':(5,45)}
NEW_FACTORS={'standard_suv':(1.5,12),'heavy_4x4':(2,16)}

def category(name):
    key=str(name).strip().lower()
    if key in NEW_FACTORS:return key
    if key in ('passenger','car','passenger tyre'):return 'passenger'
    if key in ('4x4','suv','suv/4x4','suv / 4x4'):return '4x4'
    if key in ('truck','truck tyre','truck tires','truck tyres'):return 'truck'
    return 'unknown'

def totals(rows,default_passenger=False):
    counts={key:0 for key in FACTORS};unknown=0
    for name,n in (rows.items() if hasattr(rows,'items') else rows):
        count=max(0,int(n));key=category(name)
        if key=='unknown':unknown+=count
        else:counts[key]=counts.get(key,0)+count
    if default_passenger:counts['passenger']+=unknown
    factors={**FACTORS,**NEW_FACTORS}
    weights={key:count*factors[key][1] for key,count in counts.items()}
    epu={key:count*factors[key][0] for key,count in counts.items()}
    return dict(counts=counts,weights=weights,epu=epu,total_count=sum(counts.values())+(0 if default_passenger else unknown),
                total_kg=sum(weights.values()),total_epu=sum(epu.values()),unknown=unknown)


def add_weight(record,kind):
    """Accumulate class weight alongside the exact same accepted count event."""
    key=category(kind)
    record['estimated_kg']=record.get('estimated_kg',0)+({**FACTORS,**NEW_FACTORS}.get(key,FACTORS['passenger'])[1])
    record['unknown_weight']=record.get('unknown_weight',0)+int(key=='unknown')

def weight_note(record,compact=False):
    if 'estimated_kg' not in record:return 'Est. weight —'
    kg=record['estimated_kg'];unknown=record.get('unknown_weight',0)
    value=(f'{kg/1000:,.1f} t' if kg>=1000 else f'{kg:,} kg') if compact else f'{kg:,} kg / {kg/1000:,.2f} t'
    return 'Est. '+value+(' *' if unknown else '')


def class_weight_summary(rows):
    """Per-class EPU weight groups for hourly displays and reports.

    Unknown classes use the same 8 kg / 1 EPU passenger default as live counts.
    """
    value=totals(rows)
    counts=value['counts'];weights=value['weights'];epu=value['epu']
    unknown=value['unknown']
    classes={
        'passenger':dict(label='Passenger',count=counts.get('passenger',0),kg=weights.get('passenger',0),epu=epu.get('passenger',0),kg_per_tyre=8,epu_per_tyre=1),
        'suv':dict(label='SUV',count=counts.get('standard_suv',0),kg=weights.get('standard_suv',0),epu=epu.get('standard_suv',0),kg_per_tyre=12,epu_per_tyre=1.5),
        '4x4':dict(label='4x4 / ute',count=counts.get('4x4',0)+counts.get('heavy_4x4',0),kg=weights.get('4x4',0)+weights.get('heavy_4x4',0),epu=epu.get('4x4',0)+epu.get('heavy_4x4',0),kg_per_tyre=16,epu_per_tyre=2),
        'truck':dict(label='Full-size truck',count=counts.get('truck',0),kg=weights.get('truck',0),epu=epu.get('truck',0),kg_per_tyre=45,epu_per_tyre=5),
        'unknown':dict(label='Unclassified (passenger default)',count=unknown,kg=unknown*8,epu=float(unknown),kg_per_tyre=8,epu_per_tyre=1),
    }
    total_kg=value['total_kg']+unknown*8
    total_epu=value['total_epu']+unknown
    return dict(classes=classes,total_kg=total_kg,total_epu=total_epu)


def hourly_epu_line(rows):
    """Compact two-line class weight summary for a dashboard hour tile."""
    v=class_weight_summary(rows)['classes']
    first=f"EPU kg · P {v['passenger']['kg']:,} · SUV {v['suv']['kg']:,}"
    second=f"4x4 {v['4x4']['kg']:,}"
    if v['truck']['count']:second+=f" · Truck {v['truck']['kg']:,}"
    if v['unknown']['count']:second+=f" · Other {v['unknown']['kg']:,}"
    return first+"<br>"+second


def hourly_epu_report(rows):
    """Text detail for an hourly email report, with class counts and EPU."""
    summary=class_weight_summary(rows);lines=[]
    for key in ('passenger','suv','4x4','truck','unknown'):
        item=summary['classes'][key]
        if not item['count'] and key in ('truck','unknown'):continue
        note=' (passenger default)' if key=='unknown' and item['count'] else ''
        epu=f"{item['epu']:g}"
        lines.append(f"{item['label']}: {item['count']:,} tyres × {item['kg_per_tyre']:g} kg = {item['kg']:,} kg; {epu} EPU{note}")
    lines.append(f"TOTAL EPU WEIGHT: {summary['total_kg']:,} kg; {summary['total_epu']:g} EPU")
    lines.append("EPU weights are class-based calculations, not scale readings.")
    return "\n".join(lines)
