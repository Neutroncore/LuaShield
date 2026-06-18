# obfuscator/transforms/cff_transform.py
"""
Control Flow Flattening - Transforme tout if/while/for
en une boucle switch géante avec variables d'état opaques.

Algorithme :
1. Découpe le code en Basic Blocks
2. Assigne à chaque bloc un ID opaque (calculé, pas littéral)
3. Enveloppe tout dans une boucle while(true) + switch dispatcher
4. Injette des variables d'état factices
"""

import random
import hashlib
from typing import List, Dict, Optional, Tuple
from ..core.ast_parser import LuaNode, NodeType


class OpaquePredicateGenerator:
    """
    Génère des prédicats opaques - toujours vrais/faux
    mais impossibles à déterminer statiquement.
    
    Basé sur des propriétés mathématiques invariantes :
    - n*(n+1) est toujours pair
    - (a^2 + b^2 + 1) > 0 toujours
    - p*q where p,q premiers
    """
    
    def __init__(self, rng: random.Random):
        self.rng = rng
        self._primes = self._generate_primes(1000)
    
    def _generate_primes(self, n: int) -> List[int]:
        sieve = [True] * (n + 1)
        sieve[0] = sieve[1] = False
        for i in range(2, int(n**0.5) + 1):
            if sieve[i]:
                for j in range(i*i, n+1, i):
                    sieve[j] = False
        return [i for i in range(2, n+1) if sieve[i]]
    
    def always_true(self, var: str) -> str:
        """Génère une expression toujours vraie basée sur var."""
        strategy = self.rng.choice([
            lambda v: f"({v} * ({v} + 1)) % 2 == 0",         # n(n+1) pair
            lambda v: f"({v} * {v} + 1) > 0",                 # x²+1 > 0
            lambda v: f"({v} % 2 == 0) or ({v} % 2 == 1)",    # pair ou impair
            lambda v: f"math.abs({v}) >= 0",                   # abs ≥ 0
        ])
        return strategy(var)
    
    def always_false(self, var: str) -> str:
        """Génère une expression toujours fausse."""
        strategy = self.rng.choice([
            lambda v: f"({v} * ({v} + 1)) % 2 ~= 0",
            lambda v: f"({v} * {v} + 1) < 0",
            lambda v: f"({v} % 2 == 0) and ({v} % 2 == 1)",
            lambda v: f"math.abs({v}) < 0",
        ])
        return strategy(var)
    
    def generate_state_expression(self, state_var: str, current_id: int, next_id: int) -> str:
        """
        Génère une expression qui transforme current_id → next_id.
        Ex: __s = (__s * 0x1337 + 0xBEEF) % MAX_STATE
        """
        # Transformations réversibles pour brouiller la corrélation
        ops = [
            lambda s, c, n: f"{s} = {n}",  # Simple (baseline)
            lambda s, c, n: f"{s} = ({n} ~ {self.rng.randint(1,0xFF)})",
            lambda s, c, n: f"{s} = {n}; {s} = {s} ~ 0",
        ]
        op = self.rng.choice(ops)
        return op(state_var, current_id, next_id)


class BasicBlock:
    """Représente un bloc de base du graphe de flot de contrôle."""
    
    def __init__(self, block_id: int):
        self.id           = block_id
        self.instructions: List[str] = []
        self.successors:   List[int] = []   # IDs des blocs suivants
        self.condition:    Optional[str] = None  # None = saut inconditionnel
    
    def add_instruction(self, instr: str):
        self.instructions.append(instr)
    
    def set_successor(self, succ_id: int, condition: str = None):
        self.successors.append(succ_id)
        self.condition = condition


class CFFTransformer:
    """
    Transforme un VMFunction en code Lua CFF.
    
    Sortie : code Lua avec structure :
    
    local __state = INIT_STATE
    local __rng_x = <seed>
    while true do
        if __state == BLOCK_0_ID then
            -- instructions du bloc 0
            __state = BLOCK_1_ID
        elseif __state == BLOCK_1_ID then
            ...
        elseif __state == EXIT_ID then
            break
        end
    end
    """
    
    def __init__(self, rng: random.Random):
        self.rng      = rng
        self.predicates = OpaquePredicateGenerator(rng)
        
        # Noms de variables d'état (obfusqués)
        self._state_var    = self._gen_var()
        self._dead_var     = self._gen_var()
        self._opaque_var   = self._gen_var()
    
    def _gen_var(self) -> str:
        """Génère un nom de variable illisible."""
        chars = 'IlO0'  # Très similaires selon la police
        return ''.join(self.rng.choice(chars) for _ in range(self.rng.randint(8, 14)))
    
    def _make_opaque_id(self) -> int:
        """Génère un ID d'état non-séquentiel et imprévisible."""
        # Utilise des nombres dans différentes plages pour brouiller l'analyse
        ranges = [
            (0x1000, 0x1FFF),
            (0xA000, 0xAFFF),
            (0x5500, 0x55FF),
            (0xBEEF, 0xBEFF),
        ]
        lo, hi = self.rng.choice(ranges)
        return self.rng.randint(lo, hi)
    
    def generate_cff_dispatcher(
        self,
        blocks:    List[BasicBlock],
        init_id:   int,
        exit_id:   int,
        extra_vars: List[str] = None
    ) -> str:
        """
        Génère le code Lua du dispatcher CFF.
        """
        sv = self._state_var
        dv = self._dead_var
        ov = self._opaque_var
        
        lines = []
        
        # Variables d'état + variables leurres
        opaque_seed = self.rng.randint(1, 9999)
        lines.append(f"local {sv} = {init_id}")
        lines.append(f"local {dv} = {opaque_seed}")  # Jamais utilisé réellement
        lines.append(f"local {ov} = {self.rng.randint(0, 0xFFFF)}")
        
        # Variables supplémentaires (dead code)
        if extra_vars:
            for var in extra_vars:
                lines.append(f"local {var} = {self.rng.randint(0, 255)}")
        
        lines.append(f"while true do")
        
        # Génère une chaîne de if/elseif pour chaque bloc
        first = True
        for block in blocks:
            kw = "if" if first else "elseif"
            first = False
            
            # Parfois, enveloppe la comparaison dans une expression opaque
            if self.rng.random() < 0.3:
                # Compare via opérateur bitwise pour brouiller
                masked_id = block.id ^ (opaque_seed & 0xFF)
                cond = f"{sv} ~ {opaque_seed & 0xFF} == {masked_id}"
            else:
                cond = f"{sv} == {block.id}"
            
            lines.append(f"  {kw} {cond} then")
            
            # Instructions du bloc
            for instr in block.instructions:
                lines.append(f"    {instr}")
            
            # Dead code injecté aléatoirement
            if self.rng.random() < 0.4:
                dc = self._generate_dead_instruction(dv, ov)
                lines.append(f"    {dc}")
            
            # Successeurs
            if not block.successors:
                lines.append(f"    {sv} = {exit_id}")
            elif len(block.successors) == 1:
                lines.append(f"    {sv} = {block.successors[0]}")
            else:
                # Branchement conditionnel
                true_id, false_id = block.successors[0], block.successors[1]
                lines.append(f"    if {block.condition} then")
                lines.append(f"      {sv} = {true_id}")
                lines.append(f"    else")
                lines.append(f"      {sv} = {false_id}")
                lines.append(f"    end")
        
        # Bloc de sortie
        if first:
            lines.append(f"  if {sv} == {exit_id} then")
        else:
            lines.append(f"  elseif {sv} == {exit_id} then")
        lines.append(f"    break")
        lines.append(f"  end")
        lines.append(f"end")
        
        return '\n'.join(lines)
    
    def _generate_dead_instruction(self, dead_var: str, opaque_var: str) -> str:
        """Génère une instruction morte (n'affecte pas l'exécution réelle)."""
        strategies = [
            lambda: f"{dead_var} = {dead_var} + {self.rng.randint(1,100)}",
            lambda: f"{dead_var} = {dead_var} ~ {self.rng.randint(1,255)}",
            lambda: (f"if {self.predicates.always_false(dead_var)} then "
                     f"{dead_var} = 0 end"),
            lambda: f"{opaque_var} = ({opaque_var} * 1103515245 + 12345) & 0x7FFFFFFF",
            lambda: f"-- {''.join(self.rng.choice('abcdefghijklmnop') for _ in range(20))}",
        ]
        return self.rng.choice(strategies)()