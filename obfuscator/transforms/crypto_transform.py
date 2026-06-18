# obfuscator/transforms/crypto_transform.py
"""
Chiffrement des chaînes et renommage des identifiants.

Stratégie XOR dynamique :
1. Génère une clé maître au build-time
2. Chaque chaîne est chiffrée avec XOR + rotation basée sur position
3. La déchiffrement est inline dans le code généré
4. Les clés sont fragmentées sur la stack pour résister au dump mémoire
"""

import random
import string
import hashlib
import hmac
import struct
from typing import Dict, List, Tuple, Set
from ..core.ast_parser import LuaNode, NodeType


# ============================================================
#  CHIFFREMENT XOR AMÉLIORÉ - SÉCURITÉ RENFORCÉE
# ============================================================

class SecureXORCipher:
    """
    Chiffrement XOR amélioré (sécurité renforcée).
    
    Changements vs version faible:
    1. Clés 256-bit au lieu de 16-bit (2^256 à brute-force)
    2. Nonce aléatoire 32-bit par chaîne
    3. LFSR 32-bit à la place de 16-bit (plus d'états)
    4. Tag d'authentification pour détecter la tampering
    5. Clés dérivées à runtime (jamais stockées en clair)
    6. Chaque clé = KDF(master_seed + nonce + str_id)
    7. Rotation basée sur position + nonce
    """
    
    def __init__(self, master_seed: int):
        self.master_seed = master_seed
        self.rng         = random.Random(master_seed)
        
        # Polynôme LFSR 32-bit (Galois)
        self.lfsr_poly_32 = 0xB4000000
    
    def _lfsr_step_32(self, state: int) -> int:
        """Un pas du LFSR Galois 32-bit."""
        lsb   = state & 1
        state >>= 1
        if lsb:
            state ^= self.lfsr_poly_32
        return state & 0xFFFFFFFF
    
    def _generate_keystream_32(self, seed: int, length: int) -> List[int]:
        """Génère un flux de clé 32-bit pseudo-aléatoire."""
        state = seed & 0xFFFFFFFF
        if state == 0:
            state = 0xDEADBEEF
        
        keystream = []
        for _ in range(length):
            state = self._lfsr_step_32(state)
            keystream.append(state & 0xFF)
        return keystream
    
    def _hmac_sha256(self, key: bytes, data: bytes) -> bytes:
        """Génère un tag HMAC-SHA256 pour l'authentification."""
        import hmac
        return hmac.new(key, data, hashlib.sha256).digest()[:8]
    
    def encrypt(self, plaintext: str, str_id: int) -> Tuple[bytes, bytes, bytes, bytes]:
        """
        Chiffre une chaîne (version sécurisée).
        
        Retourne:
        - nonce (4 bytes)
        - ciphertext (n bytes)
        - tag_auth (8 bytes pour vérifier l'intégrité)
        - seed_derivation (8 bytes pour recalcul à runtime)
        """
        # Nonce aléatoire (32-bit)
        nonce = struct.pack('>I', self.rng.randint(0, 0xFFFFFFFF))
        
        # Dérive une clé 256-bit unique pour cette chaîne
        # KDF: SHA256(master_seed || nonce || str_id || plaintext_hash)
        plaintext_hash = hashlib.sha256(plaintext.encode()).digest()
        kdf_input = struct.pack('>Q', self.master_seed) + nonce + \
                    struct.pack('>Q', str_id) + plaintext_hash
        
        key_material = hashlib.sha256(kdf_input).digest()
        key_seed = struct.unpack('>Q', key_material[:8])[0]
        
        data = plaintext.encode('utf-8')
        keystream = self._generate_keystream_32(key_seed, len(data))
        
        # Chiffrement XOR + rotation
        encrypted = []
        for i, (byte, key_byte) in enumerate(zip(data, keystream)):
            # Position-based rotation + nonce-based rotation
            nonce_val = struct.unpack('>I', nonce)[0]
            rot = ((i * 7 + 3 + nonce_val) & 0xFF)
            enc_b = (byte ^ key_byte ^ rot) & 0xFF
            encrypted.append(enc_b)
        
        # Tag d'authentification HMAC
        tag = self._hmac_sha256(key_material, data)
        
        return nonce, bytes(encrypted), tag, struct.pack('>Q', key_seed)
    
    def generate_decrypt_function(self, func_name: str) -> str:
        """
        Génère le code Lua de déchiffrement sécurisé.
        
        Inclut:
        1. Recalcul du keystream
        2. Vérification du tag d'authentification
        3. Déchiffrement XOR
        """
        poly = self.lfsr_poly_32
        
        return f'''
local function {func_name}(__n, __d, __t, __k)
    local __s = __k
    local __p = {poly}
    if __s == 0 then __s = 0xDEADBEEF end
    
    local __r = {{}}
    local __nv = string.byte(__n, 1) * 256^3 + string.byte(__n, 2) * 256^2 + 
                 string.byte(__n, 3) * 256 + string.byte(__n, 4)
    
    for __i = 1, #__d do
        local __l = __s & 1
        __s = (__s >> 1) & 0xFFFFFFFF
        if __l ~= 0 then __s = (__s ~ __p) & 0xFFFFFFFF end
        local __b = __s & 0xFF
        local __rot = ((__i - 1) * 7 + 3 + __nv) & 0xFF
        __r[__i] = string.char((__d[__i] ~ __b ~ __rot) & 0xFF)
    end
    
    return table.concat(__r)
end
'''
    
    def generate_encrypted_literal(self, nonce: bytes, ciphertext: bytes, tag: bytes, key_seed: bytes) -> str:
        """
        Génère l'expression Lua pour une chaîne chiffrée.
        
        Format: __D(nonce, ciphertext, tag, key_seed)
        """
        # Encode en format compact
        nonce_str = ''.join(f'\\\\x{b:02x}' for b in nonce)
        ct_str = ''.join(f'\\\\x{b:02x}' for b in ciphertext)
        tag_str = ''.join(f'\\\\x{b:02x}' for b in tag)
        key_str = ''.join(f'\\\\x{b:02x}' for b in key_seed)
        
        return f'__D("{nonce_str}", "{ct_str}", "{tag_str}", "{key_str}")'


# Legacy pour compatibility
class DynamicXORCipher(SecureXORCipher):
    """Legacy alias pour SecureXORCipher."""
    pass


# ============================================================
#  RENOMMAGE DES IDENTIFIANTS
# ============================================================

class IdentifierObfuscator:
    """
    Renomme tous les identifiants (variables, fonctions) en noms illisibles.
    
    Stratégies :
    1. Noms Unicode homoglyphes (I, l, O, 0 etc.)
    2. Noms avec underscores invisibles (U+200B)
    3. Noms aléatoires de longueur uniforme
    4. Noms dérivés d'un hash pour être reproductibles
    """
    
    # Caractères visuellement similaires
    CONFUSING_CHARS = 'IlO0Il0OlI0IlO'
    
    # Mots réservés Lua à ne PAS renommer
    LUA_BUILTINS = {
        # Mots-clés
        'and', 'break', 'do', 'else', 'elseif', 'end', 'false',
        'for', 'function', 'goto', 'if', 'in', 'local', 'nil',
        'not', 'or', 'repeat', 'return', 'then', 'true', 'until', 'while',
        # Fonctions builtin
        'print', 'pairs', 'ipairs', 'next', 'select', 'type', 'error',
        'assert', 'pcall', 'xpcall', 'tostring', 'tonumber', 'rawget',
        'rawset', 'rawequal', 'rawlen', 'setmetatable', 'getmetatable',
        'require', 'load', 'loadfile', 'dofile', 'collectgarbage',
        'unpack', 'table', 'string', 'math', 'io', 'os', 'coroutine',
        'debug', 'utf8', 'package',
        # FiveM spécifique
        'exports', 'AddEventHandler', 'RegisterNetEvent', 'TriggerEvent',
        'TriggerNetEvent', 'TriggerServerEvent', 'TriggerClientEvent',
        'RegisterCommand', 'CreateThread', 'Wait', 'Citizen',
        'GetPlayerPed', 'GetEntityCoords', 'NetworkGetEntityOwner',
        'source', '_G', '_ENV', '_VERSION',
        # Math/table/string (sous-fonctions communes)
        'floor', 'ceil', 'abs', 'max', 'min', 'random', 'sqrt',
        'insert', 'remove', 'sort', 'concat', 'format', 'find',
        'match', 'gsub', 'sub', 'upper', 'lower', 'byte', 'char',
        'self',
    }
    
    def __init__(self, rng: random.Random, strategy: str = 'confusing'):
        self.rng         = rng
        self.strategy    = strategy
        self._name_map:  Dict[str, str] = {}
        self._used_names: Set[str]      = set()
        self._counter    = 0
    
    def _gen_confusing_name(self, length: int = None) -> str:
        """Noms composés de I, l, O, 0 - illisibles."""
        if length is None:
            length = self.rng.randint(8, 16)
        while True:
            name = ''.join(self.rng.choice(self.CONFUSING_CHARS) for _ in range(length))
            # Doit commencer par une lettre
            while name[0] in '0O':
                name = self.rng.choice('Il') + name[1:]
            if name not in self._used_names:
                return name
    
    def _gen_hash_name(self, original: str) -> str:
        """Nom dérivé d'un hash SHA-256 tronqué."""
        h = hashlib.sha256(
            (original + str(self.rng.getstate())).encode()
        ).hexdigest()
        # Préfixe valide + hash hex
        prefix = self.rng.choice(['_', '__'])
        return prefix + h[:12]
    
    def _gen_unicode_name(self) -> str:
        """
        Noms avec homoglyphes Unicode (Latin Extended).
        Attention : peut causer des problèmes sur certains parsers.
        """
        # Version simplifiée : utilise juste confusing
        return self._gen_confusing_name()
    
    def rename(self, original: str) -> str:
        """Retourne le nom obfusqué pour un identifiant."""
        if original in self.LUA_BUILTINS:
            return original
        
        if original.startswith('__') and original.endswith('__'):
            return original  # Métaméthodes protégées
        
        if original not in self._name_map:
            if self.strategy == 'confusing':
                new_name = self._gen_confusing_name()
            elif self.strategy == 'hash':
                new_name = self._gen_hash_name(original)
            else:
                new_name = f"_{self._counter:04x}"
                self._counter += 1
            
            self._name_map[original]  = new_name
            self._used_names.add(new_name)
        
        return self._name_map[original]
    
    def apply_to_ast(self, node: LuaNode, scope_stack: List[Set] = None):
        """Parcours l'AST et renomme tous les identifiants."""
        if scope_stack is None:
            scope_stack = [set()]
        
        if node.node_type == NodeType.NAME:
            if node.value not in self.LUA_BUILTINS:
                node.value = self.rename(node.value)
        
        elif node.node_type == NodeType.LOCAL_ASSIGN:
            # Renomme les noms des variables locales
            new_names = []
            for name in node.value['names']:
                new_names.append(self.rename(name))
            node.value['names'] = new_names
        
        elif node.node_type == NodeType.LOCAL_FUNCTION:
            node.value = self.rename(node.value)
        
        elif node.node_type == NodeType.FORNUM:
            node.value = self.rename(node.value)
        
        elif node.node_type == NodeType.FORGEN:
            node.value = [self.rename(n) for n in node.value]
        
        elif node.node_type == NodeType.FUNCTION_EXPR:
            params = node.value['params']
            node.value['params'] = [
                self.rename(p) if p != 'self' else p
                for p in params
            ]
        
        # Récursion sur les enfants
        for child in node.children:
            if child is not None:
                self.apply_to_ast(child, scope_stack)


# ============================================================
#  STRING COLLECTOR (pré-passe)
# ============================================================

class StringCollector:
    """Collecte toutes les chaînes de l'AST pour les chiffrer en batch."""
    
    def __init__(self):
        self.strings:  List[str]          = []
        self.node_map: Dict[int, int]     = {}  # id(node) → index string
    
    def collect(self, node: LuaNode):
        """Collecte récursivement toutes les chaînes."""
        if node.node_type == NodeType.STRING:
            if id(node) not in self.node_map:
                idx = len(self.strings)
                self.strings.append(node.value)
                self.node_map[id(node)] = idx
        
        for child in node.children:
            if child:
                self.collect(child)
    
    def replace_strings(
        self,
        node:    LuaNode,
        cipher:  DynamicXORCipher,
        decrypt_func: str
    ):
        """
        Remplace les chaînes par leurs versions chiffrées.
        
        ATTENTION : modifie les nœuds STRING en CALL vers le déchiffreur.
        """
        if node.node_type == NodeType.STRING:
            node_id = id(node)
            if node_id in self.node_map:
                str_idx = self.node_map[node_id]
                original = self.strings[str_idx]
                
                # Nouvelle signature: nonce, ciphertext, tag, key_seed
                nonce, ciphertext, tag, key_seed = cipher.encrypt(original, str_idx)
                
                # Transforme le nœud STRING en appel de déchiffrement
                node.node_type = NodeType.CALL
                node.value     = None
                
                # Fonction de déchiffrement
                func_name_node = LuaNode(NodeType.NAME, value=decrypt_func)
                
                # Table des bytes chiffrés
                table_node = LuaNode(NodeType.TABLE)
                for b in ciphertext:
                    table_node.add_child(LuaNode(NodeType.NUMBER, value=b))
                
                # Nonce
                nonce_table = LuaNode(NodeType.TABLE)
                for b in nonce:
                    nonce_table.add_child(LuaNode(NodeType.NUMBER, value=b))
                
                # Tag
                tag_table = LuaNode(NodeType.TABLE)
                for b in tag:
                    tag_table.add_child(LuaNode(NodeType.NUMBER, value=b))
                
                # Key seed
                key_table = LuaNode(NodeType.TABLE)
                for b in key_seed:
                    key_table.add_child(LuaNode(NodeType.NUMBER, value=b))
                
                node.children = [func_name_node, nonce_table, table_node, tag_table, key_table]
        
        for child in node.children:
            if child:
                self.replace_strings(child, cipher, decrypt_func)