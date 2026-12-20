"""Check the completion algebra independently from the path and book scorers."""
import csv
import json
import unittest
from pathlib import Path

import numpy as np
from tools.timing_review import missing as m
from tools.timing_review.challenge_missing import conditional


class Completion(unittest.TestCase):
    def test_strata_boundary(self):
        np.testing.assert_array_equal(m.strata(np.array([0,59999999,60000000,119999999,120000000])),[0,0,1,1,2])

    def test_ownership(self):
        a=np.array([[11,1,1,22,1],[22,1,0,22,1],[33,-1,0,33,1]])
        _,_,ids,extra=m.ownership(a,np.zeros(3))
        self.assertEqual(ids.tolist(),[0])
        self.assertEqual(extra.tolist(),[2,3])
        with self.assertRaises(ValueError):
            m.ownership(a,np.arange(3))
        a[0,3]=19
        with self.assertRaises(ValueError):
            m.ownership(a,np.zeros(3))

    def test_broken_slots(self):
        a=np.array([[11,1,1,22,1]]*4+[[22,1,0,22,1]])
        with self.assertRaises(ValueError):
            m.ownership(a,np.zeros(5))

    def test_fallback(self):
        x=np.array([[[1.,2.]],[[0.,0.]]])
        p=m.means(x,np.array([[[0.,0.]],[[3.,3.]]]),np.array([[[2.]],[[3.]]]))
        np.testing.assert_allclose(p,[[[.5,1]],[[.5,1]]])
        with self.assertRaises(ValueError):
            m.means(x,x,x)

    def test_known_missing_and_undrawn(self):
        # Three shocks, one unscored. Four controls, one unscored. Five missing slots.
        a=np.array([[1],[0],[-1]])
        b=np.array([[1],[0],[-1],[1]])
        owner=np.array([0,0,1,2])
        start,low,high,obs,strict,_,co,_=m.surfaces(a,b,owner,np.array([1,2,2]),
            np.zeros(3,int),np.zeros(4,int),np.arange(3),np.ones((1,3)))
        self.assertAlmostEqual(start.item(),100*(.5-2/3))
        self.assertAlmostEqual(obs.item(),start.item())
        self.assertAlmostEqual(low.item(),100*(1/3-8/9))
        self.assertAlmostEqual(high.item(),100*(2/3-2/9))
        self.assertAlmostEqual(strict.item(),100*(.5-(2+2/3+5)/9))
        self.assertAlmostEqual(co["base"][0]+co["shock"][0]-co["control"][0]*.5,
                               100*(2/3-2.5/9))

    def test_selection(self):
        a=np.array([1,-1,0,-1])
        b=np.array([0,-1,0,1])
        r=conditional(a,b,np.array([0,0,1,3]),np.array([True,True,True,False]),
                    np.ones(4,bool),np.arange(4))
        self.assertEqual(r['shocks'],2)
        self.assertEqual(r['no_prior'],1)
        self.assertEqual(r['no_eligible_control'],1)
        self.assertAlmostEqual(r['worst_pp'][0],25)

    def test_first_on_grid(self):
        self.assertEqual(m.first([.1,0,-.1],[0,5,10]),5)
        self.assertIsNone(m.first([1],[0]))


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.x=json.loads((m.OUT/'missing.json').read_text())
        cls.daily=json.loads((m.OUT/'missing-days.json').read_text())

    def test_every_point_independently(self):
        d=self.x
        for i in range(len(d['offsets_ms'])):
            n=sum(r['shocks'] for r in d['strata'].values())
            for j,pc in enumerate(d['severity_pct']):
                total=0
                for r in d['strata'].values():
                    a,b=r["shock_hits"][i],r["control_hits"][i]
                    u,v=r["unknown_shocks"][i],r["unknown_controls"][i]
                    ps=a/(r["shocks"]-u)*(1-pc/100)
                    pq=b/(r["controls"]-v)*(1-pc/100)+pc/100
                    total+=a+u*ps-(b+(v+r["undrawn"])*pq)/3
                self.assertAlmostEqual(total*100/n,d["grid"][i][j][0],places=5)
                self.assertEqual(d["grid"][i][j][0],self.daily["grid"][i][j][0])

    def test_edge_cases(self):
        d=self.x
        for i in range(121):
            t=np.array(d["grid"][i])
            self.assertTrue(np.all(np.diff(t[:,0])<=0))
            self.assertTrue(np.all(t[:,1]<=t[:,0]))
            self.assertTrue(np.all(t[:,2]>=t[:,0]))
            self.assertEqual(t[-1,0],d["worst_pp"][i])
        self.assertEqual(d["zero"]["published_low"][0],d["grid"][60][-1][0])
        self.assertEqual(d['first_lower_includes_zero_pct'][60],80)
        self.assertEqual(d['first_nonpositive_pct'][60],95)
        self.assertLess(self.daily['grid'][80][10][1],0)
        self.assertGreater(d['grid'][80][10][1],0)

    def test_csv_matches_cube(self):
        with (m.OUT/'missing.csv').open() as f:
            rows=list(csv.reader(f))[1:]
        self.assertEqual(len(rows),2541)
        for x in rows:
            i,j=(300+int(x[0]))//5,int(x[1])//5
            self.assertEqual(list(map(float,x[2:5])),self.x["grid"][i][j])

    def test_independent_tape_scoring(self):
        self.assertEqual(self.daily['original_cells_verified'],(12642+37272)*121)
        self.assertEqual(self.daily['labels_changed'],85)
        self.assertLess(self.daily['max_effect_change_pp'],.008)
        self.assertEqual(self.daily["baseline_restriction"]["shocks"],8952)

