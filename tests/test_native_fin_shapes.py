import unittest
from math import atan2, degrees, dist

from modern_datcom.native_preview import read_cases
from modern_datcom.native_shape_panels import display_panels
from modern_datcom.gui.shape_3d import section_faces, surface_faces


class FinShapeTests(unittest.TestCase):
    deck = """DIM M
 $SYNTHS XV=3., ZV=.2, XVF=4., ZVF=-.1$
 $VTPLNF TYPE=1., CHRDR=2., CHRDTP=1., SSPN=2., SSPNE=1.5,
  SAVSI=0., CHSTAT=.25, TWISTA=8.$
 $VFPLNF TYPE=1., CHRDR=2., CHRDTP=1., SSPN=2., SSPNE=1.5,
  SAVSI=0., CHSTAT=.25, TWISTA=-8.$
NEXT CASE
"""

    def read(self, deck):
        case = read_cases(deck)[0]
        model = case.preview()
        return (model,*display_panels(case,model))

    def test_placement_heading_and_units(self):
        for card, direction in (("",1),(", VERTUP=.FALSE.",-1)):
            for unit, scale in (("M",1),("FT",.3048),("CM",.01),("IN",.0254)):
                model,panels,issues = self.read(self.deck.replace("DIM M","DIM "+unit).replace("XV=3.","XV=3."+card))
                self.assertFalse(issues)
                for p,z,sign in zip(panels,(.2,-.1),(direction,-direction)):
                    for vertex, span in zip(p.points,(.5,2,2,.5)):
                        self.assertAlmostEqual(p.world(vertex)[2], (z+span*sign)*scale)
                    self.assertAlmostEqual(dist(p.points[0],p.points[3]),1.75*scale)
                    self.assertAlmostEqual(dist(p.points[1],p.points[2]),scale)

    def test_twist_about_fixed_quarter_chord_and_mirror(self):
        for sign in (-1,1):
            panel=((0.,.5*sign,0.),(1.,2*sign,0.),(2.,2*sign,0.),(2.,.5*sign,0.))
            for twist in (-12.,12.):
                vertices={v for face in section_faces(panel,None,twist) for v in face}
                for y, fraction, quarter in ((.5*sign,.25,.5),(2*sign,1.,1.25)):
                    row=sorted(v for v in vertices if v[1]==y)
                    le,te=row[0],row[-1]
                    self.assertAlmostEqual(degrees(atan2(le[2]-te[2],te[0]-le[0])),twist*fraction)
                    self.assertAlmostEqual(.75*le[0]+.25*te[0],quarter)
                    self.assertAlmostEqual(.75*le[2]+.25*te[2],0)

    def test_each_vertical_section_in_its_own_plane(self):
        model, panels, issues = self.read(self.deck.replace("TWISTA=8.","TWISTA=0.").replace("TWISTA=-8.","TWISTA=0."))
        a=((0,0,0,0),(.5,.1,.5,-.04),(1,0,1,0))
        b=((0,0,0,0),(.5,.03,.5,-.02),(1,0,1,0))
        faces=list(surface_faces(model,{"vertical":a,"ventral":b},panels))
        for key,z,extent in (("vertical",2.2,(-.1,.04)),("ventral",-2.1,(-.02,.03))):
            ys=[v[1] for part,face in faces if part==key for v in face if abs(v[2]-z)<1e-9]
            self.assertAlmostEqual(min(ys),extent[0])
            self.assertAlmostEqual(max(ys),extent[1])

    def test_partial_input_only_drops_affected_fin(self):
        for broken in ("CHRDR=-1.","CHRDR=garbage","CHRDR=1.E999"):
            _,panels,issues=self.read(self.deck.replace("CHRDR=2.",broken,1))
            self.assertEqual([p.part for p in panels],["ventral"])
            self.assertIn("垂直尾翼未描画",issues[0])

    def test_vertical_twist_rotates_tip_sections_in_opposite_local_frames(self):
        model,panels,_=self.read(self.deck.replace("TWISTA=-8.","TWISTA=8."))
        faces=list(surface_faces(model,None,panels))
        for key,z,sign in (("vertical",2.2,1),("ventral",-2.1,-1)):
            tip=sorted({v for part,face in faces if part==key for v in face if abs(v[2]-z)<1e-9})
            le,te=tip[0],tip[-1]
            self.assertAlmostEqual(degrees(atan2(sign*(te[1]-le[1]),te[0]-le[0])),8.)
