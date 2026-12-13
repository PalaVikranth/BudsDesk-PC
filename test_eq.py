import unittest,tempfile
from unittest.mock import patch
from pathlib import Path
import buds

class EQTests(unittest.TestCase):
    def test_create_then_edit(self):
        profiles={}
        current=0
        actions=[]
        def request(s,cmd,seq,data):
            nonlocal current
            if cmd==0x122:
                return bytes([len(profiles)])+b''.join(profiles.values())
            if cmd==0x418:
                actions.append(data[0])
                k=data[3] or 4
                profiles[k]=bytes([1,250,6,k])+data[4:]
                return bytes([k])
            if cmd==0x406:
                current=data[0]
                return b''
            if cmd==0x10f: return bytes([current])
            self.fail()
        with patch.object(buds,'request',request):
            buds.apply_eq(None,254,[-6,-3,0,2,3,6])
            self.assertEqual(profiles[4][-18:].hex(),'3200fafa00fde80300a00f02401f03803e06')
            buds.apply_eq(None,30,[0]*6)
        self.assertEqual(actions,[1,2])
        self.assertEqual(current,4)
    def test_slots(self):
        data=b'\x03'+b''.join(bytes([0,250,6,k,1,65,6])+b''.join(buds.struct.pack('<Hb',f,0) for f in buds.FREQ) for k in (4,5,6))
        with patch.object(buds,'request',return_value=data) as req:
            with self.assertRaisesRegex(ValueError,'full'): buds.apply_eq(None,0,[1]*6)
            self.assertEqual(req.call_count,1)
    def test_bad_response(self):
        with self.assertRaises(ValueError): buds.profiles(b'\x01\x00')
    def test_range(self):
        with self.assertRaises(ValueError): buds.apply_eq(None,0,[8]*6)
    def test_prefs(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(buds,'PREF',Path(folder)/'settings.json'):
            p=buds.Panel.__new__(buds.Panel)
            p.name,p.dark,p.gains='Vikki',True,[1,2,0,0,0,1]
            p.save()
            self.assertEqual(buds.load(),(p.name,p.dark,p.gains))
