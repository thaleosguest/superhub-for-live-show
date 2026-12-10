"""Installeur 0.3.0 (étape 5) : « lancer avec Windows » de X32 Gain Recall retiré (retrait de Total Control,
désinstallation de SuperHub). Test repris de l'installeur Total Control (tests/test_desinstall_gr.py de XTouch-LV1,
20/10/2026) :
- clé Run sous le VRAI nom « XM32 Gain Recall LV1 » ;
- tâche planifiée 3.1 « XM32 Gain Recall LV1 » : suppression simple, sinon UNE demande UAC, puis vérification ;
- UAC refusée -> « NOT removed » + consigne ; tâche ou clé d'une AUTRE copie -> rien ; tâche illisible -> consigne.
Registre et schtasks remplacés par des faux (le vrai démarrage de Windows n'est jamais touché).

    py tests/test_systeme.py
"""
import os
import sys

ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ICI, "installeur"))

import systeme as S  # noqa: E402

ok, why = True, []


def check(name, cond):
    global ok
    print(("ok   " if cond else "ÉCHEC ") + name)
    if not cond:
        why.append(name)
    ok = ok and bool(cond)


TARGET = r"C:\Users\Test\AppData\Local\Programs\SuperHub\modules\gain-recall"
EXE = os.path.join(TARGET, "XM32_Gain_Recall_LV1.exe")
OTHER = r"D:\Outils\XM32_Gain_Recall_LV1.exe"


def task_xml(exe):
    return ('<?xml version="1.0" encoding="UTF-16"?>\n<Task><Actions Context="Author"><Exec><Command>%s</Command>'
            '<Arguments>--at-login</Arguments></Exec></Actions></Task>' % exe.replace("&", "&amp;"))


class Fake:
    """Registre (valeurs Run) + Planificateur (une tâche) ; admin_ok : ce que fait la demande UAC."""
    def __init__(self, run=None, task=None, user_delete=False, admin_ok=True, query_denied=False):
        self.run, self.task = dict(run or {}), task
        self.user_delete, self.admin_ok, self.query_denied = user_delete, admin_ok, query_denied
        self.admin_calls, self.log = [], []
        S.run_value = lambda name: self.run.get(name)
        S.drop_run_value = lambda name: self.run.pop(name, None) is not None
        S.schtasks = self.schtasks
        S.schtasks_admin = self.schtasks_admin

    def schtasks(self, *args):
        if args[0] == "/Query":
            if self.query_denied:
                return 1, "ERROR: Access is denied."
            if self.task is None:
                return 1, "ERROR: The system cannot find the file specified."
            return 0, task_xml(self.task) if "/XML" in args else "XM32 Gain Recall LV1  Ready"
        if args[0] == "/Delete":
            if self.task is None:
                return 1, "ERROR: The system cannot find the file specified."
            if not self.user_delete:
                return 1, "ERROR: Access is denied."
            self.task = None
            return 0, "SUCCESS"
        return 1, "?"

    def schtasks_admin(self, *args):
        self.admin_calls.append(args)
        if not self.admin_ok:
            return None                                    # UAC refusée
        self.task = None
        return 0

    def go(self):
        S.gainrecall_sans_demarrage(TARGET, self.log.append)
        return " | ".join(self.log)


vrais = (S.run_value, S.drop_run_value, S.schtasks, S.schtasks_admin)
try:
    check("lecture de la tâche : exe avec & et guillemets",
          S.task_exe(task_xml('"C:\\A & B\\x.exe"')) == "C:\\A & B\\x.exe")

    f = Fake(run={"XM32 Gain Recall LV1": '"%s" --at-login' % EXE})
    out = f.go()
    check("clé Run (vrai nom) retirée", "XM32 Gain Recall LV1" not in f.run and "removed from Windows startup" in out)
    check("pas de tâche : pas d'UAC", f.admin_calls == [])

    f = Fake(run={"XM32 Gain Recall LV1": '"%s" --at-login' % OTHER})
    f.go()
    check("clé Run d'une autre copie : gardée", "XM32 Gain Recall LV1" in f.run)

    f = Fake(task=EXE)
    out = f.go()
    check("tâche 3.1 : suppression refusée sans admin -> UNE demande UAC",
          f.admin_calls == [("/Delete", "/TN", S.GR_TASK, "/F")])
    check("tâche 3.1 : retirée et annoncée", f.task is None and "startup task removed" in out)

    f = Fake(task=EXE, user_delete=True)
    out = f.go()
    check("tâche supprimable sans admin : pas d'UAC", f.admin_calls == [] and f.task is None
          and "startup task removed" in out)

    f = Fake(task=EXE, admin_ok=False)
    out = f.go()
    check("UAC refusée : tâche gardée, « NOT removed » + consigne", f.task == EXE and "NOT removed" in out
          and "Launch with Windows" in out)

    f = Fake(task=OTHER)
    out = f.go()
    check("tâche d'une autre copie : pas touchée, pas d'UAC", f.task == OTHER and f.admin_calls == [] and out == "")

    f = Fake(task=EXE, query_denied=True)
    out = f.go()
    check("tâche illisible : rien supprimé, consigne", f.task == EXE and f.admin_calls == [] and "access denied" in out
          and "Launch with Windows" in out)

    f = Fake(run={"XM32 Gain Recall LV1": '"%s" --at-login' % EXE}, task=EXE)
    f.go()
    check("clé Run ET tâche : les deux retirées", not f.run and f.task is None)
finally:
    S.run_value, S.drop_run_value, S.schtasks, S.schtasks_admin = vrais

check("règle de pare-feu : arguments", S.fw_add_args()[-3:] == ["protocol=UDP", "localport=9300", "profile=private"])

print("OK" if ok else "ÉCHEC : " + ", ".join(why))
sys.exit(0 if ok else 1)
