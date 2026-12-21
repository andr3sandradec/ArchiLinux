--!nonstrict
-- Top crimson-black lyrics island with CAREFUL scream/metal dynamics:
-- - Calm verses and normal words stay completely untouched (no random stretching!)
-- - Scream mode ONLY triggers on genuine shout cues: '!', source ALL CAPS,
--   already-stretched vowels (aaa/ooo/eee), or unmistakable heavy-metal shout hooks.
-- - Progressive vowel stretching ("COOOOOOOOME ON!") ONLY triggers when:
--     (a) the lyrics already contain stretched vowels ("coooome", "yeaaaah"), OR
--     (b) a heavy artist holds a short 1-3 word shout ("come on", "yeah", "no", "go", "burn", "bleed")
--         for >= 3.2 seconds.

local lyrics_lib = require("./lyrics_lib.luau")

local FONT_ACTIVE = 15
local MARGIN = 10
local MAX_ERRORS = 3

local renderErrors = 0
local lastRangesText = nil
local lastRanges = nil

local HEAVY_ARTISTS = {
  -- Nu Metal & Alt Metal
  "slipknot", "linkin park", "korn", "system of a down", "deftones", "limp bizkit",
  "papa roach", "disturbed", "mudvayne", "static-x", "drowning pool", "coal chamber",
  "sevendust", "kittie", "mushroomhead", "soulfly", "ill nino", "ill niño", "p.o.d.",
  "staind", "evanescence", "three days grace", "breaking benjamin", "skillet",
  "thousand foot krutch", "starset", "shinedown", "seether", "chevelle", "godsmack",
  "stone sour", "rage against", "audioslave", "nine inch nails", "marilyn manson",
  "rob zombie", "rammstein", "tool", "a perfect circle", "five finger death punch",
  -- Metal / Metalcore / Thrash / Classic Metal
  "metallica", "megadeth", "slayer", "anthrax", "pantera", "iron maiden",
  "black sabbath", "judas priest", "ozzy osbourne", "avenged sevenfold",
  "bring me the horizon", "bullet for my valentine", "killswitch engage", "trivium",
  "gojira", "lamb of god", "sepultura", "mastodon", "meshuggah", "parkway drive",
  "architects", "bad omens", "spiritbox", "lorna shore", "motionless in white",
  "falling in reverse", "ice nine kills", "sleep token", "knocked loose",
  "whitechapel", "behemoth", "cannibal corpse", "ghost",
  -- Rock / Grunge / Punk / Alt Rock
  "nirvana", "alice in chains", "soundgarden", "pearl jam", "foo fighters",
  "green day", "my chemical romance", "pierce the veil", "sleeping with sirens",
  "paramore", "muse", "queens of the stone age", "ac/dc", "guns n' roses",
  "queen", "led zeppelin", "aerosmith", "bon jovi", "scorpions", "radiohead",
  "rise against", "sum 41", "blink-182", "the offspring", "maneskin", "måneskin",
  -- Rock y Metal en Español
  "soda stereo", "gustavo cerati", "heroes del silencio", "héroes del silencio",
  "enrique bunbury", "enanitos verdes", "caifanes", "jaguares", "cafe tacvba",
  "café tacvba", "zoe", "zoé", "molotov", "mana", "maná", "rata blanca",
  "mago de oz", "mägo de oz", "cuarteto de nos", "aterciopelados", "kraken",
  "ekhymosis", "los prisioneros", "los bunkers", "el tri", "fito paez", "fito páez",
  "charly garcia", "charly garcía", "la renga", "fabulosos cadillacs",
  "hombres g", "extremoduro", "baron rojo", "barón rojo", "angeles del infierno",
  "ángeles del infierno", "tierra santa", "saratoga", "warcry", "caramelos de cianuro",
  "division minuscula", "división minúscula", "pxndx", "panda", "allison",
  -- BTS & Sebastián Yatra (solo en partes fuertes/gritos/clímax)
  "bts", "suga", "agust d", "j-hope", "jung kook", "jungkook",
  "sebastian yatra", "sebastián yatra",
}

-- Strict shout-only phrases (English & Spanish, never everyday calm phrases)
local STRICT_SCREAM_PHRASES = {
  "people = shit", "people equal shit", "here we go again", "shut up when i'm talking",
  "motherfucker", "let the bodies hit the floor", "wake up!", "come on!", "let's go!",
  "fuck you", "fucking", "crawling in my skin", "i've become so numb", "break stuff",
  "bultaoreune", "mic drop", "bow wow wow", "puto!", "gimme tha power", "frijolero",
  "grita!", "fuego!", "vamos!", "dale!", "salta!", "corre!",
}

-- Only real held-scream words (used ONLY when matched artist + <=3 words + held >= 3.2s)
local HELD_SHOUT_WORDS = {
  -- English
  "come", "yeah", "yea", "no", "go", "burn", "bleed", "scream", "die", "run",
  "fire", "hey", "now", "wait", "break", "pain", "shut", "wake",
  -- Español
  "ven", "grita", "fuego", "vamos", "corre", "salta", "arde", "muere", "fuerte", "dale",
}

local function cfg(key, fallback)
  local v = noctalia.getConfig(key)
  if v == nil then return fallback end
  return v
end

local function justifyFor(anchor)
  if anchor == "top" then return "start" end
  if anchor == "center" then return "center" end
  return "end"
end

local function isHeavyTrack(s)
  local meta = ((s.artist or "") .. " " .. (s.title or "")):lower()
  for _, pat in ipairs(HEAVY_ARTISTS) do
    if meta:find(pat, 1, true) then return true end
  end
  return false
end

local function hasStretchedVowels(low)
  return (low:find("aaa") or low:find("ooo") or low:find("eee") or low:find("uuu")) ~= nil
end

local function isScreamLine(text, heavyTrack)
  local raw = text or ""
  local low = raw:lower()
  if #raw == 0 then return false end

  -- 1. Explicit exclamation mark in lyrics
  if raw:find("!", 1, true) then return true end

  -- 2. Source lyrics are already written in ALL CAPS (>= 75% uppercase, at least 4 letters)
  local letters, uppers = 0, 0
  for ch in raw:gmatch("%a") do
    letters = letters + 1
    if ch == ch:upper() then uppers = uppers + 1 end
  end
  if letters >= 4 and (uppers / letters) >= 0.75 then return true end

  -- 3. Source lyrics explicitly contain stretched vowels (e.g. "coooome", "yeaaaah", "noooo")
  if hasStretchedVowels(low) then return true end

  -- 4. Unmistakable heavy-metal shout phrases (only on heavy tracks)
  if heavyTrack then
    for _, phrase in ipairs(STRICT_SCREAM_PHRASES) do
      if low:find(phrase, 1, true) then return true end
    end
  end

  return false
end

local function stretchHeldShout(text, frac, heavyTrack, lineDur)
  local low = text:lower()

  -- Case 1: Lyrics already have stretched vowels ("Cooooome on", "Yeaaaah") -> animate growing over time
  if hasStretchedVowels(low) then
    return (text:gsub("([AEIOUaeiou])%1%1+", function(v)
      local extra = math.max(2, math.floor(2 + frac * 14))
      return string.rep(v, extra)
    end))
  end

  -- Case 2: Heavy track + genuine short shout (1-3 words) held for >= 3.2 seconds
  if heavyTrack and lineDur >= 3.2 then
    local wordCount = 0
    for _ in text:gmatch("%S+") do wordCount = wordCount + 1 end
    if wordCount >= 1 and wordCount <= 3 then
      local shoutSet = {}
      for _, sw in ipairs(HELD_SHOUT_WORDS) do shoutSet[sw] = true end
      for s1, origWord, s2 in text:gmatch("()([%a]+)()") do
        if shoutSet[origWord:lower()] then
          local vs = origWord:find("[AEIOUaeiou]")
          if vs then
            local vowel = origWord:sub(vs, vs)
            local maxReps = math.min(16, math.max(5, math.floor(lineDur * 3.5)))
            local reps = math.max(1, math.floor(1 + frac * maxReps))
            local stretched = origWord:sub(1, vs - 1) .. string.rep(vowel, reps) .. origWord:sub(vs + 1)
            return text:sub(1, s1 - 1) .. stretched .. text:sub(s2)
          end
        end
      end
    end
  end

  return text
end

local function wordRanges(text)
  if text == lastRangesText then return lastRanges end
  local ranges = {}
  for first, last in (text or ""):gmatch("()%S+()") do
    ranges[#ranges + 1] = first
    ranges[#ranges + 1] = last - 1
  end
  lastRangesText = text
  lastRanges = ranges
  return ranges
end

local function activeRow(s, idx, pos, n)
  local line = s.lyrics[idx]
  local rawText = line.text or ""
  local key = "ov" .. idx

  if s.synced and cfg("pause_marker", true) then
    local ap = lyrics_lib.activeOrPause(s.lyrics, pos,
      tonumber(cfg("pause_gap_ms", 5000)) or 5000,
      tostring(cfg("pause_marker_text", "♪♪♪")), s.lengthSec)
    if ap.kind == "pause" and ap.index == idx then
      return ui.label({ key = key, text = ap.text, fontSize = FONT_ACTIVE,
        fontWeight = "bold", color = "#ffffff", textAlign = "center",
        maxLines = 1, shadow = true }), false
    end
  end

  local lineStart = line.time or 0
  local nextLine = (idx < n) and s.lyrics[idx + 1] or nil
  local lineEnd = (nextLine and nextLine.time) or (s.lengthSec or (lineStart + 3))
  local lineDur = math.max(0.5, lineEnd - lineStart)
  local frac = math.max(0, math.min(1, (pos - lineStart) / lineDur))

  local heavy = isHeavyTrack(s)
  local okS, scream = pcall(isScreamLine, rawText, heavy)
  if not okS then scream = false end
  local text = rawText
  local fontSize = FONT_ACTIVE
  local fillCol = "#60cdff"

  if scream then
    text = text:upper()
    local okSt, stretched = pcall(stretchHeldShout, text, frac, heavy, lineDur)
    if okSt and type(stretched) == "string" and stretched ~= "" then
      text = stretched
    end
    fontSize = FONT_ACTIVE + 2
    fillCol = "#99ebff"
  end

  local hasFill = false
  pcall(function() if type(ui.fillLabel) == "function" then hasFill = true end end)
  if hasFill then
    local totalWords = 0
    for _ in text:gmatch("%S+") do totalWords = totalWords + 1 end
    local swept = (totalWords > 0)
      and (lyrics_lib.fillProgress(line.words, pos, lineStart, lineEnd, totalWords) or 0) or 0
    if text ~= rawText and totalWords > 0 then
      swept = frac * totalWords
    end
    local ranges = wordRanges(text)
    if #ranges > 0 then
      return ui.fillLabel({ key = key, text = text, fontSize = fontSize,
        fontWeight = "bold", color = "#ffffff", fillColor = fillCol,
        textAlign = "center", shadow = true,
        fillRanges = ranges, fillProgress = math.max(0, math.min(totalWords, swept)) }), scream
    end
  end
  return ui.label({ key = key, text = text, fontSize = fontSize,
    fontWeight = "bold", color = "#ffffff", textAlign = "center",
    maxLines = 1, shadow = true }), scream
end

local function renderImpl()
  local s = noctalia.state.get("media")
  if type(s) ~= "table" or type(s.lyrics) ~= "table" then
    layer.render(ui.column({ flexGrow = 1 }, {}))
    return
  end
  local shown = lyrics_lib.overlayVisible({
    overlay_enabled = cfg("overlay_enabled", false),
    playing = s.playing == true,
    hasLyrics = #s.lyrics > 0,
    status = s.lyricsStatus,
  })
  if not shown then
    layer.render(ui.column({ flexGrow = 1 }, {}))
    return
  end
  local pos = lyrics_lib.interpPos(s)
  local n = #s.lyrics
  local active = lyrics_lib.activeIndex(s.lyrics, pos)
  local want = math.max(1, math.min(3, tonumber(cfg("overlay_lines", 1)) or 1))
  local rows = {}
  local isScream = false
  if active >= 1 then
    for k = 0, want - 1 do
      local idx = active + k
      if idx >= 1 and idx <= n then
        if idx == active then
          local node, scr = activeRow(s, idx, pos, n)
          rows[#rows + 1] = node
          isScream = scr
        else
          rows[#rows + 1] = ui.label({ key = "ov" .. idx, text = s.lyrics[idx].text,
            fontSize = math.max(11, math.floor(FONT_ACTIVE * 0.72)),
            color = "on_surface/0.55", textAlign = "center", maxLines = 1, shadow = true })
        end
      end
    end
  end
  if #rows == 0 then
    layer.render(ui.column({ flexGrow = 1 }, {}))
    return
  end
  local islandBody = ui.column({
    key = "islandCol",
    align = "center",
    justify = "center",
    gap = 2,
  }, rows)
  local island = ui.row({
    key = "island",
    align = "center",
    justify = "center",
    height = isScream and 44 or 40,
    padding = 6,
    gap = 8,
    fill = "surface_container/0.88",
    radius = 20,
    border = isScream and "#60cdff" or "#383838",
    borderWidth = isScream and 2 or 1,
  }, {
    ui.box({ key = "padL", width = 10, height = 1 }),
    ui.glyph({ key = "noteIcon", name = isScream and "flame" or "music", size = 15, color = isScream and "#99ebff" or "#60cdff" }),
    islandBody,
    ui.box({ key = "padR", width = 10, height = 1 }),
  })
  layer.render(ui.column({
    flexGrow = 1,
    align = "center",
    justify = justifyFor(tostring(cfg("overlay_anchor", "top"))),
    padding = MARGIN,
  }, { island }))
end

function update()
  noctalia.setUpdateInterval(90)
  if renderErrors >= MAX_ERRORS then return end
  local ok = pcall(renderImpl)
  if ok then
    renderErrors = 0
    return
  end
  renderErrors = renderErrors + 1
  if renderErrors >= MAX_ERRORS then
    pcall(function()
      if noctalia.layer and type(noctalia.layer.hide) == "function" then
        noctalia.layer.hide("overlay")
      end
    end)
    pcall(function() layer.render(ui.column({ flexGrow = 1 }, {})) end)
  end
end
