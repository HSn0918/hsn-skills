import com.sun.source.tree.*;
import com.sun.source.util.*;
import javax.lang.model.element.*;
import javax.lang.model.type.*;
import javax.lang.model.util.*;
import java.util.*;
import java.util.stream.Collectors;

final class DeepRules {
    private static final int COMPLEX_CALCULATION = 3;
    private final Map<TypeElement, Set<String>> ancestors = new HashMap<>();
    private final Map<ExecutableElement, String> signatures = new HashMap<>();
    private final Trees trees;
    private final Types types;
    private final Elements elements;
    private final Map<TypeElement, Source> sources = new LinkedHashMap<>();
    private final Map<ExecutableElement, Body> methods = new LinkedHashMap<>();
    private final Map<TypeElement, List<TypeElement>> implementations = new HashMap<>();
    private final Set<TypeElement> referenced = new HashSet<>();
    private final Set<TypeElement> mutable = new HashSet<>();

    private static final class Source {
        final JavaFacts facts;
        final ClassTree tree;
        final TypeElement type;

        Source(JavaFacts facts, ClassTree tree, TypeElement type) {
            this.facts = facts;
            this.tree = tree;
            this.type = type;
        }

        String name() { return type.getSimpleName().toString(); }
        boolean domain() { return facts.layer.equals("domain"); }
        boolean app() { return facts.layer.equals("application"); }
    }

    private static final class Call {
        final MethodInvocationTree site;
        final ExecutableElement target;
        final TypeElement receiver;
        final boolean self;

        Call(MethodInvocationTree site, ExecutableElement target, TypeElement receiver, boolean self) {
            this.site = site;
            this.target = target;
            this.receiver = receiver;
            this.self = self;
        }
    }

    private enum Tx { NONE, START, SUSPEND, JOIN }

    private static final class Body {
        final Source source;
        final MethodTree tree;
        final ExecutableElement method;
        final List<Call> calls = new ArrayList<>();
        final Map<Tree, VariableElement> writes = new LinkedHashMap<>();
        final List<VariableElement> exposed = new ArrayList<>();
        final Tx tx;
        final boolean async;
        boolean changesState;
        int calculations;
        boolean decision;

        Body(Source source, MethodTree tree, ExecutableElement method) {
            this.source = source;
            this.tree = tree;
            this.method = method;
            tx = transaction(tree.getModifiers(), source.tree.getModifiers());
            async = annotated(tree.getModifiers(), "Async") || annotated(source.tree.getModifiers(), "Async");
        }

        boolean proxyable() {
            var flags = method.getModifiers();
            return !flags.contains(Modifier.PRIVATE) && !flags.contains(Modifier.STATIC)
                    && !flags.contains(Modifier.FINAL);
        }

        boolean listener() {
            return annotated(tree.getModifiers(), "KafkaListener")
                    || annotated(source.tree.getModifiers(), "KafkaListener")
                    && annotated(tree.getModifiers(), "KafkaHandler");
        }

        boolean query() {
            if (!source.app() || method.getModifiers().contains(Modifier.PRIVATE)) return false;
            return source.name().endsWith("QueryService") || source.name().endsWith("QueryServiceImpl")
                    || annotated(tree.getModifiers(), "QueryHandler")
                    || method.getParameters().stream().map(p -> declared(p.asType()))
                    .anyMatch(t -> t != null && t.getSimpleName().toString().endsWith("Query"));
        }
    }

    private DeepRules(JavacTask task) {
        trees = Trees.instance(task);
        elements = task.getElements();
        types = task.getTypes();
    }

    static void inspect(JavacTask task, Map<CompilationUnitTree, JavaFacts> units) {
        var index = new DeepRules(task);
        units.forEach(index::collect);
        index.propagateSelfWrites();
        index.sources.values().forEach(index::checkType);
        index.methods.values().forEach(index::checkMethod);
    }

    private void propagateSelfWrites() {
        Map<Body, List<Body>> callers = new HashMap<>();
        var pending = new ArrayDeque<Body>();
        for (Body caller : methods.values()) {
            if (!caller.source.facts.enabled("call-graph")) continue;
            if (caller.changesState) pending.add(caller);
            for (Call c : caller.calls) {
                Body target = methods.get(c.target);
                if (c.self && target != null) callers.computeIfAbsent(target, k -> new ArrayList<>()).add(caller);
            }
        }
        while (!pending.isEmpty()) {
            for (Body caller : callers.getOrDefault(pending.remove(), List.of())) {
                if (caller.changesState) continue;
                caller.changesState = true;
                pending.add(caller);
            }
        }
    }

    private static boolean annotated(ModifiersTree mods, String name) {
        return mods.getAnnotations().stream().anyMatch(a -> JavaFacts.simple(a.getAnnotationType()).equals(name));
    }

    private static Tx transaction(ModifiersTree... scopes) {
        for (var scope : scopes) {
            for (var annotation : scope.getAnnotations()) {
                if (!JavaFacts.simple(annotation.getAnnotationType()).equals("Transactional")) continue;
                for (var arg : annotation.getArguments()) {
                    if (!(arg instanceof AssignmentTree pair)) continue;
                    if (!Set.of("propagation", "value").contains(JavaFacts.simple(pair.getVariable()))) continue;
                    return switch (JavaFacts.simple(pair.getExpression())) {
                        case "NOT_SUPPORTED", "NEVER" -> Tx.SUSPEND;
                        case "SUPPORTS", "MANDATORY" -> Tx.JOIN;
                        default -> Tx.START;
                    };
                }
                return Tx.START;
            }
        }
        return Tx.NONE;
    }

    private static TypeElement declared(TypeMirror type) {
        return type != null && type.getKind() == TypeKind.DECLARED
                && ((DeclaredType) type).asElement() instanceof TypeElement t ? t : null;
    }

    private static boolean named(TypeElement type, String marker) {
        return type.getAnnotationMirrors().stream()
                .anyMatch(a -> a.getAnnotationType().asElement().getSimpleName().contentEquals(marker));
    }

    private boolean marker(TypeElement type, String marker) {
        return named(type, marker) || ancestors.computeIfAbsent(type, this::ancestorNames).contains(marker);
    }

    private Set<String> ancestorNames(TypeElement type) {
        var names = new HashSet<String>();
        var pending = new ArrayDeque<TypeMirror>(types.directSupertypes(type.asType()));
        var seen = new HashSet<TypeElement>();
        while (!pending.isEmpty()) {
            var parent = pending.remove();
            TypeElement next = declared(parent);
            if (next == null || !seen.add(next)) continue;
            names.add(next.getSimpleName().toString());
            pending.addAll(types.directSupertypes(parent));
        }
        return names;
    }

    private boolean root(TypeElement t) {
        var s = sources.get(t);
        return s != null && s.domain() && (marker(t, "AggregateRoot") || s.name().endsWith("AggregateRoot") || s.name().endsWith("Aggregate")
                || ("." + s.facts.pkg + ".").contains(".aggregate."));
    }

    private boolean entity(TypeElement t) {
        var s = sources.get(t);
        return s != null && s.domain() && !root(t) && (marker(t, "Entity")
                || ("." + s.facts.pkg + ".").contains(".entity.") || s.name().endsWith("Entity"));
    }

    private boolean repository(TypeElement t) {
        if (t == null) return false;
        var source = sources.get(t);
        return marker(t, "DomainRepository") || marker(t, "Repository")
                || source != null && (source.domain() || source.facts.layer.equals("infrastructure"))
                && source.name().endsWith("Repository");
    }

    private boolean remote(Call call) {
        var t = call.receiver;
        var owner = (TypeElement) call.target.getEnclosingElement();
        if (call.target.getModifiers().contains(Modifier.STATIC)
                || owner.getQualifiedName().contentEquals("java.lang.Object")
                || owner.getQualifiedName().contentEquals("io.grpc.stub.AbstractStub")) return false;
        var s = sources.get(t);
        String name = t.getQualifiedName().toString();
        return s != null && s.facts.layer.equals("rpc-client")
                || named(t, "FeignClient") || named(t, "HttpExchange")
                || name.equals("java.net.http.HttpClient")
                && Set.of("send", "sendAsync").contains(call.target.getSimpleName().toString())
                || name.equals("org.springframework.web.client.RestTemplate")
                || name.equals("org.springframework.web.client.RestOperations")
                || marker(t, "AbstractStub");
    }

    private void collect(CompilationUnitTree unit, JavaFacts facts) {
        new TreePathScanner<Void, Void>() {
            @Override public Void visitClass(ClassTree tree, Void unused) {
                if (!facts.written(tree) || !(trees.getElement(getCurrentPath()) instanceof TypeElement type)
                        || type.getQualifiedName().isEmpty()) return null;
                Source source = new Source(facts, tree, type);
                sources.put(type, source);
                if (!type.getModifiers().contains(Modifier.ABSTRACT)) {
                    for (var contract : type.getInterfaces()) {
                        var key = declared(contract);
                        if (key != null) implementations.computeIfAbsent(key, k -> new ArrayList<>()).add(type);
                    }
                }
                for (var member : tree.getMembers()) {
                    if (!(member instanceof MethodTree method) || method.getReturnType() == null || !facts.written(method)) continue;
                    var path = new TreePath(getCurrentPath(), method);
                    if (!(trees.getElement(path) instanceof ExecutableElement symbol)) continue;
                    var body = new Body(source, method, symbol);
                    methods.put(symbol, body);
                    if (method.getBody() != null) new Effects(body).scan(new TreePath(path, method.getBody()), null);
                    if (body.changesState) mutable.add(type);
                }
                return super.visitClass(tree, unused);
            }

            @Override public Void visitVariable(VariableTree tree, Void unused) {
                var symbol = trees.getElement(getCurrentPath());
                if (symbol instanceof VariableElement variable) remember(variable.asType());
                return super.visitVariable(tree, unused);
            }

            @Override public Void visitMethod(MethodTree tree, Void unused) {
                if (!facts.written(tree)) return null;
                if (trees.getElement(getCurrentPath()) instanceof ExecutableElement method) {
                    remember(method.getReturnType());
                }
                return super.visitMethod(tree, unused);
            }

            private void remember(TypeMirror type) {
                if (declared(type) == null) return;
                referenced.add(declared(type));
                ((DeclaredType) type).getTypeArguments().forEach(this::remember);
            }
        }.scan(unit, null);
    }

    private final class Effects extends TreePathScanner<Void, Void> {
        private final Body body;
        Effects(Body body) { this.body = body; }

        @Override public Void visitClass(ClassTree tree, Void unused) { return null; }
        @Override public Void visitLambdaExpression(LambdaExpressionTree tree, Void unused) { return null; }

        private VariableElement field(TreePath path) {
            var node = path.getLeaf();
            if (isThis(node)) return null;
            if (node instanceof ParenthesizedTree parens) return field(new TreePath(path, parens.getExpression()));
            if (node instanceof MemberSelectTree access && !isThis(access.getExpression())) return null;
            if (trees.getElement(path) instanceof VariableElement v && v.getKind() == ElementKind.FIELD
                    && !v.getModifiers().contains(Modifier.STATIC)
                    && v.getEnclosingElement().equals(body.source.type)) return v;
            return null;
        }

        private void write(ExpressionTree target) {
            var path = new TreePath(getCurrentPath(), target);
            if (field(path) != null) {
                body.changesState = true;
            } else if (trees.getElement(path) instanceof VariableElement v && v.getKind() == ElementKind.FIELD
                    && !v.getModifiers().contains(Modifier.STATIC)) {
                body.writes.put(target, v);
            }
        }

        @Override public Void visitAssignment(AssignmentTree tree, Void unused) {
            write(tree.getVariable());
            return super.visitAssignment(tree, unused);
        }

        @Override public Void visitCompoundAssignment(CompoundAssignmentTree tree, Void unused) {
            write(tree.getVariable());
            return super.visitCompoundAssignment(tree, unused);
        }

        @Override public Void visitUnary(UnaryTree tree, Void unused) {
            switch (tree.getKind()) {
                case PREFIX_INCREMENT, POSTFIX_INCREMENT, PREFIX_DECREMENT, POSTFIX_DECREMENT -> write(tree.getExpression());
                default -> {}
            }
            return super.visitUnary(tree, unused);
        }

        @Override public Void visitReturn(ReturnTree tree, Void unused) {
            if (tree.getExpression() != null && body.method.getModifiers().contains(Modifier.PUBLIC)) {
                var field = field(new TreePath(getCurrentPath(), tree.getExpression()));
                if (field != null) body.exposed.add(field);
            }
            return super.visitReturn(tree, unused);
        }

        @Override public Void visitBinary(BinaryTree tree, Void unused) {
            switch (tree.getKind()) {
                case PLUS, MINUS, DIVIDE, MULTIPLY, REMAINDER -> {
                    TypeMirror type = trees.getTypeMirror(getCurrentPath());
                    if (type != null && type.getKind().isPrimitive()) body.calculations++;
                }
                default -> {}
            }
            return super.visitBinary(tree, unused);
        }

        @Override public Void visitIf(IfTree tree, Void unused) {
            body.decision = true;
            return super.visitIf(tree, unused);
        }

        @Override public Void visitConditionalExpression(ConditionalExpressionTree tree, Void unused) {
            body.decision = true;
            return super.visitConditionalExpression(tree, unused);
        }

        @Override public Void visitMethodInvocation(MethodInvocationTree tree, Void unused) {
            if (trees.getElement(getCurrentPath()) instanceof ExecutableElement target
                    && target.getEnclosingElement() instanceof TypeElement owner) {
                var select = tree.getMethodSelect();
                TypeElement receiver = owner;
                boolean self = select instanceof IdentifierTree;
                String name = target.getSimpleName().toString();
                if (select instanceof MemberSelectTree access) {
                    var path = new TreePath(new TreePath(getCurrentPath(), access), access.getExpression());
                    self = isThis(access.getExpression());
                    var type = declared(trees.getTypeMirror(path));
                    if (type != null) receiver = type;
                    if (owner.getQualifiedName().toString().startsWith("java.util.")
                            && COLLECTION_WRITES.contains(name) && field(path) != null) body.changesState = true;
                    if (owner.getQualifiedName().contentEquals("java.math.BigDecimal")
                            && DECIMAL_MATH.contains(name)) body.calculations++;
                }
                body.calls.add(new Call(tree, target, receiver, self && owner.equals(body.source.type)));
            }
            return super.visitMethodInvocation(tree, unused);
        }
    }

    private static final Set<String> COLLECTION_WRITES = Set.of("add", "addAll", "remove", "clear",
            "put", "putAll", "replace", "removeIf", "removeAll", "set");
    private static final Set<String> DECIMAL_MATH = Set.of("add", "subtract", "multiply", "divide", "remainder");

    private static boolean isThis(Tree node) {
        return node instanceof IdentifierTree id && id.getName().contentEquals("this");
    }

    private void checkType(Source s) {
        var f = s.facts;
        if (f.enabled("DDD024") && (s.domain() || s.app()) && s.type.getKind() == ElementKind.INTERFACE
                && !referenced.contains(s.type) && !repository(s.type)
                && (s.name().endsWith("Service") || s.name().endsWith("UseCase"))
                && s.type.getInterfaces().isEmpty() && s.type.getAnnotationMirrors().isEmpty()) {
            var impl = implementations.getOrDefault(s.type, List.of());
            if (impl.size() == 1 && impl.get(0).getSimpleName().contentEquals(s.name() + "Impl")) {
                f.emit(s.tree, "DDD024", "review single implementation without typed consumers: " + s.name());
            }
        }
        if (!s.domain()) return;
        if (f.enabled("DDD026") && root(s.type)) {
            for (var field : ElementFilter.fieldsIn(s.type.getEnclosedElements())) {
                if (field.getModifiers().contains(Modifier.STATIC)) continue;
                var held = nestedTypes(field.asType());
                held.remove(s.type);
                if (held.stream().anyMatch(this::root)) {
                    f.emit(trees.getTree(field), "DDD026", "aggregate holds another root: " + field.getSimpleName());
                }
            }
        }
        if (!f.enabled("DDD023") || !repository(s.type)) return;
        var candidates = new LinkedHashSet<TypeElement>();
        for (var parent : types.directSupertypes(s.type.asType())) candidates.addAll(nestedTypes(parent));
        for (var method : ElementFilter.methodsIn(s.type.getEnclosedElements())) {
            if (!storeWrite(method)) continue;
            for (var p : method.getParameters()) candidates.addAll(nestedTypes(p.asType()));
        }
        candidates.stream().filter(this::entity).findFirst().ifPresent(t ->
                f.emit(s.tree, "DDD023", "repository persists non-root entity: " + t.getQualifiedName()));
    }

    private Set<TypeElement> nestedTypes(TypeMirror mirror) {
        Set<TypeElement> result = new LinkedHashSet<>();
        if (mirror instanceof ArrayType a) return nestedTypes(a.getComponentType());
        if (declared(mirror) != null) {
            result.add(declared(mirror));
            for (var arg : ((DeclaredType) mirror).getTypeArguments()) result.addAll(nestedTypes(arg));
        }
        return result;
    }

    private static boolean storeWrite(ExecutableElement method) {
        String name = method.getSimpleName().toString();
        return Set.of("save", "saveAll", "saveAndFlush", "insert", "update", "delete", "deleteAll",
                "deleteById", "remove", "persist", "merge", "store", "flush", "upsert").contains(name)
                || method.getAnnotationMirrors().stream().anyMatch(a ->
                a.getAnnotationType().asElement().getSimpleName().contentEquals("Modifying"));
    }

    private Body resolve(Call call) {
        var direct = methods.get(call.target);
        if (direct == null || direct.tree.getBody() != null) return direct;
        var candidates = implementations.getOrDefault(call.receiver, List.of());
        if (candidates.size() != 1) return direct;
        var impl = candidates.get(0);
        for (var method : ElementFilter.methodsIn(impl.getEnclosedElements())) {
            if (elements.overrides(method, call.target, impl)) return methods.get(method);
        }
        return direct;
    }

    private String signature(ExecutableElement method) {
        return signatures.computeIfAbsent(method, symbol -> {
            var owner = (TypeElement) symbol.getEnclosingElement();
            String params = symbol.getParameters().stream().map(p -> typeName(types.erasure(p.asType())))
                    .collect(Collectors.joining(","));
            return (owner.getQualifiedName() + "." + symbol.getSimpleName() + "(" + params + ")")
                    .replaceAll("[\\p{C}\\p{Z}]", "");
        });
    }

    // Never stringify an annotated TypeMirror. Annotation values may contain arbitrary literals.
    private String typeName(TypeMirror type) {
        if (type instanceof ArrayType array) return typeName(array.getComponentType()) + "[]";
        if (type.getKind().isPrimitive()) return type.getKind().name().toLowerCase(Locale.ROOT);
        TypeElement t = declared(type);
        return t == null ? "?" : t.getQualifiedName().toString();
    }

    private void checkMethod(Body b) {
        if (b.tree.getBody() == null) return;
        var source = b.source;
        var f = source.facts;
        boolean graph = f.enabled("call-graph");
        if (source.domain() && f.enabled("DDD022")) {
            for (var field : b.exposed) {
                TypeElement t = declared(field.asType());
                if (mutable.contains(t) || field.asType().getKind() == TypeKind.ARRAY
                        || t != null && Set.of("java.util.Date", "java.util.Calendar", "java.lang.StringBuilder")
                        .contains(t.getQualifiedName().toString())) {
                    f.emit(b.tree, "DDD022", "public return exposes mutable field: " + field.getSimpleName());
                }
            }
        }
        if (source.app() && f.enabled("DDD027") && b.decision && b.calculations >= COMPLEX_CALCULATION) {
            f.emit(b.tree, "DDD027", "review application decision with arithmetic operations: " + b.calculations);
        }
        for (Call c : b.calls) {
            Body target = graph ? resolve(c) : methods.get(c.target);
            if (graph && (target != null || remote(c))) {
                f.edge(c.site, signature(b.method), signature(target == null ? c.target : target.method));
            }
            if (c.self && target != null && target.proxyable() && target.tx == Tx.START
                    && annotated(target.tree.getModifiers(), "Transactional") && f.enabled("DDD021")) {
                f.emit(c.site, "DDD021", "self invocation may bypass transaction proxy: " + signature(c.target));
            }
            if (source.domain() && f.enabled("DDD018") && remote(c)) {
                f.emit(c.site, "DDD018", "domain calls remote service: " + signature(c.target));
            }
            if (target != null && target.changesState) checkMutation(b, c.site, c.receiver, signature(c.target));
            if (f.layer.equals("rpc-server") && f.enabled("rpc-java") && f.enabled("DDD006")
                    && repository(c.receiver) && !f.option("rpc.allowRepositoryAccess")) {
                f.emit(c.site, "DDD006", "RPC server calls repository: " + signature(c.target));
            }
        }
        b.writes.forEach((site, field) -> {
            if (field.getEnclosingElement() instanceof TypeElement owner) {
                checkMutation(b, site, owner, owner.getQualifiedName() + "." + field.getSimpleName());
            }
        });
        if (f.enabled("DDD020") && b.tx == Tx.START && b.proxyable()) trace(b, "DDD020");
        if (f.enabled("DDD025") && b.query()) trace(b, "DDD025");
        if (f.enabled("entrypoints") && b.listener() && f.enabled("DDD028")) trace(b, "DDD028");
    }

    private void checkMutation(Body b, Tree site, TypeElement receiver, String member) {
        var source = b.source;
        var f = source.facts;
        boolean controller = source.name().endsWith("Controller") || annotated(source.tree.getModifiers(), "Controller")
                || annotated(source.tree.getModifiers(), "RestController");
        boolean rootChange = root(receiver);
        if (controller && f.enabled("entrypoints") && f.enabled("DDD016") && rootChange) {
            f.emit(site, "DDD016", "controller mutates aggregate: " + member);
        }
        if (source.app() && f.enabled("DDD017") && entity(receiver)) {
            f.emit(site, "DDD017", "application mutates entity directly: " + member);
        }
        if (b.listener() && f.enabled("entrypoints") && f.enabled("DDD019")
                && (rootChange || entity(receiver))) {
            f.emit(site, "DDD019", "listener mutates domain state: " + member);
        }
        if (rootChange && f.layer.equals("rpc-server") && f.enabled("rpc-java") && f.enabled("DDD006")
                && !f.option("rpc.allowAggregateMutation")) {
            f.emit(site, "DDD006", "RPC server mutates aggregate: " + member);
        }
    }

    private static final class Step {
        final Body body;
        final Tree first;
        final Step previous;

        Step(Body body, Tree first, Step previous) {
            this.body = body;
            this.first = first;
            this.previous = previous;
        }
    }

    private String path(Step step, String target) {
        var names = new ArrayDeque<String>();
        names.add(target);
        while (step != null) {
            names.addFirst(signature(step.body.method));
            step = step.previous;
        }
        return String.join(" -> ", names);
    }

    private boolean dedup(Call c) {
        String owner = c.receiver.getSimpleName().toString();
        return (owner.contains("Inbox") || owner.contains("Dedup") || owner.contains("Idempoten"))
                && !c.site.getArguments().isEmpty()
                && Set.of("claim", "tryClaim", "tryInsert", "putIfAbsent", "markProcessed", "alreadyProcessed",
                "existsById", "existsByEventId", "tryAcquire", "recordIfAbsent").contains(c.target.getSimpleName().toString());
    }

    private void trace(Body origin, String rule) {
        var f = origin.source.facts;
        boolean graph = f.enabled("call-graph");
        var queue = new ArrayDeque<Step>();
        var seen = new HashSet<Body>();
        queue.add(new Step(origin, null, null));
        seen.add(origin);
        while (!queue.isEmpty()) {
            Step step = queue.remove();
            Body body = step.body;
            if (rule.equals("DDD028") && (annotated(body.tree.getModifiers(), "Idempotent")
                    || annotated(body.source.tree.getModifiers(), "Idempotent"))) return;
            if (rule.equals("DDD025")) {
                body.writes.forEach((site, field) -> {
                    if (field.getEnclosingElement() instanceof TypeElement owner && (root(owner) || entity(owner))) {
                        String name = owner.getQualifiedName() + "." + field.getSimpleName();
                        f.emit(step.first == null ? site : step.first, rule, "query reaches write: " + path(step, name));
                    }
                });
            }
            for (Call c : body.calls) {
                Body target = graph ? resolve(c) : methods.get(c.target);
                if (!c.self && target != null && target.proxyable()
                        && (target.async || rule.equals("DDD020") && target.tx == Tx.SUSPEND)) continue;
                Tree first = step.first == null ? c.site : step.first;
                if (rule.equals("DDD020") && remote(c)) {
                    f.emit(first, rule, "transaction reaches remote call: " + path(step, signature(c.target)));
                    continue;
                }
                if (rule.equals("DDD025") && (repository(c.receiver) && storeWrite(c.target)
                        || target != null && target.changesState && (root(c.receiver) || entity(c.receiver)))) {
                    f.emit(first, rule, "query reaches write: " + path(step, signature(c.target)));
                    continue;
                }
                if (rule.equals("DDD028") && dedup(c)) return;
                if (graph && target != null && seen.add(target)) queue.add(new Step(target, first, step));
            }
        }
        if (rule.equals("DDD028")) {
            f.emit(origin.tree, rule, "review consumer: no recognized idempotency evidence in visible calls");
        }
    }
}
