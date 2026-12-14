import com.sun.source.tree.*;
import com.sun.source.util.TreePath;
import com.sun.source.util.TreePathScanner;

import javax.lang.model.element.Modifier;
import java.util.HashSet;
import java.util.Set;

/** Advisory checks on parsed declarations. No project classes or annotation processing required. */
final class ModelHints extends TreePathScanner<Void, Void> {
    private static final Set<String> COLLECTIONS = Set.of(
            "List", "Set", "Map", "Collection", "Deque", "Queue", "ArrayList", "HashSet", "HashMap");
    private static final Set<String> BACKED_VIEWS = Set.of(
            "keySet", "values", "entrySet", "subList", "iterator", "listIterator", "descendingIterator");
    private static final Set<String> BUSINESS_TYPES = Set.of(
            "Aggregate", "ValueObject", "Command", "Query", "View", "DTO", "Dto", "Repository", "DomainService",
            "ApplicationService", "QueryService", "CommandService", "Specification", "Event");
    private static final Set<String> SERVICES = Set.of("ApplicationService", "CommandService", "QueryService", "UseCase");
    private static final Set<String> MODELS = Set.of("AggregateRoot", "Entity", "ValueObject");
    private static final Set<String> DOCUMENTED_LAYERS = Set.of("domain", "application", "infrastructure");
    private static final Set<String> MODEL_PACKAGES = Set.of(".aggregate.", ".entity.", ".model.", ".valueobject.");
    private static final String JPA_QUERY = "org.springframework.data.jpa.repository.Query";
    private final JavaFacts facts;

    ModelHints(JavaFacts facts) {
        this.facts = facts;
    }

    @Override
    public Void visitClass(ClassTree owner, Void unused) {
        boolean domain = facts.layer.equals("domain") && owner.getKind() == Tree.Kind.CLASS;
        boolean contract = owner.getKind() == Tree.Kind.INTERFACE;
        String name = owner.getSimpleName().toString();
        String base = name.endsWith("Impl") ? name.substring(0, name.length() - 4) : name;
        boolean service = facts.enabled("DDD011") && facts.layer.equals("application")
                && SERVICES.stream().anyMatch(base::endsWith);
        Set<String> fields = domain ? checkDomainFields(owner) : Set.of();

        for (Tree member : owner.getMembers()) {
            if (!(member instanceof MethodTree method) || method.getReturnType() == null) continue;
            if (facts.enabled("DDD012") && contract && DOCUMENTED_LAYERS.contains(facts.layer)
                    && !hasChineseDoc(method, false)) {
                facts.emit(method, "DDD012", "check Chinese Javadoc for interface method " + method.getName());
            }
            if (facts.enabled("DDD014")) checkQueryAnnotation(method, contract);
            Set<Modifier> flags = method.getModifiers().getFlags();
            if (flags.contains(Modifier.PRIVATE) || flags.contains(Modifier.STATIC)) continue;
            if (!contract && !flags.contains(Modifier.PUBLIC)) continue;
            if (service) checkUseCase(method);
            if (domain && facts.enabled("DDD007")) checkSetter(method);
            if (!fields.isEmpty()) checkExposure(method, fields);
        }
        return super.visitClass(owner, unused);
    }

    private void checkQueryAnnotation(MethodTree method, boolean contract) {
        if (contract && ("." + facts.pkg + ".").contains(".infrastructure.persistence.jpa.")) return;
        for (AnnotationTree annotation : method.getModifiers().getAnnotations()) {
            if (JPA_QUERY.equals(facts.resolve(annotation.getAnnotationType().toString()))) {
                facts.emit(annotation, "DDD014", "check JPA @Query outside persistence.jpa interface");
            }
        }
    }

    private boolean hasChineseDoc(Tree member, boolean multiline) {
        String doc = facts.doc(new TreePath(getCurrentPath(), member));
        if (multiline) {
            var lines = doc.lines().toList();
            if (lines.size() < 3 || !lines.get(0).strip().equals("/**")
                    || !lines.get(lines.size() - 1).strip().equals("*/")) return false;
        }
        return doc.codePoints().anyMatch(cp -> Character.UnicodeScript.of(cp) == Character.UnicodeScript.HAN);
    }

    private boolean isModel(ClassTree owner) {
        String pkg = "." + facts.pkg + ".";
        return MODEL_PACKAGES.stream().anyMatch(pkg::contains)
                || (owner.getExtendsClause() != null && MODELS.contains(JavaFacts.simple(owner.getExtendsClause())))
                || owner.getImplementsClause().stream().map(JavaFacts::simple).anyMatch(MODELS::contains);
    }

    private Set<String> checkDomainFields(ClassTree owner) {
        boolean model = facts.enabled("DDD012") && isModel(owner);
        boolean exposure = facts.enabled("DDD008");
        if (!model && !exposure) return Set.of();
        Set<String> fields = new HashSet<>();
        for (Tree member : owner.getMembers()) {
            if (!(member instanceof VariableTree field) || field.getModifiers().getFlags().contains(Modifier.STATIC)) {
                continue;
            }
            if (model && !hasChineseDoc(field, true)) {
                facts.emit(field, "DDD012", "check multiline Chinese Javadoc for field " + field.getName());
            }
            if (exposure && COLLECTIONS.contains(JavaFacts.simple(field.getType()))
                    && !knownImmutable(field, owner)) {
                fields.add(field.getName().toString());
                if (generatesGetter(field, owner)) {
                    facts.emit(field, "DDD008", "check generated collection getter " + field.getName());
                }
            }
        }
        return fields;
    }

    private boolean generatesGetter(VariableTree field, ClassTree owner) {
        for (var modifiers : java.util.List.of(field.getModifiers(), owner.getModifiers())) {
            for (var annotation : modifiers.getAnnotations()) {
                if (facts.resolve(annotation.getAnnotationType().toString()).equals("lombok.Getter")) {
                    return isPublic(annotation);
                }
            }
        }
        return false;
    }

    private static boolean isPublic(AnnotationTree annotation) {
        for (var arg : annotation.getArguments()) {
            var value = arg instanceof AssignmentTree assignment ? assignment.getExpression() : arg;
            if (Set.of("PRIVATE", "PROTECTED", "PACKAGE", "MODULE", "NONE").contains(JavaFacts.simple(value))) {
                return false;
            }
        }
        return true;
    }

    private boolean knownImmutable(VariableTree field, ClassTree owner) {
        if (!field.getModifiers().getFlags().contains(Modifier.FINAL)) return false;
        if (field.getInitializer() != null) return immutableFactory(field.getInitializer());
        if (!facts.enabled("local-flow")) return false;
        boolean assigned = false;
        for (var member : owner.getMembers()) {
            if (!(member instanceof MethodTree ctor) || ctor.getReturnType() != null || ctor.getBody() == null) continue;
            boolean copied = false;
            for (var statement : ctor.getBody().getStatements()) {
                if (statement instanceof ExpressionStatementTree expression
                        && expression.getExpression() instanceof AssignmentTree assignment
                        && assignment.getVariable() instanceof MemberSelectTree access
                        && access.getExpression() instanceof IdentifierTree id && id.getName().contentEquals("this")
                        && field.getName().equals(access.getIdentifier())) {
                    copied = immutableFactory(assignment.getExpression());
                }
            }
            if (!copied) return false;
            assigned = true;
        }
        return assigned;
    }

    private static boolean immutableFactory(ExpressionTree value) {
        if (!(value instanceof MethodInvocationTree call)
                || !(call.getMethodSelect() instanceof MemberSelectTree access)) return false;
        String owner = JavaFacts.simple(access.getExpression());
        String method = access.getIdentifier().toString();
        if (owner.equals("Collections")) {
            return method.startsWith("empty") || method.startsWith("singleton") || method.startsWith("unmodifiable");
        }
        return Set.of("List", "Set", "Map").contains(owner) && Set.of("of", "ofEntries", "copyOf").contains(method);
    }

    private void checkSetter(MethodTree method) {
        String name = method.getName().toString();
        if (method.getParameters().size() == 1 && name.startsWith("set")
                && name.length() > 3 && Character.isUpperCase(name.charAt(3))) {
            facts.emit(method, "DDD007", "check public setter " + name);
        }
    }

    private void checkExposure(MethodTree method, Set<String> fields) {
        if (!method.getParameters().isEmpty() || method.getBody() == null) return;
        // Follow direct aliases within one straight-line block. Stop at control flow or reassignment.
        var aliases = new java.util.HashMap<String, String>();
        for (Tree statement : method.getBody().getStatements()) {
            if (facts.enabled("local-flow") && statement instanceof VariableTree local) {
                String root = fieldReference(local.getInitializer(), aliases);
                aliases.put(local.getName().toString(), root);
                continue;
            }
            if (statement instanceof ReturnTree result) {
                String root = fieldReference(result.getExpression(), aliases);
                if (fields.contains(root)) facts.emit(result, "DDD008", "check direct exposure of collection " + root);
            }
            break;
        }
    }

    private String fieldReference(ExpressionTree value, java.util.Map<String, String> aliases) {
        while (value instanceof ParenthesizedTree parens) value = parens.getExpression();
        if (facts.enabled("local-flow") && value instanceof MethodInvocationTree call
                && call.getMethodSelect() instanceof MemberSelectTree selection
                && BACKED_VIEWS.contains(selection.getIdentifier().toString())) {
            return fieldReference(selection.getExpression(), aliases);
        }
        if (value instanceof MemberSelectTree access && access.getExpression() instanceof IdentifierTree object
                && object.getName().contentEquals("this")) return access.getIdentifier().toString();
        if (value instanceof IdentifierTree id) {
            String name = id.getName().toString();
            return aliases.getOrDefault(name, name);
        }
        return "";
    }

    private void checkUseCase(MethodTree method) {
        var params = method.getParameters();
        if (params.isEmpty() || method.getName().contentEquals("equals")) return;
        String type = JavaFacts.simple(params.get(0).getType());
        if (facts.option("application.allowSingleTechnicalParameter") && params.size() == 1
                && method.getName().contentEquals("authenticate") && type.equals("String")
                && params.get(0).getName().contentEquals("token")) return;
        if (params.size() == 1 && (type.endsWith("Command") || type.endsWith("Query"))
                && !type.equals("Command") && !type.equals("Query")) return;
        facts.emit(method, "DDD011", "check single Command or Query for " + method.getName());
    }

    @Override
    public Void visitAnnotation(AnnotationTree annotation, Void unused) {
        if (facts.enabled("DDD007") && facts.layer.equals("domain")
                && facts.resolve(annotation.getAnnotationType().toString()).equals("lombok.Setter")) {
            if (isPublic(annotation)) facts.emit(annotation, "DDD007", "check generated public setter");
        }
        return super.visitAnnotation(annotation, unused);
    }

    @Override
    public Void visitVariable(VariableTree variable, Void unused) {
        if (facts.enabled("DDD013") && variable.getType() != null) {
            checkName(variable, JavaFacts.simple(variable.getType()));
        }
        return super.visitVariable(variable, unused);
    }

    private void checkName(VariableTree variable, String type) {
        if (BUSINESS_TYPES.stream().noneMatch(s -> type.length() > s.length() && type.endsWith(s))) return;
        if (facts.option("naming.repositoryVariable") && type.endsWith("Repository")
                && Set.of("repository", "jpaRepository").contains(variable.getName().toString())) return;
        if (facts.option("naming.businessVariable") && !type.endsWith("Repository")
                && variable.getName().length() > 1) return;
        String expected = Character.toLowerCase(type.charAt(0)) + type.substring(1);
        if (!variable.getName().contentEquals(expected)) {
            facts.emit(variable, "DDD013", "check variable name: " + variable.getName() + " -> " + expected);
        }
    }

    @Override
    public Void visitLambdaExpression(LambdaExpressionTree lambda, Void unused) {
        var parent = getCurrentPath().getParentPath();
        if (facts.enabled("DDD013") && facts.enabled("local-flow")
                && lambda.getParameters().size() == 1 && lambda.getParameters().get(0).getType() == null
                && parent.getLeaf() instanceof MethodInvocationTree call
                && call.getMethodSelect() instanceof MemberSelectTree select
                && select.getExpression() instanceof IdentifierTree receiver) {
            checkContainerParameter(parent, receiver, select.getIdentifier().toString(), lambda.getParameters().get(0));
        }
        return super.visitLambdaExpression(lambda, unused);
    }

    // Only infer a lambda parameter for a directly named, explicitly typed JDK method parameter.
    private void checkContainerParameter(TreePath path, IdentifierTree receiver, String operation, VariableTree arg) {
        while (path != null && !(path.getLeaf() instanceof MethodTree)) {
            if (path.getLeaf() instanceof ClassTree) return;
            path = path.getParentPath();
        }
        if (path == null) return;
        for (var param : ((MethodTree) path.getLeaf()).getParameters()) {
            if (!param.getName().equals(receiver.getName()) || !(param.getType() instanceof ParameterizedTypeTree type)
                    || type.getTypeArguments().size() != 1) continue;
            String container = facts.resolve(type.getType().toString());
            boolean optional = container.equals("java.util.Optional")
                    && Set.of("ifPresent", "filter", "map", "flatMap").contains(operation);
            boolean iterable = Set.of("java.util.List", "java.util.Set", "java.util.Collection").contains(container)
                    && operation.equals("forEach");
            if (optional || iterable) checkName(arg, JavaFacts.simple(type.getTypeArguments().get(0)));
        }
    }

    @Override
    public Void visitMethodInvocation(MethodInvocationTree call, Void unused) {
        if (facts.enabled("DDD014") && facts.layer.equals("infrastructure")
                && call.getMethodSelect() instanceof MemberSelectTree access
                && Set.of("createQuery", "createNativeQuery").contains(access.getIdentifier().toString())) {
            for (TreePath path = getCurrentPath(); path != null; path = path.getParentPath()) {
                if (path.getLeaf() instanceof ClassTree owner) {
                    if (owner.getSimpleName().toString().endsWith("Adapter")) {
                        facts.emit(call, "DDD014", "check programmatic query in adapter");
                    }
                    break;
                }
            }
        }
        return super.visitMethodInvocation(call, unused);
    }
}
