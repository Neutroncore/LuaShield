# obfuscator/obfuscator.py
"""
Orchestrateur principal : coordonne tous les modules.
"""

import random
import time
import hashlib
from typing import Optional

from .core.ast_parser import LuaLexer, LuaNode
from .core.lua_parser import LuaParser
from .transforms.vm_transform import VMOp, VMCompiler
from .transforms.cff_transform import CFFTransformer
from .transforms.crypto_transform import (
    DynamicXORCipher, IdentifierObfuscator, StringCollector
)
from .transforms.anti_tamper import AntiTamperGenerator
from .transforms.dead_code import DeadCodeInjector
from .codegen.lua_codegen import LuaCodeGenerator
from .codegen.vm_runtime import VMRuntimeGenerator
from .codegen.minifier import LuaMinifier


class ObfuscatorConfig:
    """Configuration de l'obfuscateur."""
    
    def __init__(
        self,
        seed:               Optional[int] = None,
        enable_vm:          bool = True,
        enable_cff:         bool = True,
        enable_strings:     bool = True,
        enable_rename:      bool = True,
        enable_anti_tamper: bool = True,
        enable_dead_code:   bool = True,
        rename_strategy:    str  = 'confusing',  # 'confusing', 'hash', 'counter'
        dead_code_density:  float = 0.3,
        cff_blocks_per_func: int  = 5,
        oneline:            bool = True,
    ):
        self.seed               = seed or int(time.time() * 1000) & 0xFFFFFFFF
        self.enable_vm          = enable_vm
        self.enable_cff         = enable_cff
        self.enable_strings     = enable_strings
        self.enable_rename      = enable_rename
        self.enable_anti_tamper = enable_anti_tamper
        self.enable_dead_code   = enable_dead_code
        self.rename_strategy    = rename_strategy
        self.dead_code_density  = dead_code_density
        self.cff_blocks_per_func = cff_blocks_per_func
        self.oneline            = oneline


class LuaObfuscator:
    """
    Obfuscateur principal.
    
    Pipeline :
    1. Lexing + Parsing → AST
    2. [Optionnel] Renommage des identifiants
    3. [Optionnel] Chiffrement des chaînes
    4. [Optionnel] Compilation VM → bytecode
    5. [Optionnel] CFF sur le code non-VM
    6. [Optionnel] Injection de code mort
    7. [Optionnel] Anti-tamper
    8. Génération du code final
    """
    
    def __init__(self, config: ObfuscatorConfig = None):
        self.config = config or ObfuscatorConfig()
        self.rng    = random.Random(self.config.seed)
        
        print(f"[*] Obfuscateur initialisé | Seed: 0x{self.config.seed:08X}")
    
    def obfuscate(self, source_code: str) -> str:
        """
        Point d'entrée principal.
        Prend le source Lua et retourne le code obfusqué.
        """
        cfg = self.config
        
        print("[*] Phase 1: Lexing & Parsing...")
        ast = self._parse(source_code)
        
        # Phase 2 : Renommage des identifiants
        if cfg.enable_rename:
            print("[*] Phase 2: Renommage des identifiants...")
            renamer = IdentifierObfuscator(
                random.Random(self.rng.randint(0, 0xFFFFFFFF)),
                strategy=cfg.rename_strategy
            )
            renamer.apply_to_ast(ast)
        
        # Phase 3 : Chiffrement des chaînes
        string_header = ""
        decrypt_func_name = "__D"
        
        if cfg.enable_strings:
            print("[*] Phase 3: Chiffrement des chaînes...")
            cipher = DynamicXORCipher(
                master_seed=self.rng.randint(0, 0xFFFFFFFF)
            )
            collector = StringCollector()
            collector.collect(ast)
            collector.replace_strings(ast, cipher, decrypt_func_name)
            string_header = cipher.generate_decrypt_function(decrypt_func_name)
        
        # Phase 4 : Compilation VM
        vm_header  = ""
        main_proto_str = ""
        
        if cfg.enable_vm:
            print("[*] Phase 4: Compilation bytecode VM...")
            ops        = VMOp(seed=self.rng.randint(0, 0xFFFFFFFF))
            vm_compiler = VMCompiler(ops, seed=self.rng.randint(0, 0xFFFFFFFF))
            vm_func     = vm_compiler.compile(ast)
            
            vm_gen = VMRuntimeGenerator(ops, random.Random(self.rng.randint(0, 0xFFFFFFFF)))
            vm_header      = vm_gen.generate_vm_runtime()
            main_proto_str = vm_gen.serialize_vmfunction(vm_func)
        
        # Phase 5 : Code mort
        dead_code_block = ""
        if cfg.enable_dead_code:
            print("[*] Phase 5: Injection de code mort...")
            injector = DeadCodeInjector(
                random.Random(self.rng.randint(0, 0xFFFFFFFF))
            )
            dead_code_block = injector.inject_all(
                n_fake_tables=int(cfg.dead_code_density * 5),
                n_unreachable=int(cfg.dead_code_density * 8)
            )
        
        # Phase 6 : Anti-tamper
        anti_tamper_code = ""
        if cfg.enable_anti_tamper:
            print("[*] Phase 6: Génération Anti-Tamper...")
            at_gen = AntiTamperGenerator(
                random.Random(self.rng.randint(0, 0xFFFFFFFF)),
                master_seed=cfg.seed
            )
            anti_tamper_code = (
                at_gen.generate_integrity_check() +
                at_gen.generate_dead_man_switch() +
                at_gen.generate_self_check_hash([])
            )
        
        # Phase 7 : Assemblage final
        print("[*] Phase 7: Assemblage final...")
        output = self._assemble(
            string_header    = string_header,
            vm_header        = vm_header,
            main_proto_str   = main_proto_str,
            dead_code_block  = dead_code_block,
            anti_tamper_code = anti_tamper_code,
            ast              = ast,
            use_vm           = cfg.enable_vm,
        )
        
        # Phase 8: Minification (OBLIGATOIRE: enlève commentaires)
        print("[*] Phase 8: Minification (suppression commentaires)...")
        minifier = LuaMinifier(oneline=cfg.oneline)
        output = minifier.minify(output)
        
        if cfg.oneline:
            print("[*]   → Mode one-liner activé")
        else:
            print("[*]   → Commentaires supprimés (multiline conservé)")
        
        print(f"[+] Obfuscation terminée | {len(output)} bytes générés")
        return output
    
    def _parse(self, source: str) -> LuaNode:
        lexer  = LuaLexer(source)
        tokens = lexer.tokenize()
        parser = LuaParser(tokens)
        return parser.parse()
    
    def _assemble(
        self,
        string_header:    str,
        vm_header:        str,
        main_proto_str:   str,
        dead_code_block:  str,
        anti_tamper_code: str,
        ast:              LuaNode,
        use_vm:           bool,
    ) -> str:
        """Assemble toutes les parties en un seul fichier Lua."""
        
        sections = []
        
        # En-tête de confusion
        header_comment = self._generate_fake_header()
        sections.append(header_comment)
        
        # Chaîne de déchiffrement
        if string_header:
            sections.append(string_header)
        
        # Code mort (avant le vrai code pour tromper l'analyse linéaire)
        if dead_code_block:
            # Mélange avec l'anti-tamper
            sections.append(dead_code_block[:len(dead_code_block)//2])
        
        # Anti-tamper
        if anti_tamper_code:
            sections.append(anti_tamper_code)
        
        # Reste du code mort
        if dead_code_block:
            sections.append(dead_code_block[len(dead_code_block)//2:])
        
        if use_vm and vm_header:
            # Mode VM : sérialise le bytecode et lance la VM
            sections.append(vm_header)
            sections.append(f"local __payload = {main_proto_str}")
            sections.append("__VM.run(__payload)")
        else:
            # Mode AST : génère du Lua depuis l'AST transformé
            codegen = LuaCodeGenerator()
            lua_code = codegen.generate(ast)
            sections.append(lua_code)
        
        return '\n'.join(sections)
    
    def _generate_fake_header(self) -> str:
        header_text = "Copyright © 2026 LuaShield by Neutroncore. All Rights Reserved. Unauthorized access, copying, modification, or distribution is prohibited."
        return f"--[[{header_text}]]\n"