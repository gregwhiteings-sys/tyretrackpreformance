"""Thresholds, perspective, rejection, freshness and fractional EPU; no AI inference."""
import unittest
from dataclasses import replace
from belt_width_assist import BeltSettings
from three_class_size import ThreeClassSizer,classify_diameter
from tyre_weight import totals
class SizeTrialTest(unittest.TestCase):
 def measured(self,mm,cy=180,settings=None):
  s=ThreeClassSizer();c=settings or BeltSettings(width_mm=1180)
  from belt_width_assist import BeltWidthAssist
  a=BeltWidthAssist(c);l,r=a.edges(cy,640,360);bw=(r-l)*mm/c.width_mm;cx=(l+r)/2
  b=(cx-bw/2,cy-bw*.35,cx+bw/2,cy+bw*.35)
  for f in range(7):s.observe(1,b,[(1,b)],640,360,f,True,c)
  return s,b,c
 def test_boundaries(self):
  for mm,kind in [(679.9,'passenger'),(680,'standard_suv'),(759.9,'standard_suv'),(760,'heavy_4x4')]:self.assertEqual(classify_diameter(mm),kind)
 def test_perspective_and_disabled_legacy_setting(self):
  for mm,kind in [(632,'passenger'),(724,'standard_suv'),(776,'heavy_4x4')]:
   for y in [150,210,250]:
    s,_,_=self.measured(mm,y,BeltSettings(enabled=False))
    d=s.decision(1,6);self.assertAlmostEqual(d['diameter_mm'],mm);self.assertEqual(d['final_class'],kind)
 def test_unknown_stale_overlap_fallback(self):
  s,b,c=self.measured(780);self.assertEqual(s.decision(99,6)['final_class'],'passenger')
  self.assertTrue(s.decision(1,12)['size_passenger_default'])
  s.observe(1,b,[(1,b),(2,b)],640,360,7,True,c)
  d=s.decision(1,7);self.assertEqual(d['final_class'],'passenger');self.assertIsNone(d['diameter_mm'])
 def test_invalid_calibration_and_clipped(self):
  s,b,c=self.measured(780)
  s.observe(1,b,[(1,b)],640,360,7,True,replace(c,left_top=.9,right_top=.1))
  self.assertTrue(s.decision(1,7)['size_passenger_default'])
  s.observe(1,(0,150,150,240),[],640,360,8,True,c)
  self.assertTrue(s.decision(1,8)['size_passenger_default'])
 def test_weights_fraction_and_legacy_unchanged(self):
  v=totals({'passenger':1,'standard_suv':1,'heavy_4x4':1})
  self.assertEqual((v['total_count'],v['total_kg'],v['total_epu']),(3,36,4.5))
  v=totals({'4x4':1,'SUV':1,'truck':1})
  self.assertEqual((v['total_count'],v['total_kg'],v['total_epu']),(3,77,9))
if __name__=='__main__':unittest.main()
