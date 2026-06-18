# obfuscate.py
"""
Interface ligne de commande pour l'obfuscateur.

Usage:
    python obfuscate.py input.lua output.lua [options]
    
Options:
    --seed SEED          Seed pour la reproductibilité (int)
    --no-vm              Désactive la VM custom
    --no-cff             Désactive le CFF
    --no-strings         Désactive le chiffrement des strings
    --no-rename          Désactive le renommage
    --no-anti-tamper     Désactive l'anti-tamper
    --no-dead-code       Désactive le code mort
    --rename-strategy    'confusing'|'hash'|'counter'
    --dead-density       Float 0.0-1.0 (densité du code mort)
    --verbose            Affiche les détails
"""

import sys
import argparse
import time

# Import du module principal
import importlib.util, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from obfuscator.obfuscator import LuaObfuscator, ObfuscatorConfig


def parse_args():
    parser = argparse.ArgumentParser(
        description='Lua/FiveM Obfuscateur - Niveau Expert RE',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    
    parser.add_argument('input',  help='Fichier Lua source')
    parser.add_argument('output', help='Fichier Lua obfusqué de sortie')
    
    parser.add_argument('--seed',            type=int,   default=None)
    parser.add_argument('--no-vm',           action='store_true')
    parser.add_argument('--no-cff',          action='store_true')
    parser.add_argument('--no-strings',      action='store_true')
    parser.add_argument('--no-rename',       action='store_true')
    parser.add_argument('--no-anti-tamper',  action='store_true')
    parser.add_argument('--no-dead-code',    action='store_true')
    parser.add_argument('--rename-strategy', default='confusing',
                        choices=['confusing', 'hash', 'counter'])
    parser.add_argument('--dead-density',    type=float, default=0.3)
    parser.add_argument('--no-oneline',      action='store_true',  
                        help='Désactive le mode one-liner (défaut: activé)')
    parser.add_argument('--verbose',         action='store_true')
    
    return parser.parse_args()


def main():
    args  = parse_args()
    
    # Lecture du fichier source
    try:
        with open(args.input, 'r', encoding='utf-8') as f:
            source = f.read()
    except FileNotFoundError:
        print(f"[!] Fichier introuvable: {args.input}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"[!] Erreur de lecture: {e}", file=sys.stderr)
        sys.exit(1)
    
    print(f"[*] Source: {args.input} ({len(source)} bytes)")
    
    # Configuration
    oneline_enabled = not args.no_oneline
    
    cfg = ObfuscatorConfig(
        seed               = args.seed,
        enable_vm          = not args.no_vm,
        enable_cff         = not args.no_cff,
        enable_strings     = not args.no_strings,
        enable_rename      = not args.no_rename,
        enable_anti_tamper = not args.no_anti_tamper,
        enable_dead_code   = not args.no_dead_code,
        rename_strategy    = args.rename_strategy,
        dead_code_density  = args.dead_density,
        oneline            = oneline_enabled,
    )
    
    # Obfuscation
    start_time = time.time()
    
    try:
        obfuscator = LuaObfuscator(cfg)
        result     = obfuscator.obfuscate(source)
    except SyntaxError as e:
        print(f"[!] Erreur de parsing: {e}", file=sys.stderr)
        if args.verbose:
            import traceback
            traceback.print_exc()
        sys.exit(2)
    except Exception as e:
        print(f"[!] Erreur d'obfuscation: {e}", file=sys.stderr)
        if args.verbose:
            import traceback
            traceback.print_exc()
        sys.exit(3)
    
    elapsed = time.time() - start_time
    
    # Écriture du résultat
    try:
        with open(args.output, 'w', encoding='utf-8') as f:
            f.write(result)
    except Exception as e:
        print(f"[!] Erreur d'écriture: {e}", file=sys.stderr)
        sys.exit(4)
    
    # Statistiques
    ratio = len(result) / len(source) * 100
    print(f"[+] Succès en {elapsed:.2f}s")
    print(f"[+] Output: {args.output} ({len(result)} bytes, {ratio:.0f}% du source)")
    print(f"[+] Ratio d'expansion: {len(result)/len(source):.1f}x")
    
    # Résumé des modules actifs
    modules = []
    if cfg.enable_vm:          modules.append("VM")
    if cfg.enable_cff:         modules.append("CFF")
    if cfg.enable_strings:     modules.append("StringCrypt")
    if cfg.enable_rename:      modules.append("Rename")
    if cfg.enable_anti_tamper: modules.append("AntiTamper")
    if cfg.enable_dead_code:   modules.append("DeadCode")
    
    print(f"[+] Modules actifs: {', '.join(modules)}")


if __name__ == '__main__':
    main()