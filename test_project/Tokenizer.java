import java.util.ArrayList;
import java.util.List;

/**
 * Tokenizer (Lexer) - Converts a raw CALC source string into a List of Tokens.
 *
 * Recognised tokens
 * ─────────────────
 * Literals : integer / decimal numbers, double-quoted strings
 * Variables : $identifier → stored as IDENTIFIER (name without '$')
 * Operators : + - * / > < >= <= == !=
 * Keywords : := >> ? @ =>
 * Sentinel : EOF
 */
public class Tokenizer {

    private final String source;
    private int pos = 0; // current read cursor
    private final int len;

    public Tokenizer(String source) {
        this.source = source;
        this.len = source.length();
    }

    // ── Public API ────────────────────────────────────────────────────────────

    /**
     * Tokenise the entire source string.
     *
     * @return ordered list of tokens; always ends with an EOF token
     */
    public List<Token> tokenize() {
        List<Token> tokens = new ArrayList<>();

        while (pos < len) {
            skipWhitespaceAndNewlines();
            if (pos >= len)
                break;

            char c = source.charAt(pos);

            // ── Skip single-line comments (# …) ─────────────────────────
            if (c == '#') {
                skipToEndOfLine();
                continue;
            }

            // ── String literal ────────────────────────────────────────────
            if (c == '"') {
                tokens.add(readString());
                continue;
            }

            // ── Variable ($identifier) ────────────────────────────────────
            if (c == '$') {
                tokens.add(readVariable());
                continue;
            }

            // ── Numeric literal ───────────────────────────────────────────
            if (Character.isDigit(c) || (c == '.' && pos + 1 < len && Character.isDigit(source.charAt(pos + 1)))) {
                tokens.add(readNumber());
                continue;
            }

            // ── Multi-char and single-char symbols ────────────────────────
            if (c == ':' && peek(1) == '=') {
                tokens.add(new Token(TokenType.ASSIGN, ":="));
                pos += 2;
                continue;
            }
            if (c == '>' && peek(1) == '>') {
                tokens.add(new Token(TokenType.PRINT, ">>"));
                pos += 2;
                continue;
            }
            if (c == '=' && peek(1) == '>') {
                tokens.add(new Token(TokenType.ARROW, "=>"));
                pos += 2;
                continue;
            }
            if (c == '>' && peek(1) == '=') {
                tokens.add(new Token(TokenType.GREATER_EQ, ">="));
                pos += 2;
                continue;
            }
            if (c == '<' && peek(1) == '=') {
                tokens.add(new Token(TokenType.LESS_EQ, "<="));
                pos += 2;
                continue;
            }
            if (c == '=' && peek(1) == '=') {
                tokens.add(new Token(TokenType.EQUAL_EQUAL, "=="));
                pos += 2;
                continue;
            }
            if (c == '!' && peek(1) == '=') {
                tokens.add(new Token(TokenType.NOT_EQUAL, "!="));
                pos += 2;
                continue;
            }

            // ── Single-char tokens ────────────────────────────────────────
            switch (c) {
                case '+':
                    tokens.add(new Token(TokenType.PLUS, "+"));
                    pos++;
                    break;
                case '-':
                    tokens.add(new Token(TokenType.MINUS, "-"));
                    pos++;
                    break;
                case '*':
                    tokens.add(new Token(TokenType.STAR, "*"));
                    pos++;
                    break;
                case '/':
                    tokens.add(new Token(TokenType.SLASH, "/"));
                    pos++;
                    break;
                case '>':
                    tokens.add(new Token(TokenType.GREATER, ">"));
                    pos++;
                    break;
                case '<':
                    tokens.add(new Token(TokenType.LESS, "<"));
                    pos++;
                    break;
                case '?':
                    tokens.add(new Token(TokenType.IF, "?"));
                    pos++;
                    break;
                case '@':
                    tokens.add(new Token(TokenType.LOOP, "@"));
                    pos++;
                    break;
                default:
                    throw new RuntimeException(
                            "Unexpected character '" + c + "' at position " + pos);
            }
        }

        tokens.add(new Token(TokenType.EOF, ""));
        return tokens;
    }

    // ── Private helpers ───────────────────────────────────────────────────────

    /** Return the character 'offset' positions ahead, or '\0' if out of range. */
    private char peek(int offset) {
        int idx = pos + offset;
        return idx < len ? source.charAt(idx) : '\0';
    }

    /** Advance past spaces and tabs (and newlines – each line is a statement). */
    private void skipWhitespaceAndNewlines() {
        while (pos < len && (source.charAt(pos) == ' '
                || source.charAt(pos) == '\t'
                || source.charAt(pos) == '\r'
                || source.charAt(pos) == '\n')) {
            pos++;
        }
    }

    /** Advance to the end of the current line (for comment skipping). */
    private void skipToEndOfLine() {
        while (pos < len && source.charAt(pos) != '\n') {
            pos++;
        }
    }

    /** Lex a double-quoted string literal. Supports basic escape sequences. */
    private Token readString() {
        pos++; // consume opening '"'
        StringBuilder sb = new StringBuilder();
        while (pos < len && source.charAt(pos) != '"') {
            char c = source.charAt(pos);
            if (c == '\\' && pos + 1 < len) {
                pos++;
                switch (source.charAt(pos)) {
                    case 'n':
                        sb.append('\n');
                        break;
                    case 't':
                        sb.append('\t');
                        break;
                    case '"':
                        sb.append('"');
                        break;
                    case '\\':
                        sb.append('\\');
                        break;
                    default:
                        sb.append('\\');
                        sb.append(source.charAt(pos));
                        break;
                }
            } else {
                sb.append(c);
            }
            pos++;
        }
        if (pos >= len)
            throw new RuntimeException("Unterminated string literal.");
        pos++; // consume closing '"'
        return new Token(TokenType.STRING, sb.toString());
    }

    /** Lex a variable reference starting with '$'. */
    private Token readVariable() {
        pos++; // consume '$'
        StringBuilder sb = new StringBuilder();
        while (pos < len && (Character.isLetterOrDigit(source.charAt(pos))
                || source.charAt(pos) == '_')) {
            sb.append(source.charAt(pos));
            pos++;
        }
        if (sb.length() == 0) {
            throw new RuntimeException("Empty variable name after '$'.");
        }
        return new Token(TokenType.IDENTIFIER, sb.toString());
    }

    /** Lex an integer or floating-point numeric literal. */
    private Token readNumber() {
        StringBuilder sb = new StringBuilder();
        boolean seenDot = false;
        while (pos < len && (Character.isDigit(source.charAt(pos))
                || (source.charAt(pos) == '.' && !seenDot))) {
            if (source.charAt(pos) == '.')
                seenDot = true;
            sb.append(source.charAt(pos));
            pos++;
        }
        return new Token(TokenType.NUMBER, sb.toString());
    }
}
