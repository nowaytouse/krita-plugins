"""Only capture the isolated Shelf X window, never the root screen."""
from pathlib import Path
import ctypes as c
import re
import struct
import subprocess
import time
import zlib

out = Path("shots").resolve()
X = c.CDLL("libX11.so.6")
X.XOpenDisplay.restype = c.c_void_p
d = c.c_void_p(X.XOpenDisplay(None))
assert d

class Image(c.Structure):
    _fields_ = [(k,c.c_int) for k in "width height offset format".split()] + [("data",c.c_void_p)] + [
        (k,c.c_int) for k in "order unit bitorder pad depth stride bpp".split()]

X.XGetImage.restype = c.POINTER(Image)


def command(*args):
    return subprocess.check_output(["xdotool", *map(str,args)],text=True).strip()


def ready():
    for _ in range(120):
        try:
            wid = int(command("search","--onlyvisible","--name","^Krita Shelf.*descriptors$").splitlines()[0])
            command("windowraise",wid,"windowfocus",wid)
            time.sleep(.7)
            return wid
        except (IndexError, subprocess.CalledProcessError):
            time.sleep(.15)
    raise AssertionError("No visible Shelf catalog")


def click(wid,x,y):
    print("X11 click",x,y,flush=True)
    command("mousemove","--window",wid,x,y,"sleep","0.16","click","1","mousemove","--window",wid,8,8)
    time.sleep(.8)


def grab(wid,name):
    assert command("getwindowname",wid).startswith("Krita Shelf")
    w,h = map(int,re.findall(r"(?:WIDTH|HEIGHT)=(\d+)",command("getwindowgeometry","--shell",wid)))
    ptr = X.XGetImage(d,wid,0,0,w,h,c.c_ulong(-1),2)
    assert ptr and ptr.contents.bpp==32
    im = ptr.contents
    data = c.string_at(im.data,im.stride*h)
    rows = [data[i*im.stride:i*im.stride+w*4] for i in range(h)]
    X.XDestroyImage(ptr)
    def chunk(kind,b):
        return struct.pack(">I",len(b))+kind+b+struct.pack(">I",zlib.crc32(kind+b))
    rgb = bytearray(w*3)
    raw = bytearray()
    for row in rows:
        rgb[0::3],rgb[1::3],rgb[2::3]=row[2::4],row[1::4],row[::4]
        raw.extend(b"\0"+rgb)
    (out/(name+".png")).write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(raw))+chunk(b"IEND",b""))
    return rows


def buttons(rows, color):
    found=[]
    for y,row in enumerate(rows):
        if y<260:continue
        bands=list(re.finditer(b"(?:"+re.escape(color)+b".){40,}",row,re.S))
        if bands:
            left=[b.start()//4 for b in bands]
            if not found or y-found[-1][0]>33:found.append((y,left))
    return found


def begin():
    wid=ready()
    grab(wid,"00-before")
    return wid


def transact(wid,op,base,proc):
    command("windowraise",wid,"windowfocus",wid)
    click(wid,780,42)
    time.sleep(1)
    rows=grab(wid,op+"-1-scan")
    if op=="install":
        y=next(y for y,x in buttons(rows,b"\xff\xff\xff") if x[0]<38 and y>320)
        click(wid,62,y+12)
    rows=grab(wid,op+"-2-selected")
    controls=buttons(rows,b"\xc5\x46\x62")
    print("controls",controls,flush=True)
    y,left=controls[0]
    index={"install":0,"enable":0,"update":1,"uninstall":2,"restore":0}[op]
    click(wid,left[index]+20,y+12)
    rows=grab(wid,op+"-3-confirm")
    h,w=len(rows),len(rows[0])//4
    x=w//2+108
    bottom=max(y for y,row in enumerate(rows) if row[x*4:x*4+3]==b"\xff"*3)
    assert h//2+25<bottom<h-30
    click(wid,w//2,bottom-49)
    grab(wid,op+"-4-wait")
    (base/"close").touch()
    assert proc.wait(timeout=45)==0
    time.sleep(3)
    grab(wid,op+"-5-result")
