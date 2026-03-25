import java.util.HashMap;
import java.util.Map;

/**
 * Environment - Manages variable state for a CALC program execution.
 *
 * Variables are stored as Java Objects so that both numeric (Double)
 * and string (String) values can coexist in the same runtime environment.
 */
public class Environment {

    private final Map<String, Object> variables = new HashMap<>();

    /**
     * Bind a variable name to a value.
     *
     * @param name  variable name (without the leading '$')
     * @param value a Double or String
     */
    public void set(String name, Object value) {
        variables.put(name, value);
    }

    /**
     * Look up a variable by name.
     *
     * @param name variable name (without the leading '$')
     * @return the stored value
     * @throws RuntimeException if the variable is undefined
     */
    public Object get(String name) {
        if (!variables.containsKey(name)) {
            throw new RuntimeException("Undefined variable: $" + name);
        }
        return variables.get(name);
    }

    /** Returns true if the variable is defined. */
    public boolean has(String name) {
        return variables.containsKey(name);
    }
}
