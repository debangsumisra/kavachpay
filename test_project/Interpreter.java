import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.List;

/**
 * Interpreter - Main entry point for the CALC language pipeline.
 *
 * Pipeline:
 * Source String
 * └─► Tokenizer → List&lt;Token&gt;
 * └─► Parser → List&lt;Instruction&gt;
 * └─► Instruction.execute(Environment)
 *
 * Usage:
 * java Interpreter – runs the built-in test program
 * java Interpreter path/to/file.calc – runs an external CALC file
 */
public class Interpreter {

    // ── Public API ────────────────────────────────────────────────────────────

    /**
     * Execute a CALC source string.
     *
     * @param source raw CALC program text
     */
    public void run(String source) {
        try {
            // Stage 1 – Tokenize
            Tokenizer tokenizer = new Tokenizer(source);
            List<Token> tokens = tokenizer.tokenize();

            // Stage 2 – Parse
            Parser parser = new Parser(tokens);
            List<Instruction> instructions = parser.parse();

            // Stage 3 – Execute
            Environment env = new Environment();
            for (Instruction instruction : instructions) {
                instruction.execute(env);
            }

        } catch (RuntimeException e) {
            System.err.println("[CALC Error] " + e.getMessage());
        }
    }

    // ── Entry point ───────────────────────────────────────────────────────────

    /**
     * Main method – runs a .calc file passed as an argument, or the
     * built-in verification test if no argument is supplied.
     */
    public static void main(String[] args) {
        Interpreter interpreter = new Interpreter();

        if (args.length > 0) {
            // ── File mode ──────────────────────────────────────────────────
            String filePath = args[0];
            try {
                String source = new String(Files.readAllBytes(Paths.get(filePath)));
                System.out.println("=== Running: " + filePath + " ===");
                interpreter.run(source);
            } catch (IOException e) {
                System.err.println("Cannot read file: " + filePath);
                System.err.println(e.getMessage());
            }
        } else {
            // ── Built-in verification test ─────────────────────────────────
            System.out.println("=== CALC Interpreter — Verification Test ===");
            System.out.println();

            String testProgram =
                    // Basic arithmetic and operator precedence
                    "$x := 10\n" +
                            "$y := 3\n" +
                            "$result := $x + $y * 2\n" + // should be 10 + (3*2) = 16
                            ">> $result\n" +
                            // String variable
                            "$name := \"Sitare\"\n" +
                            ">> $name\n" +
                            // Conditional (16 > 15 is truthy)
                            "? $result > 15 =>\n" +
                            ">> \"Pass\"\n" +
                            // Loop (prints "Looping" 3 times)
                            "@ 3 =>\n" +
                            ">> \"Looping\"\n";

            System.out.println("--- Source ---");
            System.out.println(testProgram);
            System.out.println("--- Output ---");
            interpreter.run(testProgram);
        }
    }
}
