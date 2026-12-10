"""Fenêtre de réglages (tkinter) : adresses, cartes réseau, rôles, réseau ou USB par surface. Textes à l'écran en anglais (choix de Joseph)."""
import copy
import tkinter as tk
from tkinter import messagebox, ttk

from . import cartes as C
from . import config

AUTO_TXT = "Automatic (Windows route)"
LIAISONS = {"reseau": "Network", "usb": "USB"}


class Fenetre:
    def __init__(self, root, cfg, liste_cartes, on_save):
        self.cfg, self.cartes, self.on_save = copy.deepcopy(cfg), liste_cartes, on_save
        self.w = tk.Toplevel(root)
        self.w.title("pavjs super bridge - Settings")
        self.w.resizable(False, False)
        self.w.attributes("-topmost", True)
        self.vars = {}
        f = ttk.Frame(self.w, padding=12)
        f.grid(sticky="nsew")
        r = 0

        def titre(text):
            nonlocal r
            ttk.Label(f, text=text, font=("Segoe UI", 10, "bold")).grid(row=r, column=0, columnspan=6, sticky="w",
                                                                         pady=(10 if r else 0, 2))
            r += 1

        def champ(cle, valeur, largeur=16):
            v = tk.StringVar(value=str(valeur))
            self.vars[cle] = v
            return ttk.Entry(f, textvariable=v, width=largeur)

        def coche(cle, valeur, text, etat="normal"):
            v = tk.BooleanVar(value=bool(valeur))
            self.vars[cle] = v
            return ttk.Checkbutton(f, text=text, variable=v, state=etat)

        titre("X-Touch (Mackie Control mode, RTP-MIDI over Ethernet or USB on this PC)")
        for col, text in enumerate(("", "Device", "Connection", "IP address", "Port", "Route")):
            ttk.Label(f, text=text, foreground="#555").grid(row=r, column=col, sticky="w", padx=2)
        r += 1
        self.routes = []
        for i, d in enumerate(self.cfg["xtouch"]["devices"]):
            coche("dev%d.actif" % i, d["actif"], "").grid(row=r, column=0)
            ttk.Label(f, text="X-Touch" if d["kind"] == "main" else "X-Touch Extender").grid(row=r, column=1, sticky="w")
            self.vars["dev%d.liaison" % i] = tk.StringVar(value=LIAISONS.get(d.get("liaison", "reseau"), "Network"))
            cb = ttk.Combobox(f, textvariable=self.vars["dev%d.liaison" % i], values=list(LIAISONS.values()),
                              state="readonly", width=9)
            cb.grid(row=r, column=2, padx=2)
            cb.bind("<<ComboboxSelected>>", lambda _e: self.maj_routes())
            e_ip = champ("dev%d.ip" % i, d["ip"])
            e_ip.grid(row=r, column=3, padx=2, pady=1)
            e_port = champ("dev%d.port" % i, d["port"], 7)
            e_port.grid(row=r, column=4, padx=2)
            lab = ttk.Label(f, text="", foreground="#555")
            lab.grid(row=r, column=5, sticky="w", padx=2)
            self.routes.append((i, lab, e_ip, e_port))
            r += 1
        ttk.Label(f, text="Network card").grid(row=r, column=1, sticky="w")
        noms = [AUTO_TXT] + ["%s - %s" % (c["alias"], c["ip"]) for c in self.cartes]
        actuel = self.cfg["xtouch"]["carte"]
        choix = AUTO_TXT
        for c, n in zip(self.cartes, noms[1:]):
            if c["alias"] == actuel:
                choix = n
        if actuel not in (C.AUTO, "") and choix == AUTO_TXT:
            noms.append("%s - (absent)" % actuel)
            choix = noms[-1]
        self.vars["carte"] = tk.StringVar(value=choix)
        cb = ttk.Combobox(f, textvariable=self.vars["carte"], values=noms, state="readonly", width=40)
        cb.grid(row=r, column=2, columnspan=4, sticky="w", padx=2)
        cb.bind("<<ComboboxSelected>>", lambda _e: self.maj_routes())
        r += 1
        coche("ext_a_gauche", self.cfg["xtouch"]["ext_a_gauche"], "Extender on the left").grid(
            row=r, column=1, columnspan=3, sticky="w")
        r += 1
        ttk.Label(f, text="Start in").grid(row=r, column=1, sticky="w")
        self.vars["mode_depart"] = tk.StringVar(value="LV1" if self.cfg["mode_depart"] == "lv1" else "Lights")
        ttk.Combobox(f, textvariable=self.vars["mode_depart"], values=["Lights", "LV1"], state="readonly",
                     width=10).grid(row=r, column=2, sticky="w", padx=2)
        r += 1

        titre("Software")
        for cle, text in (("lv1", "XTouch-LV1 (relay host, PC of the LV1)"),
                          ("lumiere", "X-Touch - QLC+ (relay host)")):
            ttk.Label(f, text=text).grid(row=r, column=1, columnspan=2, sticky="w")
            champ(cle + ".ip", self.cfg[cle]["ip"]).grid(row=r, column=3, padx=2, pady=1)
            champ(cle + ".port", self.cfg[cle]["port"], 7).grid(row=r, column=4, padx=2)
            r += 1

        titre("Only one core on the network")
        ttk.Label(f, text="Other PCs to warn (IPs, comma separated, e.g. over Tailscale)").grid(
            row=r, column=1, columnspan=5, sticky="w")
        r += 1
        champ("pairs", ", ".join(self.cfg["verrou"]["pairs"]), 50).grid(row=r, column=1, columnspan=5, sticky="w")
        r += 1

        b = ttk.Frame(f)
        b.grid(row=r, column=0, columnspan=6, sticky="e", pady=(12, 0))
        ttk.Button(b, text="Cancel", command=self.w.destroy).grid(row=0, column=0, padx=4)
        ttk.Button(b, text="Save and restart", command=self.enregistrer).grid(row=0, column=1)
        self.maj_routes()
        self.w.lift()
        self.w.focus_force()

    def carte_choisie(self):
        v = self.vars["carte"].get()
        return C.AUTO if v == AUTO_TXT else v.rsplit(" - ", 1)[0]

    def maj_routes(self):
        bind = C.ip_de(self.carte_choisie(), self.cartes)
        for i, lab, e_ip, e_port in self.routes:
            usb = self.vars["dev%d.liaison" % i].get() == "USB"
            for e in (e_ip, e_port):
                e.config(state="disabled" if usb else "normal")
            ip = self.vars["dev%d.ip" % i].get().strip()
            if usb:
                port = self.cfg["xtouch"]["devices"][i].get("usb_port", "")
                lab.config(text=("USB port « %s »" % port) if port else "USB port found automatically")
            elif bind is None:
                lab.config(text="card absent")
            elif bind:
                lab.config(text="from %s" % bind)
            else:
                via = C.route_vers(ip) if ip else None
                lab.config(text=("via %s" % via) if via else "no route")

    def enregistrer(self):
        cfg, v = self.cfg, self.vars

        def entier(cle):
            try:
                return int(v[cle].get().strip())
            except ValueError:
                return v[cle].get().strip()

        for i, d in enumerate(cfg["xtouch"]["devices"]):
            d["actif"] = v["dev%d.actif" % i].get()
            d["liaison"] = "usb" if v["dev%d.liaison" % i].get() == "USB" else "reseau"
            d.setdefault("usb_port", "")
            d["ip"] = v["dev%d.ip" % i].get().strip()
            d["port"] = entier("dev%d.port" % i)
        cfg["xtouch"]["carte"] = self.carte_choisie()
        cfg["xtouch"]["ext_a_gauche"] = v["ext_a_gauche"].get()
        cfg["mode_depart"] = "lv1" if v["mode_depart"].get() == "LV1" else "lumiere"
        for cle in ("lv1", "lumiere"):
            cfg[cle]["ip"] = v[cle + ".ip"].get().strip()
            cfg[cle]["port"] = entier(cle + ".port")
        cfg["verrou"]["pairs"] = [p.strip() for p in v["pairs"].get().split(",") if p.strip()]
        err = config.verifier(cfg)
        if err:
            messagebox.showerror("Settings", "\n".join(err), parent=self.w)
            return
        self.w.destroy()
        self.on_save(cfg)
