"""X/M32 Gain Recall — float v3 en Qt (PySide6).

Même rôle que x32_gain_float.py (float tk, 2.x), avec une interface Qt : potards lissés et surtout MULTI-TOUCH
(la LV1 est pensée pour plusieurs doigts ; tk ne voit qu'un doigt, chaque toucher y devient un clic de souris).
Toute la logique sans interface est reprise telle quelle de x32_gain_float (liaison avec l'appli principale,
fenêtres et couches de la LV1, lectures d'écran, calage, configuration) : seuls l'affichage et le toucher
changent. Configuration partagée avec le float tk (même fichier) : le calage est conservé.

v3 (2026-10-14) : colonnes, languette, suivi de la LV1, calage, 48V, bulle des dB, saisie d'une valeur, fonds,
verrou (étape 1) ; cadres Edit / Channel (étape 2) ; panneaux Scènes / Routing / Consoles et connexion
(étape 3, x32_qt_panels.py).
"""
import argparse
import math
import os
import sys
import threading
import time
import webbrowser

os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")     # pixels Qt = pixels écran (calage sur la LV1)

import x32_gain_float as xf                                   # noqa: E402
import x32_i18n                                               # noqa: E402
from x32_i18n import T                                        # noqa: E402
from brand_icon import LOGO_SVG                               # noqa: E402
from x32_gain_float import (                                  # noqa: E402
    APP_SHORT, APP_VERSION, APP_AUTHOR, AUTO_H, AUTO_OPEN_MODES, AUTO_PITCH, AUTO_X0, AUTO_Y0, BANKS,
    DEFAULT_THEME, GAIN_DB_PER_PX, GAIN_MAX, GAIN_MIN, LAYOUT_VERSION, LV1_BANKS, LV1_TABS, MIXER_TABS,
    CH_BOX, OLD_TAB_W, OLD_TITLE_H, SEL_BOX, STRIP_EXTRA_H, TAB_W, THEMES, client_rect, exp_txt, find_lv1_window,
    foreground_window, join_tags, lv1_tab, lv1_windows, monitor_rect, quantize, set_theme_map,
    set_topmost, strip_tag, tc, window_alive, window_iconic, window_pid)

from PySide6.QtCore import Qt, QRectF, QPointF, QPoint, QTimer, QEvent, QByteArray, QObject, Signal  # noqa: E402
from PySide6.QtSvg import QSvgRenderer                                         # noqa: E402
from PySide6.QtGui import (QPainter, QColor, QPen, QFont, QFontMetrics, QRadialGradient,  # noqa: E402
                           QPainterPath, QInputDevice, QEventPoint, QIcon, QPixmap,
                           QImage, QLinearGradient)
from PySide6.QtWidgets import (QApplication, QWidget, QDialog, QLabel, QLineEdit,   # noqa: E402
                               QPushButton, QVBoxLayout, QHBoxLayout)

QT_FLOAT_VERSION = "3.1.0"

# couleurs du float tk (teintes du thème d'origine, converties par tc() pour le fond choisi)
BG, PANEL, BOX, LINE2 = "#08090a", "#111213", "#0d0e0f", "#3a3e43"
TXT, MUT, OK, AMBER, WARN, TEAL = "#e9edf0", "#8c939a", "#3ddc84", "#f2b63b", "#ff5b4d", "#13a9af"
PH_ON = xf.PH_ON
TAP_PX = 12                     # un toucher qui bouge moins que ça est un « tap » (48V, valeur, languette)
# Calage relevé sur la LV1 V17 en 1920x1080 (2026-10-14, Mixer 1, SndChk) : intérieur du cadre « Preamp / Gain / 48 »
# d'une tranche = 92 px au pas de 96 (x 143..234 pour la tranche 1), y 184..315. Les cartes restent DANS le cadre :
# le contour gris et le liseré jaune de la tranche sélectionnée restent visibles (demande de Joseph).
CARD_L, CARD_R = 1 / 96.0, 93 / 96.0        # bords de la carte, en fraction du pas des tranches
QT_AUTO_H = 132 / 1080.0
# Rangée de la section Input (lv1/layers.py, « input_bay ») : cadres Preamp à y 184 en Top, 505 en Middle, 781 en
# Bottom (mêmes colonnes ; relevé le 2026-10-14 en 1920x1080 : Home et Monitor)
BAY_Y0 = {"top": AUTO_Y0, "middle": 505 / 1080.0, "bottom": 781 / 1080.0}
# Languette (v3) : dans l'espace vide de la barre du haut, entre « Setup » et le cadenas (x 1287..1370, boutons
# y 8..49 en 1920x1080) ; calée par la droite (le cadenas ne bouge pas quand des pages sont détachées)
TOOL_BOX = (1290 / 1920.0, 8 / 1080.0, 78 / 1920.0, 42 / 1080.0)
TOOL_ITEMS = ("logo", "arrow", "more")
TOOL_TAP_PX = 28                # languette : un doigt qui glisse un peu reste un « tap » (menus qui ne s'ouvraient pas)
# Tuile « X32 Routing » de la page Patch : place des tuiles d'appareils (96x96 à y 110 en 1920x1080), dans l'espace
# vide à droite (x 1771..1887, relevé sur capture de Joseph le 2026-10-16)
PATCH_BOX = (1782 / 1920.0, 110 / 1080.0, 96 / 1920.0, 96 / 1080.0)
# Bouton « X32 Gains » de la page Show : colonne de gauche, sous « Sessions » (boutons 92x54 à x 17 ; espace vide
# vers y 866..950 en 1920x1080, relevé sur capture de Joseph le 2026-10-16)
SHOW_BOX = (17 / 1920.0, 884 / 1080.0, 92 / 1920.0, 54 / 1080.0)
TOAST_WAIT = 20.0      # pas de console après ce délai : message « aucune console trouvée »
TOOL_SPLIT = (0.40, 0.29, 0.31)  # parts de la largeur de la languette (logo plus large)
PH_MS = 260                     # 48V : allumage / extinction en fondu


class _Poke(QObject):
    """Signal envoyé par le fil de lecture d'écran quand l'onglet de la LV1 change : le float réagit aussitôt
    (reçu sur le fil de l'interface)."""
    poke = Signal()


TAB_EVERY = 0.06       # onglet de la LV1 relu toutes les 60 ms (~23 ms par lecture) : changement de page suivi vite
FULL_EVERY = 0.3       # tranche sélectionnée (Edit) et page Channel : toutes les 300 ms, comme avant


def place_after(me, other):
    """Range `me` juste sous la fenêtre `other` (0 = HWND_TOP), sans l'activer."""
    ctypes, u32 = xf._user32()
    if u32:
        xf._wintypes(u32, ctypes)
        u32.SetWindowPos(me, other, 0, 0, 0, 0, xf._SWP)


def place_bottom(me):
    """Tout en bas de la pile des fenêtres (HWND_BOTTOM), sans l'activer."""
    ctypes, u32 = xf._user32()
    if u32:
        xf._wintypes(u32, ctypes)
        u32.SetWindowPos(me, 1, 0, 0, 0, 0, xf._SWP)


def qc(color):
    return QColor(tc(color))


# --------------------------------------------------------------------------
#  Liaison avec l'appli : lectures et envois sur des fils (l'interface ne bloque jamais)
# --------------------------------------------------------------------------
class Link:
    def __init__(self, backend):
        self.backend = backend
        self.snap = None
        self.meters = None
        self.pending = {}
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.stop = False
        threading.Thread(target=self._poll, name="etat", daemon=True).start()
        threading.Thread(target=self._send, name="envois", daemon=True).start()

    def _poll(self):
        while not self.stop:
            if not self.backend.needs_login:
                self.snap = self.backend.snapshot()
                self.meters = self.backend.meters()
            time.sleep(0.2)

    def _send(self):
        while not self.stop:
            self.wake.wait()
            self.wake.clear()
            with self.lock:
                todo, self.pending = self.pending, {}
            for (kind, idx), val in todo.items():
                if kind == "gain":
                    self.backend.set_gain(idx, val)
                else:
                    self.backend.set_phantom(idx, val)

    def set_gain(self, idx, db):
        with self.lock:
            self.pending[("gain", idx)] = db       # seule la dernière valeur de chaque préampli part
        self.wake.set()

    def set_phantom(self, idx, on):
        with self.lock:
            self.pending[("ph", idx)] = on
        self.wake.set()


# --------------------------------------------------------------------------
#  Colonnes : dessin et géométrie
# --------------------------------------------------------------------------
class Col:
    """Une colonne : canal LV1 (vue LV1) ou préampli (vue X32). idxs vide = trou transparent."""

    def __init__(self, idxs, ch):
        self.idxs, self.ch = list(idxs), ch
        self.color = None
        self.tag = ""
        self.name = ""
        self.x = self.w = 0              # zone de la colonne (pas des tranches) : prise au doigt
        self.cx = self.cw = 0            # carte, DANS le cadre de la tranche LV1
        self.full = False                # cadre Channel : un préampli mono prend toute la largeur


def draw_knob(p, kr, db, color, held):
    size = kr.width()
    a = kr.adjusted(2, 2, -2, -2)
    pen = QPen(qc(BG), max(2.0, size * 0.09), Qt.SolidLine, Qt.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawArc(a, (90 + 135) * 16, -270 * 16)
    frac = None
    if db is not None:
        frac = max(0.0, min(1.0, (db - GAIN_MIN) / (GAIN_MAX - GAIN_MIN)))
        pen.setColor(QColor(color or MUT))
        p.setPen(pen)
        p.drawArc(a, (90 + 135) * 16, int(-270 * frac * 16))
    b = kr.adjusted(size * .2, size * .2, -size * .2, -size * .2)
    grad = QRadialGradient(b.center() - QPointF(b.width() * .2, b.height() * .25), b.width() * .75)
    grad.setColorAt(0, QColor("#8f96a0" if held else "#747a83"))
    grad.setColorAt(1, QColor("#4a4f56"))
    p.setPen(QPen(QColor("#22252a"), 1))
    p.setBrush(grad)
    p.drawEllipse(b)
    if frac is not None:
        th = math.radians(-135 + frac * 270)
        c, rr = b.center(), b.width() / 2
        u = QPointF(math.sin(th), -math.cos(th))
        p.setPen(QPen(QColor(TXT), max(1.6, size * .07), Qt.SolidLine, Qt.RoundCap))
        p.drawLine(c + u * rr * .15, c + u * rr * .8)
    else:
        p.setPen(QColor(MUT))
        p.setFont(QFont("Segoe UI", 8))
        p.drawText(b, Qt.AlignCenter, "?")


def _mix(a, b, k):
    return QColor(round(a.red() + (b.red() - a.red()) * k), round(a.green() + (b.green() - a.green()) * k),
                  round(a.blue() + (b.blue() - a.blue()) * k))


def draw_phantom(p, ph, k, known, font):
    """Bouton 48V : k = 0 éteint (contour), 1 allumé (rouge lumineux avec halo) ; entre les deux : fondu."""
    r = ph.height() / 2
    p.setPen(Qt.NoPen)
    if k > 0:
        for grow, a in ((7, 0.07), (5, 0.11), (3, 0.17), (1.5, 0.26)):        # halo
            c = QColor(255, 45, 45)
            c.setAlphaF(a * k)
            p.setBrush(c)
            p.drawRoundedRect(ph.adjusted(-grow, -grow, grow, grow), r + grow, r + grow)
        g = QLinearGradient(ph.topLeft(), ph.bottomLeft())
        top, bot = QColor(255, 120, 105), QColor(225, 22, 32)
        top.setAlphaF(k)
        bot.setAlphaF(k)
        g.setColorAt(0, top)
        g.setColorAt(1, bot)
        p.setBrush(g)
        p.drawRoundedRect(ph, r, r)
        hi = QColor(255, 255, 255)
        hi.setAlphaF(0.28 * k)                           # reflet en haut
        p.setBrush(hi)
        p.drawRoundedRect(QRectF(ph.left() + r * 0.6, ph.top() + 1.5, ph.width() - r * 1.2, ph.height() * 0.32),
                          2, 2)
    if k < 1:
        c = qc(LINE2)
        c.setAlphaF(1 - k)
        p.setPen(QPen(c, 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(ph, r, r)
    p.setPen(_mix(QColor(MUT if known else tc(LINE2)), QColor("#ffffff"), k))
    p.setFont(font)
    p.drawText(ph, Qt.AlignCenter, "48V")


class Canvas(QWidget):
    """Colonnes de préamplis dessinées et touchables (multi-touch : un doigt = un potard). Base du float et
    des cadres posés sur les pages Edit / Channel de la LV1. Fenêtre transparente : un trou est traversable."""

    def __init__(self, app):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.app = app
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_AcceptTouchEvents)
        self.setWindowTitle(APP_SHORT + " — Float")
        self.f_tag = QFont("Segoe UI", 7, QFont.Bold)
        self.f_name = QFont("Segoe UI", 9, QFont.Bold)
        self.f_val = QFont("Consolas", 9, QFont.Bold)
        self.f_val_s = QFont("Consolas", 8, QFont.Bold)
        self.f_ph = QFont("Segoe UI", 7, QFont.Bold)
        self.f_val_l = QFont("Consolas", 15, QFont.Bold)
        self.f_ph_l = QFont("Segoe UI", 10, QFont.Bold)
        self.points = {}                 # id du point (doigt / souris) -> état du geste

    # à préciser par les sous-classes
    def columns(self):
        return []

    def col_h(self):
        return self.height()

    def knob_cap(self):
        return None

    def live(self):
        """Gestes acceptés (pas pendant une animation)."""
        return True

    def effect(self):
        """(opacité, décalage x, décalage y) des colonnes : animations."""
        return 1.0, 0.0, 0.0

    # -- géométrie -------------------------------------------------------------
    def unit_rects(self, col):
        """[(idx, zone du préampli, potard, valeur, 48V, diode)] d'une colonne."""
        h = self.col_h()
        top = 5 + QFontMetrics(self.f_tag).height() + 3
        if col.ch is None:
            top += QFontMetrics(self.f_name).height()
        n = len(col.idxs[:2])
        uw = col.cw / float(n if col.full else 2)
        body_h = h - top - 2
        vh, phh = (26, 22) if col.full else (16, 15)      # cadre Channel : valeur et 48V plus gros
        fixed = 7 + 4 + vh + 4 + phh + 6
        ksz = max(14, min(uw - 6, body_h - fixed))
        if self.knob_cap():
            ksz = min(ksz, self.knob_cap())
        block = fixed + ksz
        y0 = top + max(0, (body_h - block) / 2)
        x0 = col.cx + (col.cw - uw * n) / 2
        out = []
        for k, idx in enumerate(col.idxs[:2]):
            ux = x0 + k * uw
            cx = ux + uw / 2
            led = QRectF(cx - 4, y0, 8, 7)
            kr = QRectF(cx - ksz / 2, y0 + 11, ksz, ksz)
            val = QRectF(ux, kr.bottom() + 3, uw, vh)
            pw = max(20, min(uw - 8, 64 if col.full else 38))
            ph = QRectF(cx - pw / 2, val.bottom() + 3, pw, phh)
            out.append((idx, QRectF(ux, top, uw, h - top), kr, val, ph, led))
        return out

    # -- dessin ----------------------------------------------------------------
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        op, dx, dy = self.effect()
        if op > 0:
            p.setOpacity(op)
            p.translate(dx, dy)
            clip = e.rect()
            h = self.col_h()
            for col in self.columns():
                if col.idxs and (dx or clip.intersects(QRectF(col.x, 0, col.w, h).toAlignedRect())):
                    self._paint_col(p, col)
        p.end()

    def _paint_col(self, p, col):
        app = self.app
        r = QRectF(col.cx, 0, col.cw, self.col_h())
        card = QPainterPath()
        card.addRoundedRect(r, 5, 5)
        p.fillPath(card, qc(PANEL))
        p.save()
        p.setClipPath(card)
        p.fillRect(QRectF(r.left(), 0, r.width(), 5), QColor(col.color) if col.color else qc(PANEL))
        p.restore()
        fm = QFontMetrics(self.f_tag)
        p.setPen(QColor(MUT))
        p.setFont(self.f_tag)
        p.drawText(QRectF(col.cx, 7, col.cw, fm.height()), Qt.AlignCenter, self._fit_tag(col.tag, col.cw - 4))
        if col.ch is None and col.name:
            p.setPen(QColor(TXT))
            p.setFont(self.f_name)
            name = QFontMetrics(self.f_name).elidedText(col.name, Qt.ElideRight, int(col.cw - 4))
            p.drawText(QRectF(col.cx, 7 + fm.height(), col.cw, QFontMetrics(self.f_name).height()), Qt.AlignCenter, name)
        held = {g["idx"] for g in self.points.values() if g.get("mode") == "gain"}
        for idx, zone, kr, val, ph, led in self.unit_rects(col):
            db = app.gain(idx)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(app.led_color(idx)))
            p.drawEllipse(led.center(), 3.5, 3.5)
            draw_knob(p, kr, db, col.color, idx in held)
            p.setPen(QColor(TXT))
            f = self.f_val_l if val.height() >= 24 else (self.f_val if val.width() >= 34 else self.f_val_s)
            text = "—" if db is None else "%.1f" % db
            if QFontMetrics(f).horizontalAdvance(text) > val.width() - 2 and db is not None:
                text = "%.0f" % db
            p.setFont(f)
            p.drawText(val, Qt.AlignCenter, text)
            draw_phantom(p, ph, app.ph_level(idx), app.phantom(idx) is not None,
                         self.f_ph_l if ph.height() >= 20 else self.f_ph)

    def _fit_tag(self, one, avail):
        """« L 15 = EXP 15 », raccourci si la colonne est étroite (comme le float tk)."""
        fm = QFontMetrics(self.f_tag)
        if " = " not in one or fm.horizontalAdvance(one) <= avail:
            return one
        src, exp = one.split(" = ", 1)
        nums = exp.replace("EXP ", "")
        for cand in ("%s=%s" % (src.replace(" ", ""), exp.replace(" ", "")),
                     "%s · %s" % (src.replace(" ", ""), nums), exp, nums):
            if fm.horizontalAdvance(cand) <= avail:
                return cand
        return nums

    # -- toucher / souris ------------------------------------------------------
    def _hit(self, pos):
        if not self.live():
            return None
        for col in self.columns():
            if col.idxs and col.x <= pos.x() < col.x + col.w:
                for idx, zone, kr, val, ph, led in self.unit_rects(col):
                    if ph.adjusted(-3, -3, 3, 3).contains(pos):
                        return ("ph", idx)
                    if val.contains(pos):
                        return ("val", idx)
                    if zone.contains(pos):
                        return ("gain", idx)
                if len(col.idxs) >= 1:
                    return ("gain", self._nearest(col, pos))
        return None

    def _nearest(self, col, pos):
        rects = self.unit_rects(col)
        return min(rects, key=lambda r: abs(r[1].center().x() - pos.x()))[0]

    def _press(self, pid, pos, gpos):
        hit = self._hit(pos)
        if not hit:
            return
        kind, what = hit
        g = {"mode": kind, "idx": what, "y0": pos.y(), "p0": QPointF(gpos), "moved": False}
        if kind == "gain":
            db = self.app.gain(what)
            if db is None or self.app.locked:
                return
            g["db0"] = db
            self.app.dragging_start()
            self.app.pop.show_for(self, what)
        self.points[pid] = g
        self.update()

    def _move(self, pid, pos, gpos):
        g = self.points.get(pid)
        if not g:
            return
        d = QPointF(gpos) - g["p0"]
        if abs(d.x()) + abs(d.y()) > TAP_PX:
            g["moved"] = True
        if g["mode"] == "gain":
            db = quantize(g["db0"] + (g["y0"] - pos.y()) * self.app.sensitivity)
            if db != self.app.local.get(g["idx"]):
                self.app.set_gain_local(g["idx"], db)
                self.app.pop.show_for(self, g["idx"])

    def _release(self, pid, gpos):
        g = self.points.pop(pid, None)
        if not g:
            return
        if g["mode"] == "gain":
            self.app.dragging_end(g["idx"])
            self.app.pop.hide_soon()
        elif not g["moved"]:
            if g["mode"] == "ph":
                self.app.phantom_tap(g["idx"])
            elif g["mode"] == "val":
                self.app.edit_value(g["idx"])
        self.update()

    def event(self, e):
        t = e.type()
        if t in (QEvent.TouchBegin, QEvent.TouchUpdate, QEvent.TouchEnd, QEvent.TouchCancel):
            for pt in e.points():
                st = pt.state()
                gp = pt.globalPosition()
                if st == QEventPoint.State.Pressed:
                    self._press(pt.id(), pt.position(), gp)
                elif st == QEventPoint.State.Updated:
                    self._move(pt.id(), pt.position(), gp)
                elif st == QEventPoint.State.Released:
                    self._release(pt.id(), gp)
            if t == QEvent.TouchCancel:
                for pid in list(self.points):
                    self._release(pid, QPointF())
            e.accept()
            return True
        return super().event(e)

    @staticmethod
    def _from_touch(e):
        return e.device() is not None and e.device().type() == QInputDevice.DeviceType.TouchScreen

    def mousePressEvent(self, e):
        if not self._from_touch(e) and e.button() == Qt.LeftButton:
            self._press("mouse", e.position(), e.globalPosition())

    def mouseMoveEvent(self, e):
        if not self._from_touch(e):
            self._move("mouse", e.position(), e.globalPosition())

    def mouseReleaseEvent(self, e):
        if not self._from_touch(e) and e.button() == Qt.LeftButton:
            self._release("mouse", e.globalPosition())


class FloatWindow(Canvas):
    """Les 16 colonnes, calées sur les tranches de la LV1."""

    def columns(self):
        return self.app.cols

    def col_h(self):
        return self.app.strip_h

    def live(self):
        return not self.app.collapsed


class BoxWindow(Canvas):
    """Préampli(s) d'un canal posé(s) dans une zone de la LV1 (fractions de sa zone client) : cadre « Input » de la
    page Edit (tranche sélectionnée), zone Preamp de la page Channel (big : potards grand format)."""

    def __init__(self, app, big=False):
        super().__init__(app)
        self.big = big
        self.col = None
        self.key = None
        self.geom = None

    def columns(self):
        return [self.col] if self.col else []

    def knob_cap(self):
        if self.big and self.col:
            return 130 if len(self.col.idxs) == 1 else 96
        return None

    def sync(self, sel, hwnd, box):
        """sel = (canal, [préamplis]) ou None (cadre caché) ; hwnd = fenêtre LV1 où se poser ; box = fractions."""
        rect = client_rect(hwnd) if (sel and hwnd) else None
        if not rect:
            if self.isVisible():
                self.hide()
            return
        x, y, w, h = rect
        geom = (x + round(w * box[0]), y + round(h * box[1]), max(40, round(w * box[2])), max(60, round(h * box[3])))
        if sel != self.key or geom[2:] != (self.geom or (0, 0, 0, 0))[2:]:
            self.key = sel
            ch, idxs = sel
            col = Col(idxs[:2], ch)
            col.full = self.big
            col.x = col.cx = 0
            col.w = col.cw = geom[2]
            self.col = col
            self.app.refresh_col(col)
        if geom != self.geom:
            self.geom = geom
            self.setGeometry(*geom)
        if not self.isVisible():
            self.show()
            self.app._z_state = None
        self.update()


_LOGOS = {}


def logo_image(size, color):
    """Logo de l'appli (assets/logo.svg) à la taille voulue ; en gris (color False) : pas de console connectée."""
    key = (size, color)
    if key not in _LOGOS:
        img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        QSvgRenderer(QByteArray(LOGO_SVG.encode("utf-8"))).render(p, QRectF(0, 0, size, size))
        p.end()
        if not color:
            img = img.convertToFormat(QImage.Format_ARGB32)
            for y in range(size):
                for x in range(size):
                    c = img.pixelColor(x, y)
                    g = int(0.30 * c.red() + 0.59 * c.green() + 0.11 * c.blue())
                    img.setPixelColor(x, y, QColor(g, g, g, int(c.alpha() * 0.85)))
        _LOGOS[key] = img
    return _LOGOS[key]


class ToolBar(QWidget):
    """Languette (v3) : logo de l'appli (en couleur = console connectée, gris sinon), chevron de repli, menu.
    Posée dans l'espace vide de la barre du haut de la LV1 (demande de Joseph) ; sans LV1 : à gauche du float.
    Le float est fixe (calé sur la LV1) : plus rien ne se déplace à la main."""

    def __init__(self, app):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.app = app
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_AcceptTouchEvents)
        self.points = {}
        self.resize(78, 42)

    def zones(self):
        x, out = 0.0, []
        for f in TOOL_SPLIT:
            out.append(QRectF(x, 0, self.width() * f, self.height()))
            x += self.width() * f
        return out

    def item_at(self, pos):
        for item, z in zip(TOOL_ITEMS, self.zones()):
            if pos.x() < z.right():
                return item
        return TOOL_ITEMS[-1]

    def paintEvent(self, _e):
        app = self.app
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        path = QPainterPath()
        # même style que le bouton cadenas de la LV1 juste à droite (relevé : fond (17,17,17), contour
        # (160,160,160), coins de ~6 px) : la languette fait partie de la barre du haut (demande de Joseph)
        path.addRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 6, 6)
        p.fillPath(path, QColor(17, 17, 17))
        p.setPen(QPen(QColor(160, 160, 160), 1))
        p.drawPath(path)
        zl, za, zm = self.zones()
        pressed = {g["item"] for g in self.points.values()}
        for item, z in zip(TOOL_ITEMS, (zl, za, zm)):
            if item in pressed:
                hl = QPainterPath()
                hl.addRoundedRect(z.adjusted(3, 4, -3, -4), 4, 4)
                p.fillPath(hl, QColor(255, 255, 255, 40))
        # logo : couleur = console connectée, gris sinon
        ls = int(min(zl.width() - 6, h - 12))
        lc = QPointF(zl.center().x() + 2, h / 2)
        p.drawImage(QRectF(lc.x() - ls / 2, lc.y() - ls / 2, ls, ls), logo_image(ls, app.conn_state == "ok"))
        if app.locked:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(WARN))
            p.drawEllipse(QPointF(lc.x() + ls / 2 - 1, lc.y() - ls / 2 + 1), 3.5, 3.5)
        # chevron : tourne avec l'animation de repli
        c = za.center()
        p.save()
        p.translate(c)
        p.rotate(180 if app.collapsed else 0)
        p.setPen(QPen(QColor(TXT), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPolyline([QPointF(-7, 3.5), QPointF(0, -3.5), QPointF(7, 3.5)])
        p.restore()
        # menu (hamburger)
        x0, x1 = zm.center().x() - 8, zm.center().x() + 7
        p.setPen(QPen(QColor(TXT), 2.4, Qt.SolidLine, Qt.RoundCap))
        for dy in (-6, 0, 6):
            p.drawLine(QPointF(x0, h / 2 + dy), QPointF(x1, h / 2 + dy))
        p.end()

    def _press(self, pid, pos, gpos):
        self.points[pid] = {"item": self.item_at(pos), "p0": QPointF(gpos), "moved": False}
        self.update()

    def _move(self, pid, pos, gpos):
        g = self.points.get(pid)
        if g and abs(QPointF(gpos).x() - g["p0"].x()) + abs(QPointF(gpos).y() - g["p0"].y()) > TOOL_TAP_PX:
            g["moved"] = True

    def _release(self, pid):
        g = self.points.pop(pid, None)
        self.update()
        if not g or g["moved"]:
            return
        if g["item"] == "arrow":
            self.app.toggle_collapse()
        elif g["item"] == "more":
            self.app.more_menu(self.mapToGlobal(QPoint(0, self.height() + 2)))

    def event(self, e):
        t = e.type()
        if t in (QEvent.TouchBegin, QEvent.TouchUpdate, QEvent.TouchEnd, QEvent.TouchCancel):
            for pt in e.points():
                st = pt.state()
                if st == QEventPoint.State.Pressed:
                    self._press(pt.id(), pt.position(), pt.globalPosition())
                elif st == QEventPoint.State.Updated:
                    self._move(pt.id(), pt.position(), pt.globalPosition())
                elif st == QEventPoint.State.Released:
                    self._release(pt.id())
            if t == QEvent.TouchCancel:
                self.points.clear()
            e.accept()
            return True
        return super().event(e)

    def mousePressEvent(self, e):
        if not FloatWindow._from_touch(e) and e.button() == Qt.LeftButton:
            self._press("mouse", e.position(), e.globalPosition())

    def mouseMoveEvent(self, e):
        if not FloatWindow._from_touch(e):
            self._move("mouse", e.position(), e.globalPosition())

    def mouseReleaseEvent(self, e):
        if not FloatWindow._from_touch(e) and e.button() == Qt.LeftButton:
            self._release("mouse")


# --------------------------------------------------------------------------
#  Petites fenêtres : bulle des dB, confirmation, saisie
# --------------------------------------------------------------------------
class ValuePop(QWidget):
    """Bulle « +32.5 dB » en gros au-dessus du potard qu'on tourne : le doigt ne la cache pas."""

    def __init__(self, app):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
                         | Qt.WindowStaysOnTopHint)
        self.app = app
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.idx = None
        self.text = ""
        self.sub = ""
        self.color = None
        self.resize(150, 66)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._hide)

    def show_for(self, fw, idx):
        if not self.app.cfg.get("value_pop", True):
            return
        self.timer.stop()
        db = self.app.gain(idx)
        self.text = ("%+.1f dB" % db) if db is not None else "— dB"
        if self.isVisible() and self.idx == idx:
            self.update()
            return
        self.idx = idx
        self.sub = T("Gain ") + self.app.label(idx)
        self.color = self.app.color_of(idx)
        for col in fw.columns():
            for r in fw.unit_rects(col) if idx in col.idxs else ():
                if r[0] == idx:
                    c = fw.mapToGlobal(r[2].center().toPoint())
                    x, y = c.x() - self.width() // 2, c.y() - self.height() - 80
                    if y < 0:
                        y = c.y() + 80
                    self.move(max(0, x), y)
        self.show()
        self.update()

    def hide_soon(self, ms=700):
        self.timer.start(ms)

    def _hide(self):
        self.idx = None
        self.hide()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 1, self.width() - 2, self.height() - 2)
        path = QPainterPath()
        path.addRoundedRect(r, 10, 10)
        p.fillPath(path, QColor(20, 22, 25, 235))
        p.setPen(QPen(QColor(self.color or AMBER), 2))
        p.drawPath(path)
        p.setPen(QColor(TXT))
        p.setFont(QFont("Consolas", 20, QFont.Bold))
        p.drawText(QRectF(0, 4, self.width(), 36), Qt.AlignCenter, self.text)
        p.setPen(QColor(MUT))
        p.setFont(QFont("Segoe UI", 9, QFont.Bold))
        p.drawText(QRectF(0, 40, self.width(), 20), Qt.AlignCenter, self.sub)
        p.end()


DLG_CSS = """
QDialog { background: %(panel)s; border: 2px solid %(edge)s; border-radius: 10px; }
QLabel { color: %(txt)s; }
QLabel#title { color: %(edge)s; font: bold 14pt "Segoe UI"; }
QLabel#body { font: 11pt "Segoe UI"; }
QLineEdit { background: #000; color: %(txt)s; border: 1px solid %(line)s; border-radius: 6px;
            font: 16pt "Consolas"; padding: 6px; }
QPushButton { font: bold 13pt "Segoe UI"; padding: 10px 20px; border-radius: 8px; border: 0; }
QPushButton#cancel { background: %(btn)s; color: %(txt)s; }
QPushButton#ok { background: %(okbg)s; color: %(okfg)s; }
"""


class Dialog(QDialog):
    """Fenêtre au style du float : gros boutons pour le doigt, toujours devant, centrée sur le float."""

    def __init__(self, app, title, text, ok_text, danger=False, edit=None, parent=None, cancel_text=None):
        # parent : fenêtre sur laquelle se centrer (STAGE PATCH). Toujours devant : app._modal, passé en dernier par
        # le float quand il remet ses fenêtres au premier plan (3.1 : un message passé derrière la fenêtre STAGE
        # PATCH bloquait tout, Joseph : « il faut que tous les messages soient devant »)
        super().__init__(None, Qt.FramelessWindowHint | Qt.Dialog | Qt.WindowStaysOnTopHint)
        self.app = app
        self.setAttribute(Qt.WA_TranslucentBackground, False)
        edge = WARN if danger else TEAL
        self.setStyleSheet(DLG_CSS % {"panel": tc(PANEL), "edge": edge, "txt": TXT, "line": tc(LINE2),
                                      "btn": tc("#25282b"), "okbg": WARN if danger else TEAL,
                                      "okfg": "#ffffff" if danger else "#032"})
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 16)
        head = QHBoxLayout()
        self.led = QLabel("●")
        self.led.setStyleSheet("color:%s; font: 18pt 'Segoe UI';" % edge)
        head.addWidget(self.led)
        t = QLabel(title)
        t.setObjectName("title")
        head.addWidget(t, 1)
        lay.addLayout(head)
        b = QLabel(text)
        b.setObjectName("body")
        b.setWordWrap(True)
        b.setMinimumWidth(360)
        lay.addWidget(b)
        self.edit = None
        if edit is not None:
            self.edit = QLineEdit(edit)
            self.edit.selectAll()
            self.edit.returnPressed.connect(self.accept)
            lay.addWidget(self.edit)
        row = QHBoxLayout()
        c = QPushButton(cancel_text or T("Annuler"))
        c.setObjectName("cancel")
        c.clicked.connect(self.reject)
        o = QPushButton(ok_text)
        o.setObjectName("ok")
        o.clicked.connect(self.accept)
        row.addWidget(c)
        row.addStretch(1)
        row.addWidget(o)
        lay.addSpacing(8)
        lay.addLayout(row)
        self._blink = True
        if danger:
            tm = QTimer(self)
            tm.timeout.connect(self._tick)
            tm.start(450)
        self.adjustSize()
        fw = parent if parent is not None and parent.isVisible() else app.win
        c0 = fw.mapToGlobal(QPoint(fw.width() // 2, fw.height() // 2))
        self.move(max(0, c0.x() - self.width() // 2), max(0, c0.y() - self.height() // 2))

    def _tick(self):
        self._blink = not self._blink
        self.led.setStyleSheet("color:%s; font: 18pt 'Segoe UI';" % (WARN if self._blink else "#3a1d1b"))

    def ask(self):
        self.app._modal = self
        try:
            ok = self.exec() == QDialog.Accepted
        finally:
            self.app._modal = None
        if self.edit is not None:
            return self.edit.text().strip() if ok else None
        return ok


# --------------------------------------------------------------------------
#  Le float
# --------------------------------------------------------------------------
class QtFloat:
    def __init__(self, args, qapp):
        self.args = args
        self.qapp = qapp
        cfg = xf.load_cfg()
        self.cfg = cfg
        self.bank = cfg.get("bank", 0) if 0 <= cfg.get("bank", 0) < len(BANKS) else 0
        self.view = cfg.get("view") or ("x32" if cfg else "lv1")
        self.lv1_bank = cfg.get("lv1_bank", 0) if 0 <= cfg.get("lv1_bank", 0) < len(LV1_BANKS) else 0
        self.strip_w = float(cfg.get("strip_w", 46))
        self.strip_h = int(cfg.get("strip_h") or round(self.strip_w) + STRIP_EXTRA_H)
        self.auto_place = True           # v3 : float fixe, toujours calé sur la LV1 (demande de Joseph)
        self.theme = cfg.get("theme") if cfg.get("theme") in THEMES else DEFAULT_THEME
        set_theme_map(self.theme)
        x32_i18n.set_lang(cfg.get("lang", "en"))
        self.sensitivity = args.sensitivity
        self.clip_db = args.clip_db
        self.max_knob = None
        self.locked = False
        self.collapsed = False
        self._ph_k = {}                  # 48V affichés (fondu) : préampli -> 0..1
        self._ph_timer = QTimer()
        self._ph_timer.timeout.connect(self._ph_tick)
        self.conn_state = None
        self.active_scene_id = None      # dernière scène chargée / sauvegardée (surlignée dans le panneau)
        self.ip_text = args.ip or ""
        self._consoles, self._lv1_cards = [], []
        self._console_auto = None        # connexion ouverte d'office tant qu'aucune console (une fois)
        self.editor = None
        self.stage_win = None            # STAGE PATCH (x32_qt_stage.StagePatch), créée à la 1re ouverture
        self.stage_btn = None
        self.update = None
        self.autostart = None
        self.lv1_sources, self.exp_map, self.lv1_map, self.lv1_channels = {}, {}, {}, {}
        self.lv1_custom, self.lv1_custom_name = None, ""
        self._layout = None
        self._lv1_layer_seen = self._lv1_preset_seen = None
        self._lv1_lay = {}
        self.local = {}                  # préampli -> gain tenu pendant / juste après un glisser
        self._drags = 0
        self.cols = []

        # LV1 (comme le float tk, voir x32_gain_float.FloatApp._follow_lv1)
        self.detached = args.lv1_window
        self._lv1_hwnd = self._lv1_pid = None
        self._lv1_seek = 0.0
        self._lv1_found = {}
        self._detached_now = ()
        self._gone_since = None
        self._lv1_tab = None
        self._surface = "mixer1"
        if self.detached:
            self._lv1_tab = "Mixer 2" if self.detached == "MIXER2" else "Mixer 1"
            self._surface = "mixer2" if self.detached == "MIXER2" else "mixer1"
        self._wait_lv1 = bool(args.wait_lv1)
        self._shown = None
        self._z_state = None
        self._reader_args = self._reader_res = None
        # page Edit (tranche sélectionnée) et page Channel : lus à l'écran comme dans le float tk
        self._sel_col = None
        self._ch_page = None
        self._ch_hwnd = None
        self._lv1_channels = {}
        self._digits_learned = xf.load_learned_digits()
        self._poker = _Poke()
        self._poker.poke.connect(self.follow_lv1)
        self._server_seen = False
        self._refused_since = None

        if args.direct:
            self.backend = xf.DirectBackend(None if args.no_colors else args.companion, args.color_poll)
        else:
            self.backend = xf.ServerBackend(args.port, session_token=args.session_token)
        if args.direct and args.sim:
            self.backend.demo()
        elif args.direct and args.ip:
            self.backend.connect(args.ip)
        self.link = Link(self.backend)

        self.win = FloatWindow(self)
        self.tool = ToolBar(self)
        self.sel_box = BoxWindow(self)
        self.ch_box = BoxWindow(self, big=True)
        self.pop = ValuePop(self)
        import x32_qt_panels as qp       # ici : le module des panneaux importe celui-ci
        self.qp = qp
        self.panel = qp.Panel(self)
        self.menu = qp.MenuPopup(self)
        self.patch_btn = qp.PatchButton(self)
        self.show_btn = qp.ShowButton(self)
        if hasattr(self.backend, "stage"):          # STAGE PATCH (3.1) : bouton sous Input A / B de la page Patch
            import x32_qt_stage
            self.stage_btn = x32_qt_stage.StageButton(self)
            self.stage_btn_box = x32_qt_stage.STAGE_BTN_BOX
        self.toast = qp.Toast(self)
        self._toast_state = None if not args.lv1_window else "done"     # message de démarrage : une fois
        self._t_start = time.time()
        self._fg_hook = None
        self._install_fg_hook()
        try:
            icon = QIcon()
            for d in xf.ICON_PNG_B64:
                pm = QPixmap()
                pm.loadFromData(__import__("base64").b64decode(d), "PNG")
                icon.addPixmap(pm)
            qapp.setWindowIcon(icon)
        except Exception:
            pass
        x, y = self._apply_screen_profile(cfg.get("x", 200), cfg.get("y", 200))
        self.win.move(x + TAB_W, y)          # config partagée avec le float tk : sa fenêtre commence à la languette
        self.build_cols()

        self._save_timer = QTimer()
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self.save_cfg)
        self._t_poll = QTimer()
        self._t_poll.timeout.connect(self.apply_state)
        self._t_poll.start(200)
        self._t_follow = QTimer()
        self._t_follow.timeout.connect(self.follow_lv1)
        self._t_follow.start(100)
        threading.Thread(target=self._screen_reader, name="lecture-ecran", daemon=True).start()
        if args.lv1_front:
            QTimer.singleShot(500, lambda: self._lv1_front(15))
        self.follow_lv1()

    # -- état des préamplis ----------------------------------------------------
    def gain(self, idx):
        if idx in self.local:
            return self.local[idx]
        g = (self.link.snap or {}).get("gains")
        return g[idx] if g and idx < len(g) else None

    def phantom(self, idx):
        p = (self.link.snap or {}).get("phantom")
        return p[idx] if p and idx < len(p) else None

    def led_color(self, idx):
        m = self.link.meters or {}
        v = (m.get("v") or [None] * (idx + 1))[idx] if m.get("live") and idx < len(m.get("v") or []) else None
        if v is None:
            return "#333333"
        if v >= self.clip_db:
            return WARN
        if v >= self.clip_db - 10:
            return AMBER
        return OK if v > -60 else "#333333"

    def canvases(self):
        return (self.win, self.sel_box, self.ch_box)

    def color_of(self, idx):
        for cv in self.canvases():
            for col in cv.columns():
                if idx in col.idxs:
                    return col.color
        return None

    def ph_level(self, idx):
        """48V affiché, de 0 (éteint) à 1 (allumé) : suit l'état de la console en fondu (PH_MS)."""
        k = self._ph_k.get(idx)
        return k if k is not None else (1.0 if self.phantom(idx) else 0.0)

    def _ph_tick(self):
        step = self._ph_timer.interval() / float(PH_MS)
        moving = False
        for cv in self.canvases():
            for col in cv.columns():
                for idx in col.idxs:
                    target = 1.0 if self.phantom(idx) else 0.0
                    k = self._ph_k.get(idx, target)
                    if k != target:
                        k = min(target, k + step) if target > k else max(target, k - step)
                        moving = True
                    self._ph_k[idx] = k
        if moving:
            for cv in self.canvases():
                cv.update()
        else:
            self._ph_timer.stop()

    def label(self, idx):
        return strip_tag(idx)

    def set_gain_local(self, idx, db):
        self.local[idx] = db
        self.link.set_gain(idx, db)
        self._update_col_of(idx)

    def dragging_start(self):
        self._drags += 1

    def dragging_end(self, idx):
        self._drags = max(0, self._drags - 1)
        # l'état lu peut être en retard d'un tour : la valeur locale tient encore un instant
        QTimer.singleShot(800, lambda: self.local.pop(idx, None) if not self._held(idx) else None)

    def _held(self, idx):
        return any(g.get("mode") == "gain" and g.get("idx") == idx
                   for cv in self.canvases() for g in cv.points.values())

    def _update_col_of(self, idx):
        for col in self.cols:
            if idx in col.idxs:
                self.win.update(QRectF(col.x, 0, col.w, self.strip_h).toAlignedRect())
        for box in (self.sel_box, self.ch_box):
            if box.col and idx in box.col.idxs:
                box.update()

    def phantom_tap(self, idx):
        if self.locked:
            return
        on = self.phantom(idx)
        if on is None:
            return
        if on:
            self.link.set_phantom(idx, False)
        elif Dialog(self, T("Activer le +48 V ?"),
                    T("Voie %s : vérifiez qu'aucun micro ruban / dynamique non protégé n'est branché avant "
                    "d'activer l'alimentation fantôme.") % self.label(idx), T("Activer +48 V"), danger=True).ask():
            self.link.set_phantom(idx, True)

    def edit_value(self, idx):
        if self.locked:
            return
        cur = self.gain(idx)
        r = Dialog(self, T("Gain — voie %s") % self.label(idx), T("Valeur en dB (%.0f à +%.0f) :") % (GAIN_MIN, GAIN_MAX),
                   T("OK"), edit="%.1f" % (cur if cur is not None else 0.0)).ask()
        if r is None:
            return
        try:
            db = quantize(float(r.replace(",", ".")))
        except ValueError:
            Dialog(self, "Gain", T("« %s » n'est pas un nombre valide.") % r, T("OK")).ask()
            return
        self.set_gain_local(idx, db)
        QTimer.singleShot(1500, lambda: self.local.pop(idx, None) if not self._held(idx) else None)

    # -- colonnes ----------------------------------------------------------------
    def bank_name(self):
        if self.view == "lv1" and self.lv1_custom is not None:
            return self.lv1_custom_name
        return LV1_BANKS[self.lv1_bank][0] if self.view == "lv1" else BANKS[self.bank][0]

    def lv1_layout(self):
        exp_to_idx = {int(e): int(k) for k, e in (self.exp_map or {}).items() if e}
        if self.lv1_custom is not None:
            chans = self.lv1_custom
        else:
            start = LV1_BANKS[self.lv1_bank][1]
            chans = list(range(start, start + 16))
        return [(ch or 0, [exp_to_idx[e] for e in (self.lv1_sources.get(ch, []) if ch else []) if e in exp_to_idx])
                for ch in chans]

    def build_cols(self):
        if self.view == "lv1":
            self._layout = self.lv1_layout()
            self.cols = [Col(idxs, ch) for ch, idxs in self._layout]
        else:
            self._layout = None
            start = BANKS[self.bank][1]
            self.cols = [Col([start + k], None) for k in range(16)]
        self._relayout()
        self._refresh_cols()

    def _relayout(self):
        w = self.strip_w
        for i, col in enumerate(self.cols):
            col.x, col.w = int(round(i * w)), int(round((i + 1) * w)) - int(round(i * w))
            col.cx = int(round(i * w + w * CARD_L))
            col.cw = int(round(i * w + w * CARD_R)) - col.cx
        width = int(round(len(self.cols) * w))
        if (self.win.width(), self.win.height()) != (width, self.strip_h):
            self.win.setFixedSize(width, self.strip_h)
        self.win.update()

    def set_strip_size(self, w, h=None):
        w = max(28.0, min(140.0, w))
        h = self.strip_h if h is None else int(max(70, min(700, h)))
        if abs(w - self.strip_w) < 0.01 and h == self.strip_h:
            return
        self.strip_w, self.strip_h = w, h
        self._relayout()
        self.save_soon()

    def _refresh_cols(self):
        for col in self.cols:
            self.refresh_col(col)
        for box in (self.sel_box, self.ch_box):
            if box.col:
                self.refresh_col(box.col)
                box.update()

    def refresh_col(self, col):
        """Repère, couleur et nom (vue LV1 : la colonne EST le canal ; vue X32 : canal qui reçoit l'EXP)."""
        em, lc = self.exp_map or {}, self.lv1_channels or {}
        if col.ch == 0:
            col.tag, col.color, col.name = "", None, ""
            return
        if col.ch is not None:
            ch = col.ch
            exps = self.lv1_sources.get(ch, [])
            col.tag = ("%s = EXP %s" % (join_tags(col.idxs), "/".join(exp_txt(e) for e in exps)) if col.idxs
                       else ("EXP %s" % "/".join(exp_txt(e) for e in exps) if exps else ""))
        else:
            exp = em.get(str(col.idxs[0]), em.get(col.idxs[0]))
            col.tag = strip_tag(col.idxs[0]) + (" = EXP %s" % exp_txt(exp) if exp else "")
            lm = self.lv1_map or {}
            ch = (lm.get(str(exp), lm.get(exp)) if exp else None)
        info = (lc.get(str(ch), lc.get(ch)) or {}) if ch else {}
        col.color = info.get("color")
        col.name = info.get("label") or ("In %d" % ch if ch else "")

    def _ask_tablets(self, snap):
        """3.2 (décision de Joseph, 27/10) : tablette TouchOSC inconnue -> « Autoriser la tablette ? » (une fois par
        tablette et par lancement du float) ; oui = retenue par Gain Recall, non = ignorée jusqu'à son prochain
        lancement. Rien depuis une page détachée (un seul float pose la question)."""
        if self.args.lv1_window or getattr(self, "_tablet_open", False):
            return
        asked = self.__dict__.setdefault("_tablets_asked", set())
        for t in ((snap or {}).get("touchosc") or {}).get("pending") or []:
            ip = t.get("ip")
            if not ip or ip in asked:
                continue
            asked.add(ip)
            self._tablet_open = True
            try:
                text = T("Autoriser la tablette %s (%s) à piloter X/M32 Gain Recall ?") % (ip, t.get("name") or "?")
                ok = Dialog(self, T("Tablette TouchOSC"), text, T("Autoriser"), cancel_text=T("Refuser")).ask()
                self.backend._post("/api/touchosc/allow", {"ip": ip, "allow": bool(ok)})
            finally:
                self._tablet_open = False
            return

    def _ask_lv1_session(self, snap):
        """3.3 (demande de Joseph du 2026-12-09) : session LV1 chargée dont les gains gardés diffèrent de la
        console -> « Rappeler ? » avec ce qui change (48 V à part, voyant rouge s'il s'allume). Une fois par question."""
        if self.args.lv1_window or self.args.direct or getattr(self, "_session_open", False):
            return
        o = ((snap or {}).get("lv1_session") or {}).get("offer")
        if not o or o.get("id") == getattr(self, "_session_asked", None):
            return
        self._session_asked = o.get("id")
        d = o.get("diff") or {}

        def voies(lst):
            t = ", ".join(self.label(int(i)) for i in lst[:12])
            return t + (" …" if len(lst) > 12 else "")
        lines = [T("Gains X32 gardés avec cette session (%s).") % str(o.get("saved") or "?").replace("T", " ")]
        if d.get("gains"):
            lines.append(T("Gains à rappeler : %d voies (%s)") % (len(d["gains"]), voies(d["gains"])))
        if d.get("routing"):
            lines.append(T("Routing à rappeler : %s") % ", ".join(str(c) for c in (o.get("routing_names") or d["routing"])))
        if d.get("phantom_on"):
            lines.append(T("+48 V ALLUMÉ sur : %s") % voies(d["phantom_on"]))
        if d.get("phantom_off"):
            lines.append(T("+48 V éteint sur : %s") % voies(d["phantom_off"]))
        self._session_open = True
        try:
            ok = Dialog(self, T("Session LV1 « %s »") % o.get("name", "?"), "\n".join(lines), T("Rappeler"),
                        danger=bool(d.get("phantom_on")), cancel_text=T("Pas maintenant")).ask()
            r = self.backend._post("/api/lv1session/answer", {"id": o.get("id"), "accept": bool(ok)}) or {}
            if ok:
                res = r.get("result") or {}
                if r.get("ok"):
                    self.toast.say(T("Session LV1 « %s »") % o.get("name", "?"),
                                   T("%d gains rappelés") % res.get("sent_gain", 0), ok=True)
                else:
                    self.toast.say(T("Session LV1 « %s »") % o.get("name", "?"), r.get("error") or T("Échec"), ok=False)
        finally:
            self._session_open = False

    def _notify_lv1_session(self, snap):
        """3.3.0-a5 : rappel automatique au chargement d'une session -> notification en bas à droite (une fois ; celui
        d'avant l'ouverture du float n'est pas remontré)."""
        if self.args.lv1_window or self.args.direct:
            return
        n = ((snap or {}).get("lv1_session") or {}).get("notice")
        if not hasattr(self, "_notice_seen"):
            self._notice_seen = (n or {}).get("id")
            return
        if not n or n.get("id") == self._notice_seen:
            return
        self._notice_seen = n.get("id")
        if n.get("kind") == "save":                # 3.3.0-a6 : Save de la LV1 -> gains gardés avec la session
            if n.get("ok"):
                text = T("Session et gains X32 enregistrés (%d voies)") % n.get("gains", 0)
                if n.get("routing_names"):
                    text += " · " + T("routing : %s") % ", ".join(str(x) for x in n["routing_names"])
            else:
                text = T("Session enregistrée, mais aucune console lue : gains X32 NON gardés")
            self.toast.say(T("Session LV1 « %s »") % n.get("name", "?"), text, ok=bool(n.get("ok")))
            return
        parts = []
        if n.get("gains"):
            parts.append(T("%d gains rappelés") % n["gains"])
        if n.get("routing_names"):
            parts.append(T("routing : %s") % ", ".join(str(x) for x in n["routing_names"]))
        if n.get("phantom_off"):
            parts.append(T("+48 V éteint sur %d voies") % n["phantom_off"])
        if n.get("phantom_pending"):
            parts.append(T("+48 V à confirmer"))
        self.toast.say(T("Session LV1 « %s »") % n.get("name", "?"), " · ".join(parts) or T("Console à jour"), ok=True)

    def _session_ask_now(self):
        """Menu ⋮ (3.3.0-a4, demande de Joseph : « si j'appuie sur Not now, comment je les rappelle ? ») : la même
        question que pour une session chargée, pour la session ouverte."""
        r = self.backend._post("/api/lv1session/ask", {}) or {}
        if not r.get("ok"):
            self.toast.say(T("Session LV1"), r.get("error") or T("Échec"), ok=False)
        elif r.get("same"):
            self.toast.say(T("Session LV1 « %s »") % r.get("name", "?"),
                           T("La console est déjà comme dans la session."), ok=True)
        else:
            self._ask_lv1_session({"lv1_session": {"offer": r.get("offer")}})

    def _session_save_now(self):
        sess = (self.link.snap or {}).get("lv1_session") or {}
        name = sess.get("name") or "?"
        text = T("Garder les gains, le 48 V et le routing actuels de la console avec la session « %s » ?") % name
        if sess.get("saved"):
            text += "\n" + T("Remplace ceux gardés le %s.") % str(sess["saved"]).replace("T", " ")
        if not Dialog(self, T("Session LV1 « %s »") % name, text, T("Garder")).ask():
            return
        r = self.backend._post("/api/lv1session/save", {}) or {}
        self.toast.say(T("Session LV1 « %s »") % name,
                       T("Gains gardés avec la session.") if r.get("ok") else (r.get("error") or T("Échec")),
                       ok=bool(r.get("ok")))

    # -- boucle d'état (200 ms) --------------------------------------------------
    def apply_state(self):
        b = self.backend
        if b.needs_login and not getattr(self, "_login_open", False):
            self._login_open = True
            code = Dialog(self, T("Code d'accès"), T("Code d'accès de l'appli (affiché sur la page) :"), T("OK"),
                          edit="").ask()
            if code:
                b.login(code)
            self._login_open = False
        snap = self.link.snap
        self._ask_tablets(snap)
        self._ask_lv1_session(snap)
        self._notify_lv1_session(snap)
        if not self.args.direct:
            if b.reachable:
                self._server_seen, self._refused_since = True, None
            elif b.refused and self._server_seen:
                self._refused_since = self._refused_since or time.monotonic()
                if time.monotonic() - self._refused_since > 1.5:
                    self.quit()
                    return
        if not snap:
            return
        conn = "ok" if snap.get("connected") else ("trying" if snap.get("trying") else None)
        changed = conn != self.conn_state
        self.conn_state = conn
        self._consoles = snap.get("consoles") or []
        self._lv1_cards = snap.get("lv1_cards") or []
        # connexion : ouverte d'office tant que la console n'est pas connectée (une fois), refermée toute seule
        # dès la connexion si c'est elle qui s'était ouverte
        if self._console_auto is None:
            if snap.get("connected"):
                self._console_auto = False
            elif not snap.get("trying") and b.reachable:
                self._console_auto = True
                if not self.panel.mode:
                    self.panel.open("console", auto=True)
        elif self._console_auto and snap.get("connected"):
            self._console_auto = False
            if self.panel.mode == "console" and self.panel.auto:
                self.panel.close_panel()
        if snap.get("lang"):
            self._apply_language(snap["lang"])
        self._startup_toast(snap)
        if snap.get("autostart_ok"):
            self.autostart = bool(snap.get("autostart"))
        self.update = snap.get("update")
        self.exp_map = snap.get("exp_map") or {}
        self.lv1_map = snap.get("lv1_map") or {}
        self.lv1_channels = snap.get("lv1_channels") or {}
        self._lv1_channels = self.lv1_channels          # nom utilisé par les méthodes reprises du float tk
        self.lv1_sources = {int(k): [int(e) for e in v] for k, v in (snap.get("lv1_sources") or {}).items()}
        lay = (snap.get("lv1_layers") or {}).get(self._surface) or (
            snap.get("lv1_layer") if self._surface == "mixer1" else None) or {}
        self._lv1_lay = lay
        if self._surface != getattr(self, "_surface_seen", None):
            self._surface_seen = self._surface
            self._lv1_layer_seen = self._lv1_preset_seen = None
        key = (lay.get("mode"), lay.get("page"), tuple(lay.get("channels") or ()))
        rebuild = False
        if key != self._lv1_layer_seen:
            self._lv1_layer_seen = key
            lb, chans = lay.get("bank"), lay.get("channels")
            if self.view == "lv1" and chans:
                if lb is not None and 0 <= lb < len(LV1_BANKS):
                    self.lv1_bank, self.lv1_custom = lb, None
                else:
                    self.lv1_custom = list(chans)[:16] + [None] * (16 - len(chans))
                    self.lv1_custom_name = ("LV1 Custom %d" % (lay.get("page", 0) + 1) if lay.get("mode") == 1
                                            else "LV1 Mix (Talk Back)")
                rebuild = True
        preset = lay.get("preset_name")
        has_inputs = any(lay.get("channels") or [])
        # déplié quand la section Input est visible (Top, ou Middle sans Big Fader), replié sinon ; appli
        # d'avant (pas de « bays ») : SndChk / Setup comme le float tk. Seulement quand ça CHANGE : un repli /
        # dépli à la main tient jusqu'au prochain changement dans la LV1.
        bay = lay.get("input_bay")
        state = (preset, bay, has_inputs)
        if preset and state != self._lv1_preset_seen:
            self._lv1_preset_seen = state
            if "bays" in lay:
                # déplié dès que la section Input est affichée, y compris en Bottom sous les faders (Small Fader en
                # Middle) : posé sur les cadres du bas, par-dessus le bas des faders (choix de Joseph, 2026-10-14)
                want_open = bay is not None and has_inputs
            else:
                want_open = preset in AUTO_OPEN_MODES and has_inputs
            if want_open == self.collapsed:
                self.toggle_collapse()
        if self.view == "lv1" and self.lv1_layout() != self._layout:
            rebuild = True
        if rebuild:
            self.build_cols()
        else:
            self._refresh_cols()
        self.win.update()
        if not self._ph_timer.isActive():
            self._ph_timer.start(16)
        if changed:
            self.tool.update()

    # -- LV1 : devant / derrière, caché, calage (100 ms) -------------------------
    def follow_lv1(self):
        now = time.time()
        if self._lv1_hwnd and not window_alive(self._lv1_hwnd):
            self._lv1_hwnd = None
        if now >= self._lv1_seek:
            self._lv1_seek = now + 2.0
            found = lv1_windows()
            self._lv1_found = found
            self._detached_now = tuple(k for k in found if k != "main")
            if not self._lv1_hwnd:
                self._lv1_hwnd = found.get(self.detached or "main")
                self._lv1_pid = window_pid(self._lv1_hwnd) if self._lv1_hwnd else None
        lv1 = self._lv1_hwnd
        if self.detached:
            if lv1:
                self._gone_since = None
            else:
                self._gone_since = self._gone_since or now
                if now - self._gone_since > 4:
                    self.quit()
                    return
        fg = foreground_window()
        front = (not lv1) or (fg and window_pid(fg) in (self._lv1_pid, os.getpid()))
        res, self._reader_res = self._reader_res, None
        if res:
            tab = res.get("tab")                  # illisible : on garde le dernier connu
            if tab:
                self._lv1_tab = tab
                if tab in MIXER_TABS:
                    self._surface = "mixer2" if tab == "Mixer 2" else "mixer1"
            if "sel" in res:                      # tranche désélectionnée -> cadre vide
                self._sel_col = res["sel"]
            if "page" in res:
                self._ch_hwnd = res["page"]
                self._ch_page = self._resolve_channel(res["ch"]) if res.get("ch") else None
        if not (lv1 and not window_iconic(lv1) and front and not self._drags):
            self._reader_args = None              # pas de lecture d'écran : LV1 absente / derrière, ou glisser
        else:
            self._reader_args = {
                "hwnd": lv1, "detached": self.detached, "tab": self._lv1_tab, "found": dict(self._lv1_found),
                "names": tuple(t for t in LV1_TABS if t.replace(" ", "").upper() not in self._detached_now),
                "edit": self._lv1_lay.get("preset_name") == "Edit"}
        if lv1:
            self._wait_lv1 = True
        shown = not (lv1 and (window_iconic(lv1) or (self._lv1_tab and self._lv1_tab not in MIXER_TABS)))
        if self._wait_lv1 and not lv1:
            shown = False
        if shown != self._shown:
            self._shown = shown
            if shown:
                if not self.collapsed:
                    self.win.show()
                self.tool.show()
                self._z_state = None
            else:
                self.win.hide()
                self.tool.hide()
                self.pop.hide()
        if shown and lv1 and self.auto_place and not window_iconic(lv1):
            self._auto_fit(lv1)
        lv1_up = bool(lv1) and not window_iconic(lv1)
        sel = None
        if shown and lv1_up and self._lv1_tab in MIXER_TABS and self._lv1_lay.get("preset_name") == "Edit":
            sel = self._sel_channel()
        self.sel_box.sync(sel, lv1, SEL_BOX)
        self.ch_box.sync(self._ch_page if (lv1_up and not self.detached) else None, self._ch_hwnd, CH_BOX)
        if shown:
            self._place_tool(lv1)
        main_lv1 = lv1 if (lv1_up and not self.detached) else None
        self._sync_tile(self.patch_btn, PATCH_BOX, main_lv1 if self._lv1_tab == "Patch" else None)
        self._sync_tile(self.show_btn, SHOW_BOX, main_lv1 if self._lv1_tab == "Show" else None)
        if self.stage_btn:
            self._sync_tile(self.stage_btn, self.stage_btn_box, main_lv1 if self._lv1_tab == "Patch" else None)
        if self.stage_win:
            self.stage_win.sync(main_lv1, self._lv1_tab == "Patch")
        self.sync_panel()
        if not shown and self.menu.isVisible():
            self.menu.hide()
        self._front = bool(front)
        hwnds = [int(w.winId()) for w in self._windows() if w.isVisible()]
        if hwnds:
            key = (len(hwnds),)
            if front:
                if self._z_state != ("top",) + key:
                    for h in hwnds:
                        set_topmost(h, True)
                    self._z_state = ("top",) + key
            else:
                # autre appli active : JUSTE AU-DESSUS DE LA LV1, sous la fenêtre qui la recouvre (3.0.1). Se placer
                # par rapport à la LV1 elle-même est refusé (administrateur) ; sous la fenêtre au-dessus d'elle, non.
                # Essayé avant : sous l'appli active (3.0.0 : float au-dessus de Reaper) puis tout en dessous (gains
                # invisibles dès qu'une appli est devant).
                above = self._window_above(lv1, set(hwnds)) if lv1 else None
                if self._z_state != ("above", above) + key:
                    for h in hwnds:
                        set_topmost(h, False)
                        if above:
                            place_after(h, above)
                        else:
                            place_after(h, 0)          # rien au-dessus de la LV1 : en haut des fenêtres normales
                    self._z_state = ("above", above) + key

    @staticmethod
    def _window_above(lv1, mine):
        """Première fenêtre visible, normale (pas « toujours devant ») et pas à nous, au-dessus de la LV1."""
        ctypes, u32 = xf._user32()
        if not u32:
            return None
        u32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        h, n = lv1, 0
        while n < 400:
            n += 1
            h = u32.GetWindow(h, 3)                    # GW_HWNDPREV : fenêtre juste au-dessus
            if not h:
                return None
            if h in mine or not u32.IsWindowVisible(h):
                continue
            if u32.GetWindowLongW(h, -20) & 0x8:       # WS_EX_TOPMOST : on s'arrête sous les « toujours devant »
                return None
            return h
        return None

    def _windows(self):
        # ordre = ordre de passage au premier plan : le dernier finit DEVANT (STAGE PATCH en premier, messages et
        # notification en dernier : jamais cachés, 3.1)
        return tuple(w for w in (self.stage_win, self.win, self.tool, self.sel_box, self.ch_box, self.panel, self.menu,
                                 self.patch_btn, self.show_btn, self.stage_btn, getattr(self, "toast", None),
                                 getattr(self, "_modal", None)) if w is not None)

    def raise_now(self, w):
        """Fenêtre qui vient de s'ouvrir (menu, panneau...) : au premier plan tout de suite si la LV1 ou le float
        est actif, sans attendre le tour suivant (menus qui avaient du mal à apparaître)."""
        if w.isVisible() and getattr(self, "_front", True):
            set_topmost(int(w.winId()), True)
        self._z_state = None

    def _install_fg_hook(self):
        """Réagit tout de suite quand la fenêtre active change (au lieu d'attendre le tour de 100 ms) : float qui
        arrivait avec du retard, ou restait devant une autre appli."""
        try:
            import ctypes
            from ctypes import wintypes
            proto = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG,
                                       wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
            self._fg_cb = proto(lambda *_a: QTimer.singleShot(0, self.follow_lv1))
            u32 = ctypes.windll.user32
            u32.SetWinEventHook.restype = wintypes.HANDLE
            u32.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, proto, wintypes.DWORD,
                                            wintypes.DWORD, wintypes.DWORD]
            # 3 = EVENT_SYSTEM_FOREGROUND ; 0x16/0x17 = réduction / restauration ; 0 = WINEVENT_OUTOFCONTEXT
            self._fg_hook = [u32.SetWinEventHook(a, b, None, self._fg_cb, 0, 0, 0) for a, b in ((3, 3), (0x16, 0x17))]
        except (AttributeError, OSError):
            self._fg_hook = None

    def _sync_tile(self, pb, box, lv1):
        """Bouton posé sur une page de la LV1 (fenêtre principale) : tuile « X32 Routing » (Patch), « X32 Gains »
        (Show). lv1 None = caché."""
        rect = client_rect(lv1) if lv1 else None
        if not rect or rect[2] < 400:
            if pb.isVisible():
                pb.hide()
            return
        x, y, w, h = rect
        geom = (x + round(w * box[0]), y + round(h * box[1]), round(w * box[2]),
                round(h * box[3]))
        if (pb.x(), pb.y(), pb.width(), pb.height()) != geom:
            pb.setGeometry(*geom)
        if not pb.isVisible():
            pb.show()
            self.raise_now(pb)
        pb.update()

    def sync_panel(self):
        """Panneau (Scènes, Routing, Consoles, connexion) : visible avec les colonnes, caché sinon."""
        pn = self.panel
        on_page = ((pn.mode == "routing" and self.patch_btn.isVisible())      # page Patch : sous la tuile Routing
                   or (pn.mode == "scenes" and self.show_btn.isVisible()))    # page Show : à côté du bouton
        show = bool(pn.mode) and ((bool(self._shown) and not self.collapsed) or on_page)
        if show:
            pn.place()
            if not pn.isVisible():
                pn.show()
                self.raise_now(pn)
        elif pn.isVisible():
            pn.hide()

    def edit_routing(self, src):
        r = self.backend.routing_model(src)
        choices, slots = self.backend.routing_choices()
        if not r.get("ok") or not choices:
            Dialog(self, "Routing", r.get("error") or T("Éditeur indisponible"), T("OK")).ask()
            return
        if self.editor and self.editor.isVisible():
            self.editor.close()
        self.editor = self.qp.RoutingEditor(self, src, r, choices, slots)
        self.editor.show()
        self.editor.raise_()
        self.editor.activateWindow()

    def toggle_stage(self, docked=False):
        """STAGE PATCH (3.1) : PATCH MAP + faces des boîtiers (étiquettes stockées par l'appli principale). docked =
        ouverte par le bouton de la page Patch (cachée quand la LV1 affiche une autre page)."""
        if not hasattr(self.backend, "stage"):
            Dialog(self, T("Patch de scène"), T("Disponible avec l'appli principale (pas en --direct)."), T("OK")).ask()
            return
        import x32_qt_stage
        if self.stage_win is None:
            self.stage_win = x32_qt_stage.StagePatch(self)
        if self.stage_win.is_open and self.stage_win.isVisible():
            self.stage_win.close_win()
        else:
            self.stage_win.open(docked)
        if self.stage_btn:
            self.stage_btn.update()

    def stage_lv1(self):
        """Fenêtre principale de la LV1 si elle est à l'écran (STAGE PATCH posée sur sa zone de patch), sinon None."""
        lv1 = self._lv1_hwnd
        return lv1 if (lv1 and not self.detached and window_alive(lv1) and not window_iconic(lv1)) else None

    def _place_tool(self, lv1):
        """Languette dans l'espace vide de la barre du haut de la LV1 (fenêtre principale) ; Mixer détaché ou
        pas de LV1 : à gauche des colonnes, comme l'ancienne languette."""
        rect = client_rect(lv1) if (lv1 and not self.detached and not window_iconic(lv1)) else None
        if rect and rect[2] >= 400:
            x, y, w, h = rect
            geom = (x + round(w * TOOL_BOX[0]), y + round(h * TOOL_BOX[1]),
                    max(60, round(w * TOOL_BOX[2])), max(32, round(h * TOOL_BOX[3])))
        else:
            p = self.win.pos()
            geom = (p.x() - 80, p.y(), 78, 42)
        if (self.tool.x(), self.tool.y(), self.tool.width(), self.tool.height()) != geom:
            self.tool.setGeometry(*geom)

    # Lectures d'écran (onglet, tranche sélectionnée en mode Edit, page Channel) et vérification contre le patch :
    # reprises telles quelles du float tk (validées sur la LV1 de Joseph). Elles n'utilisent que des données
    # (exp_map, lv1_sources, _lv1_channels, _lv1_lay, _sel_col, _digits_learned), pas d'interface.
    def _screen_reader(self):
        """Fil des lectures d'écran (3.0.1, deux vitesses) : l'onglet toutes les TAB_EVERY (le float suivait les
        changements de page avec un retard visible : lecture toutes les 0,3 s + tour de 0,1 s), le reste toutes les
        FULL_EVERY. Ne touche jamais à l'interface : dépose ses résultats dans _reader_res (fusionnés), et prévient
        le float tout de suite quand l'onglet change."""
        cache, last_full, last_tab = {}, 0.0, None
        while True:
            args = self._reader_args
            if not args:
                time.sleep(0.05)
                continue
            try:
                lv1 = args["hwnd"]
                tab = None if args["detached"] else lv1_tab(lv1, args["names"])
                res = {"tab": tab}
                now = time.time()
                if now - last_full >= FULL_EVERY:
                    last_full = now
                    if args["edit"]:
                        col = xf.lv1_selected_column_top(lv1)
                        res["sel"] = col if col is not None else xf.lv1_selected_column(lv1)
                    if not args["detached"]:
                        found = args["found"]
                        page = found.get("CHANNEL") or (
                            found.get("main") if (tab or args["tab"]) == "Channel" else None)
                        res["page"] = page
                        res["ch"] = (xf.lv1_channel_page(page, cache, self._digits_learned)
                                     if page and not window_iconic(page) else None)
                self._reader_res = dict(self._reader_res or {}, **res)
                if tab and tab != last_tab:
                    last_tab = tab
                    self._poker.poke.emit()
            except Exception as e:          # une lecture ratée ne doit pas arrêter le fil
                print("Lecture d'écran : %s" % e)
            time.sleep(TAB_EVERY)

    _resolve_channel = xf.FloatApp._resolve_channel
    _learn_digits = xf.FloatApp._learn_digits
    _preamps = xf.FloatApp._preamps
    _sel_channel = xf.FloatApp._sel_channel
    _channel_color = xf.FloatApp._channel_color

    # -- calage ------------------------------------------------------------------
    def recalibrate(self):
        """Menu « Recaler sur la LV1 » : refait le calage même si la fenêtre de la LV1 n'a pas bougé."""
        self._auto_geom = None
        self._lv1_seek = 0.0
        self._lv1_hwnd = None

    def _auto_fit(self, lv1):
        rect = client_rect(lv1)
        y0 = BAY_Y0.get(self._lv1_lay.get("input_bay"), AUTO_Y0)      # Input en Top ou en Middle
        if not rect or rect[2] < 400 or (rect, y0) == getattr(self, "_auto_geom", None):
            return
        self._auto_geom = (rect, y0)
        x, y, w, h = rect
        self.set_strip_size(w * AUTO_PITCH, round(h * QT_AUTO_H))
        self.win.move(x + round(w * AUTO_X0), y + round(h * y0))
        self.save_soon()

    def _apply_screen_profile(self, x, y):
        """Comme le float tk : calage mémorisé pour cet écran, sinon le dernier mis à l'échelle."""
        layout = self.cfg.get("layout")
        if layout != LAYOUT_VERSION:
            dx, dy = (OLD_TAB_W[layout] - TAB_W, 0) if layout in OLD_TAB_W else (-TAB_W, OLD_TITLE_H)
            x, y = x + dx, y + dy
            for prof in (self.cfg.get("screens") or {}).values():
                prof["dx"] = prof.get("dx", 0) + dx
                prof["dy"] = prof.get("dy", 0) + dy
        rect = monitor_rect(x, y)
        screens = self.cfg.get("screens") or {}
        if not rect:
            return x, y
        prof = screens.get("%dx%d" % (rect[2], rect[3]))
        if prof:
            self.strip_w = float(prof.get("strip_w", self.strip_w))
            self.strip_h = int(prof.get("strip_h") or self.strip_h)
            return rect[0] + prof["dx"], rect[1] + prof["dy"]
        last = screens.get(self.cfg.get("last_screen") or "")
        if last:
            try:
                w0, h0 = (int(v) for v in self.cfg["last_screen"].split("x"))
            except ValueError:
                return x, y
            s = min(rect[2] / float(w0), rect[3] / float(h0))
            self.strip_w = float(last.get("strip_w", self.strip_w)) * s
            self.strip_h = int(int(last.get("strip_h") or self.strip_h) * s)
            return rect[0] + int(last["dx"] * rect[2] / float(w0)), rect[1] + int(last["dy"] * rect[3] / float(h0))
        return x, y

    def save_soon(self):
        self._save_timer.start(800)

    def save_cfg(self):
        p = self.win.pos()
        x, y = p.x() - TAB_W, p.y()        # repère du float tk (voir __init__)
        screens = dict(self.cfg.get("screens") or {})
        last = self.cfg.get("last_screen")
        rect = monitor_rect(x, y)
        if rect:
            last = "%dx%d" % (rect[2], rect[3])
            screens[last] = {"dx": x - rect[0], "dy": y - rect[1], "strip_w": round(self.strip_w, 3),
                             "strip_h": self.strip_h}
        cfg = dict(self.cfg)            # garde les réglages propres au float tk (routing_view...)
        cfg.update({"bank": self.bank, "view": self.view, "lv1_bank": self.lv1_bank,
                    "strip_w": round(self.strip_w, 3), "strip_h": self.strip_h, "theme": self.theme, "x": x, "y": y,
                    "screens": screens, "last_screen": last, "layout": LAYOUT_VERSION,
                    "auto_place": True, "value_pop": self.cfg.get("value_pop", True)})
        self.cfg = cfg
        xf.save_cfg(cfg)

    # -- languette et menu -------------------------------------------------------
    def toggle_collapse(self):
        """Repli / dépli des colonnes (sans animation, demande de Joseph). La languette reste."""
        self.collapsed = not self.collapsed
        self.pop.hide()
        if self.collapsed:
            self.win.hide()
        elif self._shown:
            self.win.show()
            self._z_state = None
        self.sync_panel()
        self.tool.update()

    def toggle_lock(self):
        self.locked = not self.locked
        self.tool.update()

    def select_bank(self, name):
        for view, banks in (("lv1", LV1_BANKS), ("x32", BANKS)):
            for i, (n, _s) in enumerate(banks):
                if n == name:
                    self.view = view
                    self.lv1_custom = None
                    if view == "lv1":
                        self.lv1_bank = i
                    else:
                        self.bank = i
                    self.build_cols()
                    self.save_cfg()
                    return

    def set_theme(self, name):
        self.theme = name
        set_theme_map(name)
        self.win.update()
        self.save_cfg()

    def more_menu(self, gpos=None):
        """Menu de la languette (hamburger) : retoucher le hamburger le referme."""
        if self.menu.isVisible():
            self.menu.hide()
        else:
            self.menu.show_entries(self._menu_entries())

    def _menu_entries(self):
        """Entrées : (texte, action) ; (texte, action, coché) ; (texte, [sous-menu]) ; (texte, None) = info ; "-"."""
        bank = self.bank_name()
        banks = ([(n, lambda n=n: self.select_bank(n), n == bank, "radio") for n, _s in LV1_BANKS] + ["-"]
                 + [(n, lambda n=n: self.select_bank(n), n == bank, "radio") for n, _s in BANKS])
        themes = [(T(n) + (T("  (défaut)") if n == DEFAULT_THEME else ""), lambda n=n: self.set_theme(n), n == self.theme, "radio")
                  for n in THEMES]
        e = [(T("Banque : %s") % bank, banks),
             (T("Recaler sur la LV1"), self.recalibrate),
             (T("Bulle des dB en réglant"), lambda: (self.cfg.__setitem__("value_pop", not self.cfg.get("value_pop", True)),
                                                  self.save_soon()), self.cfg.get("value_pop", True)),
             "-",
             (T("Scènes…"), lambda: self.panel.toggle("scenes")),
             (T("Routing…"), lambda: self.panel.toggle("routing")),
             (T("Stage patch…"), lambda: self.toggle_stage(False))]
        sess = ((getattr(self.link, "snap", None) or {}).get("lv1_session") or {}) if not self.args.direct else {}
        if sess.get("name"):                       # 3.3.0-a4 : rappel / enregistrement à la demande
            e.append((T("Rappeler les gains de la session LV1…"), self._session_ask_now))
            e.append((T("Garder les gains dans la session LV1…"), self._session_save_now))
        if hasattr(self.backend, "consoles_add"):
            e.append((T("Consoles…"), lambda: self.panel.toggle("consoles")))
        e.append((T("Console (IP, connexion)"), lambda: self.panel.toggle("console"), self.panel.mode == "console"))
        if not self.args.direct:
            e.append((T("Ouvrir la page dans le navigateur"),
                      lambda: xf.open_url("http://127.0.0.1:%d/" % self.args.port)))
            e.append((T("Template TouchOSC…"), self._touchosc_template))
        e += [(T("Verrouiller l'édition"), self.toggle_lock, self.locked),
              (T("Fond de la fenêtre"), themes),
              ("Language / Langue", [(name, lambda c=code: self.set_language(c), code == x32_i18n.LANG, "radio")
                                     for code, name in x32_i18n.LANGS]),
              "-",
              ("%s v%s (float Qt %s)" % (APP_SHORT, APP_VERSION, QT_FLOAT_VERSION), None)]
        if self.update and self.update.get("url"):
            e.append((T("⬆ Mise à jour %s disponible…") % self.update.get("version"),
                      lambda: xf.open_url(self.update["url"])))
        e.append((T("Fermer le float"), self.quit))
        if not self.args.direct:
            if self.autostart is not None:
                e.append((T("Lancer avec Windows"), lambda: self._toggle_autostart(not self.autostart), self.autostart))
            e.append((T("Quitter l'appli"), self._quit_app))
        return e

    def _startup_toast(self, snap):
        """Au démarrage (3.0.1, demande de Joseph) : petit message en bas à droite, l'appli est active et les
        consoles trouvées ; ou, faute de console au bout de TOAST_WAIT, comment en choisir une."""
        if self._toast_state == "done":
            return
        cons = [c for c in (snap.get("consoles") or []) if c.get("connected")]
        if snap.get("connected") and cons:
            if len(cons) == 1:
                c = cons[0]
                text = T("Connecté à %s (%s)") % (c.get("name") or "X32", c.get("ip") or "?")
            else:
                text = T("%d consoles connectées") % len(cons)
            self.toast.say(T("X/M32 Gain Recall est actif"), text, ok=True)
            self._toast_state = "done"
        elif time.time() - self._t_start > TOAST_WAIT and self._toast_state is None:
            self.toast.say(T("X/M32 Gain Recall est actif"),
                           T("Aucune console trouvée pour l'instant : menu → Console."), ok=False, ms=9000)
            self._toast_state = "waiting"          # le message « connecté » viendra quand même ensuite

    def set_language(self, lang):
        """Anglais / français : enregistré par l'appli principale (aussi pour l'icône près de l'horloge et les
        floats des Mixers détachés), ou dans la configuration du float en --direct."""
        self._apply_language(lang)
        self.cfg["lang"] = x32_i18n.LANG
        self.save_soon()
        if hasattr(self.backend, "_post"):
            self.backend._post("/api/lang", {"lang": x32_i18n.LANG})

    def _apply_language(self, lang):
        if lang == x32_i18n.LANG:
            return
        x32_i18n.set_lang(lang)
        if self.panel.mode:
            self.panel.open(self.panel.mode, self.panel.auto)
        for w in (self.win, self.tool, self.patch_btn, self.show_btn, self.stage_btn):
            if w:
                w.update()

    def _toggle_autostart(self, on):
        r = self.backend.set_autostart(on)
        if r.get("ok"):
            self.autostart = r.get("on")
        else:
            Dialog(self, T("Lancer avec Windows"), r.get("error") or T("Impossible"), T("OK")).ask()

    def _touchosc_template(self):
        """Template de la tablette (28/10, plug and play) : écrit par l'appli à côté de ses données et montré dans
        l'Explorateur ; la marche à suivre en notification (toujours devant)."""
        r = self.backend._post("/api/touchosc/template", {}) or {}
        if r.get("ok"):
            self.toast.say(T("Template TouchOSC"), T("Ouvrez ce fichier dans TouchOSC sur ce PC, puis activez Editor "
                                                     "Network > Server pour les tablettes. OSC : Browse → « XM32 Gain "
                                                     "Recall », Receive Port 9301."), ok=True, ms=15000)
        else:
            Dialog(self, T("Template TouchOSC"), r.get("error") or self.backend.last_error or T("Impossible"),
                   T("OK")).ask()

    def _quit_app(self):
        if Dialog(self, T("Quitter l'appli ?"), T("Le float, la page et la connexion à la console s'arrêtent."),
                  T("Quitter"), danger=True).ask():
            self.backend.quit_app()
            self.quit()

    def _lv1_front(self, tries):
        ctypes, u32 = xf._user32()
        hwnd = find_lv1_window()
        if not (u32 and hwnd) or u32.GetForegroundWindow() == hwnd:
            return
        if u32.IsIconic(hwnd):
            u32.ShowWindow(hwnd, 9)
        u32.SetForegroundWindow(hwnd)
        if tries > 1:
            QTimer.singleShot(200, lambda: self._lv1_front(tries - 1))

    def quit(self):
        if self.editor:
            self.editor.orig = self.editor.model         # pas de question en quittant
            self.editor.close()
        try:
            self.save_cfg()
        except Exception:
            pass
        self.link.stop = True
        self.backend.close()
        self.qapp.quit()


def main():
    ap = argparse.ArgumentParser(description=APP_SHORT + " (Float Qt) — float v3, multi-touch")
    ap.add_argument("--version", action="version", version="%s Float Qt %s - by %s" % (APP_SHORT, QT_FLOAT_VERSION,
                                                                                         APP_AUTHOR))
    ap.add_argument("--port", type=int, default=8032, help="port local de l'appli principale (défaut 8032)")
    ap.add_argument("--session-token", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--lv1-front", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--wait-lv1", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--lv1-window", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--direct", action="store_true", help="connexion OSC directe à la console")
    ap.add_argument("--ip", help="adresse IP de la X32 (avec --direct)")
    ap.add_argument("--sim", action="store_true", help="simulateur de X32 intégré (avec --direct)")
    ap.add_argument("--clip-db", type=float, default=-3.0, help="seuil (dBFS) de la diode rouge (défaut -3)")
    ap.add_argument("--sensitivity", type=float, default=GAIN_DB_PER_PX, help="dB par pixel (défaut 0.05)")
    ap.add_argument("--companion", nargs="?", const="http://127.0.0.1:8000", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--no-colors", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--color-poll", type=float, default=1.0, help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.lv1_window:
        main_cfg = xf.load_cfg()
        xf.CFG_PATH = os.path.join(os.path.dirname(xf.CFG_PATH), "x32_float_config_%s.json" % args.lv1_window)
        if not os.path.exists(xf.CFG_PATH):
            xf.save_cfg({k: v for k, v in main_cfg.items() if k in ("theme", "view", "routing_view")})
    qapp = QApplication(sys.argv[:1])
    qapp.setQuitOnLastWindowClosed(False)
    QtFloat(args, qapp)
    sys.exit(qapp.exec())


if __name__ == "__main__":
    main()
