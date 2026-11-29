/**
 * EFF expression evaluator — TypeScript port of the semantics documented in
 * docs/studio-tauri-rewrite-plan.md appendix B (authority:
 * reference/upstream/EFF/src/eiem_expression.h).
 *
 * - Variables start with `$`; first char after `$` must be a letter or `_`,
 *   the rest may be alphanumeric/underscore. Every variable must be declared
 *   in the provided defaults — unknown variables are an error.
 * - Literals: floats, `true`, `false`.
 * - Unary `! - +`; binary `|| && == != <= >= < > + - * / %`.
 * - Precedence: `||` < `&&` < equality < comparison < additive <
 *   multiplicative < unary.
 * - `&&`/`||` short-circuit; division/modulo by zero and non-finite results
 *   are errors. Truthiness is numeric (non-zero).
 */

export class ExpressionError extends Error {}

type Token =
    | { kind: 'num'; value: number }
    | { kind: 'var'; name: string }
    | { kind: 'op'; op: string }
    | { kind: 'lparen' }
    | { kind: 'rparen' };

const OPERATORS = ['||', '&&', '==', '!=', '<=', '>=', '<', '>', '+', '-', '*', '/', '%', '!'];

function tokenize(input: string): Token[] {
    const tokens: Token[] = [];
    let i = 0;
    const text = input.trim();
    while (i < text.length) {
        const ch = text[i];
        if (ch === ' ' || ch === '\t' || ch === '\n' || ch === '\r') {
            i++;
            continue;
        }
        if (ch === '(') {
            tokens.push({ kind: 'lparen' });
            i++;
            continue;
        }
        if (ch === ')') {
            tokens.push({ kind: 'rparen' });
            i++;
            continue;
        }
        if (ch === '$') {
            let j = i + 1;
            if (j >= text.length || !/[A-Za-z_]/.test(text[j])) {
                throw new ExpressionError(`invalid variable name at ${i}`);
            }
            let name = '';
            while (j < text.length && /[A-Za-z0-9_]/.test(text[j])) {
                name += text[j];
                j++;
            }
            tokens.push({ kind: 'var', name });
            i = j;
            continue;
        }
        if (/[0-9.]/.test(ch)) {
            let j = i;
            while (j < text.length && /[0-9.eE+-]/.test(text[j])) {
                // exponent signs belong to the number only right after e/E
                if ((text[j] === '+' || text[j] === '-') && !/[eE]/.test(text[j - 1] ?? '')) break;
                j++;
            }
            const raw = text.slice(i, j);
            const value = Number.parseFloat(raw);
            if (!Number.isFinite(value)) {
                throw new ExpressionError(`invalid number literal: ${raw}`);
            }
            tokens.push({ kind: 'num', value });
            i = j;
            continue;
        }
        if (/[a-z]/.test(ch)) {
            // true / false literals
            const word = text.slice(i).match(/^[a-z]+/)?.[0] ?? '';
            if (word === 'true') tokens.push({ kind: 'num', value: 1 });
            else if (word === 'false') tokens.push({ kind: 'num', value: 0 });
            else throw new ExpressionError(`unknown literal: ${word}`);
            i += word.length;
            continue;
        }
        const op = OPERATORS.find((candidate) => text.startsWith(candidate, i));
        if (op) {
            tokens.push({ kind: 'op', op });
            i += op.length;
            continue;
        }
        throw new ExpressionError(`unexpected character '${ch}' at ${i}`);
    }
    return tokens;
}

/**
 * Evaluate an EFF expression against declared variables.
 * Returns a number; truthiness is the caller's decision (non-zero = true).
 */
export function evaluateExpression(input: string, variables: Record<string, number>): number {
    const tokens = tokenize(input);
    let pos = 0;

    const peek = (): Token | undefined => tokens[pos];
    const takeOp = (ops: string[]): string | null => {
        const token = peek();
        if (token?.kind === 'op' && ops.includes(token.op)) {
            pos++;
            return token.op;
        }
        return null;
    };

    const variableValue = (name: string): number => {
        if (!(name in variables)) {
            throw new ExpressionError(`undeclared variable $${name}`);
        }
        const value = variables[name];
        if (!Number.isFinite(value)) {
            throw new ExpressionError(`non-finite variable $${name}`);
        }
        return value;
    };

    const assertFinite = (value: number): number => {
        if (!Number.isFinite(value)) {
            throw new ExpressionError('non-finite expression result');
        }
        return value;
    };

    function parsePrimary(): number {
        const token = peek();
        if (!token) throw new ExpressionError('unexpected end of expression');
        if (token.kind === 'num') {
            pos++;
            return token.value;
        }
        if (token.kind === 'var') {
            pos++;
            return variableValue(token.name);
        }
        if (token.kind === 'lparen') {
            pos++;
            const value = parseOr();
            if (peek()?.kind !== 'rparen') throw new ExpressionError('missing closing parenthesis');
            pos++;
            return value;
        }
        throw new ExpressionError('unexpected token in primary position');
    }

    function parseUnary(): number {
        const op = takeOp(['!', '-', '+']);
        if (op === '!') return parseUnary() === 0 ? 1 : 0;
        if (op === '-') return assertFinite(-parseUnary());
        if (op === '+') return parseUnary();
        return parsePrimary();
    }

    function parseMultiplicative(): number {
        let left = parseUnary();
        for (;;) {
            const op = takeOp(['*', '/', '%']);
            if (!op) return left;
            const right = parseUnary();
            if ((op === '/' || op === '%') && right === 0) {
                throw new ExpressionError('division by zero');
            }
            left = assertFinite(op === '*' ? left * right : op === '/' ? left / right : left % right);
        }
    }

    function parseAdditive(): number {
        let left = parseMultiplicative();
        for (;;) {
            const op = takeOp(['+', '-']);
            if (!op) return left;
            const right = parseMultiplicative();
            left = assertFinite(op === '+' ? left + right : left - right);
        }
    }

    function parseComparison(): number {
        let left = parseAdditive();
        for (;;) {
            const op = takeOp(['<=', '>=', '<', '>']);
            if (!op) return left;
            const right = parseAdditive();
            left = (op === '<' ? left < right : op === '>' ? left > right : op === '<=' ? left <= right : left >= right) ? 1 : 0;
        }
    }

    function parseEquality(): number {
        let left = parseComparison();
        for (;;) {
            const op = takeOp(['==', '!=']);
            if (!op) return left;
            const right = parseComparison();
            left = (op === '==' ? left === right : left !== right) ? 1 : 0;
        }
    }

    function parseAnd(): number {
        let left = parseEquality();
        for (;;) {
            if (!takeOp(['&&'])) return left;
            if (left === 0) {
                // short-circuit: still parse for syntax validity, discard value
                parseEquality();
                left = 0;
            } else {
                left = parseEquality() !== 0 ? 1 : 0;
            }
        }
    }

    function parseOr(): number {
        let left = parseAnd();
        for (;;) {
            if (!takeOp(['||'])) return left;
            if (left !== 0) {
                parseAnd();
                left = 1;
            } else {
                left = parseAnd() !== 0 ? 1 : 0;
            }
        }
    }

    const result = parseOr();
    if (pos !== tokens.length) {
        throw new ExpressionError('unexpected trailing tokens');
    }
    return result;
}

/** Convenience truthiness wrapper for Part.visible expressions. */
export function evaluateVisibility(expression: string, variables: Record<string, number>): boolean {
    const trimmed = expression.trim();
    if (!trimmed) return true;
    return evaluateExpression(trimmed, variables) !== 0;
}
