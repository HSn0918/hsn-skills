import com.sun.source.tree.*;
import com.sun.source.util.*;
import javax.tools.*;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.*;

final class JavaFacts {
    private final int index;
    private final CompilationUnitTree unit;
    private final DocTrees trees;
    private final String source;
    private final Map<String, String> imports = new HashMap<>();
    private final Set<String> disabled;
    private final Set<String> options;
    private final Set<Tree> declarations = Collections.newSetFromMap(new IdentityHashMap<>());
    private final NavigableMap<Long, String> anchors = new TreeMap<>();
    final String pkg;
    final String layer;
    final String context;

    private JavaFacts(int index, CompilationUnitTree unit, DocTrees trees,
                      LayerRules rules, Set<String> disabled) throws IOException {
        this.index = index;
        this.unit = unit;
        this.trees = trees;
        this.source = unit.getSourceFile().getCharContent(true).toString();
        this.disabled = disabled;
        options = rules.options;
        pkg = unit.getPackageName() == null ? "" : unit.getPackageName().toString();
        var owner = rules.owner(pkg);
        layer = owner.layer;
        context = owner.context;
        indexMembers();
        for (ImportTree imp : unit.getImports()) {
            if (imp.getQualifiedIdentifier() instanceof MemberSelectTree ref && !ref.getIdentifier().contentEquals("*")) {
                imports.put(ref.getIdentifier().toString(), ref.toString());
            }
        }
    }

    private void indexMembers() {
        anchors.put(0L, pkg);
        var positions = trees.getSourcePositions();
        new TreeScanner<Void, String>() {
            @Override
            public Void visitClass(ClassTree tree, String prefix) {
                declarations.add(tree);
                String owner = prefix.isEmpty() ? tree.getSimpleName().toString() : prefix + "." + tree.getSimpleName();
                anchors.put(positions.getStartPosition(unit, tree), owner);
                for (var member : tree.getMembers()) {
                    declarations.add(member);
                    String name = owner;
                    if (member instanceof MethodTree method) {
                        name += "#" + method.getName() + "(" + String.join(",",
                                method.getParameters().stream().map(p -> parameterType(p.getType())).toList()) + ")";
                    } else if (member instanceof VariableTree field) {
                        name += "#" + field.getName();
                    }
                    anchors.put(positions.getStartPosition(unit, member), name);
                    scan(member, name);
                    anchors.put(positions.getEndPosition(unit, member), owner);
                }
                return null;
            }
        }.scan(unit.getTypeDecls(), pkg);
    }

    boolean written(Tree node) {
        return declarations.contains(node);
    }

    boolean option(String name) {
        return options.contains(name);
    }

    void edge(Tree site, String caller, String callee) {
        if (!enabled("call-graph")) return;
        long pos = trees.getSourcePositions().getStartPosition(unit, site);
        if (pos >= 0) System.out.println(index + "\tEDGE\t" + unit.getLineMap().getLineNumber(pos)
                + "\t" + caller + "\t" + callee);
    }

    boolean enabled(String rule) {
        return !disabled.contains(rule);
    }

    void emit(Tree node, String rule, String detail) {
        if (!enabled(rule)) return;
        long offset = trees.getSourcePositions().getStartPosition(unit, node);
        if (offset < 0) return;
        long line = unit.getLineMap().getLineNumber(offset);
        String symbol = anchors.floorEntry(offset).getValue();
        String message = detail.replace('\t',' ').replace('\n',' ').replace('\r',' ');
        System.out.println(index + "\t" + line + "\t" + rule + "\t" + symbol + "\t" + message);
    }

    String doc(TreePath member) {
        // Associate comments via DocTrees. Keep delimiters for the multiline Javadoc check.
        var comment = trees.getDocCommentTree(member);
        if (comment == null) return "";
        long offset = trees.getSourcePositions().getStartPosition(unit, comment, comment);
        if (offset < 0) return "";
        int start = source.lastIndexOf("/**", (int) offset);
        int end = source.indexOf("*/", (int) offset);
        return start < 0 || end < start ? "" : source.substring(start, end + 2);
    }

    String resolve(String name) {
        int dot = name.indexOf('.');
        String first = dot < 0 ? name : name.substring(0, dot);
        return imports.getOrDefault(first, first) + (dot < 0 ? "" : name.substring(dot));
    }

    private static String parameterType(Tree type) {
        if (type instanceof ArrayTypeTree t) return parameterType(t.getType()) + "[]";
        if (type instanceof PrimitiveTypeTree t) return t.toString();
        if (type instanceof AnnotatedTypeTree t) return parameterType(t.getUnderlyingType());
        if (type instanceof ParameterizedTypeTree t) return parameterType(t.getType());
        if (type instanceof MemberSelectTree t) return parameterType(t.getExpression()) + "." + t.getIdentifier();
        return simple(type);
    }

    static String simple(Tree type) {
        if (type instanceof ParameterizedTypeTree t) return simple(t.getType());
        if (type instanceof AnnotatedTypeTree t) return simple(t.getUnderlyingType());
        if (type instanceof MemberSelectTree t) return t.getIdentifier().toString();
        if (type instanceof IdentifierTree t) return t.getName().toString();
        return "";
    }

    public static void main(String[] args) throws IOException {
        // Options are passed as a tab-separated stream over stdin, filenames as absolute arguments.
        var rules = new LayerRules();
        var disabled = new HashSet<String>();
        String lombok = null;
        var classpath = new ArrayList<java.nio.file.Path>();
        var input = new java.io.BufferedReader(new java.io.InputStreamReader(System.in, StandardCharsets.UTF_8));
        for (String line; (line = input.readLine()) != null; ) {
            int delimiter = line.indexOf('\t');
            String key = line.substring(0, delimiter);
            String value = line.substring(delimiter + 1);
            switch (key) {
                case "option" -> rules.options.add(value);
                case "lombok" -> lombok = value;
                case "classpath" -> classpath.add(java.nio.file.Path.of(value));
                case "disable" -> disabled.add(value);
                case "shared" -> rules.shared.add(value);
                case "protocol" -> rules.protocols.add(value);
                case "allow" -> rules.allow(value);
                default -> rules.prefixes.put(value, key);
            }
        }
        JavaCompiler compiler = ToolProvider.getSystemJavaCompiler();
        var diagnostics = new DiagnosticCollector<JavaFileObject>();
        try (var files = compiler.getStandardFileManager(diagnostics, Locale.ROOT, StandardCharsets.UTF_8)) {
            files.setLocationFromPaths(StandardLocation.CLASS_PATH, classpath);
            files.setLocationFromPaths(StandardLocation.SOURCE_PATH, List.of());
            var indexes = new HashMap<java.net.URI, Integer>();
            var sources = new ArrayList<JavaFileObject>();
            int i = 0;
            for (var file : files.getJavaFileObjectsFromStrings(Arrays.asList(args))) {
                indexes.put(file.toUri(), i++);
                // Preserve the original checker's UTF-8 BOM support.
                sources.add(new ForwardingJavaFileObject<>(file) {
                    @Override
                    public CharSequence getCharContent(boolean ignoreEncodingErrors) throws IOException {
                        var text = super.getCharContent(ignoreEncodingErrors);
                        return !text.isEmpty() && text.charAt(0) == '\uFEFF'
                                ? text.subSequence(1, text.length()) : text;
                    }
                });
            }
            var flags = new ArrayList<>(List.of("-encoding", "UTF-8", "-Xmaxerrs", "100000"));
            if (lombok == null || disabled.contains("type-resolution")) {
                flags.add("-proc:none");
            } else {
                flags.addAll(List.of("-processorpath", lombok, "-processor",
                        "lombok.launch.AnnotationProcessorHider$AnnotationProcessor"));
            }
            var task = (JavacTask) compiler.getTask(null, files, diagnostics, flags, null, sources);
            var units = task.parse();
            for (var diagnostic : diagnostics.getDiagnostics()) {
                if (diagnostic.getKind() == Diagnostic.Kind.ERROR) {
                    String path = diagnostic.getSource() == null ? "javac" : diagnostic.getSource().getName();
                    System.err.printf("%s:%d:%d: %s%n", path, diagnostic.getLineNumber(),
                            diagnostic.getColumnNumber(), diagnostic.getCode());
                }
            }
            if (diagnostics.getDiagnostics().stream().anyMatch(d -> d.getKind() == Diagnostic.Kind.ERROR)) {
                System.exit(2);
            }
            var trees = DocTrees.instance(task);
            var context = new LinkedHashMap<CompilationUnitTree, JavaFacts>();
            for (var unit : units) {
                int id = indexes.get(unit.getSourceFile().toUri());
                var facts = new JavaFacts(id, unit, trees, rules, disabled);
                context.put(unit, facts);
                rules.inspect(facts, unit);
                if (!disabled.contains("style")) new ModelHints(facts).scan(unit, null);
                System.out.println(id + "\tOK");
            }
            if (rules.options.contains("deep") && !disabled.contains("type-resolution")) {
                task.analyze();
                for (var diagnostic : diagnostics.getDiagnostics()) {
                    if (diagnostic.getKind() != Diagnostic.Kind.ERROR) continue;
                    var file = diagnostic.getSource();
                    int id = file == null ? -1 : indexes.getOrDefault(file.toUri(), -1);
                    System.out.println(id + "\tGAP\t" + diagnostic.getLineNumber() + "\t" + diagnostic.getCode());
                }
                DeepRules.inspect(task, context);
            }
        }
    }
}
