/**
 * Instruction - Interface for all executable statement nodes.
 *
 * Unlike expressions, instructions do not return a value; they
 * produce side effects (variable assignment, output, branching, loops).
 */
public interface Instruction {
    /**
     * Execute this instruction.
     *?/this is nothing but using the interface 
     
     * @param env the current runtime environment
     */
    void execute(Environment env);
}


// ─── Concrete instruction nodes ───────────────────────────────────────────────

/**
 * AssignInstruction - Evaluates an expression and binds the result to a variable.
 *
 * CALC syntax: $variable := expression
 */
class AssignInstruction implements Instruction {

    private final String     name;   // without '$'
    private final Expression value;

    public AssignInstruction(String name, Expression value) {
        this.name  = name;
        this.value = value;
    }

    @Override
    public void execute(Environment env) {
        env.set(name, value.evaluate(env));
    }

    @Override
    public String toString() { return "Assign($" + name + " := " + value + ")"; }
}


/**
 * PrintInstruction - Evaluates an expression and prints the result to stdout.
 *
 * CALC syntax: >> expression
 */
class PrintInstruction implements Instruction {

    private final Expression expression;

    public PrintInstruction(Expression expression) {
        this.expression = expression;
    }

    @Override
    public void execute(Environment env) {
        Object result = expression.evaluate(env);

        if (result instanceof Double) {
            double d = (Double) result;
            // Print whole numbers without trailing ".0"
            if (d == Math.floor(d) && !Double.isInfinite(d)) {
                System.out.println((long) d);
            } else {
                System.out.println(d);
            }
        } else {
            System.out.println(result);
        }
    }

    @Override
    public String toString() { return "Print(" + expression + ")"; }
}


/**
 * IfInstruction - Conditionally executes a body instruction.
 *
 * CALC syntax: ? condition => instruction
 *
 * The condition is truthy when it evaluates to a non-zero Double,
 * or to a non-empty String.
 */
class IfInstruction implements Instruction {

    private final Expression condition;
    private final Instruction body;

    public IfInstruction(Expression condition, Instruction body) {
        this.condition = condition;
        this.body      = body;
    }

    @Override
    public void execute(Environment env) {
        Object cond = condition.evaluate(env);
        if (isTruthy(cond)) {
            body.execute(env);
        }
    }

    private boolean isTruthy(Object val) {
        if (val instanceof Double) return ((Double) val) != 0.0;
        if (val instanceof String) return !((String) val).isEmpty();
        return false;
    }

    @Override
    public String toString() { return "If(" + condition + " => " + body + ")"; }
}


/**
 * RepeatInstruction - Executes a body instruction a fixed number of times.
 *
 * CALC syntax: @ count => instruction
 *
 * The count expression must evaluate to a non-negative Double.
 */
class RepeatInstruction implements Instruction {

    private final Expression  count;
    private final Instruction body;

    public RepeatInstruction(Expression count, Instruction body) {
        this.count = count;
        this.body  = body;
    }

    @Override
    public void execute(Environment env) {
        Object countVal = count.evaluate(env);

        if (!(countVal instanceof Double)) {
            throw new RuntimeException(
                "Loop count must be a number, got: " + countVal);
        }

        int times = (int) Math.floor((Double) countVal);
        if (times < 0) {
            throw new RuntimeException("Loop count cannot be negative: " + times);
        }

        for (int i = 0; i < times; i++) {
            body.execute(env);
        }
    }

    @Override
    public String toString() { return "Repeat(" + count + " => " + body + ")"; }
}
