/**
 * Token - An immutable value object representing a single lexical unit.
 *
 * Fields:
 *   type  – what kind of token this is
 *   value – the raw lexeme string (e.g. "42", "hello", "x")
 */
public final class Token {

    private final TokenType type;
    private final String    value;

    public Token(TokenType type, String value) {
        this.type  = type;
        this.value = value;
    }

    public TokenType getType()  { return type;  }
    public String    getValue() { return value; }

    @Override
    public String toString() {
        return "Token(" + type + ", " + value + ")";
    }
}
