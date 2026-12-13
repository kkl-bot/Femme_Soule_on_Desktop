"""The roaming pose, mouse target and recall effect share a contact line."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.assets import Assets, DEFAULT_ROOT
from src.roam import Pose
from src.scene import Walker


@unittest.skipUnless(DEFAULT_ROOT.is_dir(), "Requires local artwork in assets/")
class WalkerEdgeTests(unittest.TestCase):
    anchor = QPointF(240, 240)
    # Direction from the contact line towards the head.
    normals = {0: QPointF(0, -1), 90: QPointF(1, 0),
               180: QPointF(0, 1), 270: QPointF(-1, 0)}

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise unittest.SkipTest("Requires an offscreen Qt desktop")
        cls.assets = Assets()

    def setUp(self):
        self.walker = Walker(self.assets)
        self.addCleanup(self.walker.hide)

    def solid(self, image, offset):
        local = self.anchor - QPointF(self.walker.pos()) + offset
        pixel = local * image.devicePixelRatio()
        x, y = int(pixel.x()), int(pixel.y())
        self.assertTrue(image.rect().contains(x, y))
        return image.pixelColor(x, y).alpha() > 0

    def test_dip_stays_flush_and_horn_hits_follow_mirroring(self):
        w = self.walker
        for angle, normal in self.normals.items():
            tangent = QPointF(-normal.y(), normal.x())
            for scale in (.75, 1, 1.5):
                for right in (False, True):
                    with self.subTest(angle=angle, scale=scale, right=right):
                        w.present(self.anchor, scale, Pose(.08, 2.8, right, angle))
                        img = w.grab().toImage()
                        self.assertTrue(self.solid(img, normal * .5))
                        self.assertFalse(self.solid(img, normal * -.5))
                        self.assertEqual(w.hit(normal * -.5), "")
                        for x, visible in ((38, right), (-38, not right)):
                            pt = normal * (76 - w.pose.dip) + tangent * x
                            self.assertEqual(self.solid(img, pt * scale), visible)
                            self.assertEqual(w.hit(pt), "recall" if visible else "")

    def test_click_and_smoke_stay_on_the_same_side_of_the_edge(self):
        w = self.walker
        clicks = []
        w.clicked.connect(clicks.append)
        for angle, normal in self.normals.items():
            with self.subTest(angle=angle):
                w.present(self.anchor, 1, Pose(.17, 0, False, angle))
                pos = self.anchor - QPointF(w.pos()) + normal * 40
                QTest.mouseClick(w, Qt.LeftButton, pos=pos.toPoint())
                self.assertEqual(clicks, ["recall"])
                clicks.clear()
                bounds = w.geometry()
                w.present_smoke(self.anchor, 1, .12)
                self.assertEqual(w.geometry(), bounds)
                self.assertIsNone(w.actor)
                self.assertTrue(self.solid(w.grab().toImage(), normal * 72))
                self.assertEqual(w.hit(normal * 72), "")
