import unittest
from buds import address,transact,frame,MODES,EQ

class Device:
    def __init__(self,fail=False):
        self.buffer=b''
        self.sent=[]
        self.fail=fail
    def settimeout(self,t): pass
    def sendall(self,d):
        self.sent.append(d)
        if self.fail=='drop': return
        c=int.from_bytes(d[4:6],'little')
        data=bytes([3,1,80,2,178,3,255]) if c==262 else b''
        self.buffer+=frame(0x8001,2,b'')+frame(c|32768,d[6],bytes([int(self.fail and c!=262)])+data)
    def recv(self,n):
        b,self.buffer=self.buffer[:1],self.buffer[1:]
        return b

class Tests(unittest.TestCase):
    def test_commands(self):
        for label,code in zip([*MODES,*EQ],['0404090300010108','0404090300010102','0404090300010101','060409010000','060409010001','060409010002','060409010003']):
            s=Device()
            self.assertEqual(transact(s,8,label),{1:'80%',2:'50% +'})
            self.assertEqual(s.sent[0].hex(),'aa0700000601080000')
            self.assertEqual(s.sent[1].hex(),'aa'+('0a' if label in MODES else '08')+'0000'+code)
    def test_rejection(self):
        with self.assertRaises(RuntimeError): transact(Device(True),1,'Off')
    def test_disconnect(self):
        s=Device('drop')
        with self.assertRaises(ConnectionError): transact(s,1,'Off')
        self.assertEqual(len(s.sent),1)
    def test_address(self):
        self.assertEqual(address(0x112233445566).hex(),'200066554433221100000111000000000010800000805f9b34fb00000000')

if __name__=='__main__': unittest.main()
