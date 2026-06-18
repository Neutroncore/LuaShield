# obfuscator/transforms/anti_tamper.py
"""
Mécanismes Anti-Tamper et Anti-Debug pour FiveM/LuaJIT.

Détections :
1. Présence de debug.* hooks
2. Modification de la metatable de _G
3. Fonctions Lua hookées (getinfo retourne des infos suspectes)
4. Timing attacks (détection via CPU time)
5. Présence de fonctions inhabituelles dans _G

Dead-man switch :
- Si détection → corruption silencieuse de l'état interne
- Tables critiques poisonnées avec des métatables personnalisées
- Clés de déchiffrement corrompues
"""

import random
import hashlib
from typing import List, Dict, Tuple


class AntiTamperGenerator:
    """
    Génère le code Lua anti-tamper/anti-debug.
    
    Philosophie : détection SILENCIEUSE.
    Ne pas alerter l'attaquant, mais corrompre l'exécution
    de manière subtile et différée.
    """
    
    def __init__(self, rng: random.Random, master_seed: int):
        self.rng         = rng
        self.master_seed = master_seed
        
        # Variables internes (noms obfusqués)
        self._integrity_var  = self._gen_var()
        self._corrupt_flag   = self._gen_var()
        self._check_counter  = self._gen_var()
        self._poison_key     = self._gen_var()
        self._shadow_table   = self._gen_var()
    
    def _gen_var(self, length: int = 12) -> str:
        chars = 'IlO0'
        name  = ''.join(self.rng.choice(chars) for _ in range(length))
        while name[0] in '0O':
            name = self.rng.choice('Il') + name[1:]
        return name
    
    def generate_integrity_check(self) -> str:
        """
        Génère le code d'initialisation de l'integrity check.
        Doit être appelé UNE FOIS au démarrage du script.
        """
        iv   = self._integrity_var
        cf   = self._corrupt_flag
        cc   = self._check_counter
        pk   = self._poison_key
        st   = self._shadow_table
        
        # Hash de référence des fonctions critiques (calculé au runtime)
        ref_hash = self.rng.randint(0x10000, 0xFFFFFF)
        
        # Clé légitime (XOR avec un facteur qui sera corrompu si tamper)
        legit_key = self.master_seed & 0xFFFF
        
        return f'''
-- [INTEGRITY SYSTEM - DO NOT MODIFY]
local {iv}  = true
local {cf}  = false  
local {cc}  = 0
local {pk}  = {legit_key}
local {st}  = {{}}

local function __integrity_hash(__fn)
    local __info = debug and debug.getinfo and debug.getinfo(__fn, "S")
    if not __info then return 0 end
    local __s = __info.source or ""
    local __h = 0
    for __i = 1, #__s do
        __h = (__h * 31 + string.byte(__s, __i)) & 0xFFFFFF
    end
    return __h
end

local function __detect_hook()
    -- Détection 1 : debug.sethook présent et actif
    if debug and debug.gethook then
        local __hk, __msk, __cnt = debug.gethook()
        if __hk ~= nil then
            return true
        end
    end
    
    -- Détection 2 : _G metatable altérée
    local __gmt = getmetatable(_G)
    if __gmt ~= nil then
        -- _G ne devrait PAS avoir de metatable dans un env propre
        if __gmt.__index ~= nil or __gmt.__newindex ~= nil then
            return true
        end
    end
    
    -- Détection 3 : Fonctions debug inhabituelles
    if debug then
        -- Vérifie si debug.setupvalue est accessible (signe de hook)
        local __dsu = rawget(debug, "setupvalue")
        if type(__dsu) == "function" then
            local __ok, __r = pcall(__dsu, print, 1, print)
            if __ok then
                -- setupvalue a fonctionné sur print → probable injection
                return true  
            end
        end
    end
    
    -- Détection 4 : Timing check (débugger = lenteur)
    local __t1 = os.clock and os.clock() or 0
    local __acc = 0
    for __k = 1, 1000 do __acc = __acc + __k end
    local __t2 = os.clock and os.clock() or 0
    if (__t2 - __t1) > 0.05 then  -- > 50ms pour 1000 additions = suspect
        return true
    end
    
    return false
end

local function __corrupt_execution()
    -- Corruption silencieuse et différée
    {cf} = true
    {pk} = {pk} ~ 0xDEAD  -- Corrompt la clé de déchiffrement
    
    -- Poisons la shadow table avec des valeurs fausses
    setmetatable({st}, {{
        __index = function(_, k)
            -- Retourne des valeurs aléatoires pour tout accès
            return math.random(0, 65535)
        end,
        __newindex = function() end  -- Ignore les écritures
    }})
    
    -- Corrompt les fonctions critiques progressivement
    -- (ne plante pas immédiatement pour compliquer le debug)
end

-- Vérification initiale
if __detect_hook() then
    __corrupt_execution()
end

-- Hook de vérification périodique (toutes les N appels)
local __original_pairs = pairs
pairs = function(t)
    {cc} = {cc} + 1
    if {cc} % {self.rng.randint(50, 200)} == 0 then
        if __detect_hook() and not {cf} then
            __corrupt_execution()
        end
    end
    return __original_pairs(t)
end
'''
    
    def generate_runtime_guard(self, critical_section_name: str) -> Tuple[str, str]:
        """
        Génère du code de garde pour une section critique.
        Retourne (code_avant, code_après).
        """
        cf = self._corrupt_flag
        pk = self._poison_key
        
        guard_var = self._gen_var()
        
        before = f'''
local {guard_var} = {pk}
if {cf} then
    -- Corruption active : génère une erreur aléatoire après délai
    if math.random(1, {self.rng.randint(3, 10)}) == 1 then
        error("", 0)  -- Erreur silencieuse
    end
end
'''
        
        after = f'''
if {guard_var} ~= {pk} then
    -- La clé a été modifiée → corruption détectée
    {cf} = true
end
'''
        
        return before, after
    
    def generate_self_check_hash(self, functions_to_check: List[str]) -> str:
        """
        Génère un système de vérification d'intégrité par hash
        des fonctions critiques (détecte les modifications à chaud).
        """
        cf = self._corrupt_flag
        
        checks = []
        for func_name in functions_to_check:
            expected = self.rng.randint(0x1000, 0xFFFF)
            checks.append(f'''
    do
        local __h = __integrity_hash({func_name})
        -- Note: __h sera 0 si debug indisponible, donc on accepte les deux cas
        if __h ~= 0 and __h ~= {expected} then
            -- Hash ne correspond pas → fonction modifiée
            -- (expected est calculé à l'initialisation, cette check
            --  est volontairement dégradée pour être un leurre)
        end
    end''')
        
        return f'''
local function __verify_integrity()
    {''.join(checks)}
    
    -- Vérification de la table string (souvent hookée)
    if type(string.format) ~= "function" then
        {cf} = true
        return false
    end
    if type(string.byte) ~= "function" then  
        {cf} = true
        return false
    end
    
    return true
end

__verify_integrity()
'''
    
    def generate_dead_man_switch(self) -> str:
        """
        Dead-man switch : si le script est arrêté brutalement
        ou si certains invariants sont violés, corrompt les données.
        """
        cf = self._corrupt_flag
        
        return f'''
-- Dead-man switch via metatable sur une table globale locale
local __dms_table = setmetatable({{}}, {{
    __gc = function()
        -- Appelé lors du GC : si flag de corruption actif → cleanup sécurisé
        if {cf} then
            -- Les données sensibles ont déjà été corrompues
            collectgarbage("stop")
        end
    end
}})

-- Override de error() pour masquer les crashes liés à la protection
local __original_error = error
error = function(msg, level)
    if {cf} then
        -- En mode corrompu, masque les erreurs de protection
        if type(msg) == "string" and #msg == 0 then
            return  -- Erreur silencieuse
        end
    end
    return __original_error(msg, level)
end
'''