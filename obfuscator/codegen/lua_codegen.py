# obfuscator/codegen/lua_codegen.py
"""
Génère le code Lua final depuis l'AST transformé.

Inclut :
1. Sérialisation du bytecode VM en table Lua
2. Génération de la VM interprète
3. Assemblage final de tous les modules
"""

import random
import struct
import base64
from typing import List, Dict, Optional, Any
from ..core.ast_parser import LuaNode, NodeType
from ..transforms.vm_transform import VMFunction, VMOp, VMInstruction


class LuaCodeGenerator:
    """
    Génère le code Lua source final depuis l'AST.
    Utilisé pour les parties non-VM du code obfusqué.
    """
    
    def __init__(self, indent: int = 0):
        self.indent_level = indent
        self.indent_str   = "  "
    
    def ind(self) -> str:
        return self.indent_str * self.indent_level
    
    def generate(self, node: LuaNode) -> str:
        nt = node.node_type
        
        if nt == NodeType.BLOCK:
            return self.gen_block(node)
        elif nt == NodeType.NUMBER:
            return self.gen_number(node.value)
        elif nt == NodeType.STRING:
            return self.gen_string(node.value)
        elif nt == NodeType.BOOLEAN:
            return 'true' if node.value else 'false'
        elif nt == NodeType.NIL:
            return 'nil'
        elif nt == NodeType.VARARG:
            return '...'
        elif nt == NodeType.NAME:
            return str(node.value)
        elif nt == NodeType.BINOP:
            return self.gen_binop(node)
        elif nt == NodeType.UNOP:
            return self.gen_unop(node)
        elif nt == NodeType.FIELD:
            return f"{self.generate(node.children[0])}.{node.value}"
        elif nt == NodeType.INDEX:
            return f"{self.generate(node.children[0])}[{self.generate(node.children[1])}]"
        elif nt == NodeType.CALL:
            return self.gen_call(node)
        elif nt == NodeType.METHOD_CALL:
            return self.gen_method_call(node)
        elif nt == NodeType.FUNCTION_EXPR:
            return self.gen_function_expr(node)
        elif nt == NodeType.TABLE:
            return self.gen_table(node)
        elif nt == NodeType.LOCAL_ASSIGN:
            return self.gen_local_assign(node)
        elif nt == NodeType.ASSIGN:
            return self.gen_assign(node)
        elif nt == NodeType.IF:
            return self.gen_if(node)
        elif nt == NodeType.WHILE:
            return self.gen_while(node)
        elif nt == NodeType.REPEAT:
            return self.gen_repeat(node)
        elif nt == NodeType.FORNUM:
            return self.gen_fornum(node)
        elif nt == NodeType.FORGEN:
            return self.gen_forgen(node)
        elif nt == NodeType.DO:
            return self.gen_do(node)
        elif nt == NodeType.RETURN:
            return self.gen_return(node)
        elif nt == NodeType.BREAK:
            return f"{self.ind()}break"
        elif nt == NodeType.CALL_STMT:
            return f"{self.ind()}{self.generate(node.children[0])}"
        elif nt == NodeType.FUNCTION_DEF:
            return self.gen_function_def(node)
        elif nt == NodeType.LOCAL_FUNCTION:
            return self.gen_local_function(node)
        
        return f"-- UNKNOWN NODE: {nt}"
    
    def gen_number(self, val: Any) -> str:
        if isinstance(val, float):
            if val == int(val) and abs(val) < 1e15:
                return str(int(val)) + '.0'
            return repr(val)
        return str(val)
    
    def gen_string(self, val: str) -> str:
        # Encode la chaîne de manière sécurisée
        escaped = val.replace('\\', '\\\\').replace('"', '\\"') \
                     .replace('\n', '\\n').replace('\r', '\\r') \
                     .replace('\0', '\\0')
        return f'"{escaped}"'
    
    def gen_block(self, node: LuaNode) -> str:
        lines = []
        for child in node.children:
            if child:
                code = self.generate(child)
                if code and not code.startswith(self.ind()):
                    code = self.ind() + code.lstrip()
                lines.append(code)
        return '\n'.join(lines)
    
    def gen_binop(self, node: LuaNode) -> str:
        lhs = self.generate(node.children[0])
        rhs = self.generate(node.children[1])
        op  = node.value
        return f"({lhs} {op} {rhs})"
    
    def gen_unop(self, node: LuaNode) -> str:
        operand = self.generate(node.children[0])
        op      = node.value
        if op == 'not':
            return f"(not {operand})"
        return f"({op}{operand})"
    
    def gen_call(self, node: LuaNode) -> str:
        func = self.generate(node.children[0])
        args = ', '.join(self.generate(c) for c in node.children[1:])
        return f"{func}({args})"
    
    def gen_method_call(self, node: LuaNode) -> str:
        obj    = self.generate(node.children[0])
        method = node.value
        args   = ', '.join(self.generate(c) for c in node.children[1:])
        return f"{obj}:{method}({args})"
    
    def gen_function_expr(self, node: LuaNode) -> str:
        params    = ', '.join(node.value['params'])
        if node.value.get('has_vararg'):
            params = (params + ', ...' if params else '...')
        
        self.indent_level += 1
        body = self.generate(node.children[0])
        self.indent_level -= 1
        
        ind = self.ind()
        return f"function({params})\n{body}\n{ind}end"
    
    def gen_table(self, node: LuaNode) -> str:
        if not node.children:
            return '{}'
        
        self.indent_level += 1
        ind_inner = self.ind()
        self.indent_level -= 1
        ind_outer = self.ind()
        
        entries = []
        for child in node.children:
            if child.node_type == NodeType.ASSIGN:
                key, val = child.children
                k = self.generate(key)
                v = self.generate(val)
                if key.node_type == NodeType.STRING:
                    entries.append(f"{ind_inner}{key.value} = {v}")
                else:
                    entries.append(f"{ind_inner}[{k}] = {v}")
            else:
                entries.append(f"{ind_inner}{self.generate(child)}")
        
        return '{\n' + ',\n'.join(entries) + f'\n{ind_outer}}}'
    
    def gen_local_assign(self, node: LuaNode) -> str:
        names = ', '.join(node.value['names'])
        ind   = self.ind()
        
        if node.children:
            vals = ', '.join(self.generate(c) for c in node.children)
            return f"{ind}local {names} = {vals}"
        return f"{ind}local {names}"
    
    def gen_assign(self, node: LuaNode) -> str:
        targets = ', '.join(self.generate(t) for t in node.value)
        values  = ', '.join(self.generate(c) for c in node.children)
        return f"{self.ind()}{targets} = {values}"
    
    def gen_if(self, node: LuaNode) -> str:
        children = node.children
        ind      = self.ind()
        lines    = []
        
        i    = 0
        kw   = 'if'
        while i < len(children) - 1:
            cond = children[i]
            body = children[i + 1]
            i   += 2
            
            if cond is None:
                break
            
            self.indent_level += 1
            body_code = self.generate(body)
            self.indent_level -= 1
            
            lines.append(f"{ind}{kw} {self.generate(cond)} then")
            lines.append(body_code)
            kw = 'elseif'
        
        else_body = children[-1]
        if else_body is not None:
            self.indent_level += 1
            else_code = self.generate(else_body)
            self.indent_level -= 1
            lines.append(f"{ind}else")
            lines.append(else_code)
        
        lines.append(f"{ind}end")
        return '\n'.join(lines)
    
    def gen_while(self, node: LuaNode) -> str:
        cond, body = node.children
        ind        = self.ind()
        
        self.indent_level += 1
        body_code = self.generate(body)
        self.indent_level -= 1
        
        return f"{ind}while {self.generate(cond)} do\n{body_code}\n{ind}end"
    
    def gen_repeat(self, node: LuaNode) -> str:
        body, cond = node.children
        ind        = self.ind()
        
        self.indent_level += 1
        body_code = self.generate(body)
        self.indent_level -= 1
        
        return f"{ind}repeat\n{body_code}\n{ind}until {self.generate(cond)}"
    
    def gen_fornum(self, node: LuaNode) -> str:
        var           = node.value
        start, limit, step, body = node.children
        ind           = self.ind()
        
        self.indent_level += 1
        body_code = self.generate(body)
        self.indent_level -= 1
        
        step_str = f", {self.generate(step)}" if step else ""
        return (f"{ind}for {var} = {self.generate(start)}, "
                f"{self.generate(limit)}{step_str} do\n{body_code}\n{ind}end")
    
    def gen_forgen(self, node: LuaNode) -> str:
        names     = ', '.join(node.value)
        iters     = node.children[:-1]
        body      = node.children[-1]
        ind       = self.ind()
        
        self.indent_level += 1
        body_code = self.generate(body)
        self.indent_level -= 1
        
        iters_str = ', '.join(self.generate(e) for e in iters)
        return f"{ind}for {names} in {iters_str} do\n{body_code}\n{ind}end"
    
    def gen_do(self, node: LuaNode) -> str:
        ind = self.ind()
        self.indent_level += 1
        body = self.generate(node.children[0])
        self.indent_level -= 1
        return f"{ind}do\n{body}\n{ind}end"
    
    def gen_return(self, node: LuaNode) -> str:
        ind = self.ind()
        if node.children:
            vals = ', '.join(self.generate(c) for c in node.children)
            return f"{ind}return {vals}"
        return f"{ind}return"
    
    def gen_function_def(self, node: LuaNode) -> str:
        fields    = node.value
        func_expr = node.children[0]
        name      = '.'.join(fields)
        ind       = self.ind()
        
        params = ', '.join(func_expr.value['params'])
        if func_expr.value.get('has_vararg'):
            params = (params + ', ...' if params else '...')
        
        self.indent_level += 1
        body = self.generate(func_expr.children[0])
        self.indent_level -= 1
        
        return f"{ind}function {name}({params})\n{body}\n{ind}end"
    
    def gen_local_function(self, node: LuaNode) -> str:
        name      = node.value
        func_expr = node.children[0]
        ind       = self.ind()
        
        params = ', '.join(func_expr.value['params'])
        if func_expr.value.get('has_vararg'):
            params = (params + ', ...' if params else '...')
        
        self.indent_level += 1
        body = self.generate(func_expr.children[0])
        self.indent_level -= 1
        
        return f"{ind}local function {name}({params})\n{body}\n{ind}end"