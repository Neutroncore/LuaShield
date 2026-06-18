# obfuscator/codegen/minifier.py
"""
Minificateur Lua : enlève commentaires, whitespace, reformate sur une ligne.
"""

import re
from typing import Optional


class LuaMinifier:
    """
    Minifie du code Lua:
    - Enlève tous les commentaires (-- et --[[...]])
    - Collapse whitespace (mais préserve structure)
    - Option: one-liner (tout sur une ligne avec ; comme séparateur)
    """
    
    def __init__(self, oneline: bool = True):
        self.oneline = oneline
    
    def minify(self, source: str) -> str:
        """Minifie le code Lua."""
        # Étape 1: Enlever les commentaires (OBLIGATOIRE)
        source = self._remove_comments(source)
        
        # Étape 2: Collapse whitespace
        source = self._collapse_whitespace(source)
        
        # Étape 3: One-liner (optionnel)
        if self.oneline:
            source = self._to_oneline(source)
        
        return source.strip()
    
    def _remove_comments(self, source: str) -> str:
        """Enlève -- comments et --[[ block comments ]], SAUF les comments avec Copyright/License header."""
        result = []
        i = 0
        in_string = False
        string_char = None
        in_block_comment = False
        
        # Garder la première ligne si elle contient le header de copyright
        lines = source.split('\n')
        first_line = lines[0] if lines else ""
        
        # Si la première ligne est un comment avec Copyright/License, la garder
        preserve_first_line = False
        if first_line.strip().startswith('--') and ('Copyright' in first_line or 'PROTECTED' in first_line or 'LICENSE' in first_line or 'All Rights Reserved' in first_line):
            preserve_first_line = True
            result.append(first_line + '\n')
            i = len(first_line) + 1  # Skip la première ligne
        
        while i < len(source):
            # Gestion des strings (pour ne pas enlever les -- dedans)
            if not in_block_comment:
                if source[i] in ('"', "'") and (i == 0 or source[i-1] != '\\'):
                    if not in_string:
                        in_string = True
                        string_char = source[i]
                    elif source[i] == string_char:
                        in_string = False
                        string_char = None
            
            # Block comment --[[...]]
            if not in_string and i + 3 < len(source):
                if source[i:i+3] == '--[' and source[i+3] == '[':
                    # Trouve ]]
                    end = source.find(']]', i + 4)
                    if end != -1:
                        i = end + 2
                        in_block_comment = False
                        continue
                    else:
                        in_block_comment = True
                        i += 4
                        continue
            
            # Line comment --
            if not in_string and i + 1 < len(source) and source[i:i+2] == '--':
                # Saute jusqu'à newline
                end = source.find('\n', i)
                if end != -1:
                    result.append('\n')  # Préserve la newline
                    i = end + 1
                else:
                    break
                continue
            
            result.append(source[i])
            i += 1
        
        return ''.join(result)
    
    def _collapse_whitespace(self, source: str) -> str:
        """Collapse multiple whitespace en single space (sauf newlines importantes)."""
        # Multiple spaces → single space
        source = re.sub(r'[ \t]+', ' ', source)
        
        # Empty lines → remove
        source = re.sub(r'\n\s*\n+', '\n', source)
        
        # Whitespace autour de symboles importants
        # Attention: préserver certaines structures
        
        return source
    
    def _to_oneline(self, source: str) -> str:
        """Reformate le code sur une seule ligne."""
        lines = source.split('\n')
        
        result = []
        for line in lines:
            line = line.strip()
            if line:
                result.append(line)
        
        # Join avec ' ' et ajoute ';' si nécessaire
        code = ' '.join(result)
        
        # Remplace les newlines implicites par des ';'
        # Dans Lua: end, then, do, etc. peuvent être précédés de ;
        code = re.sub(r'\s*;\s*', '; ', code)
        
        # Comprime les espaces autour des opérateurs (mais prudent)
        # À éviter : casse la structure
        
        return code
    
    def minify_aggressive(self, source: str) -> str:
        """
        Minification ultra-agressive: enlève presque tout le whitespace.
        Attention: peut casser le code !
        """
        source = self._remove_comments(source)
        
        # Enlève TOUS les whitespace inutiles
        # Mais préserve structure des strings
        result = []
        i = 0
        in_string = False
        string_char = None
        
        while i < len(source):
            if source[i] in ('"', "'") and (i == 0 or source[i-1] != '\\'):
                if not in_string:
                    in_string = True
                    string_char = source[i]
                elif source[i] == string_char:
                    in_string = False
            
            if in_string:
                result.append(source[i])
            else:
                if source[i] in ' \t\n':
                    # Skip whitespace SAUF si c'est critique
                    if i > 0 and i + 1 < len(source):
                        prev_char = source[i-1]
                        next_char = source[i+1]
                        
                        # Preserve whitespace si entouré de alphanumeric/underscore
                        if (prev_char.isalnum() or prev_char == '_') and \
                           (next_char.isalnum() or next_char == '_'):
                            result.append(' ')
                else:
                    result.append(source[i])
            
            i += 1
        
        return ''.join(result).strip()
