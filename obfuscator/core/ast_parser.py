# obfuscator/core/ast_parser.py
"""
Parser AST pour Lua 5.4 - Transforme le source en arbre syntaxique
manipulable par les passes de transformation.
"""

import re
import ast
import random
import string
import hashlib
import struct
from enum import Enum, auto
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Any, Tuple, Union
from abc import ABC, abstractmethod


# ============================================================
#  TYPES AST LUA
# ============================================================

class NodeType(Enum):
    # Statements
    BLOCK          = auto()
    ASSIGN         = auto()
    LOCAL_ASSIGN   = auto()
    DO             = auto()
    WHILE          = auto()
    REPEAT         = auto()
    IF             = auto()
    FORNUM         = auto()
    FORGEN         = auto()
    FUNCTION_DEF   = auto()
    LOCAL_FUNCTION = auto()
    RETURN         = auto()
    BREAK          = auto()
    CALL_STMT      = auto()
    
    # Expressions
    NUMBER         = auto()
    STRING         = auto()
    BOOLEAN        = auto()
    NIL            = auto()
    VARARG         = auto()
    NAME           = auto()
    INDEX          = auto()
    FIELD          = auto()
    METHOD_CALL    = auto()
    CALL           = auto()
    BINOP          = auto()
    UNOP           = auto()
    TABLE          = auto()
    FUNCTION_EXPR  = auto()


@dataclass
class LuaNode:
    """Nœud de base de l'AST Lua."""
    node_type: NodeType
    children:  List['LuaNode'] = field(default_factory=list)
    value:     Any             = None
    metadata:  Dict            = field(default_factory=dict)
    line:      int             = 0
    
    def add_child(self, child: 'LuaNode'):
        self.children.append(child)
        return self
    
    def clone(self) -> 'LuaNode':
        import copy
        return copy.deepcopy(self)


# ============================================================
#  LEXER LUA SIMPLIFIÉ
# ============================================================

class TokenType(Enum):
    # Littéraux
    NUMBER   = 'NUMBER'
    STRING   = 'STRING'
    NAME     = 'NAME'
    
    # Mots-clés
    AND      = 'and'
    BREAK    = 'break'
    DO       = 'do'
    ELSE     = 'else'
    ELSEIF   = 'elseif'
    END      = 'end'
    FALSE    = 'false'
    FOR      = 'for'
    FUNCTION = 'function'
    GOTO     = 'goto'
    IF       = 'if'
    IN       = 'in'
    LOCAL    = 'local'
    NIL      = 'nil'
    NOT      = 'not'
    OR       = 'or'
    REPEAT   = 'repeat'
    RETURN   = 'return'
    THEN     = 'then'
    TRUE     = 'true'
    UNTIL    = 'until'
    WHILE    = 'while'
    
    # Opérateurs & Ponctuation
    PLUS     = '+'
    MINUS    = '-'
    STAR     = '*'
    SLASH    = '/'
    PERCENT  = '%'
    CARET    = '^'
    HASH     = '#'
    AMPERSAND = '&'
    TILDE    = '~'
    PIPE     = '|'
    LSHIFT   = '<<'
    RSHIFT   = '>>'
    DSLASH   = '//'
    EQ       = '=='
    NEQ      = '~='
    LT       = '<'
    GT       = '>'
    LEQ      = '<='
    GEQ      = '>='
    ASSIGN   = '='
    LPAREN   = '('
    RPAREN   = ')'
    LBRACE   = '{'
    RBRACE   = '}'
    LBRACKET = '['
    RBRACKET = ']'
    DCOLON   = '::'
    SEMICOLON = ';'
    COLON    = ':'
    COMMA    = ','
    DOT      = '.'
    CONCAT   = '..'
    ELLIPSIS = '...'
    
    EOF      = 'EOF'


@dataclass
class Token:
    type:   TokenType
    value:  Any
    line:   int
    col:    int


class LuaLexer:
    """Lexer complet pour Lua 5.4."""
    
    KEYWORDS = {
        kw.value: kw for kw in TokenType
        if kw.value in ('and','break','do','else','elseif','end','false',
                        'for','function','goto','if','in','local','nil',
                        'not','or','repeat','return','then','true',
                        'until','while')
    }
    
    def __init__(self, source: str):
        self.source = source
        self.pos    = 0
        self.line   = 1
        self.col    = 1
        self.tokens: List[Token] = []
    
    def error(self, msg: str):
        raise SyntaxError(f"[Lexer] Line {self.line}:{self.col} - {msg}")
    
    def peek(self, offset=0) -> str:
        idx = self.pos + offset
        return self.source[idx] if idx < len(self.source) else '\0'
    
    def advance(self) -> str:
        ch = self.source[self.pos]
        self.pos += 1
        if ch == '\n':
            self.line += 1
            self.col = 1
        else:
            self.col += 1
        return ch
    
    def match(self, expected: str) -> bool:
        if self.pos < len(self.source) and self.source[self.pos] == expected:
            self.advance()
            return True
        return False
    
    def skip_whitespace_and_comments(self):
        while self.pos < len(self.source):
            ch = self.peek()
            
            if ch in (' ', '\t', '\r', '\n'):
                self.advance()
                
            elif ch == '-' and self.peek(1) == '-':
                # Commentaire
                self.advance(); self.advance()
                if self.peek() == '[':
                    level = self._check_long_bracket()
                    if level >= 0:
                        self._read_long_string(level)
                        continue
                # Commentaire ligne
                while self.pos < len(self.source) and self.peek() != '\n':
                    self.advance()
            else:
                break
    
    def _check_long_bracket(self) -> int:
        """Retourne le niveau du crochet long, -1 si pas un crochet long."""
        save = self.pos
        if self.peek() != '[':
            return -1
        level = 0
        i = self.pos + 1
        while i < len(self.source) and self.source[i] == '=':
            level += 1
            i += 1
        if i < len(self.source) and self.source[i] == '[':
            return level
        return -1
    
    def _read_long_string(self, level: int) -> str:
        # Consomme le [=*[
        self.advance()  # [
        for _ in range(level): self.advance()  # =*
        self.advance()  # [
        
        closing = ']' + '=' * level + ']'
        buf = []
        while self.pos < len(self.source):
            if self.source[self.pos:self.pos+len(closing)] == closing:
                self.pos += len(closing)
                self.col += len(closing)
                return ''.join(buf)
            buf.append(self.advance())
        self.error("Unfinished long string")
    
    def _read_string(self, delim: str) -> str:
        self.advance()  # opening quote
        buf = []
        while self.pos < len(self.source):
            ch = self.peek()
            if ch == delim:
                self.advance()
                return ''.join(buf)
            elif ch == '\\':
                self.advance()
                esc = self.advance()
                escape_map = {
                    'a': '\a', 'b': '\b', 'f': '\f', 'n': '\n',
                    'r': '\r', 't': '\t', 'v': '\v', '\\': '\\',
                    "'": "'", '"': '"', '\n': '\n', '\r': '\n'
                }
                if esc in escape_map:
                    buf.append(escape_map[esc])
                elif esc == 'x':
                    h = self.advance() + self.advance()
                    buf.append(chr(int(h, 16)))
                elif esc.isdigit():
                    d = esc
                    for _ in range(2):
                        if self.peek().isdigit():
                            d += self.advance()
                    buf.append(chr(int(d)))
                else:
                    buf.append(esc)
            elif ch == '\n':
                self.error("Unfinished string")
            else:
                buf.append(self.advance())
        self.error("Unfinished string")
    
    def _read_number(self) -> Any:
        start = self.pos
        # Hex
        if self.peek() == '0' and self.peek(1) in ('x', 'X'):
            self.advance(); self.advance()
            while self.peek() in '0123456789abcdefABCDEF_':
                self.advance()
            if self.peek() == '.':
                self.advance()
                while self.peek() in '0123456789abcdefABCDEF_':
                    self.advance()
            if self.peek() in ('p', 'P'):
                self.advance()
                if self.peek() in ('+', '-'): self.advance()
                while self.peek().isdigit(): self.advance()
        else:
            while self.peek().isdigit() or self.peek() == '_':
                self.advance()
            if self.peek() == '.' and self.peek(1) != '.':
                self.advance()
                while self.peek().isdigit(): self.advance()
            if self.peek() in ('e', 'E'):
                self.advance()
                if self.peek() in ('+', '-'): self.advance()
                while self.peek().isdigit(): self.advance()
        
        num_str = self.source[start:self.pos].replace('_', '')
        try:
            if '.' in num_str or 'e' in num_str.lower() or \
               ('x' not in num_str.lower() and 'p' in num_str.lower()):
                return float(num_str)
            elif num_str.startswith('0x') or num_str.startswith('0X'):
                return int(num_str, 16)
            else:
                return int(num_str)
        except ValueError:
            return float(num_str)
    
    def tokenize(self) -> List[Token]:
        while True:
            self.skip_whitespace_and_comments()
            
            if self.pos >= len(self.source):
                self.tokens.append(Token(TokenType.EOF, None, self.line, self.col))
                break
            
            line, col = self.line, self.col
            ch = self.peek()
            
            # Nombres
            if ch.isdigit() or (ch == '.' and self.peek(1).isdigit()):
                num = self._read_number()
                self.tokens.append(Token(TokenType.NUMBER, num, line, col))
                continue
            
            # Identifiants & mots-clés
            if ch.isalpha() or ch == '_':
                start = self.pos
                while self.peek().isalnum() or self.peek() == '_':
                    self.advance()
                word = self.source[start:self.pos]
                ttype = self.KEYWORDS.get(word, TokenType.NAME)
                val   = word if ttype == TokenType.NAME else (
                    True if word == 'true' else
                    False if word == 'false' else
                    None if word == 'nil' else word
                )
                self.tokens.append(Token(ttype, val, line, col))
                continue
            
            # Chaînes
            if ch in ('"', "'"):
                s = self._read_string(ch)
                self.tokens.append(Token(TokenType.STRING, s, line, col))
                continue
            
            # Chaînes longues
            if ch == '[':
                level = self._check_long_bracket()
                if level >= 0:
                    s = self._read_long_string(level)
                    self.tokens.append(Token(TokenType.STRING, s, line, col))
                    continue
            
            # Opérateurs multi-caractères
            self.advance()
            
            two_char = ch + self.peek()
            three_char = two_char + (self.source[self.pos+1] if self.pos+1 < len(self.source) else '')
            
            op_map_3 = {'...': TokenType.ELLIPSIS, '<<=': None, '>>=': None}
            op_map_2 = {
                '..': TokenType.CONCAT, '==': TokenType.EQ,
                '~=': TokenType.NEQ,    '<=': TokenType.LEQ,
                '>=': TokenType.GEQ,    '<<': TokenType.LSHIFT,
                '>>': TokenType.RSHIFT, '//': TokenType.DSLASH,
                '::': TokenType.DCOLON,
            }
            op_map_1 = {
                '+': TokenType.PLUS,   '-': TokenType.MINUS,
                '*': TokenType.STAR,   '/': TokenType.SLASH,
                '%': TokenType.PERCENT,'^': TokenType.CARET,
                '#': TokenType.HASH,   '&': TokenType.AMPERSAND,
                '~': TokenType.TILDE,  '|': TokenType.PIPE,
                '<': TokenType.LT,     '>': TokenType.GT,
                '=': TokenType.ASSIGN, '(': TokenType.LPAREN,
                ')': TokenType.RPAREN, '{': TokenType.LBRACE,
                '}': TokenType.RBRACE, '[': TokenType.LBRACKET,
                ']': TokenType.RBRACKET,';': TokenType.SEMICOLON,
                ':': TokenType.COLON,  ',': TokenType.COMMA,
                '.': TokenType.DOT,
            }
            
            if three_char in op_map_3 and op_map_3[three_char]:
                self.advance(); self.advance()
                self.tokens.append(Token(op_map_3[three_char], three_char, line, col))
            elif two_char in op_map_2:
                self.advance()
                self.tokens.append(Token(op_map_2[two_char], two_char, line, col))
            elif ch in op_map_1:
                self.tokens.append(Token(op_map_1[ch], ch, line, col))
            else:
                self.error(f"Unknown character: {repr(ch)}")
        
        return self.tokens