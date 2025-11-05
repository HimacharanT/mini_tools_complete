import ast
import operator as op

ALLOWED_BINOPS = {
    ast.Add: op.add,
    ast.Sub: op.sub,
    ast.Mult: op.mul,
    ast.Div: lambda a,b: a//b if b!=0 else 0,
    ast.Mod: op.mod,
    ast.Pow: op.pow,
    ast.BitXor: op.xor,
    ast.LShift: op.lshift,
    ast.RShift: op.rshift,
}

ALLOWED_UNARYOPS = {
    ast.UAdd: lambda x: x,
    ast.USub: lambda x: -x,
    ast.Invert: lambda x: ~x,
}

REL_OPS = {
    '==': lambda a, b: a == b,
    '!=': lambda a, b: a != b,
    '<': lambda a, b: a < b,
    '>': lambda a, b: a > b,
    '<=': lambda a, b: a <= b,
    '>=': lambda a, b: a >= b,
}

class InterpreterError(Exception):
    pass

def eval_expr(node, vars_):
    if isinstance(node, ast.Num):
        return node.n
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return int(node.value)
        raise InterpreterError("Unsupported constant type")
    if isinstance(node, ast.BinOp):
        left = eval_expr(node.left, vars_)
        right = eval_expr(node.right, vars_)
        op_type = type(node.op)
        if op_type in ALLOWED_BINOPS:
            try:
                return ALLOWED_BINOPS[op_type](left, right)
            except Exception as e:
                raise InterpreterError(f"Error in binary op: {e}")
        raise InterpreterError(f"Operator {op_type} not allowed")
    if isinstance(node, ast.UnaryOp):
        operand = eval_expr(node.operand, vars_)
        op_type = type(node.op)
        if op_type in ALLOWED_UNARYOPS:
            return ALLOWED_UNARYOPS[op_type](operand)
        raise InterpreterError(f"Unary operator {op_type} not allowed")
    if isinstance(node, ast.Name):
        return vars_.get(node.id, 0)
    if isinstance(node, ast.Expr):
        return eval_expr(node.value, vars_)
    raise InterpreterError(f"Unsupported expression: {ast.dump(node)}")

def eval_arith_expr(expr_text, vars_):
    try:
        node = ast.parse(expr_text, mode='eval')
    except SyntaxError:
        raise InterpreterError("Syntax error in expression")
    return eval_expr(node.body, vars_)

def parse_program(text):
    lines = []
    label_map = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if ':' in line:
            parts = line.split(':', 1)
            label = parts[0].strip()
            rest = parts[1].strip()
            label_map[label] = len(lines)
            if rest:
                lines.append(rest)
        else:
            lines.append(line)
    return lines, label_map

def run_program(text, input_vars=None, max_steps=10000):
    vars_ = dict(input_vars or {})
    output = []
    lines, label_map = parse_program(text)
    pc = 0
    steps = 0
    while 0 <= pc < len(lines):
        if steps >= max_steps:
            raise InterpreterError("Max steps exceeded (possible infinite loop)")
        steps += 1
        raw = lines[pc]
        tokens = raw.split()
        instr = tokens[0].upper()

        if instr == 'LET' or ('=' in raw and raw.split('=')[0].strip().isidentifier()):
            if instr == 'LET':
                rest = raw[len('LET'):].strip()
            else:
                rest = raw
            if '=' not in rest:
                raise InterpreterError(f"Bad LET syntax: {raw}")
            left, right = rest.split('=', 1)
            varname = left.strip()
            if not varname.isidentifier():
                raise InterpreterError(f"Invalid variable name: {varname}")
            val = eval_arith_expr(right.strip(), vars_)
            vars_[varname] = int(val)
            pc += 1
            continue

        if instr == 'PRINT':
            expr = raw[len('PRINT'):].strip()
            if expr.startswith('"') and expr.endswith('"'):
                output.append(expr[1:-1])
            else:
                val = eval_arith_expr(expr, vars_)
                output.append(str(val))
            pc += 1
            continue

        if instr == 'GOTO':
            label = tokens[1]
            if label not in label_map:
                raise InterpreterError(f"Unknown label: {label}")
            pc = label_map[label]
            continue

        if instr == 'IF':
            try:
                goto_idx = tokens.index('GOTO')
            except ValueError:
                raise InterpreterError("IF must end with GOTO <label>")
            cond_tokens = tokens[1:goto_idx]
            if len(cond_tokens) < 3:
                raise InterpreterError("Bad IF condition")
            joined = ' '.join(cond_tokens)
            for rel in ('<=', '>=', '==', '!=', '<', '>'):
                if rel in joined:
                    left_s, right_s = joined.split(rel, 1)
                    left_v = eval_arith_expr(left_s.strip(), vars_)
                    right_v = eval_arith_expr(right_s.strip(), vars_)
                    cond = REL_OPS[rel](left_v, right_v)
                    break
            else:
                raise InterpreterError("No relational operator found in IF")
            label = tokens[goto_idx + 1]
            if cond:
                if label not in label_map:
                    raise InterpreterError(f"Unknown label: {label}")
                pc = label_map[label]
            else:
                pc += 1
            continue

        if instr in ('END', 'HALT', 'STOP'):
            break

        pc += 1

    return output, vars_
