/**
 * TokenType - Enumeration of all token categories in the CALC language.
 */
public enum TokenType {
    // Literals
    NUMBER,       // e.g. 42, 3.14
    STRING,       // e.g. "hello"

    // Identifier
    IDENTIFIER,   // e.g. $x, $result (stored without $)

    // Arithmetic operators
    PLUS,         // +
    MINUS,        // -
    STAR,         // *
    SLASH,        // /

    // Comparison operators
    GREATER,      // >
    LESS,         // <
    GREATER_EQ,   // >=
    LESS_EQ,      // <=
    EQUAL_EQUAL,  // ==
    NOT_EQUAL,    // !=

    // CALC keywords / symbols
    ASSIGN,       // :=
    PRINT,        // >>
    IF,           // ?
    LOOP,         // @
    ARROW,        // =>

    // End-of-file sentinel
    EOF
}
