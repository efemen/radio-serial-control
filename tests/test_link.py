"""python3 -m unittest discover tests   (from the repo root)"""
import os
import unittest

from radio_serial_control.link import Link


class LinkTest(unittest.TestCase):
    def setUp(self):
        self.r, self.w = os.pipe()
        self.link = Link(self.w)

    def tearDown(self):
        os.close(self.r)
        os.close(self.w)

    def test_send_format_and_clamp(self):
        self.link.send(roll=250.4, pitch=-5000, thr=0, yaw=1000)
        self.assertEqual(os.read(self.r, 100), b"S,1,250,-1000,0,1000\n")

    def test_telemetry_line(self):
        self.link.send()
        self.link.handle("T,500,1,0,5,0.120,-0.310,0.010,3.60,100,87,4,1", now=1e9)
        d = self.link.last
        self.assertEqual((d["seq"], d["age_ms"], d["gap_ms"], d["rqly"], d["rx"]), (1, 0, 50, 100, [87, 4, 1]))
        self.assertAlmostEqual(d["roll"], -0.31)
        self.assertEqual(len(self.link.rtts), 1)

    def test_full_line(self):
        self.link.handle("T,500,0,9999,5,0.120,-0.310,0.010,3.60,100,87,4,1,"
                         "1,0,11,22,-1024,44,1024,ANGL*,1.5,12,80,-60,9,25", now=0)
        d = self.link.last
        self.assertTrue(d["ctl"])
        self.assertFalse(d["alarm"])
        self.assertEqual(d["ch"], [11, 22, -1024, 44, 1024])
        self.assertEqual((d["fm"], d["capa"], d["batpct"], d["rss1"], d["rsnr"], d["tpwr"]),
                         ("ANGL*", 12, 80, -60, 9, 25))

    def test_old_ten_field_line_and_garbage(self):
        self.link.handle("T,500,0,9999,5,0,0,0,0,0", now=0)
        self.assertEqual(self.link.last["rx"], [0, 0, 0])
        self.link.handle("hello", now=0)
        self.link.handle("T,x,0,0,0,0,0,0,0,0", now=0)
        self.assertEqual((self.link.lines, self.link.bad), (1, 2))

    def test_poll_raises_when_device_gone(self):
        link = Link(self.r)
        os.close(self.w)
        self.w = os.open(os.devnull, os.O_WRONLY)  # so tearDown can close something
        with self.assertRaises(OSError):
            link.poll(0.1)


if __name__ == "__main__":
    unittest.main()
