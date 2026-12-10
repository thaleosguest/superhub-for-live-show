-- Fonctions communes aux scripts LV1 de Reaper (lv1_scenes.lua, lv1_sync_tracks.lua) — xtouch-lv1-bridge.
-- Chargé par dofile(). Liste écrite par le pont dans lv1_tracks.txt, une ligne par entrée LV1 :
--   canal (0-based) TAB nom TAB r TAB g TAB b TAB stéréo(0|1) TAB rec TAB play
--   rec / play : canaux du pilote SoundGrid de ce PC (0-based, « 0,1 » = paire) ; rec = à enregistrer (source de
--   l'entrée A envoyée au pilote), play = lecture branchée sur l'entrée B de la LV1 (virtual soundcheck).
local M = {}

local function list_of(s)
  local t = {}
  for n in (s or ""):gmatch("%d+") do t[#t + 1] = tonumber(n) end
  return t
end

function M.parse(text)
  local entries = {}
  for line in text:gmatch("[^\n]+") do
    local ch, name, r, g, b, st, rest = line:match("^(%d+)\t(.-)\t(%-?%d+)\t(%-?%d+)\t(%-?%d+)\t(%d)(.*)$")
    if ch then
      local rec, play = rest:match("^\t([%d,]*)\t([%d,]*)$")
      r, g, b = tonumber(r), tonumber(g), tonumber(b)
      entries[#entries + 1] = {ch = tonumber(ch), name = name, stereo = st == "1",
                               color = r >= 0 and (reaper.ColorToNative(r, g, b) | 0x1000000) or 0,
                               rec = list_of(rec), play = list_of(play)}
    end
  end
  return entries
end

function M.read(path)
  local f = io.open(path, "r")
  if not f then return nil end
  local text = f:read("a")
  f:close()
  return text
end

function M.is_default_name(e)
  return e.name == "" or e.name == ("Channel " .. (e.ch + 1))
end

-- Entrée retenue selon le choix de synchro : "routed" = son entrée A est enregistrée par le pilote de ce PC ;
-- "named" (ancien choix) = renommée ; "all" = toutes.
function M.wanted(e, mode)
  if mode == "routed" then return #e.rec > 0 end
  if mode == "named" then return not M.is_default_name(e) end
  return mode == "all"
end

function M.tagged_tracks()
  local map = {}
  for i = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, i)
    local ok, v = reaper.GetSetMediaTrackInfo_String(tr, "P_EXT:lv1_in", "", false)
    if ok and v ~= "" then map[tonumber(v)] = tr end
  end
  return map
end

-- Nom et couleur (toujours sans danger)
function M.apply_look(tr, e)
  local _, cur = reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", "", false)
  if cur ~= e.name then reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", e.name, true) end
  if math.floor(reaper.GetMediaTrackInfo_Value(tr, "I_CUSTOMCOLOR")) ~= e.color then
    reaper.SetMediaTrackInfo_Value(tr, "I_CUSTOMCOLOR", e.color)
  end
  reaper.GetSetMediaTrackInfo_String(tr, "P_EXT:lv1_stereo", e.stereo and "1" or "0", true)
end

local function pair(t)                      -- {n, n+1} = paire stéréo
  return #t >= 2 and t[2] == t[1] + 1
end

-- Sortie vers la LV1 : canaux « play » (lecture branchée sur l'entrée B) ; si l'entrée B n'est pas sur le pilote, on
-- sort sur les MÊMES numéros que l'enregistrement (Joseph, 15/10 : canal 1 A = EXP 3 -> enregistré sur LV1-PORT 3 ;
-- il suffit de mettre l'entrée B = LV1-PORT 3 pour le Flip B, sans refaire la synchro).
function M.out_of(e)
  if #e.play > 0 then return e.play end
  return e.rec
end

-- Routage : entrée d'enregistrement = canaux « rec » du pilote ; sortie matérielle = M.out_of (entrée B).
-- La sortie matérielle créée ici est marquée (P_EXT:lv1) : on ne touche jamais aux autres envois de la piste.
-- À n'appeler que Reaper à l'ARRÊT (changer l'entrée d'une piste en enregistrement couperait la prise).
function M.apply_routing(tr, e)
  local want_in = -1
  if #e.rec > 0 then want_in = pair(e.rec) and (1024 + e.rec[1]) or e.rec[1] end
  if want_in >= 0 and math.floor(reaper.GetMediaTrackInfo_Value(tr, "I_RECINPUT")) ~= want_in then
    reaper.SetMediaTrackInfo_Value(tr, "I_RECINPUT", want_in)
  end
  local ours = nil
  for i = 0, reaper.GetTrackNumSends(tr, 1) - 1 do       -- catégorie 1 = sorties matérielles
    local ok, v = reaper.GetSetTrackSendInfo_String(tr, 1, i, "P_EXT:lv1", "", false)
    if ok and v == "1" then ours = i end
  end
  local out = M.out_of(e)
  if #out == 0 then
    if ours then reaper.RemoveTrackSend(tr, 1, ours) end
    return
  end
  if not ours then
    ours = reaper.CreateTrackSend(tr, nil)
    reaper.GetSetTrackSendInfo_String(tr, 1, ours, "P_EXT:lv1", "1", true)
  end
  local dst = pair(out) and out[1] or (1024 + out[1])           -- &1024 = sortie mono
  local src = pair(out) and 0 or 1024                           -- piste mono : canal 1 seul
  if math.floor(reaper.GetTrackSendInfo_Value(tr, 1, ours, "I_DSTCHAN")) ~= dst then
    reaper.SetTrackSendInfo_Value(tr, 1, ours, "I_DSTCHAN", dst)
  end
  if math.floor(reaper.GetTrackSendInfo_Value(tr, 1, ours, "I_SRCCHAN")) ~= src then
    reaper.SetTrackSendInfo_Value(tr, 1, ours, "I_SRCCHAN", src)
  end
end

function M.new_track(index, e)
  reaper.InsertTrackAtIndex(index, true)
  local tr = reaper.GetTrack(0, index)
  reaper.GetSetMediaTrackInfo_String(tr, "P_EXT:lv1_in", tostring(e.ch), true)
  reaper.SetMediaTrackInfo_Value(tr, "I_RECARM", 0)        -- nouvelle piste : désarmée, monitoring OFF (Joseph, 16/10)
  reaper.SetMediaTrackInfo_Value(tr, "I_RECMON", 0)
  return tr
end

-- ── Dossier d'échange avec le pont (2026-12-09, sécurité) ───────────────────────────────────────────────────────────
-- Tous les fichiers échangés avec XTouch-LV1 sont dans le sous-dossier « exchange » des scripts. Quand REAPER est sur
-- un autre PC, SEUL ce sous-dossier est partagé : les scripts .lua, que REAPER exécute, ne sont jamais modifiables
-- par le réseau.
function M.exchange_dir(script_dir)
  local sep = script_dir:sub(-1)
  local d = script_dir .. "exchange" .. ((sep == "/" or sep == "\\") and sep or "\\")
  reaper.RecursiveCreateDirectory(d, 0)
  return d
end

-- ── Virtual soundcheck (XTouch-LV1 0.9.4, R1, demande de Joseph du 2026-12-09) ──────────────────────────────────
-- Le pont écrit lv1_state.txt (« ab A|B|? », « bpatch n », « t secondes ») ; REAPER écrit reaper_cmd.txt
-- (« n°\tflip ») pour le bouton VSC. Pont arrêté = inconnu : le fichier ne change plus depuis STATE_MAX_AGE s.
-- Fraîcheur jugée au CHANGEMENT de « t » (réécrit toutes les 2 s), mesuré à l'horloge de CE PC : REAPER peut être sur
-- un autre PC dont l'heure diffère (réseau de spectacle sans internet ; demande de Joseph du 2026-12-09). Au premier
-- coup d'œil, « t » proche de l'heure de ce PC suffit (même PC : pas d'attente) ; sinon on attend de le voir changer.
M.STATE_MAX_AGE = 6
local seen_t, seen_at = nil, nil            -- dernier « t » lu et heure locale (time_precise) de son changement

-- {ab = "A" | "B" | nil (inconnu), bpatch = n}
function M.lv1_state(dir, now, wall)
  now = now or reaper.time_precise()
  local st = {ab = nil, bpatch = 0, sel = nil, show = ""}
  local text = M.read(dir .. "lv1_state.txt")
  if not text then return st end
  local kv = {}
  for k, v in text:gmatch("(%w+)\t([^\n]*)") do kv[k] = v end
  local t = tonumber(kv.t)
  if not t then return st end
  if t ~= seen_t then
    if seen_t ~= nil or math.abs((wall or os.time()) - t) <= M.STATE_MAX_AGE then
      seen_at = now                         -- vu changer (ou même heure que ce PC au premier coup d'œil) : frais
    end
    seen_t = t
  end
  if not seen_at or now - seen_at > M.STATE_MAX_AGE then return st end
  if kv.ab == "A" or kv.ab == "B" then st.ab = kv.ab end
  st.bpatch = tonumber(kv.bpatch) or 0
  st.sel = tonumber(kv.sel)                -- R3 : entrée LV1 sélectionnée (0-based), -1 = autre chose / rien
  st.show = kv.show or ""                  -- R4 : nom de la session ouverte dans la LV1 ("" = inconnu)
  return st
end

local cmd_n = 0
function M.send_cmd(dir, cmd)
  cmd_n = cmd_n + 1
  local f = io.open(dir .. "reaper_cmd.txt", "w")
  if not f then return false end
  f:write(string.format("%d%03d\t%s\n", os.time(), cmd_n % 1000, cmd))
  f:close()
  return true
end

-- État des pistes gardé dans le projet pendant le passage en B : « GUID,arm,mon;… » (ProjExtState lv1/vsc_saved).
function M.vsc_saved()
  local _, v = reaper.GetProjExtState(0, "lv1", "vsc_saved")
  return v or ""
end

-- Passage en B : garde armement + monitoring de TOUTES les pistes, puis tout désarmer, monitoring OFF (sinon une
-- piste armée en monitoring renvoie le direct vers la LV1 au lieu de la prise). Rend le nombre de pistes changées.
function M.vsc_to_b()
  local saved, changed = {}, 0
  for i = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, i)
    local arm = math.floor(reaper.GetMediaTrackInfo_Value(tr, "I_RECARM"))
    local mon = math.floor(reaper.GetMediaTrackInfo_Value(tr, "I_RECMON"))
    saved[#saved + 1] = string.format("%s,%d,%d", reaper.GetTrackGUID(tr), arm, mon)
    if arm ~= 0 or mon ~= 0 then changed = changed + 1 end
  end
  reaper.SetProjExtState(0, "lv1", "vsc_saved", #saved > 0 and table.concat(saved, ";") or "-")
  if changed > 0 then
    reaper.Undo_BeginBlock()
    for i = 0, reaper.CountTracks(0) - 1 do
      local tr = reaper.GetTrack(0, i)
      reaper.SetMediaTrackInfo_Value(tr, "I_RECARM", 0)
      reaper.SetMediaTrackInfo_Value(tr, "I_RECMON", 0)
    end
    reaper.Undo_EndBlock("LV1 virtual soundcheck: tracks disarmed, monitoring off", -1)
  end
  return changed
end

-- Retour en A : remet armement + monitoring gardés (pistes retrouvées par GUID ; une piste supprimée entre-temps est
-- oubliée), puis efface la sauvegarde. Rend le nombre de pistes remises.
function M.vsc_restore()
  local saved = M.vsc_saved()
  if saved == "" then return 0 end
  local by_guid = {}
  for i = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, i)
    by_guid[reaper.GetTrackGUID(tr)] = tr
  end
  local restored = 0
  reaper.Undo_BeginBlock()
  for guid, arm, mon in saved:gmatch("([^,;]+),(%-?%d+),(%-?%d+)") do
    local tr = by_guid[guid]
    if tr then
      reaper.SetMediaTrackInfo_Value(tr, "I_RECARM", tonumber(arm))
      reaper.SetMediaTrackInfo_Value(tr, "I_RECMON", tonumber(mon))
      if tonumber(arm) ~= 0 or tonumber(mon) ~= 0 then restored = restored + 1 end
    end
  end
  reaper.Undo_EndBlock("LV1 back to live: tracks re-armed, monitoring restored", -1)
  reaper.SetProjExtState(0, "lv1", "vsc_saved", "")
  return restored
end

-- ── Synchro des pistes (lv1_sync_tracks.lua, et touche TRIM de la X-Touch depuis le 2026-12-09) ──────────────────
-- Crée / met à jour une piste par entrée retenue (mode "routed" | "all"), dans l'ordre de la LV1 ; rien n'est
-- supprimé. Rend (créées, mises à jour).
function M.sync(list, mode)
  local tagged = M.tagged_tracks()
  reaper.Undo_BeginBlock()
  reaper.PreventUIRefresh(1)
  local created, updated, last = 0, 0, -1
  for _, e in ipairs(list) do
    local tr = tagged[e.ch]
    if tr or M.wanted(e, mode) then
      if not tr then
        tr = M.new_track(last + 1, e)
        created = created + 1
      else
        updated = updated + 1
      end
      M.apply_look(tr, e)
      M.apply_routing(tr, e)
      last = math.floor(reaper.GetMediaTrackInfo_Value(tr, "IP_TRACKNUMBER")) - 1
    end
  end
  reaper.PreventUIRefresh(-1)
  reaper.TrackList_AdjustWindows(false)
  reaper.Undo_EndBlock("LV1 : synchroniser les pistes", -1)
  return created, updated
end

-- ── Touches de la X-Touch pour REAPER (demande de Joseph du 2026-12-09) ─────────────────────────────────────────
-- WRITE = arm all, READ/OFF = monitor, TRIM = sync. Le pont écrit xtouch_cmd.txt (« n°\tarm|mon|sync ») ; REAPER
-- écrit reaper_state.txt (« arm 0|1 », « mon 0|1 », « msg n°\ttexte », « t n ») : voyants et réponse affichée.
-- Pistes visées : celles de la LV1 (synchronisées) ; s'il n'y en a pas, toutes.
function M.targets()
  local list = {}
  for _, tr in pairs(M.tagged_tracks()) do list[#list + 1] = tr end
  if #list == 0 then
    for i = 0, reaper.CountTracks(0) - 1 do list[#list + 1] = reaper.GetTrack(0, i) end
  end
  return list
end

-- key = "I_RECARM" | "I_RECMON" : vrai si TOUTES les pistes visées l'ont (voyant allumé)
function M.all_on(key)
  local list = M.targets()
  if #list == 0 then return false end
  for _, tr in ipairs(list) do
    if math.floor(reaper.GetMediaTrackInfo_Value(tr, key)) == 0 then return false end
  end
  return true
end

-- Bascule : toutes l'ont -> toutes l'enlèvent ; sinon toutes le prennent. Rend (allumé, nombre de pistes).
function M.toggle_all(key, undo)
  local list = M.targets()
  if #list == 0 then return nil, 0 end
  local on = not M.all_on(key)
  reaper.Undo_BeginBlock()
  for _, tr in ipairs(list) do reaper.SetMediaTrackInfo_Value(tr, key, on and 1 or 0) end
  reaper.Undo_EndBlock(undo .. (on and " on" or " off"), -1)
  return on, #list
end

-- Une commande de la X-Touch -> texte de réponse (anglais, affiché sur l'overlay et les écrans de la X-Touch).
-- ab = "A" | "B" | nil ; tracks_text = lv1_tracks.txt. Jamais en B pour arm / mon (virtual soundcheck : REAPER
-- rejoue vers la LV1) ; jamais de synchro pendant un enregistrement (elle change les entrées des pistes).
function M.xtouch_command(cmd, ab, tracks_text)
  local recording = reaper.GetPlayState() & 4 == 4
  if cmd == "arm" or cmd == "mon" then
    local what = cmd == "arm" and "ARM ALL" or "MONITOR"
    if ab == "B" then return what .. ": refused in B (virtual soundcheck)" end
    local on, n = M.toggle_all(cmd == "arm" and "I_RECARM" or "I_RECMON", cmd == "arm" and "LV1: arm all" or "LV1: monitor")
    if on == nil then return what .. ": no track" end
    return string.format("%s %s (%d tracks)", what, on and "ON" or "OFF", n)
  elseif cmd == "sync" then
    if recording then return "SYNC: refused while recording" end
    local list = tracks_text and M.parse(tracks_text) or {}
    if #list == 0 then return "SYNC: no LV1 input list" end
    local _, mode = reaper.GetProjExtState(0, "lv1", "sync_mode")
    if mode ~= "routed" and mode ~= "all" then         -- jamais synchronisé (ou ancien « named ») : choix OUI de la
      mode = "routed"                                  -- synchro à la main = les canaux enregistrés sur ce pilote
      reaper.SetProjExtState(0, "lv1", "sync_mode", mode)
    end
    local created, updated = M.sync(list, mode)
    return string.format("SYNC: %d created, %d updated", created, updated)
  end
  return nil
end

-- ── R2 sécurité d'enregistrement (2026-12-10) ───────────────────────────────────────────────────────────────────
-- Lignes ajoutées à reaper_state.txt pour X-Touch – LV1 (qui juge et alerte) :
--   « disk\tMo libres\tcanaux armés\tfréquence » (dossier d'enregistrement du projet ; -1 = inconnu),
--   « rec\t0|1 » (enregistrement en cours), « audio\t1|0\tnom du pilote » (pilote audio ouvert ou perdu).
-- « audio 0 » seulement si l'audio s'arrête PENDANT une lecture / un enregistrement (ou dans les 5 s qui suivent), puis
-- jusqu'à son retour : REAPER ferme aussi son pilote à l'arrêt quand il n'est pas au premier plan (option « Close audio
-- device when stopped and application is inactive ») -> fausse alerte toutes les 20 s chez Joseph le 2026-12-10.
local audio_lost, rolling_t, last_dev = false, -100, ""
function M.health()
  local free = -1
  if reaper.GetFreeDiskSpaceForRecordPath then
    free = math.floor(reaper.GetFreeDiskSpaceForRecordPath(0, 0) or -1)
  end
  local ch = 0
  for i = 0, reaper.CountTracks(0) - 1 do
    local tr = reaper.GetTrack(0, i)
    if reaper.GetMediaTrackInfo_Value(tr, "I_RECARM") >= 1 then
      local inp = math.floor(reaper.GetMediaTrackInfo_Value(tr, "I_RECINPUT"))
      if inp >= 0 and inp < 4096 then ch = ch + ((inp & 1024) ~= 0 and 2 or 1) end
    end
  end
  local ok, sr = reaper.GetAudioDeviceInfo("SRATE", "")
  sr = tonumber(ok and sr or "") or 48000
  local running = 1
  if reaper.Audio_IsRunning then running = reaper.Audio_IsRunning() end
  local now = reaper.time_precise()
  if reaper.GetPlayState() & 5 ~= 0 then rolling_t = now end          -- lecture (1) ou enregistrement (4)
  if running ~= 0 then audio_lost = false elseif now - rolling_t < 5 then audio_lost = true end
  local _, dev = reaper.GetAudioDeviceInfo("IDENT_IN", "")
  dev = (dev or ""):gsub("[\t\r\n]", " ")
  if dev ~= "" then last_dev = dev else dev = last_dev end           -- pilote fermé : nom vide, on garde le dernier vu
  local rec = (reaper.GetPlayState() & 4 == 4) and 1 or 0
  return string.format("disk\t%d\t%d\t%d\nrec\t%d\naudio\t%d\t%s\n", free, ch, math.floor(sr), rec,
                       audio_lost and 0 or 1, dev)
end

-- ── R3 sélection croisée LV1 <-> REAPER (2026-12-10) ─────────────────────────────────────────────────────────────
-- Entrée LV1 (0-based) de la 1re piste sélectionnée, -1 si aucune ou si elle n'est pas une piste de la LV1.
function M.selected_input()
  local tr = reaper.GetSelectedTrack(0, 0)
  if not tr then return -1 end
  local ok, v = reaper.GetSetMediaTrackInfo_String(tr, "P_EXT:lv1_in", "", false)
  return (ok and tonumber(v)) or -1
end

-- Sélectionne SEULE la piste de l'entrée LV1 ch et la montre (vue des pistes et mixer). Rend vrai si fait.
function M.select_input(ch)
  local tr = M.tagged_tracks()[ch]
  if not tr then return false end
  if M.selected_input() == ch and reaper.CountSelectedTracks(0) == 1 then return true end
  reaper.SetOnlyTrackSelected(tr)
  reaper.Main_OnCommand(40913, 0)          -- Track: Vertical scroll selected tracks into view
  reaper.SetMixerScroll(tr)
  return true
end

-- ── R4 session automatique (2026-12-10, choix de Joseph) ──────────────────────────────────────────────────────────
-- Projet jamais enregistré + pistes armées -> enregistré sous « AAAA-MM-JJ HHMM <session LV1> » dans
-- Documents\REAPER Shows\<même nom>\ (les prises vont alors dans ce dossier). Jamais pendant un enregistrement,
-- jamais un projet qui a déjà un fichier.
function M.safe_name(s)
  s = (s or ""):gsub('[\\/:%*%?"<>|%c]', "_"):gsub("^%s+", ""):gsub("%s+$", "")
  return s
end

function M.untitled()
  local proj, fn = reaper.EnumProjects(-1, "")
  return proj, (fn or "") == ""
end

function M.any_armed()
  for i = 0, reaper.CountTracks(0) - 1 do
    if reaper.GetMediaTrackInfo_Value(reaper.GetTrack(0, i), "I_RECARM") >= 1 then return true end
  end
  return false
end

-- Rend (chemin du .rpp, nom) pour la session LV1 show (peut être "").
function M.show_project_path(show)
  local name = os.date("%Y-%m-%d %H%M")
  local s = M.safe_name(show)
  if s ~= "" then name = name .. " " .. s end
  local docs = (os.getenv("USERPROFILE") or "C:\\Users\\Public") .. "\\Documents\\REAPER Shows\\"
  return docs .. name .. "\\" .. name .. ".rpp", name
end

-- Régions de scène d'une prise [t0, t1] : une par marqueur de scène (liste triée {pos, name}), jusqu'au suivant,
-- la dernière jusqu'à t1. Rend une liste {pos, rend, name}.
function M.scene_regions(markers, t0, t1)
  local inside = {}
  for _, m in ipairs(markers) do
    if m.pos >= t0 - 0.01 and m.pos < t1 then inside[#inside + 1] = m end
  end
  local out = {}
  for i, m in ipairs(inside) do
    local rend = inside[i + 1] and inside[i + 1].pos or t1
    if rend > m.pos then out[#out + 1] = {pos = m.pos, rend = rend, name = m.name} end
  end
  return out
end

return M
