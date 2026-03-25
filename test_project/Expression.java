/**
 * Expression - Interface for all AST expression nodes.
 *
 * Every node knows how to evaluate itself within a given environment
 * and returns a value (Double or String).
 */
public interface Expression {
    /**
     * Evaluate this expression.
     *
     * @param env the current runtime environment
     * @return a Double or String result
     */
    Object evaluate(Environment env);
}


// ─── Concrete expression nodes ────────────────────────────────────────────────

/**
 * NumberNode - A literal numeric constant (e.g. 42, 3.14).
 */
class NumberNode implements Expression {

    private final double value;

    public NumberNode(double value) {
        this.value = value;
    }

    @Override
    public Object evaluate(Environment env) {
        return value;
    }

    @Override
    public String toString() { return "NumberNode(" + value + ")"; }
}


/**
 * StringNode - A literal string constant (e.g. "hello").
 */
class StringNode implements Expression {

    private final String value;

    public StringNode(String value) {
        this.value = value;
    }

    @Override
    public Object evaluate(Environment env) {
        return value;
    }

    @Override
    public String toString() { return "StringNode(\"" + value + "\")"; }
}


/**
 * VariableNode - A reference to a named variable (e.g. $x).
 */
class VariableNode implements Expression {

    private final String name;  // stored without leading '$'

    public VariableNode(String name) {
        this.name = name;
    }

    @Override
    public Object evaluate(Environment env) {
        return env.get(name);
    }

    @Override
    public String toString() { return "VariableNode($" + name + ")"; }
}


/**
 * BinaryOpNode - A binary arithmetic or comparison operation.
 *
 * Supported operators: +  -  *  /  >  <  >=  <=  ==  !=
 */
class BinaryOpNode implements Expression {

    private final Expression left;
    private final String     op;
    private final Expression right;

    public BinaryOpNode(Expression left, String op, Expression right) {
        this.left  = left;
        this.op    = op;
        this.right = right;
    }

    @Override
    public Object evaluate(Environment env) {
        Object lVal = left.evaluate(env);
        Object rVal = right.evaluate(env);

        // ── String concatenation with + ────────────────────────────────────
        if (op.equals("+") && (lVal instanceof String || rVal instanceof String)) {
            return format(lVal) + format(rVal);
        }

        // ── Numeric operations ─────────────────────────────────────────────
        double l = toDouble(lVal);
        double r = toDouble(rVal);

        switch (op) {
            case "+":  return l + r;
            case "-":  return l - r;
            case "*":  return l * r;
            case "/":
                if (r == 0) throw new RuntimeException("Division by zero.");
                return l / r;
            // Comparison – return 1.0 for true, 0.0 for false
            case ">":  return l > r  ? 1.0 : 0.0;
            case "<":  return l < r  ? 1.0 : 0.0;
            case ">=": return l >= r ? 1.0 : 0.0;
            case "<=": return l <= r ? 1.0 : 0.0;
            case "==": return l == r ? 1.0 : 0.0;
            case "!=": return l != r ? 1.0 : 0.0;
            default:
                throw new RuntimeException("Unknown operator: " + op);
        }
    }

    // ── Helpers ──────────────────────────────────────────────────────────────

    private double toDouble(Object val) {
        if (val instanceof Double) return (Double) val;
        throw new RuntimeException(
            "Expected a number but got: " + val + " (type: " +
            val.getClass().getSimpleName() + ")");
    }

    private String format(Object val) {
        if (val instanceof Double) {
            double d = (Double) val;
            // Print whole numbers without a decimal point
            return d == Math.floor(d) ? String.valueOf((long) d) : String.valueOf(d);
        }
        return String.valueOf(val);
    }

    @Override
    public String toString() {
        return "BinaryOpNode(" + left + " " + op + " " + right + ")";
    }
}
