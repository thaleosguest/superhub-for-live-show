# Copie de thaleosguest/xtouch-lv1, commit ed1c69941249cd65fb53da32137dd7225ce75692 (2026-12-02) : WinMidiIn de surface/midi.py et WinMidiOut de
# xtouch_probe.py, sans modification. Seul ajout, en fin de fichier : WinMidiIn.close (fermer une seule entrée,
# pour une X-Touch débranchée). Pour mettre à jour : recopier les deux classes et changer ce commit.
"""MIDI de Windows (winmm) : entrées en file d'attente (unité, status, d1, d2, instant), sorties courtes et SysEx."""
import time


class WinMidiIn:
    """Entrée MIDI Windows (winmm). Les messages arrivent dans une file : (unité, status, d1, d2, instant)."""
    MIM_DATA = 0x3C3
    CALLBACK_FUNCTION = 0x00030000

    def __init__(self, events):
        import ctypes
        from ctypes import wintypes as wt
        self.ct = ctypes
        self.w = ctypes.WinDLL("winmm")
        self.events = events
        self.handles = []
        self._keep = []

        class MIDIINCAPSW(ctypes.Structure):
            _fields_ = [("wMid", wt.WORD), ("wPid", wt.WORD), ("vDriverVersion", wt.UINT),
                        ("szPname", wt.WCHAR * 32), ("dwSupport", wt.DWORD)]
        self.CAPS = MIDIINCAPSW
        self.PROC = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, wt.UINT, ctypes.c_size_t,
                                       ctypes.c_size_t, ctypes.c_size_t)
        w = self.w
        w.midiInGetNumDevs.restype = wt.UINT
        w.midiInGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(MIDIINCAPSW), wt.UINT]
        w.midiInOpen.argtypes = [ctypes.POINTER(ctypes.c_void_p), wt.UINT, ctypes.c_void_p,
                                 ctypes.c_size_t, wt.DWORD]
        w.midiInStart.argtypes = [ctypes.c_void_p]
        w.midiInStop.argtypes = [ctypes.c_void_p]
        w.midiInClose.argtypes = [ctypes.c_void_p]

    def list(self):
        out = []
        for i in range(self.w.midiInGetNumDevs()):
            caps = self.CAPS()
            if self.w.midiInGetDevCapsW(i, self.ct.byref(caps), self.ct.sizeof(caps)) == 0:
                out.append((i, caps.szPname))
        return out

    def open(self, index, unit):
        def cb(hmi, msg, inst, p1, p2, unit=unit):
            if msg == self.MIM_DATA:
                self.events.put((unit, p1 & 0xFF, (p1 >> 8) & 0x7F, (p1 >> 16) & 0x7F, time.time()))
        proc = self.PROC(cb)
        self._keep.append(proc)
        h = self.ct.c_void_p()
        r = self.w.midiInOpen(self.ct.byref(h), index, self.ct.cast(proc, self.ct.c_void_p), 0,
                              self.CALLBACK_FUNCTION)
        if r != 0:
            raise OSError("entrée MIDI %d : erreur %d%s" % (index, r, " (déjà ouverte ?)" if r == 4 else ""))
        self.w.midiInStart(h)
        self.handles.append(h)
        return h

    def close_all(self):
        for h in self.handles:
            try:
                self.w.midiInStop(h)
                self.w.midiInClose(h)
            except OSError:
                pass
        self.handles = []


class WinMidiOut:
    MHDR_DONE = 0x00000001

    def __init__(self):
        import ctypes
        from ctypes import wintypes as wt
        self.ct = ctypes
        self.wt = wt
        self.winmm = ctypes.WinDLL("winmm")

        class MIDIOUTCAPSW(ctypes.Structure):
            _fields_ = [("wMid", wt.WORD), ("wPid", wt.WORD), ("vDriverVersion", wt.UINT),
                        ("szPname", wt.WCHAR * 32), ("wTechnology", wt.WORD), ("wVoices", wt.WORD),
                        ("wNotes", wt.WORD), ("wChannelMask", wt.WORD), ("dwSupport", wt.DWORD)]

        class MIDIHDR(ctypes.Structure):
            pass
        MIDIHDR._fields_ = [("lpData", ctypes.c_char_p), ("dwBufferLength", wt.DWORD),
                            ("dwBytesRecorded", wt.DWORD), ("dwUser", ctypes.c_size_t),
                            ("dwFlags", wt.DWORD), ("lpNext", ctypes.POINTER(MIDIHDR)),
                            ("reserved", ctypes.c_size_t), ("dwOffset", wt.DWORD),
                            ("dwReserved", ctypes.c_size_t * 8)]
        self.CAPS = MIDIOUTCAPSW
        self.HDR = MIDIHDR
        w = self.winmm
        w.midiOutGetNumDevs.restype = wt.UINT
        w.midiOutGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(MIDIOUTCAPSW), wt.UINT]
        w.midiOutOpen.argtypes = [ctypes.POINTER(ctypes.c_void_p), wt.UINT, ctypes.c_size_t,
                                  ctypes.c_size_t, wt.DWORD]
        w.midiOutShortMsg.argtypes = [ctypes.c_void_p, wt.DWORD]
        w.midiOutPrepareHeader.argtypes = [ctypes.c_void_p, ctypes.POINTER(MIDIHDR), wt.UINT]
        w.midiOutUnprepareHeader.argtypes = [ctypes.c_void_p, ctypes.POINTER(MIDIHDR), wt.UINT]
        w.midiOutLongMsg.argtypes = [ctypes.c_void_p, ctypes.POINTER(MIDIHDR), wt.UINT]
        w.midiOutClose.argtypes = [ctypes.c_void_p]
        w.midiOutGetErrorTextW.argtypes = [wt.UINT, wt.LPWSTR, wt.UINT]

    def error_text(self, code):
        buf = self.ct.create_unicode_buffer(256)
        self.winmm.midiOutGetErrorTextW(code, buf, 256)
        return buf.value or ("erreur %d" % code)

    def list(self):
        out = []
        for i in range(self.winmm.midiOutGetNumDevs()):
            caps = self.CAPS()
            if self.winmm.midiOutGetDevCapsW(i, self.ct.byref(caps), self.ct.sizeof(caps)) == 0:
                out.append((i, caps.szPname))
        return out

    def open(self, index):
        h = self.ct.c_void_p()
        r = self.winmm.midiOutOpen(self.ct.byref(h), index, 0, 0, 0)
        if r != 0:
            hint = ""
            if r == 4:  # MMSYSERR_ALLOCATED
                hint = " (port déjà ouvert par une autre appli : la LV1 ?)"
            raise OSError("ouverture du port %d impossible : %s%s" % (index, self.error_text(r), hint))
        return h

    def short(self, h, status, d1, d2=0):
        r = self.winmm.midiOutShortMsg(h, status | (d1 << 8) | (d2 << 16))
        if r != 0:
            raise OSError("envoi court : " + self.error_text(r))

    def long(self, h, data):
        buf = self.ct.create_string_buffer(bytes(data), len(data))
        hdr = self.HDR()
        hdr.lpData = self.ct.cast(buf, self.ct.c_char_p)
        hdr.dwBufferLength = len(data)
        hdr.dwFlags = 0
        size = self.ct.sizeof(hdr)
        r = self.winmm.midiOutPrepareHeader(h, self.ct.byref(hdr), size)
        if r != 0:
            raise OSError("préparation SysEx : " + self.error_text(r))
        r = self.winmm.midiOutLongMsg(h, self.ct.byref(hdr), size)
        if r != 0:
            self.winmm.midiOutUnprepareHeader(h, self.ct.byref(hdr), size)
            raise OSError("envoi SysEx : " + self.error_text(r))
        t_end = time.time() + 1.0
        while not (hdr.dwFlags & self.MHDR_DONE) and time.time() < t_end:
            time.sleep(0.001)
        self.winmm.midiOutUnprepareHeader(h, self.ct.byref(hdr), size)

    def close(self, h):
        self.winmm.midiOutClose(h)


def _close_in(self, h):
    """Ajout du super bridge : ferme une entrée (X-Touch débranchée) sans toucher aux autres."""
    try:
        self.w.midiInStop(h)
        self.w.midiInClose(h)
    except OSError:
        pass
    self.handles = [x for x in self.handles if x is not h]


WinMidiIn.close = _close_in
