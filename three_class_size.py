"""Provisional belt-relative size classes; no extra AI, image writes or count events.
Diameter bands are an owner-authorised trial, not a construction/weight measurement.
"""
from dataclasses import replace, asdict
from belt_width_assist import BeltWidthAssist, BeltSettings

POLICY='belt-size-three-class-680-760-v1'
LABELS={'passenger':'Passenger','standard_suv':'Standard SUV','heavy_4x4':'Heavy 4x4 / light truck'}

def classify_diameter(mm):
    if mm is None:return 'passenger'
    return 'passenger' if mm<680 else 'standard_suv' if mm<760 else 'heavy_4x4'

class ThreeClassSizer:
    def __init__(self):
        self.assist=None
    def observe(self,ident,box,boxes,width,height,frame,confident,settings):
        settings=replace(settings,enabled=True,observe_only=True)
        if self.assist is None or self.assist.settings!=settings:self.assist=BeltWidthAssist(settings)
        self.assist.observe(ident,box,boxes,width,height,frame,confident)
    def decision(self,ident,frame):
        e=self.assist.evidence(ident,frame) if self.assist else None
        # Crops outside a plausible diameter range cannot establish a size class.
        mm=e['diameter_mm'] if e else None
        if mm is not None and not 450<=mm<=1000:e=None;mm=None
        kind=classify_diameter(mm)
        c=self.assist.settings if self.assist else BeltSettings()
        return dict(final_class=kind,size_candidate=kind,assisted_class=kind,
            diameter_mm=mm,belt_fraction=mm/c.width_mm if mm is not None else None,
            size_passenger_default=mm is None,evidence_observations=e['observations'] if e else 0,
            size_policy=POLICY,calibration=asdict(c),classification_is_estimate=True,
            passenger_upper_mm=680,suv_upper_mm=760,
            fallback_reason='No stable, current, unobstructed measurement' if mm is None else '',
            boundary_distance_mm=min(abs(mm-680),abs(mm-760)) if mm is not None else None)
    def forget(self,ident):
        if self.assist:self.assist.forget(ident)
    def reset(self):
        if self.assist:self.assist.reset()
