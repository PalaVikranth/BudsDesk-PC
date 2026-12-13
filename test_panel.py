import unittest, tempfile, time
from unittest.mock import MagicMock,patch
import buds
from test_buds import Device

class Controls(unittest.TestCase):
    def test_session(self):
        root=MagicMock()
        d=Device()
        d.close=MagicMock()
        pending=[]
        def later(ms,fn):
            if ms in (80,2000): pending.append(fn)
        root.after.side_effect=later
        def finish():
            for _ in range(100):
                if not pending: break
                time.sleep(.005)
                pending.pop(0)()
            self.assertFalse(p.busy)
        with patch.object(buds,'connect',return_value=d),patch.object(buds,'tk') as tk:
            tk.Canvas.return_value.winfo_width.return_value=160
            p=buds.Panel(root)
            p.run('Off')
            self.assertFalse(d.sent)
            p.run(None)
            finish()
            self.assertEqual(p.levels[1],'80%')
            for key in [*buds.MODES,*buds.EQ]:
                p.run(key)
                finish()
                self.assertIn(key,p.last.values())
            p.refresh()
            finish()
            self.assertEqual(len(d.sent),16)
            p.check_case()
            finish()
            self.assertEqual(len(d.sent),21)
            self.assertEqual(p.retries,0)
            self.assertEqual(len(p.reports),10)
            p.show({3:'45% +'})
            p.show({1:'95%'})
            self.assertEqual(p.previous[0],'45%')
            p.disconnect()
            self.assertFalse(p.levels)
            self.assertFalse(p.last)
            d.close.assert_called_once()

class Case(unittest.TestCase):
    def test_charging(self):
        self.assertEqual(buds.reading(buds.battery(bytes([1,3,198]))[3]),('70%','Charging'))
    def test_no_flag(self):
        self.assertEqual(buds.reading(buds.battery(bytes([1,3,70]))[3]),('70%','Not charging'))
    def test_missing(self):
        for v in (0,255,127):
            self.assertNotIn(3,buds.battery(bytes([2,1,95,3,v])))
        self.assertEqual(buds.reading(None,('50%','11:34')),('50%','Last seen 11:34'))
        self.assertEqual(buds.reading(None),('—','Unavailable'))
    def test_full(self):
        self.assertEqual(buds.reading('100%'),('100%','Full'))
