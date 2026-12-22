--[[
YouClips · qué juego está abierto en esta PC

Va en el OBS de la PC donde se juega: Herramientas → Scripts → "+".
Cada 2 segundos mira qué programa está al frente (el .exe, si está en
pantalla completa y, solo en ese caso y si no es un programa conocido —un
navegador, un chat—, el título de la ventana) y lo deja en la fuente de texto
"YouClips · juego". YouClips, en la PC que graba, lo lee por el WebSocket de
OBS y fija el juego solo.

La fuente se crea sola la primera vez, dentro de una escena propia
("YouClips (no borrar)"). Si querés el nombre del juego como cartel en tu
diseño, agregá esa fuente a tu escena como "fuente existente": muestra el
título de la ventana del juego mientras está en pantalla completa.

No manda nada a ningún lado por su cuenta: solo escribe en esa fuente.
]]

obs = obslua
local ffi = require("ffi")

-- El mismo nombre está en pipeline/deteccion.py (FUENTE_OBS).
local FUENTE = "YouClips · juego"
local ESCENA = "YouClips (no borrar)"
local CADA_MS = 2000
-- Al abrir OBS las escenas tardan en cargarse: antes de crear la fuente se
-- espera, para no duplicarla si ya existía.
local ESPERA_INICIAL = 5

ffi.cdef[[
typedef void* HWND;
typedef void* HANDLE;
typedef void* HMONITOR;
typedef unsigned long DWORD;
typedef int BOOL;
typedef struct { long left; long top; long right; long bottom; } RECT;
typedef struct { DWORD cbSize; RECT rcMonitor; RECT rcWork; DWORD dwFlags; } MONITORINFO;
HWND GetForegroundWindow(void);
DWORD GetWindowThreadProcessId(HWND hWnd, DWORD* lpdwProcessId);
int GetWindowTextW(HWND hWnd, wchar_t* lpString, int nMaxCount);
BOOL GetWindowRect(HWND hWnd, RECT* lpRect);
HMONITOR MonitorFromWindow(HWND hwnd, DWORD dwFlags);
BOOL GetMonitorInfoW(HMONITOR hMonitor, MONITORINFO* lpmi);
HANDLE OpenProcess(DWORD dwDesiredAccess, BOOL bInheritHandle, DWORD dwProcessId);
BOOL QueryFullProcessImageNameW(HANDLE hProcess, DWORD dwFlags, wchar_t* lpExeName, DWORD* lpdwSize);
BOOL CloseHandle(HANDLE hObject);
int WideCharToMultiByte(unsigned int CodePage, DWORD dwFlags, const wchar_t* lpWideCharStr,
                        int cchWideChar, char* lpMultiByteStr, int cbMultiByte,
                        const char* lpDefaultChar, BOOL* lpUsedDefaultChar);
]]

local user32 = ffi.load("user32")
local kernel32 = ffi.load("kernel32")

local CP_UTF8 = 65001
local PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
local MONITOR_DEFAULTTONEAREST = 2

-- Programas que nunca son el juego (los mismos que IGNORADOS_SIEMPRE en
-- pipeline/deteccion.py). De estos no sale el título de la ventana: es el
-- nombre de un chat, de una pestaña o de un documento, no el de un juego.
local NO_SON_JUEGOS = {}
for _, nombre in ipairs({
    "applicationframehost.exe", "battle.net.exe", "brave.exe", "chrome.exe",
    "cmd.exe", "code.exe", "discord.exe", "eadesktop.exe", "ealauncher.exe",
    "epicgameslauncher.exe", "explorer.exe", "firefox.exe", "gamebar.exe",
    "lockapp.exe", "mpc-hc64.exe", "msedge.exe", "notepad.exe",
    "nvidia app.exe", "nvidia overlay.exe", "obs32.exe", "obs64.exe",
    "opera.exe", "opera_gx.exe", "powershell.exe", "python.exe",
    "pythonw.exe", "searchhost.exe", "shellexperiencehost.exe", "spotify.exe",
    "startmenuexperiencehost.exe", "steam.exe", "steamwebhelper.exe",
    "systemsettings.exe", "taskmgr.exe", "telegram.exe", "textinputhost.exe",
    "ubisoftconnect.exe", "vivaldi.exe", "vlc.exe", "whatsapp.exe",
    "windowsterminal.exe"
}) do NO_SON_JUEGOS[nombre] = true end

local tick = 0
local espera = ESPERA_INICIAL

local function a_utf8(wtexto, largo)
    if largo <= 0 then return "" end
    local n = kernel32.WideCharToMultiByte(CP_UTF8, 0, wtexto, largo, nil, 0, nil, nil)
    if n <= 0 then return "" end
    local salida = ffi.new("char[?]", n)
    kernel32.WideCharToMultiByte(CP_UTF8, 0, wtexto, largo, salida, n, nil, nil)
    return ffi.string(salida, n)
end

local function leer_ventana()
    local hwnd = user32.GetForegroundWindow()
    if hwnd == nil then return nil end

    local titulo_w = ffi.new("wchar_t[512]")
    local titulo = a_utf8(titulo_w, user32.GetWindowTextW(hwnd, titulo_w, 512))

    local pid = ffi.new("DWORD[1]")
    user32.GetWindowThreadProcessId(hwnd, pid)
    local exe = ""
    local proceso = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid[0])
    if proceso ~= nil then
        local ruta_w = ffi.new("wchar_t[1024]")
        local largo = ffi.new("DWORD[1]", 1024)
        if kernel32.QueryFullProcessImageNameW(proceso, 0, ruta_w, largo) ~= 0 then
            local ruta = a_utf8(ruta_w, largo[0])
            exe = ruta:match("([^\\/]+)$") or ruta
        end
        kernel32.CloseHandle(proceso)
    end

    local completa = false
    local rect = ffi.new("RECT")
    local info = ffi.new("MONITORINFO")
    info.cbSize = ffi.sizeof(info)
    local monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if user32.GetWindowRect(hwnd, rect) ~= 0 and monitor ~= nil
            and user32.GetMonitorInfoW(monitor, info) ~= 0 then
        local m = info.rcMonitor
        completa = rect.left <= m.left and rect.top <= m.top
                   and rect.right >= m.right and rect.bottom >= m.bottom
    end

    -- El título solo hace falta para preguntar «¿es un juego?», y eso se
    -- pregunta de lo que está en pantalla completa y no es un programa
    -- conocido. De todo lo demás (un chat, el navegador, un documento en
    -- ventana) no sale de esta PC.
    if not completa or NO_SON_JUEGOS[exe:lower()] then titulo = "" end

    return { exe = exe, titulo = titulo, completa = completa }
end

local function tipo_de_texto()
    for _, id in ipairs({ "text_gdiplus_v3", "text_gdiplus_v2", "text_gdiplus",
                          "text_ft2_source_v2", "text_ft2_source" }) do
        if obs.obs_source_get_display_name(id) ~= nil then return id end
    end
    return nil
end

local function crear_fuente()
    local id = tipo_de_texto()
    if id == nil then return end
    local ajustes = obs.obs_data_create()
    obs.obs_data_set_string(ajustes, "text", "")
    local fuente = obs.obs_source_create(id, FUENTE, ajustes, nil)
    obs.obs_data_release(ajustes)
    if fuente == nil then return end

    local fuente_escena = obs.obs_get_source_by_name(ESCENA)
    if fuente_escena == nil then
        local escena = obs.obs_scene_create(ESCENA)
        obs.obs_scene_add(escena, fuente)
        obs.obs_scene_release(escena)
    else
        local escena = obs.obs_scene_from_source(fuente_escena)
        if escena ~= nil then obs.obs_scene_add(escena, fuente) end
        obs.obs_source_release(fuente_escena)
    end
    obs.obs_source_release(fuente)
    print("YouClips: creé la fuente «" .. FUENTE .. "» en la escena «" .. ESCENA .. "».")
end

local function actualizar()
    local fuente = obs.obs_get_source_by_name(FUENTE)
    if fuente == nil then
        if espera > 0 then
            espera = espera - 1
            return
        end
        crear_fuente()
        fuente = obs.obs_get_source_by_name(FUENTE)
        if fuente == nil then return end
    end

    local ok, lectura = pcall(leer_ventana)
    tick = tick + 1
    local ajustes = obs.obs_data_create()
    if ok and lectura ~= nil then
        obs.obs_data_set_string(ajustes, "youclips_exe", lectura.exe)
        obs.obs_data_set_string(ajustes, "youclips_titulo", lectura.titulo)
        obs.obs_data_set_bool(ajustes, "youclips_completa", lectura.completa)
        -- El cartel: el título del juego mientras está en pantalla completa.
        -- Un alt-tab no lo borra.
        if lectura.completa and lectura.titulo ~= "" then
            obs.obs_data_set_string(ajustes, "text", lectura.titulo)
        end
    end
    -- Si YouClips ve que esto no avanza, sabe que el script está parado.
    obs.obs_data_set_int(ajustes, "youclips_tick", tick)
    obs.obs_source_update(fuente, ajustes)
    obs.obs_data_release(ajustes)
    obs.obs_source_release(fuente)
end

function script_description()
    return "<b>YouClips · juego</b><br>Mira qué juego está abierto en esta PC " ..
           "y lo deja en la fuente «" .. FUENTE .. "» para que YouClips lo lea " ..
           "por el WebSocket de OBS.<br><br>Activá el servidor WebSocket en " ..
           "<i>Herramientas → Configuración del servidor WebSocket</i>, con " ..
           "contraseña, y poné esa contraseña y la IP de esta PC en YouClips " ..
           "(AJUSTES → DETECCIÓN DEL JUEGO)."
end

function script_load(settings)
    obs.timer_add(actualizar, CADA_MS)
end

function script_unload()
    obs.timer_remove(actualizar)
end
