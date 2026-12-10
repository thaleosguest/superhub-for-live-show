"""Test : virtual soundcheck (0.9.4, R1) côté pont.
1. SceneBridge.write_state : contenu de lv1_state.txt, réécrit au changement et toutes les 2 s seulement.
2. Pont complet avec une fausse LV1 (User Key 16 = « Flip AB Input channel ») : une commande « flip » déjà présente
   dans reaper_cmd.txt au démarrage est IGNORÉE ; une nouvelle (bouton VSC) -> /Set/UserKey 15 appui + relâché ;
   une commande inconnue est ignorée ; lv1_state.txt est écrit (A/B inconnu en --dry-run : « ? »)."""
import contextlib, io, os, socket, sys, tempfile, threading, time
sys.path.insert(0, sys.argv[1])
import lv1_probe as P
import xtouch_probe as X
import xtouch_lv1_display as D
D.lv1_show_name = lambda: ""                     # R4 : jamais la vraie fenêtre de la LV1 dans un test
import reaper_scenes as RS

ok = True

# 1. write_state seul
tmp1 = tempfile.mkdtemp()
b = RS.SceneBridge(folder=tmp1)
b.stop_flag = True
state_path = os.path.join(tmp1, RS.STATE_FILE)
w1 = b.write_state(True, 3, now=1000.0)
t1 = open(state_path, encoding="utf-8").read()
w2 = b.write_state(True, 3, now=1001.0)          # même état, < 2 s : pas réécrit
w3 = b.write_state(True, 3, now=1002.5)          # même état, >= 2 s : réécrit (« je tourne »)
w4 = b.write_state(False, 0, now=1002.6)         # changement : réécrit tout de suite
t4 = open(state_path, encoding="utf-8").read()
w5 = b.write_state(None, 0, now=1002.7)
t5 = open(state_path, encoding="utf-8").read()
print("write_state :", (w1, w2, w3, w4, w5), repr(t1), repr(t4), repr(t5))
ok = ok and (w1, w2, w3, w4, w5) == (True, False, True, True, True)
ok = ok and t1 == "ab\tB\nbpatch\t3\nsel\t-1\nt\t1000\n" and t4.startswith("ab\tA\nbpatch\t0\n") and t5.startswith("ab\t?\n")

# 2. pont complet
TMP = tempfile.mkdtemp()
RS.FOLDER = TMP
with open(os.path.join(TMP, RS.CMD_FILE), "w", encoding="utf-8") as f:
    f.write("999\tflip\n")                        # vieille commande : ne doit jamais repartir
got = []
srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("127.0.0.1", 0)); srv.listen(1)
T0 = time.time()


def track(name, g, c):
    return [("s", name), ("i", g), ("i", c), ("d", 0.0), ("d", 0.0)] + [("i", 0)] * 12 + [("h", 0), ("d", 0.0)]


def at(t):
    time.sleep(max(0, t - (time.time() - T0)))


def lv1():
    c, _ = srv.accept(); c.settimeout(0.1)
    send = lambda a, args=(): c.sendall(P.frame(a, args))

    def rx():
        buf = b""
        while True:
            try: d = c.recv(65536)
            except socket.timeout: continue
            except OSError: return
            if not d: return
            buf += d
            pk, buf = P.split_frames(buf)
            for p in pk:
                a, args = P.osc_decode(p)
                if a.startswith("/Set"): got.append((a, [v for _t, v in args], round(time.time() - T0, 1)))
    threading.Thread(target=rx, daemon=True).start()
    send("/handshake", [("i", 1)])
    send("/Channels", [("i", 1)] + track("Ch1", 0, 0))
    lay = [("i", 0), ("i", 0), ("i", 1), ("s", "Ch 1-16"), ("i", 16)] + [("i", 0), ("i", 0)] * 16
    send("/Notify/Layers", lay); send("/Notify/CurrentLayer", [("i", 0), ("i", 0)])
    for k in range(16):
        func = "Flip AB Input channel" if k == 15 else "None"
        send("/Notify/UserKeyInfo", [("i", k), ("s", "FlipAB" if k == 15 else "None"), ("s", func), ("i", 1 if k == 15 else 0)])
    at(5)
threading.Thread(target=lv1, daemon=True).start()


def reaper():
    at(2.0)
    with open(os.path.join(TMP, RS.CMD_FILE), "w", encoding="utf-8") as f:
        f.write("1000\tflip\n")                   # bouton VSC
    at(3.0)
    with open(os.path.join(TMP, RS.CMD_FILE), "w", encoding="utf-8") as f:
        f.write("1001\tformat c:\n")              # inconnue : ignorée
threading.Thread(target=reaper, daemon=True).start()


class Cap(X.DryOut):
    def short(self, *a): pass
    def long(self, *a): pass
X.DryOut = Cap
sys.argv = ["x", "--dry-run", "--no-journal", "--x32", "aucun", "--host", "127.0.0.1",
            "--port", str(srv.getsockname()[1]), "--reaper", "127.0.0.1:9:0", "--seconds", "4.5"]
with contextlib.redirect_stdout(io.StringIO()):
    D.main()
keys = [(a, v, t) for a, v, t in got if a == "/Set/UserKey"]
print("/Set/UserKey vers la LV1 :", keys)
ok = ok and [v for _a, v, _t in keys] == [[15, True], [15, False]] and all(t >= 2.0 for *_x, t in keys)
try:
    st = open(os.path.join(TMP, RS.STATE_FILE), encoding="utf-8").read()
except OSError:
    st = None
print("lv1_state.txt :", repr(st))
ok = ok and bool(st) and st.startswith("ab\t?\nbpatch\t0\nsel\t-1\nt\t") and abs(int(st.split("\t")[-1]) - time.time()) < 10
print("OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
