# obfuscator/transforms/vm_transform.py
"""
Transforme l'AST en bytecode VM personnalisé.

Architecture VM :
  - Stack-based avec registres virtuels
  - Instructions de taille variable (1-4 bytes d'opcode + opérandes)
  - Pool de constantes séparé
  - Dispatching par table de saut (ultra-rapide)
"""

import random
import struct
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple, Any
from ..core.ast_parser import LuaNode, NodeType


# ============================================================
#  OPCODES VM PERSONNALISÉS
# ============================================================

class VMOp:
    """
    Opcodes de la VM personnalisée.
    Les valeurs sont RANDOMISÉES à chaque build pour
    rendre la table d'opcodes non-standard.
    """
    
    def __init__(self, seed: int = None):
        if seed is None:
            seed = random.randint(0, 0xFFFFFFFF)
        
        self.seed = seed
        rng = random.Random(seed)
        
        # Génère des opcodes uniques et aléatoires (0-255)
        op_names = [
            'LOAD_CONST', 'LOAD_NIL', 'LOAD_TRUE', 'LOAD_FALSE',
            'LOAD_VAR',   'STORE_VAR', 'LOAD_GLOBAL', 'STORE_GLOBAL',
            'LOAD_UPVAL', 'STORE_UPVAL',
            'GET_TABLE',  'SET_TABLE', 'NEW_TABLE',
            'ADD', 'SUB', 'MUL', 'DIV', 'MOD', 'POW', 'IDIV',
            'BAND', 'BOR', 'BXOR', 'BNOT', 'SHL', 'SHR',
            'CONCAT', 'LEN',
            'EQ', 'NEQ', 'LT', 'LEQ', 'GT', 'GEQ',
            'AND', 'OR', 'NOT',
            'JMP', 'JMP_TRUE', 'JMP_FALSE', 'JMP_NIL',
            'CALL', 'CALL_METHOD', 'RETURN', 'RETURN_NONE',
            'MAKE_FUNC', 'CLOSE_UPVAL',
            'PUSH_SCOPE', 'POP_SCOPE',
            'FOR_PREP', 'FOR_STEP', 'FOR_GEN_PREP', 'FOR_GEN_STEP',
            'DUP', 'POP', 'SWAP',
            'NOP',  # Dead code anchor
        ]
        
        indices = list(range(256))
        rng.shuffle(indices)
        
        self._op_to_byte: Dict[str, int] = {}
        self._byte_to_op: Dict[int, str] = {}
        
        for i, name in enumerate(op_names):
            byte_val = indices[i]
            setattr(self, name, byte_val)
            self._op_to_byte[name] = byte_val
            self._byte_to_op[byte_val] = name
    
    def name_of(self, byte: int) -> str:
        return self._byte_to_op.get(byte, f'UNKNOWN_{byte:02X}')
    
    def byte_of(self, name: str) -> int:
        return self._op_to_byte[name]


# ============================================================
#  INSTRUCTIONS VM
# ============================================================

@dataclass
class VMInstruction:
    opcode:   int
    operands: List[int] = field(default_factory=list)
    comment:  str = ''  # Debug seulement, supprimé en production
    
    def encode(self) -> bytes:
        """Encode l'instruction en bytes."""
        parts = [self.opcode]
        parts.extend(self.operands)
        return bytes(parts)
    
    def size(self) -> int:
        return 1 + len(self.operands)


@dataclass
class VMFunction:
    """Représente une fonction compilée en bytecode VM."""
    instructions:  List[VMInstruction]  = field(default_factory=list)
    constants:     List[Any]            = field(default_factory=list)
    upvalue_names: List[str]            = field(default_factory=list)
    local_count:   int                  = 0
    param_count:   int                  = 0
    has_vararg:    bool                 = False
    children:      List['VMFunction']   = field(default_factory=list)  # Fonctions imbriquées
    source_name:   str                  = ''
    
    def add_instruction(self, instr: VMInstruction) -> int:
        idx = len(self.instructions)
        self.instructions.append(instr)
        return idx
    
    def add_constant(self, value: Any) -> int:
        try:
            return self.constants.index(value)
        except ValueError:
            idx = len(self.constants)
            self.constants.append(value)
            return idx
    
    def patch_operand(self, instr_idx: int, operand_idx: int, value: int):
        self.instructions[instr_idx].operands[operand_idx] = value
    
    def current_pc(self) -> int:
        return len(self.instructions)


# ============================================================
#  COMPILATEUR AST → BYTECODE VM
# ============================================================

class VMCompiler:
    """
    Compile l'AST Lua en bytecode VM personnalisé.
    
    Stratégie :
    1. Parcours en profondeur de l'AST
    2. Génération d'instructions séquentielles
    3. Backpatching pour les sauts forward
    4. Gestion de scopes pour les locals/upvalues
    """
    
    def __init__(self, ops: VMOp, seed: int = None):
        self.ops  = ops
        self.seed = seed or random.randint(0, 0xFFFFFFFF)
        self.rng  = random.Random(self.seed)
    
    def compile(self, ast: LuaNode) -> VMFunction:
        """Point d'entrée : compile l'AST en VMFunction principale."""
        
        func = VMFunction(source_name='@main')
        ctx  = CompilationContext(func, self.ops, self.rng)
        
        ctx.compile_block(ast)
        ctx.emit(VMInstruction(self.ops.RETURN_NONE))
        
        return func


class CompilationContext:
    """
    Contexte de compilation pour une fonction.
    Gère les scopes, locals, upvalues.
    """
    
    def __init__(
        self,
        func:   VMFunction,
        ops:    VMOp,
        rng:    random.Random,
        parent: Optional['CompilationContext'] = None
    ):
        self.func   = func
        self.ops    = ops
        self.rng    = rng
        self.parent = parent
        
        # Stack de scopes : chaque scope est {name: local_index}
        self.scopes:   List[Dict[str, int]] = [{}]
        self.n_locals: int                  = 0
        
        # Upvalues : {name: upvalue_index}
        self.upvalues: Dict[str, int] = {}
        
        # Labels pour backpatching : {label_id: [pc_à_patcher]}
        self.pending_jumps: Dict[str, List[int]] = {}
        self.defined_labels: Dict[str, int]      = {}
        
        # Boucles actives (pour break)
        self.loop_ends: List[List[int]] = []
    
    # --------------------------------------------------------
    #  GESTION DES VARIABLES
    # --------------------------------------------------------
    
    def push_scope(self):
        self.scopes.append({})
        self.emit(VMInstruction(self.ops.PUSH_SCOPE))
    
    def pop_scope(self):
        scope = self.scopes.pop()
        self.n_locals -= len(scope)
        self.emit(VMInstruction(self.ops.POP_SCOPE, [len(scope)]))
    
    def define_local(self, name: str) -> int:
        idx = self.n_locals
        self.scopes[-1][name] = idx
        self.n_locals += 1
        self.func.local_count = max(self.func.local_count, self.n_locals)
        return idx
    
    def resolve_local(self, name: str) -> Optional[int]:
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None
    
    def resolve_upvalue(self, name: str) -> Optional[int]:
        """Cherche la variable dans les contextes parents."""
        if self.parent is None:
            return None
        
        # Dans le parent direct ?
        local_idx = self.parent.resolve_local(name)
        if local_idx is not None:
            if name not in self.upvalues:
                uv_idx = len(self.upvalues)
                self.upvalues[name] = uv_idx
                self.func.upvalue_names.append(name)
            return self.upvalues[name]
        
        # Plus haut ?
        parent_uv = self.parent.resolve_upvalue(name)
        if parent_uv is not None:
            if name not in self.upvalues:
                uv_idx = len(self.upvalues)
                self.upvalues[name] = uv_idx
                self.func.upvalue_names.append(name)
            return self.upvalues[name]
        
        return None
    
    # --------------------------------------------------------
    #  ÉMISSION D'INSTRUCTIONS
    # --------------------------------------------------------
    
    def emit(self, instr: VMInstruction) -> int:
        return self.func.add_instruction(instr)
    
    def emit_load_const(self, value: Any) -> int:
        const_idx = self.func.add_constant(value)
        # Encode l'index sur 2 bytes (big-endian) pour supporter > 256 constantes
        high = (const_idx >> 8) & 0xFF
        low  = const_idx & 0xFF
        return self.emit(VMInstruction(self.ops.LOAD_CONST, [high, low]))
    
    def emit_jump(self, opcode: int, target_pc: int = -1) -> int:
        """Émet un saut. target_pc=-1 = forward jump (backpatch nécessaire)."""
        if target_pc == -1:
            return self.emit(VMInstruction(opcode, [0xFF, 0xFF]))
        offset = target_pc - self.func.current_pc() - 1
        high = (offset >> 8) & 0xFF
        low  = offset & 0xFF
        return self.emit(VMInstruction(opcode, [high, low]))
    
    def patch_jump(self, jump_pc: int):
        """Backpatch un forward jump vers le PC courant."""
        target = self.func.current_pc()
        offset = target - jump_pc - 1
        self.func.instructions[jump_pc].operands[0] = (offset >> 8) & 0xFF
        self.func.instructions[jump_pc].operands[1] = offset & 0xFF
    
    # --------------------------------------------------------
    #  COMPILATION DES BLOCS
    # --------------------------------------------------------
    
    def compile_block(self, node: LuaNode):
        for child in node.children:
            if child:
                self.compile_statement(child)
    
    def compile_statement(self, node: LuaNode):
        nt = node.node_type
        
        if nt == NodeType.LOCAL_ASSIGN:
            self._compile_local_assign(node)
        elif nt == NodeType.ASSIGN:
            self._compile_assign(node)
        elif nt == NodeType.IF:
            self._compile_if(node)
        elif nt == NodeType.WHILE:
            self._compile_while(node)
        elif nt == NodeType.REPEAT:
            self._compile_repeat(node)
        elif nt == NodeType.FORNUM:
            self._compile_fornum(node)
        elif nt == NodeType.FORGEN:
            self._compile_forgen(node)
        elif nt == NodeType.DO:
            self.push_scope()
            self.compile_block(node.children[0])
            self.pop_scope()
        elif nt == NodeType.RETURN:
            self._compile_return(node)
        elif nt == NodeType.BREAK:
            self._compile_break()
        elif nt in (NodeType.CALL_STMT, NodeType.CALL, NodeType.METHOD_CALL):
            self._compile_call_stmt(node)
        elif nt == NodeType.FUNCTION_DEF:
            self._compile_function_def(node)
        elif nt == NodeType.LOCAL_FUNCTION:
            self._compile_local_function(node)
    
    def compile_expression(self, node: LuaNode):
        """Compile une expression, laisse le résultat sur la stack."""
        nt = node.node_type
        
        if nt == NodeType.NUMBER:
            self.emit_load_const(node.value)
        
        elif nt == NodeType.STRING:
            self.emit_load_const(node.value)
        
        elif nt == NodeType.BOOLEAN:
            op = self.ops.LOAD_TRUE if node.value else self.ops.LOAD_FALSE
            self.emit(VMInstruction(op))
        
        elif nt == NodeType.NIL:
            self.emit(VMInstruction(self.ops.LOAD_NIL))
        
        elif nt == NodeType.NAME:
            self._compile_load_name(node.value)
        
        elif nt == NodeType.BINOP:
            self._compile_binop(node)
        
        elif nt == NodeType.UNOP:
            self._compile_unop(node)
        
        elif nt == NodeType.FIELD:
            self.compile_expression(node.children[0])
            self.emit_load_const(node.value)
            self.emit(VMInstruction(self.ops.GET_TABLE))
        
        elif nt == NodeType.INDEX:
            self.compile_expression(node.children[0])
            self.compile_expression(node.children[1])
            self.emit(VMInstruction(self.ops.GET_TABLE))
        
        elif nt == NodeType.CALL:
            self._compile_call(node, keep_result=True)
        
        elif nt == NodeType.METHOD_CALL:
            self._compile_method_call(node, keep_result=True)
        
        elif nt == NodeType.FUNCTION_EXPR:
            self._compile_function_expr(node)
        
        elif nt == NodeType.TABLE:
            self._compile_table(node)
        
        elif nt == NodeType.VARARG:
            self.emit(VMInstruction(self.ops.LOAD_CONST, [0, 0]))  # placeholder
    
    # --------------------------------------------------------
    #  COMPILATION DÉTAILLÉE
    # --------------------------------------------------------
    
    def _compile_load_name(self, name: str):
        local_idx = self.resolve_local(name)
        if local_idx is not None:
            self.emit(VMInstruction(self.ops.LOAD_VAR, [local_idx]))
            return
        
        uv_idx = self.resolve_upvalue(name)
        if uv_idx is not None:
            self.emit(VMInstruction(self.ops.LOAD_UPVAL, [uv_idx]))
            return
        
        # Global
        const_idx = self.func.add_constant(name)
        high, low = (const_idx >> 8) & 0xFF, const_idx & 0xFF
        self.emit(VMInstruction(self.ops.LOAD_GLOBAL, [high, low]))
    
    def _compile_store_name(self, name: str):
        local_idx = self.resolve_local(name)
        if local_idx is not None:
            self.emit(VMInstruction(self.ops.STORE_VAR, [local_idx]))
            return
        
        uv_idx = self.resolve_upvalue(name)
        if uv_idx is not None:
            self.emit(VMInstruction(self.ops.STORE_UPVAL, [uv_idx]))
            return
        
        const_idx = self.func.add_constant(name)
        high, low = (const_idx >> 8) & 0xFF, const_idx & 0xFF
        self.emit(VMInstruction(self.ops.STORE_GLOBAL, [high, low]))
    
    def _compile_local_assign(self, node: LuaNode):
        names   = node.value['names']
        exprs   = node.children
        
        # Compile les expressions
        for i, expr in enumerate(exprs):
            self.compile_expression(expr)
        
        # Pad avec NIL si nécessaire
        for i in range(len(names) - len(exprs)):
            self.emit(VMInstruction(self.ops.LOAD_NIL))
        
        # Définit les locaux dans l'ordre inverse
        for name in names:
            self.define_local(name)
        
        # Pop les valeurs dans les slots locaux
        for i, name in enumerate(names):
            local_idx = self.resolve_local(name)
            self.emit(VMInstruction(self.ops.STORE_VAR, [local_idx]))
    
    def _compile_assign(self, node: LuaNode):
        targets = node.value
        values  = node.children
        
        # Compile toutes les valeurs
        for expr in values:
            self.compile_expression(expr)
        for _ in range(len(targets) - len(values)):
            self.emit(VMInstruction(self.ops.LOAD_NIL))
        
        # Assigne en ordre inverse
        for target in reversed(targets):
            if target.node_type == NodeType.NAME:
                self._compile_store_name(target.value)
            elif target.node_type == NodeType.FIELD:
                # table.field = val : on a besoin de la table et du champ
                self.compile_expression(target.children[0])
                self.emit_load_const(target.value)
                self.emit(VMInstruction(self.ops.SET_TABLE))
            elif target.node_type == NodeType.INDEX:
                self.compile_expression(target.children[0])
                self.compile_expression(target.children[1])
                self.emit(VMInstruction(self.ops.SET_TABLE))
    
    def _compile_if(self, node: LuaNode):
        """
        Structure AST IF :
        children = [cond1, body1, cond2, body2, ..., else_body]
        """
        children = node.children
        end_jumps = []
        
        i = 0
        while i < len(children) - 1:
            cond = children[i]
            body = children[i + 1]
            i   += 2
            
            if cond is None:  # Else
                break
            
            # Compile condition
            self.compile_expression(cond)
            false_jump = self.emit_jump(self.ops.JMP_FALSE)
            
            # Compile body
            self.push_scope()
            self.compile_block(body)
            self.pop_scope()
            
            # Saut vers la fin du if complet
            end_jmp = self.emit_jump(self.ops.JMP)
            end_jumps.append(end_jmp)
            
            # Patchage du saut false
            self.patch_jump(false_jump)
        
        # Else
        else_body = children[-1]
        if else_body is not None:
            self.push_scope()
            self.compile_block(else_body)
            self.pop_scope()
        
        # Patchage des sauts de fin
        for jmp in end_jumps:
            self.patch_jump(jmp)
    
    def _compile_while(self, node: LuaNode):
        cond, body = node.children
        
        loop_start = self.func.current_pc()
        
        self.compile_expression(cond)
        false_jump = self.emit_jump(self.ops.JMP_FALSE)
        
        self.loop_ends.append([])
        self.push_scope()
        self.compile_block(body)
        self.pop_scope()
        
        # Retour au début
        back_offset = loop_start - self.func.current_pc() - 1
        high = (back_offset >> 8) & 0xFF
        low  = back_offset & 0xFF
        self.emit(VMInstruction(self.ops.JMP, [high, low]))
        
        # Fin
        self.patch_jump(false_jump)
        for break_jmp in self.loop_ends.pop():
            self.patch_jump(break_jmp)
    
    def _compile_repeat(self, node: LuaNode):
        body, cond = node.children
        
        loop_start = self.func.current_pc()
        
        self.loop_ends.append([])
        self.push_scope()
        self.compile_block(body)
        
        self.compile_expression(cond)
        self.pop_scope()
        
        # JMP_FALSE retourne au début (until → si faux, continue)
        back_offset = loop_start - self.func.current_pc() - 1
        high = (back_offset >> 8) & 0xFF
        low  = back_offset & 0xFF
        self.emit(VMInstruction(self.ops.JMP_FALSE, [high, low]))
        
        for break_jmp in self.loop_ends.pop():
            self.patch_jump(break_jmp)
    
    def _compile_fornum(self, node: LuaNode):
        start_expr, limit_expr, step_expr, body = node.children
        var_name = node.value
        
        self.compile_expression(start_expr)
        self.compile_expression(limit_expr)
        self.compile_expression(step_expr)
        
        prep_pc = self.emit(VMInstruction(self.ops.FOR_PREP, [0, 0]))
        
        self.push_scope()
        loop_var = self.define_local(var_name)
        
        loop_start = self.func.current_pc()
        self.loop_ends.append([])
        
        self.compile_block(body)
        self.pop_scope()
        
        step_jmp = self.emit(VMInstruction(self.ops.FOR_STEP, [loop_var, 0, 0]))
        end_pc = self.func.current_pc()
        
        # Backpatch
        back_offset = loop_start - end_pc
        self.func.instructions[step_jmp].operands[1] = (back_offset >> 8) & 0xFF
        self.func.instructions[step_jmp].operands[2] = back_offset & 0xFF
        
        end_offset = end_pc - prep_pc - 1
        self.func.instructions[prep_pc].operands[0] = (end_offset >> 8) & 0xFF
        self.func.instructions[prep_pc].operands[1] = end_offset & 0xFF
        
        for break_jmp in self.loop_ends.pop():
            self.patch_jump(break_jmp)
    
    def _compile_forgen(self, node: LuaNode):
        names  = node.value
        # children = iter_exprs... + body
        iters  = node.children[:-1]
        body   = node.children[-1]
        
        for expr in iters:
            self.compile_expression(expr)
        
        # Pad à 3 (iter_func, state, control)
        for _ in range(3 - len(iters)):
            self.emit(VMInstruction(self.ops.LOAD_NIL))
        
        prep_pc = self.emit(VMInstruction(self.ops.FOR_GEN_PREP, [0, 0]))
        loop_start = self.func.current_pc()
        
        self.push_scope()
        self.loop_ends.append([])
        
        for name in names:
            self.define_local(name)
        
        self.compile_block(body)
        self.pop_scope()
        
        back_offset = loop_start - self.func.current_pc() - 1
        high = (back_offset >> 8) & 0xFF
        low  = back_offset & 0xFF
        self.emit(VMInstruction(self.ops.FOR_GEN_STEP, [high, low]))
        
        end_pc = self.func.current_pc()
        end_offset = end_pc - prep_pc - 1
        self.func.instructions[prep_pc].operands[0] = (end_offset >> 8) & 0xFF
        self.func.instructions[prep_pc].operands[1] = end_offset & 0xFF
        
        for break_jmp in self.loop_ends.pop():
            self.patch_jump(break_jmp)
    
    def _compile_return(self, node: LuaNode):
        n = len(node.children)
        for child in node.children:
            self.compile_expression(child)
        self.emit(VMInstruction(self.ops.RETURN, [n]))
    
    def _compile_break(self):
        jmp = self.emit_jump(self.ops.JMP)
        if self.loop_ends:
            self.loop_ends[-1].append(jmp)
    
    def _compile_call_stmt(self, node: LuaNode):
        inner = node.children[0] if node.node_type == NodeType.CALL_STMT else node
        if inner.node_type == NodeType.CALL:
            self._compile_call(inner, keep_result=False)
        elif inner.node_type == NodeType.METHOD_CALL:
            self._compile_method_call(inner, keep_result=False)
    
    def _compile_call(self, node: LuaNode, keep_result: bool = True):
        # children[0] = fonction, children[1:] = args
        func_node = node.children[0]
        args      = node.children[1:]
        
        self.compile_expression(func_node)
        n_args = len(args)
        for arg in args:
            self.compile_expression(arg)
        
        result_flag = 1 if keep_result else 0
        self.emit(VMInstruction(self.ops.CALL, [n_args, result_flag]))
    
    def _compile_method_call(self, node: LuaNode, keep_result: bool = True):
        # children[0] = objet, children[1:] = args, value = method_name
        obj    = node.children[0]
        args   = node.children[1:]
        method = node.value
        
        self.compile_expression(obj)
        self.emit_load_const(method)
        
        n_args = len(args)
        for arg in args:
            self.compile_expression(arg)
        
        result_flag = 1 if keep_result else 0
        self.emit(VMInstruction(self.ops.CALL_METHOD, [n_args, result_flag]))
    
    def _compile_function_expr(self, node: LuaNode) -> int:
        """Compile une closure, retourne son index dans func.children."""
        params    = node.value['params']
        has_vararg = node.value['has_vararg']
        body      = node.children[0]
        
        child_func             = VMFunction()
        child_func.param_count = len(params)
        child_func.has_vararg  = has_vararg
        
        child_ctx = CompilationContext(child_func, self.ops, self.rng, parent=self)
        
        child_ctx.push_scope()
        for param in params:
            child_ctx.define_local(param)
        
        child_ctx.compile_block(body)
        child_ctx.emit(VMInstruction(self.ops.RETURN_NONE))
        child_ctx.pop_scope()
        
        func_idx = len(self.func.children)
        self.func.children.append(child_func)
        
        self.emit(VMInstruction(self.ops.MAKE_FUNC, [func_idx]))
        return func_idx
    
    def _compile_function_def(self, node: LuaNode):
        fields   = node.value
        func_expr = node.children[0]
        
        self._compile_function_expr(func_expr)
        
        # Stocke dans la bonne variable
        if len(fields) == 1:
            self._compile_store_name(fields[0])
        else:
            # a.b.c = func
            # Charge a
            self._compile_load_name(fields[0])
            for field in fields[1:-1]:
                self.emit_load_const(field)
                self.emit(VMInstruction(self.ops.GET_TABLE))
            # SET_TABLE avec le dernier champ
            self.emit_load_const(fields[-1])
            self.emit(VMInstruction(self.ops.SET_TABLE))
    
    def _compile_local_function(self, node: LuaNode):
        name     = node.value
        func_expr = node.children[0]
        
        # Défini avant pour permettre la récursion
        local_idx = self.define_local(name)
        self._compile_function_expr(func_expr)
        self.emit(VMInstruction(self.ops.STORE_VAR, [local_idx]))
    
    def _compile_binop(self, node: LuaNode):
        lhs, rhs = node.children
        op_str   = node.value
        
        op_map = {
            '+':  self.ops.ADD,   '-':  self.ops.SUB,
            '*':  self.ops.MUL,   '/':  self.ops.DIV,
            '%':  self.ops.MOD,   '^':  self.ops.POW,
            '//': self.ops.IDIV,  '&':  self.ops.BAND,
            '|':  self.ops.BOR,   '~':  self.ops.BXOR,
            '<<': self.ops.SHL,   '>>': self.ops.SHR,
            '..': self.ops.CONCAT,'==': self.ops.EQ,
            '~=': self.ops.NEQ,   '<':  self.ops.LT,
            '<=': self.ops.LEQ,   '>':  self.ops.GT,
            '>=': self.ops.GEQ,   'and':self.ops.AND,
            'or': self.ops.OR,
        }
        
        self.compile_expression(lhs)
        self.compile_expression(rhs)
        
        opcode = op_map.get(op_str)
        if opcode is not None:
            self.emit(VMInstruction(opcode))
    
    def _compile_unop(self, node: LuaNode):
        operand = node.children[0]
        op_str  = node.value
        
        self.compile_expression(operand)
        
        op_map = {
            '-':   self.ops.SUB,    # Unaire → émis différemment à l'exécution
            'not': self.ops.NOT,
            '#':   self.ops.LEN,
            '~':   self.ops.BNOT,
        }
        opcode = op_map.get(op_str)
        if opcode:
            self.emit(VMInstruction(opcode))
    
    def _compile_table(self, node: LuaNode):
        self.emit(VMInstruction(self.ops.NEW_TABLE))
        
        for child in node.children:
            self.emit(VMInstruction(self.ops.DUP))  # Duplique la ref table
            
            if child.node_type == NodeType.ASSIGN:
                # key = val
                key, val = child.children
                self.compile_expression(key)
                self.compile_expression(val)
                self.emit(VMInstruction(self.ops.SET_TABLE))
            else:
                # Valeur séquentielle → sera insérée par le runtime
                self.compile_expression(child)
                self.emit(VMInstruction(self.ops.SET_TABLE))