"""Temporary, for the check. python -B tests/tmp_drive.py SCRIPT ; the script gets b (browser), go, pic, home, t"""
import json, os, sys, threading
from functools import partial
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path[:0]=[str(ROOT/"src"),str(ROOT/"tests")]
from support.browser import Browser, free
from kazproof.interfaces import cli
from kazproof.interfaces.window import home, server
T=Path(os.environ["T"])
own=home.Home(T/"home"); own.set(language="en",look="light",person="Mona")
w=server.Window(own,partial(cli.pressed,own)); s=server.listen(w,free()); threading.Thread(target=s.serve_forever,args=(0.05,),daemon=True).start()
TEXT={l:{k:v for f in server.WEB.glob(f"texts/*.{l}.json") for k,v in json.loads(f.read_text(encoding="utf-8")).items()} for l in ("en","ar")}
(T/"pic").mkdir(exist_ok=True)
READY="document.body.dataset.ready && !document.querySelector('#page[aria-busy=true]') && !document.querySelector('main .busy')"
class D:
    def __init__(self,b): self.b=b
    def lang(self,l,**k): own.set(language=l,**k); self.l=l
    def t(self,k,**v):
        x=TEXT[self.l][k]
        for a,c in v.items(): x=x.replace("{%s}"%a,str(c))
        return x
    def go(self,page): self.b.open(server.address(s,page)); self.b.wait(READY)
    def ready(self): self.b.wait(READY)
    def at(self,hash_): self.b.wait(f"location.hash==={json.dumps('#'+hash_)}",60); self.b.wait(READY,60)
    def press(self,key,**v): self.b.click("button, a.button, a",self.t(key,**v))
    def pic(self,name): self.b.picture(T/"pic"/f"{name}.png")
    def text(self): return self.b.text("#page")
try:
    with Browser(width=1200,dark=False) as b:
        d=D(b); exec(compile(Path(sys.argv[1]).read_text(encoding="utf-8"),sys.argv[1],"exec"),{"b":b,"d":d,"own":own,"T":T,"json":json,"Path":Path,"sys":sys,"w":w,"s":s,"server":server})
        print("errors",b.errors)
finally:
    s.shutdown(); s.server_close(); w.close()
