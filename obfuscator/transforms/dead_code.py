# obfuscator/transforms/dead_code.py
"""
Injection de code mort sophistiqué pour tromper l'analyse statique.

Stratégies :
1. Fonctions jamais appelées mais syntaxiquement valides
2. Branches toujours fausses avec opaque predicates  
3. Tables avec données binaires leurres (fausses clés XOR)
4. Boucles à itération nulle
5. Références croisées circulaires entre fonctions mortes
"""

import random
import hashlib
from typing import List


class DeadCodeInjector:
    """
    Injecte du code mort réaliste pour confondre l'analyse.
    
    Le code mort doit :
    1. Être syntaxiquement et sémantiquement valide
    2. Ressembler à du "vrai" code de protection
    3. Contenir de fausses clés et structures
    4. Référencer des variables existantes pour éviter l'élimination triviale
    """
    
    def __init__(self, rng: random.Random):
        self.rng = rng
        self._var_pool: List[str] = []
        self._func_pool: List[str] = []
        
        # Pré-génère un pool de noms confusants
        self._generate_pools()
    
    def _gen_confusing_name(self, length: int = 10) -> str:
        chars = 'IlO0'
        name  = ''.join(self.rng.choice(chars) for _ in range(length))
        while name[0] in '0O':
            name = self.rng.choice('Il') + name[1:]
        return name
    
    def _generate_pools(self):
        for _ in range(30):
            self._var_pool.append(self._gen_confusing_name())
        for _ in range(20):
            self._func_pool.append(self._gen_confusing_name())
    
    def _random_var(self) -> str:
        return self.rng.choice(self._var_pool)
    
    def _random_func(self) -> str:
        return self.rng.choice(self._func_pool)
    
    # --------------------------------------------------------
    #  GÉNÉRATEURS DE CODE MORT
    # --------------------------------------------------------
    
    def generate_fake_crypto_table(self) -> str:
        """
        Génère une fausse table de clés cryptographiques.
        Ressemble à une vraie table S-box ou lookup table.
        """
        var = self._random_var()
        
        # Génère des bytes pseudo-aléatoires qui ressemblent à une S-box AES
        entries = [self.rng.randint(0, 255) for _ in range(256)]
        
        # Formate en groupes de 16
        rows = []
        for i in range(0, 256, 16):
            row = ','.join(str(b) for b in entries[i:i+16])
            rows.append(f"  {row}")
        
        table_content = ',\n'.join(rows)
        
        return f'''
local {var} = {{
{table_content}
}}
-- Lookup table pour le cipher interne (non utilisée dans ce path)
'''
    
    def generate_fake_hash_function(self) -> str:
        """Génère une fonction de hash jamais appelée."""
        fname  = self._random_func()
        acc    = self._random_var()
        idx    = self._random_var()
        prime  = self.rng.choice([31, 37, 53, 97, 131, 257])
        mod    = 2 ** self.rng.choice([16, 24, 32])
        
        return f'''
local function {fname}(__input)
    local {acc} = {self.rng.randint(0x1000, 0xFFFF)}
    for {idx} = 1, #__input do
        {acc} = ({acc} * {prime} + string.byte(__input, {idx})) % {mod}
    end
    return {acc}
end
'''
    
    def generate_fake_encrypt_function(self) -> str:
        """Génère une fausse fonction de chiffrement (leurre)."""
        fname  = self._random_func()
        fkey   = self._random_func()
        i      = self._random_var()
        r      = self._random_var()
        
        fake_key = [self.rng.randint(0, 255) for _ in range(16)]
        key_str  = '{' + ','.join(str(b) for b in fake_key) + '}'
        
        return f'''
local function {fname}(__data)
    local {fkey} = {key_str}
    local {r} = {{}}
    for {i} = 1, #__data do
        {r}[{i}] = __data[{i}] ~ {fkey}[(({i} - 1) % 16) + 1]
    end
    return {r}
end
'''
    
    def generate_unreachable_block(self, opaque_var: str) -> str:
        """
        Génère un bloc de code sous un prédicat opaque TOUJOURS FAUX.
        Contient du code plausible pour tromper l'analyste.
        """
        a = self._random_var()
        b = self._random_var()
        c = self._random_var()
        
        # Prédicat toujours faux : x² + 1 < 0
        # Avec x basé sur une variable réelle pour éviter l'élimination
        seed_val = self.rng.randint(1, 100)
        
        fake_operations = []
        for _ in range(self.rng.randint(3, 8)):
            op = self.rng.choice([
                f"  {a} = {b} ~ {self.rng.randint(1, 255)}",
                f"  {b} = ({a} * {self.rng.randint(2, 50)} + {c}) & 0xFFFF",
                f"  {c} = string.byte(tostring({a}), 1) or 0",
                f"  {a}, {b} = {b}, {a}",
            ])
            fake_operations.append(op)
        
        ops_str = '\n'.join(fake_operations)
        
        return f'''
do
    local {a} = {seed_val}
    local {b} = {a} * {a}
    local {c} = {b} + 1
    -- Ce bloc ne s'exécute jamais : c > 0 toujours
    if {c} < 0 then
        -- Faux chemin de déchiffrement
{ops_str}
        -- Faux appel réseau
        if {a} ~= 0 then
            TriggerNetEvent("__fake_sync", {b}, {c})
        end
    end
end
'''
    
    def generate_fake_network_handler(self) -> str:
        """Faux event handler qui ressemble à du vrai code FiveM."""
        event_names = [
            '__internal_sync', '__state_update', '__config_push',
            '__heartbeat_ack', '__session_validate'
        ]
        
        event  = self.rng.choice(event_names)
        a      = self._random_var()
        b      = self._random_var()
        key    = [self.rng.randint(0, 255) for _ in range(8)]
        key_s  = '{' + ','.join(str(k) for k in key) + '}'
        
        return f'''
-- Dead handler - jamais déclenché en conditions normales
RegisterNetEvent("{event}")
AddEventHandler("{event}", function({a}, {b})
    -- Validation d'intégrité factice
    local __k = {key_s}
    local __v = 0
    for __i = 1, 8 do
        __v = __v ~ __k[__i]
    end
    if __v == {self.rng.randint(0, 255)} then
        -- Ce path n'existe pas vraiment
        return
    end
end)
'''
    
    def generate_circular_dead_functions(self) -> str:
        """
        Génère des fonctions mortes qui se référencent mutuellement.
        Trompe l'analyse de graphe d'appels.
        """
        f1 = self._random_func()
        f2 = self._random_func()
        f3 = self._random_func()
        a  = self._random_var()
        b  = self._random_var()
        
        return f'''
local {f1}, {f2}, {f3}

{f1} = function({a})
    if {a} > 1 then
        return {f2}({a} - 1) + {f3}({a} - 2)
    end
    return {a}
end

{f2} = function({a})
    local {b} = {f1}(({a} // 2) + 1)
    return {b} ~ {self.rng.randint(1, 255)}
end

{f3} = function({a})
    if {a} <= 0 then return 1 end
    return {f1}({a} - 1) * {f2}({a})
end
-- Note: ces fonctions sont jamais appelées depuis le code principal
'''
    
    def inject_all(self, n_fake_tables: int = 2, n_unreachable: int = 3) -> str:
        """Génère un bloc complet de code mort à injecter."""
        sections = []
        
        # Fonctions de hash/crypto fausses
        for _ in range(self.rng.randint(1, 3)):
            sections.append(self.generate_fake_hash_function())
        
        for _ in range(self.rng.randint(1, 2)):
            sections.append(self.generate_fake_encrypt_function())
        
        # Tables de données fausses
        for _ in range(n_fake_tables):
            sections.append(self.generate_fake_crypto_table())
        
        # Fonctions mutuellement récursives mortes
        sections.append(self.generate_circular_dead_functions())
        
        # Faux handlers réseau
        sections.append(self.generate_fake_network_handler())
        
        # Blocs inaccessibles
        opaque_var = self._random_var()
        for _ in range(n_unreachable):
            sections.append(self.generate_unreachable_block(opaque_var))
        
        # Mélange l'ordre pour éviter le pattern reconnaissable
        self.rng.shuffle(sections)
        
        return '\n'.join(sections)