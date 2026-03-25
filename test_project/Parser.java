import java.util.ArrayList;
import java.util.List;

/**
 * Parser - Converts a flat List&lt;Token&gt; into a List&lt;Instruction&gt;.
 *
 * Grammar (one instruction per line)
 * ───────────────────────────────────
 *   instruction  ::= assignment | print | conditional | loop
 *   assignment   ::= IDENTIFIER ASSIGN expression
 *   print        ::= PRINT expression
 *   conditional  ::= IF expression ARROW instruction
 *   loop         ::= LOOP expression ARROW instruction
 *
 *   expression   ::= term   ( ('+' | '-') term   )*
 *   term         ::= primary( ('*' | '/') primary)*
 *   primary      ::= NUMBER | STRING | IDENTIFIER | '(' expression ')'
 *
 * Operator precedence is enforced by the three-level descent:
 *   parseExpression → parseTerm → parsePrimary
 */
public class Parser {

    private final List<Token> tokens;
    private int               pos = 0;

    public Parser(List<Token> tokens) {
        this.tokens = tokens;
    }

    // ── Public API ────────────────────────────────────────────────────────────

    /**
     * Parse all instructions until EOF.
     *
     * @return an ordered list of parsed instructions
     */
    public List<Instruction> parse() {
        List<Instruction> instructions = new ArrayList<>();

        while (!isAtEnd()) {
            instructions.add(parseInstruction());
        }

        return instructions;
    }

    // ── Instruction-level parsers ─────────────────────────────────────────────

    /**
     * Dispatch to the appropriate instruction parser based on the current token.
     */
    private Instruction parseInstruction() {
        Token current = peek();

        if (current.getType() == TokenType.IDENTIFIER) {
            return parseAssignment();
        } else if (current.getType() == TokenType.PRINT) {
            return parsePrint();
        } else if (current.getType() == TokenType.IF) {
            return parseIf();
        } else if (current.getType() == TokenType.LOOP) {
            return parseLoop();
        } else {
            throw new RuntimeException(
                "Unexpected token at start of instruction: " + current);
        }
    }

    /**
     * assignment ::= IDENTIFIER ASSIGN expression
     *
     * The IDENTIFIER token has already had '$' stripped by the Tokenizer.
     */
    private Instruction parseAssignment() {
        Token varToken = consume(TokenType.IDENTIFIER, "Expected variable name (e.g. $x).");
        consume(TokenType.ASSIGN, "Expected ':=' after variable name.");
        Expression value = parseExpression();
        return new AssignInstruction(varToken.getValue(), value);
    }

    /**
     * print ::= PRINT expression
     */
    private Instruction parsePrint() {
        consume(TokenType.PRINT, "Expected '>>'.");
        Expression expr = parseExpression();
        return new PrintInstruction(expr);
    }

    /**
     * conditional ::= IF expression ARROW instruction
     */
    private Instruction parseIf() {
        consume(TokenType.IF, "Expected '?'.");
        Expression condition = parseExpression();
        consume(TokenType.ARROW, "Expected '=>' after condition.");
        Instruction body = parseInstruction();
        return new IfInstruction(condition, body);
    }

    /**
     * loop ::= LOOP expression ARROW instruction
     */
    private Instruction parseLoop() {
        consume(TokenType.LOOP, "Expected '@'.");
        Expression count = parseExpression();
        consume(TokenType.ARROW, "Expected '=>' after loop count.");
        Instruction body = parseInstruction();
        return new RepeatInstruction(count, body);
    }

    // ── Expression-level parsers (recursive descent) ─────────────────────────

    /**
     * expression ::= term ( ('+' | '-') term )*
     *
     * Handles addition and subtraction (lowest precedence).
     */
    private Expression parseExpression() {
        Expression left = parseTerm();

        while (check(TokenType.PLUS) || check(TokenType.MINUS)
            || check(TokenType.GREATER) || check(TokenType.LESS)
            || check(TokenType.GREATER_EQ) || check(TokenType.LESS_EQ)
            || check(TokenType.EQUAL_EQUAL) || check(TokenType.NOT_EQUAL)) {

            Token op = advance();
            Expression right = parseTerm();
            left = new BinaryOpNode(left, op.getValue(), right);
        }

        return left;
    }

    /**
     * term ::= primary ( ('*' | '/') primary )*
     *
     * Handles multiplication and division (higher precedence than +/-).
     */
    private Expression parseTerm() {
        Expression left = parsePrimary();

        while (check(TokenType.STAR) || check(TokenType.SLASH)) {
            Token op = advance();
            Expression right = parsePrimary();
            left = new BinaryOpNode(left, op.getValue(), right);
        }

        return left;
    }

    /**
     * primary ::= NUMBER | STRING | IDENTIFIER
     *
     * Handles atomic values: literals and variable references.
     */
    private Expression parsePrimary() {
        Token tok = peek();

        if (tok.getType() == TokenType.NUMBER) {
            advance();
            return new NumberNode(Double.parseDouble(tok.getValue()));
        }

        if (tok.getType() == TokenType.STRING) {
            advance();
            return new StringNode(tok.getValue());
        }

        if (tok.getType() == TokenType.IDENTIFIER) {
            advance();
            return new VariableNode(tok.getValue());
        }

        throw new RuntimeException(
            "Expected a primary expression (number, string, or variable) but got: " + tok);
    }

    // ── Token navigation helpers ──────────────────────────────────────────────

    /** Return the current token without consuming it. */
    private Token peek() {
        return tokens.get(pos);
    }

    /** Consume and return the current token. */
    private Token advance() {
        Token t = tokens.get(pos);
        if (t.getType() != TokenType.EOF) pos++;
        return t;
    }

    /** Return true if the current token is of the given type. */
    private boolean check(TokenType type) {
        return peek().getType() == type;
    }

    /** Consume the current token if it matches; otherwise throw with a message. */
    private Token consume(TokenType type, String message) {
        if (!check(type)) {
            throw new RuntimeException(message + " Got: " + peek());
        }
        return advance();
    }

    /** Return true if the current token is EOF. */
    private boolean isAtEnd() {
        return peek().getType() == TokenType.EOF;
    }
}
