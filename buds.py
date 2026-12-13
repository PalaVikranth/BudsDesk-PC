"""BudsDesk for Windows. Protocol reference in README.txt."""
import ctypes, socket, struct, uuid, subprocess, time, threading, queue, os
import tkinter as tk

MODES = {'Noise cancellation':8, 'Transparency':2, 'Off':1}
EQ = {'Nature Balance':0,'Bass Boost':1,'Clear Vocals':2,'Clear Bass':3}
SPP = uuid.UUID('00001101-0000-1000-8000-00805F9B34FB')

def discover():
    script = r"""
    $ErrorActionPreference='Stop'
    Get-PnpDevice -Class Bluetooth -PresentOnly | ForEach-Object {
      if ($_.FriendlyName -match 'T310' -and $_.InstanceId -match '^BTHENUM\\DEV_([A-F0-9]{12})\\') {
        $Matches[1]
      }
    }"""
    p=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],
                     capture_output=True,timeout=25,creationflags=subprocess.CREATE_NO_WINDOW)
    if p.returncode:
        raise RuntimeError('Windows could not list Bluetooth devices. Check Bluetooth settings.')
    found=set(p.stdout.decode('ascii').split())
    if not found:
        raise RuntimeError('No paired T310 found. Connect in Windows and check that its name contains T310.')
    if len(found)>1:
        raise RuntimeError('Multiple T310 entries found. Rename the other device in Windows and retry.')
    return int(found.pop(),16)

def address(mac):
    return struct.pack('<HQ16sI',32,mac,SPP.bytes_le,0)

def connect():
    addr=address(discover())
    ws=ctypes.WinDLL('Ws2_32.dll')
    ws.connect.argtypes=[ctypes.c_size_t, ctypes.c_char_p, ctypes.c_int]
    s=socket.socket(32,socket.SOCK_STREAM,3)
    try:
        if ws.connect(s.fileno(),addr,len(addr)):
            raise ctypes.WinError(ws.WSAGetLastError())
        return s
    except Exception:
        s.close()
        raise

def frame(cmd,seq,data):
    packet=struct.pack('<BBHBH',0,0,cmd,seq,len(data))+data
    if len(packet)>127:
        raise ValueError('Command too long')
    return bytes([170,len(packet)])+packet

def receive(s,deadline):
    def read(n):
        out=bytearray()
        while len(out)<n:
            remaining=deadline-time.monotonic()
            if remaining<=0:
                raise TimeoutError('No response. Close realme Link and reconnect.')
            s.settimeout(remaining)
            chunk=s.recv(n-len(out))
            if not chunk:
                raise ConnectionError('Bluetooth connection closed.')
            out.extend(chunk)
        return bytes(out)
    while read(1)!=b'\xaa':
        pass
    size=0
    for shift in (0,7):
        b=read(1)[0]
        size|=(b&127)<<shift
        if b<128:
            break
    if b>=128 or not 7<=size<=4096:
        raise ValueError('Unexpected Bluetooth frame size.')
    raw=read(size)
    cmd,seq,n=struct.unpack_from('<HBH',raw,2)
    if n!=len(raw)-7:
        raise ValueError('Incomplete Bluetooth reply.')
    return cmd,seq,raw[7:]

def request(s,cmd,seq,data=b''):
    s.settimeout(5)
    s.sendall(frame(cmd,seq,data))
    limit=time.monotonic()+5
    while True:
        code,num,payload=receive(s,limit)
        if code!=(cmd|0x8000) or num!=seq:
            continue
        if not payload or payload[0]:
            raise RuntimeError(f'Buds rejected command {cmd:04X}. Check firmware compatibility.')
        return payload[1:]

def battery(data):
    if not data or len(data)<1+2*data[0]:
        raise ValueError('Incomplete battery data.')
    levels={}
    for i in range(1,2*data[0]+1,2):
        k,v=data[i:i+2]
        if k in (1,2,3) and (v&127)<=100 and not (k==3 and v==0):
            levels[k]=str(v&127)+'%'+(' +' if v&128 else '')
    if not levels:
        raise ValueError('No valid battery readings. Check your model.')
    return levels

def transact(s,seq,label,report=None):
    raw=request(s,0x106,seq)
    if report is not None: report.append(raw.hex(" "))
    levels=battery(raw)
    if label in MODES:
        request(s,0x404,(seq+1)%256,bytes([1,1,MODES[label]]))
    elif label in EQ:
        request(s,0x406,(seq+1)%256,bytes([EQ[label]]))
    return levels

BG='#f5f5f3'
INK='#191919'
MUTED='#606163'
GOLD='#ffc915'
WHITE='#ffffff'

def reading(value,previous=None):
    if value:
        pct=value.split()[0]
        return pct,('Charging' if '+' in value else 'Full' if pct=='100%' else 'Not charging')
    if previous:
        return previous[0], 'Last seen '+previous[1]
    return '—','Unavailable'

from pathlib import Path
import json
from tkinter import messagebox
PREF=Path(os.getenv('LOCALAPPDATA',Path.home()))/'BudsDesk'/'settings.json'
NAME='realme Buds T310'
FREQ=(50,250,1000,4000,8000,16000)
PROFILE=b'BudsDesk'
CUSTOM='Custom EQ'
def valid(g):
    return isinstance(g,(list,tuple)) and len(g)==6 and all(type(v)==int and -6<=v<=6 for v in g)
def load():
    try:
        d=json.loads(PREF.read_text('utf8'))
        if isinstance(d,dict) and isinstance(d.get('name'),str) and valid(d.get('eq')):
            return d['name'][:28] or NAME, bool(d.get('dark')), d['eq']
    except (OSError,ValueError): pass
    return NAME,False,[0]*6

def profiles(raw):
    bad=ValueError('Unrecognized EQ profile list. No settings changed.')
    if not raw or raw[0]>3: raise bad
    pos=1
    result={}
    for _ in range(raw[0]):
        if pos+5>len(raw): raise bad
        flag,lo,hi,k,n=raw[pos:pos+5]
        pos+=5
        if k<4 or k in result or pos+n>=len(raw): raise bad
        name=raw[pos:pos+n]
        pos+=n
        count=raw[pos]
        pos+=1
        if count!=6 or len(raw)<pos+18 or (lo,hi)!=(250,6): raise bad
        pairs=[struct.unpack_from('<Hb',raw,pos+i*3) for i in range(count)]
        pos+=18
        f,g=zip(*pairs)
        if f not in (FREQ,(62,)+FREQ[1:]) or not valid(g): raise bad
        result[k]=(name,f,g)
    if pos!=len(raw): raise bad
    return result

def apply_eq(sock,seq,gains):
    if not valid(gains): raise ValueError('Choose six gains from -6 to +6.')
    def send(cmd,data=b''):
        nonlocal seq
        seq=(seq+1)%256
        return request(sock,cmd,seq,data)
    presets=profiles(send(0x122))
    matches=[k for k,v in presets.items() if v[0]==PROFILE]
    if len(matches)>1: raise ValueError('Multiple BudsDesk profiles found. Rename one in realme Link.')
    if not matches and len(presets)>=3: raise ValueError('All custom slots are full. Free one in realme Link.')
    k=matches[0] if matches else 0
    freq=presets[k][1] if k else next((p[1] for p in presets.values()),FREQ)
    payload=bytes([2 if k else 1,250,6,k,len(PROFILE)])+PROFILE+b'\x06'
    payload+=b''.join(struct.pack('<Hb',f,g) for f,g in zip(freq,gains))
    send(0x418,payload)
    updated=profiles(send(0x122))
    ids=[i for i,v in updated.items() if v[0]==PROFILE and v[2]==tuple(gains)]
    if len(ids)!=1: raise ValueError('Could not verify saved gains. Check the profile in realme Link.')
    send(0x406,bytes(ids))
    if send(0x10f)[:1]!=bytes(ids): raise ValueError('Profile saved. Active EQ could not be verified.')

def palette(dark):
    global BG,INK,WHITE,MUTED,GREEN
    BG,INK,WHITE,MUTED,GREEN=('#131416','#f4f4f4','#25262a','#c1c1c4','#68e5a4') if dark else ('#f5f5f3','#191919','#ffffff','#606163','#087343')
palette(False)

class Panel:
    def save(self):
        try:
            PREF.parent.mkdir(parents=True,exist_ok=True)
            PREF.write_text(json.dumps(dict(name=self.name,dark=self.dark,eq=self.gains)),'utf8')
        except OSError as err:
            messagebox.showwarning('Settings','Unable to save preferences. '+str(err))
    def dialog(self,title):
        w=tk.Toplevel(self.root)
        w.title(title)
        w.transient(self.root)
        w.configure(bg=BG,padx=22,pady=18)
        w.grab_set()
        w.bind('<Escape>',lambda event:w.destroy())
        tk.Label(w,text=title,font=('Segoe UI',16,'bold'),fg=INK,bg=BG).pack(anchor='w',pady=(0,12))
        return w
    def settings(self):
        w=self.dialog('Settings')
        tk.Label(w,text='Earbud nickname',fg=INK,bg=BG,font=('Segoe UI',11,'bold')).pack(anchor='w')
        e=tk.Entry(w,font=('Segoe UI',12),width=34,relief='flat',bg=WHITE,fg=INK,insertbackground=INK)
        e.insert(0,self.name)
        e.pack(fill='x',ipady=7,pady=6)
        tk.Label(w,text='Shown in BudsDesk only. Leave blank to reset.',bg=BG,fg=MUTED).pack(anchor='w')
        tk.Label(w,text='Appearance',bg=BG,fg=INK,font=('Segoe UI',11,'bold')).pack(anchor='w',pady=(16,4))
        dark=tk.BooleanVar(value=self.dark)
        line=tk.Frame(w,bg=BG)
        line.pack(fill='x')
        for value,title in [(False,'Light'),(True,'Dark')]:
            tk.Radiobutton(line,text=title,value=value,variable=dark,fg=INK,bg=BG,selectcolor=WHITE,
                           activebackground=BG,activeforeground="#151515",font=('Segoe UI',11)).pack(side='left',padx=8)
        def commit():
            self.name=e.get().strip()[:28] or NAME
            self.dark=dark.get()
            self.save()
            w.destroy()
            old=(BG,INK,WHITE,MUTED,GREEN)
            palette(self.dark)
            colors=dict(zip(old,(BG,INK,WHITE,MUTED,GREEN)))
            def repaint(parent):
                for opt in ('background','foreground'):
                    if opt in parent.keys() and parent[opt] in colors:
                        parent.configure(**{opt:colors[parent[opt]]})
                for child in parent.winfo_children(): repaint(child)
            repaint(self.root)
            self.title.config(text=self.name)
            self.ready(self.busy)
        tk.Button(w,text='Save settings',command=commit,bg=GOLD,fg='#151515',bd=0,pady=9,font=('Segoe UI',10,'bold')).pack(fill='x',pady=(18,0))
    def equalizer(self):
        w=self.dialog('Equalizer')
        tk.Label(w,text='Custom tuning   /   ±6 dB',bg=BG,fg=MUTED).pack(anchor='w')
        line=tk.Frame(w,bg=BG)
        line.pack(pady=12)
        sliders=[]
        for i,label in enumerate(('50 Hz','250 Hz','1 kHz','4 kHz','8 kHz','16 kHz')):
            f=tk.Frame(line,bg=WHITE,padx=6,pady=9)
            f.pack(side='left',padx=3)
            s=tk.Scale(f,from_=6,to=-6,length=175,width=13,sliderlength=18,resolution=1,
                       bg=WHITE,fg=INK,troughcolor=GOLD,activebackground=MUTED,highlightthickness=0,bd=0)
            s.set(self.gains[i])
            s.pack()
            sliders.append(s)
            tk.Label(f,text=label,width=7,bg=WHITE,fg=INK,font=('Segoe UI',9,'bold')).pack()
        def set_values(values):
            for s,v in zip(sliders,values): s.set(v)
        def commit(apply):
            if apply and (not self.sock or self.busy):
                messagebox.showinfo('Equalizer','Connect first or wait for the current request.',parent=w)
                return
            self.gains=[s.get() for s in sliders]
            self.save()
            w.destroy()
            if apply: self.run(CUSTOM)
            else: self.status.config(text='Saved on this PC. Choose Apply to buds to hear the changes.')
        tk.Label(w,text='Apply creates or updates the “BudsDesk” profile on your T310.',fg=MUTED,bg=BG).pack(anchor='w')
        actions=tk.Frame(w,bg=BG)
        actions.pack(fill='x',pady=(12,0))
        for label,fn in [('Flat',lambda:set_values([0]*6)),('Warm',lambda:set_values([3,2,0,-1,0,1])),('Save on PC',lambda:commit(False)),('Apply to buds',lambda:commit(True))]:
            tk.Button(actions,text=label,command=fn,bg=GOLD if label=='Apply to buds' else WHITE,
                      fg='#151515' if label=='Apply to buds' else INK,bd=0,pady=9,padx=6,
                      font=('Segoe UI',10,'bold')).pack(side='left',expand=True,fill='x',padx=3)

    def __init__(self,root):
        self.name,self.dark,self.gains=load()
        palette(self.dark)
        self.root=root
        self.sock=None
        self.seq=1
        self.results=queue.Queue()
        self.buttons={}
        self.last={}
        self.levels={}
        self.previous=None
        self.busy=False
        self.retries=0
        self.timer=None
        self.reports=[]
        root.title('BudsDesk  •  realme Buds T310')
        root.configure(bg=BG)
        body=tk.Frame(root,bg=BG,padx=22,pady=14)
        body.pack(fill='both',expand=True)
        def row(pad=4):
            f=tk.Frame(body,bg=BG)
            f.pack(fill='x',pady=pad)
            return f
        def label(f,text,size=10,color=INK,side='left',bold=True):
            w=tk.Label(f,text=text,bg=f['bg'],fg=color,font=('Segoe UI',size,'bold' if bold else 'normal'))
            w.pack(side=side)
            return w
        def btn(f,title,fn,bg=WHITE,fg=INK):
            b=tk.Button(f,text=title,command=fn,bg=bg,fg=fg,font=('Segoe UI',10,'bold'),
                activebackground=GOLD,activeforeground="#151515",disabledforeground='#808080',
                cursor='hand2',bd=0,relief='flat',pady=10,padx=9)
            b.pack(side='left',fill='x',expand=True,padx=3)
            return b
        top=row()
        label(top,'  BudsDesk  ',10).config(bg=GOLD,fg='#151515',pady=4)
        self.state=label(top,'Disconnected',10,MUTED,'right',False)
        head=row()
        self.title=label(head,self.name,17)
        self.title.config(wraplength=305,justify='left')
        tk.Button(head,text='Settings',command=self.settings,bg=WHITE,fg=INK,bd=0,padx=12,pady=8,font=('Segoe UI',10,'bold')).pack(side='right')
        self.eqbtn=tk.Button(head,text='Equalizer',command=self.equalizer,bg=WHITE,fg=INK,bd=0,padx=12,pady=8,font=('Segoe UI',10,'bold'))
        self.eqbtn.pack(side='right',padx=7)
        f=row()
        self.cells=[]
        for name in ('Left earbud','Right earbud','Case'):
            card=tk.Frame(f,bg=WHITE,padx=12,pady=10)
            card.pack(side='left',expand=True,fill='both',padx=3)
            label(card,name,10,MUTED,'top',False)
            pct=label(card,'—',19,INK,'top')
            status=label(card,'Unavailable',9,MUTED,'top',False)
            status.config(width=18)
            self.cells.append((pct,status))
        f=row()
        self.hint=label(f,'Keep both buds in the open case to check its battery.',9,MUTED,bold=False)
        self.case=btn(f,'Check case',self.check_case)
        for title,options,start in [('Noise control',MODES,1),('Sound preset',EQ,4)]:
            label(row(),title,11)
            f=row()
            for n,key in enumerate(options,start):
                self.buttons[key]=btn(f,key,lambda k=key:self.run(k))
                root.bind(str(n),lambda event,k=key:self.buttons[k].invoke())
        self.status=label(row(),'Connect to enable controls.',10,MUTED,bold=False)
        self.status.config(wraplength=495,justify='left',height=2,anchor='w')
        f=row()
        self.check=btn(f,'Connect',lambda:self.run(None),INK,WHITE)
        self.stop=btn(f,'Disconnect',self.disconnect)
        btn(f,'Bluetooth settings',lambda:os.startfile('ms-settings:bluetooth'))
        f=row()
        label(f,'Yellow marks the last confirmed selections.',9,MUTED,bold=False)
        self.details=tk.Button(f,text='Battery details',command=self.details_window,relief='flat',
                               bg=BG,fg=MUTED,bd=0,font=('Segoe UI',9,'underline'),cursor='hand2')
        self.details.pack(side='right')
        self.ready()
        root.protocol('WM_DELETE_WINDOW',self.close)
        root.after(30000,self.refresh)
        root.update_idletasks()
        root.minsize(root.winfo_reqwidth(),root.winfo_reqheight())
    def details_window(self):
        win=tk.Toplevel(self.root)
        win.title('Battery details')
        t=tk.Text(win,bg=WHITE,fg=INK,width=49,height=14,padx=14,pady=14,relief='flat')
        t.pack(fill='both',expand=True)
        t.insert('end','Recent battery replies (hex)\n01 left    02 right    03 case\n\n'+'\n'.join(self.reports[-10:]))
        t.config(state='disabled')
    def ready(self,busy=False):
        self.busy=busy
        self.state.config(text='Connecting…' if busy and not self.sock else 'Connected' if self.sock else 'Disconnected')
        self.check.config(state='disabled' if busy else 'normal',text='Refresh' if self.sock else 'Connect')
        self.stop.config(state='normal' if self.sock and not busy else 'disabled')
        self.case.config(state='normal' if self.sock and not busy and not self.retries else 'disabled')
        for key,w in self.buttons.items():
            w.config(state='normal' if self.sock and not busy else 'disabled',
                     bg=GOLD if key in self.last.values() else WHITE,fg='#151515' if key in self.last.values() else INK)
        active=self.last.get(False)==CUSTOM
        self.eqbtn.config(bg=GOLD if active else WHITE,fg='#151515' if active else INK)
    def show(self,levels):
        self.levels=levels
        if 3 in levels:
            self.previous=(levels[3].split()[0],time.strftime('%H:%M'))
        for n,(pct,desc) in enumerate(self.cells,1):
            value,state=reading(levels.get(n),self.previous if n==3 else None)
            pct.config(text=value,fg=INK if n in levels else MUTED)
            desc.config(text=state,fg=GREEN if state=='Charging' else MUTED)
        self.hint.config(text='Case updated at '+self.previous[1] if 3 in levels else
                         'Keep both buds in the open case to check its battery.')
    def refresh(self):
        if self.sock and not self.busy and not self.retries:
            self.run(None)
        self.root.after(30000,self.refresh)
    def check_case(self):
        self.retries=5
        self.retry()
    def retry(self):
        self.timer=None
        if self.sock and self.retries:
            if self.busy:
                self.timer=self.root.after(300,self.retry)
            else:
                self.run(None,True)
    def cancel_scan(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
        self.timer=None
        self.retries=0
    def disconnect(self):
        self.cancel_scan()
        if self.sock:
            self.sock.close()
        self.sock=None
        self.last.clear()
        self.show({})
        self.status.config(text='Disconnected. Windows audio is unchanged.')
        self.ready()
    def close(self):
        self.disconnect()
        self.root.destroy()
    def run(self,key,scan=False):
        if self.busy or (key and not self.sock): return
        self.ready(True)
        self.status.config(text='Checking case…' if scan else 'Reading battery…' if not key else 'Applying '+key+'…')
        self.seq=(self.seq+8)%256
        gains=tuple(self.gains)
        report=[]
        def work():
            s=self.sock
            try:
                if not s:
                    s=connect()
                levels=transact(s,self.seq,key,report)
                if key==CUSTOM:
                    try:
                        apply_eq(s,self.seq,gains)
                    except (ValueError,RuntimeError) as err:
                        self.results.put((s,levels,str(err)))
                        return
                self.results.put((s,levels,None))
            except Exception as ex:
                if s:
                    s.close()
                self.results.put((None,None,str(ex) or 'Bluetooth error'))
        threading.Thread(target=work,daemon=True).start()
        def poll():
            try:
                s,levels,error=self.results.get_nowait()
            except queue.Empty:
                self.root.after(80,poll)
                return
            if report:
                self.reports=(self.reports+[time.strftime('%H:%M:%S')+'   '+report[0]])[-10:]
            if error and s is not None:
                self.last.pop(False,None)
                self.status.config(text=error)
                self.ready()
                return
            if error:
                self.disconnect()
                self.status.config(text=error+'  Close realme Link and retry.')
                return
            self.sock=s
            self.show(levels)
            if key:
                self.last[key in MODES]=key
            msg=key+' applied.' if key else 'Battery updated.'
            if 3 in levels:
                self.cancel_scan()
                if scan: msg='Case reading received.'
            elif scan:
                self.retries-=1
                if self.retries:
                    msg='Checking case… Keep the lid open.'
                    self.timer=self.root.after(2000,self.retry)
                else:
                    msg='No current case reading. Check Battery details for the latest replies.'
            self.status.config(text=msg)
            self.ready()
        poll()

if __name__=='__main__':
    root=tk.Tk()
    Panel(root)
    root.mainloop()
