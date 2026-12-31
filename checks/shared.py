"""Joined, same-sequence and disconnect checks. No real projects or credentials."""
import json
from pathlib import Path
from queue import Queue
import subprocess
import sys
from threading import Thread
import time
import uuid

HERE = Path(__file__).resolve().parents[1]
RUNTIME = HERE/"runtime/bridge/Scripts/python.exe"
KEY = uuid.uuid4().hex
OUT = HERE.parents[1]/"work/workbench-checks"/KEY/"state"
CODE = ("from pathlib import Path;import sys;sys.path.insert(0,str(Path.cwd()));"
        "from studio.shared import connect;connect(Path(sys.argv[1]))")


class Link:
    def __init__(self):
        self.queue=Queue()
        self.process=subprocess.Popen([str(RUNTIME),"-I","-B","-u","-X","utf8","-c",CODE,str(OUT)],
            cwd=HERE,stdin=subprocess.PIPE,stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
        def read():
            for line in self.process.stdout:
                assert line.startswith(b"AGFLOW ")
                self.queue.put(json.loads(line[7:]))
        Thread(target=read,daemon=True).start()
        self.state=self.get()["state"]

    def get(self):
        return self.queue.get(timeout=12)

    def send(self, seq, action, **fields):
        message=json.dumps(dict(action=action,id="",seq=seq,**fields))
        self.process.stdin.write(message.encode()+b"\n")
        self.process.stdin.flush()

    def close(self):
        self.process.stdin.close()


if __name__=="__main__":
    a=Link()
    b=Link()
    try:
        assert a.state["version"]==b.state["version"]==1
        a.send(1,"snapshot")
        b.send(1,"no-such-action")
        assert a.get()["state"]==a.state
        assert a.get()==dict(ack=1,ok=True,value={})
        assert b.get()["ok"] is False
        a.send(2,"new")
        assert a.get()["state"]["version"]==b.get()["state"]["version"]==2
        assert a.get()["ok"]
        a.close()
        time.sleep(.75)
        b.send(2,"snapshot")
        assert b.get()["state"]["version"]==2 and b.get()["ok"]
        c=Link()
        assert c.state["version"]==2
        c.close()
        assert c.process.wait(8)==0
    finally:
        a.close()
        b.close()
    for p in a,b:
        assert p.process.wait(8)==0
    d=Link()
    assert d.state["version"]==1
    d.close()
    assert d.process.wait(8)==0
    print("PASS shared state, ack isolation, detach, rejoin, owner shutdown and re-election")
