import com.sun.source.tree.*;
import com.sun.source.util.TreePathScanner;
import java.util.*;

/** Resolve layer ownership once per declaration or type reference. No text search over Java code. */
final class LayerRules {
    private static final Set<String> FRAMEWORKS = Set.of(
            "org.springframework", "jakarta.persistence", "javax.persistence", "jakarta.validation",
            "javax.validation", "io.swagger", "org.hibernate", "org.mybatis", "org.apache.ibatis",
            "org.apache.kafka", "redis.clients", "io.lettuce", "org.redisson", "java.net.http",
            "jakarta.servlet", "javax.servlet", "jakarta.ws.rs", "javax.ws.rs");
    private static final Set<String> MAPPING = Set.of(
            "Entity", "Column", "Table", "Id", "GeneratedValue", "Version", "MappedSuperclass",
            "Transient", "Embeddable", "Embedded", "EmbeddedId", "IdClass", "GeneratedValueStrategy",
            "JoinColumn", "JoinColumns", "JoinTable", "OneToMany", "OneToOne", "ManyToOne", "ManyToMany",
            "Enumerated", "EnumType", "GenerationType", "Inheritance", "InheritanceType", "Convert",
            "Converter", "AttributeConverter", "AttributeOverride", "AttributeOverrides", "ForeignKey", "ConstraintMode",
            "SequenceGenerator", "Index", "UniqueConstraint", "Temporal", "TemporalType", "Lob",
            "FetchType", "CascadeType", "Basic", "OrderBy", "ElementCollection", "CollectionTable");
    // Layer checks run before attribution. Keep non-mapping JPA 3.1/3.2 names visible under star imports.
    private static final Set<String> NON_MAPPING = Set.of(
            "Access", "AccessType", "AssociationOverride", "AssociationOverrides", "AttributeNode", "Cache",
            "CacheRetrieveMode", "CacheStoreMode", "Cacheable", "CheckConstraint", "ColumnResult",
            "ConnectionConsumer", "ConnectionFunction", "ConstructorResult", "Converts", "DiscriminatorColumn",
            "DiscriminatorType", "DiscriminatorValue", "EntityExistsException", "EntityGraph", "EntityListeners",
            "EntityManager", "EntityManagerFactory", "EntityNotFoundException", "EntityResult", "EntityTransaction",
            "EnumeratedValue", "ExcludeDefaultListeners", "ExcludeSuperclassListeners", "FieldResult", "FindOption",
            "FlushModeType", "Graph", "LockModeType", "LockOption", "LockTimeoutException", "MapKey", "MapKeyClass",
            "MapKeyColumn", "MapKeyEnumerated", "MapKeyJoinColumn", "MapKeyJoinColumns", "MapKeyTemporal", "MapsId",
            "NamedAttributeNode", "NamedEntityGraph", "NamedEntityGraphs", "NamedNativeQueries", "NamedNativeQuery",
            "NamedQueries", "NamedQuery", "NamedStoredProcedureQueries", "NamedStoredProcedureQuery",
            "NamedSubgraph", "NoResultException", "NonUniqueResultException", "OptimisticLockException",
            "OrderColumn", "Parameter", "ParameterMode", "Persistence", "PersistenceConfiguration",
            "PersistenceContext", "PersistenceContextType", "PersistenceContexts", "PersistenceException",
            "PersistenceProperty", "PersistenceUnit", "PersistenceUnitTransactionType", "PersistenceUnitUtil",
            "PersistenceUnits", "PersistenceUtil", "PessimisticLockException", "PessimisticLockScope", "PostLoad",
            "PostPersist", "PostRemove", "PostUpdate", "PrePersist", "PreRemove", "PreUpdate",
            "PrimaryKeyJoinColumn", "PrimaryKeyJoinColumns", "Query", "QueryHint", "QueryTimeoutException",
            "RefreshOption", "RollbackException", "SchemaManager", "SchemaValidationException", "SecondaryTable",
            "SecondaryTables", "SequenceGenerators", "SharedCacheMode", "SqlResultSetMapping",
            "SqlResultSetMappings", "StoredProcedureParameter", "StoredProcedureQuery", "Subgraph",
            "SynchronizationType", "TableGenerator", "TableGenerators", "Timeout", "TransactionRequiredException",
            "Tuple", "TupleElement", "TypedQuery", "TypedQueryReference", "ValidationMode");
    final Set<String> options = new HashSet<>();
    final Set<String> protocols = new HashSet<>(Set.of("io.grpc", "com.google.protobuf"));
    final Set<String> shared = new HashSet<>();
    final Map<String, String> prefixes = new HashMap<>();
    private final Map<String, Set<String>> allowed = new HashMap<>();

    void allow(String pair) {
        int split = pair.indexOf('\t');
        allowed.computeIfAbsent(pair.substring(0, split), k -> new HashSet<>()).add(pair.substring(split + 1));
    }

    static final class Owner {
        final String context;
        final String layer;

        Owner(String context, String layer) {
            this.context = context;
            this.layer = layer;
        }
    }

    private static boolean within(String name, String prefix) {
        return name.equals(prefix) || name.startsWith(prefix + ".");
    }

    Owner owner(String name) {
        String prefix = prefixes.keySet().stream().filter(p -> within(name, p))
                .max(Comparator.comparingInt(String::length)).orElse(null);
        if (prefix != null) {
            int dot = prefix.lastIndexOf('.');
            return new Owner(dot < 0 ? "" : prefix.substring(0, dot), prefixes.get(prefix));
        }
        var parts = new StringTokenizer(name, ".");
        int start = 0;
        while (parts.hasMoreTokens()) {
            String part = parts.nextToken();
            if (allowed.containsKey(part) && !prefixes.containsValue(part)) {
                if (part.equals("rpc") && parts.hasMoreTokens()) {
                    String sublayer = "rpc-" + parts.nextToken();
                    if (allowed.containsKey(sublayer)) part = sublayer;
                }
                return new Owner(name.substring(0, Math.max(0, start - 1)), part);
            }
            start += part.length() + 1;
        }
        return new Owner("", "");
    }

    private boolean framework(String name, boolean domain) {
        if (name.startsWith("com.google.rpc.")) {
            String type = name.substring("com.google.rpc.".length());
            if (type.equals("*") || !type.isEmpty() && Character.isUpperCase(type.codePointAt(0))) return true;
        }
        return protocols.stream().anyMatch(p -> within(name, p))
                || (domain && FRAMEWORKS.stream().anyMatch(p -> within(name, p)));
    }

    private boolean permittedFramework(String name) {
        if (options.contains("domain.allowSpringService") && name.equals("org.springframework.stereotype.Service")) {
            return true;
        }
        if (options.contains("domain.allowRepositoryImplementation")
                && (name.equals("org.springframework.data.jpa.repository.JpaRepository")
                || name.equals("org.springframework.data.repository.CrudRepository"))) return true;
        if (!options.contains("domain.allowJpaMapping")) return false;
        if (within(name, "org.hibernate.type.SqlTypes")) return true;
        if (Set.of("org.hibernate.annotations.DynamicUpdate", "org.hibernate.annotations.JdbcTypeCode",
                "org.hibernate.annotations.DynamicInsert", "org.hibernate.annotations.SQLRestriction").contains(name)) return true;
        for (String prefix : List.of("jakarta.persistence.", "javax.persistence.")) {
            if (name.startsWith(prefix)) {
                String type = name.substring(prefix.length());
                int dot = type.indexOf('.');
                return MAPPING.contains(dot < 0 ? type : type.substring(0, dot));
            }
        }
        return false;
    }

    private boolean permittedContract(String name) {
        if (name.endsWith(".*")) return false;
        if (name.contains(".domain.exception.") && name.endsWith("ErrorCode")) {
            return options.contains("rpc.allowDomainErrorCode");
        }
        if (name.contains(".domain.repository.")) return options.contains("rpc.allowRepositoryAccess");
        if (name.contains(".domain.entity.")) return options.contains("rpc.allowAggregateMutation");
        return (options.contains("rpc.allowDomainEnum") && name.contains(".domain.enums."))
                || (options.contains("rpc.allowValueObject") && name.contains(".domain.valueobject."));
    }

    private void checkDependency(JavaFacts facts, Tree node, String name) {
        String layer = facts.layer;
        boolean domain = layer.equals("domain");
        boolean app = layer.equals("application");
        if (!domain && !app && !layer.startsWith("rpc")) return;
        String rule = domain ? "DDD002" : "DDD003";
        if (domain && permittedFramework(name)) return;
        if ((domain || app) && framework(name, domain)) {
            facts.emit(node, rule, layer + " framework dependency: " + name);
            return;
        }
        if (framework(name, true)) return;
        Owner target = owner(name);
        if (target.layer.isEmpty() || shared.stream().anyMatch(p -> within(name, p))) return;
        boolean foreign = !facts.context.equals(target.context);
        // A matching layer name does not grant access to another bounded context.
        if (foreign && (domain || app)) {
            if (facts.enabled("DDD004")) {
                facts.emit(node, "DDD004", "cross-context " + layer + " dependency: " + name);
            }
            return;
        }
        if (!foreign && layer.equals("rpc-server") && target.layer.equals("domain") && permittedContract(name)) return;
        boolean foreignContract = layer.equals("rpc-server") && foreign
                && Set.of("rpc-api", "application").contains(target.layer);
        if (!foreignContract && allowed.get(layer).contains(target.layer)) return;
        if (layer.startsWith("rpc")) {
            if (!facts.enabled("rpc-java")) return;
            rule = "DDD006";
        }
        facts.emit(node, rule, layer + " dependency: " + name);
    }

    private static boolean mappingOnly(JavaFacts facts, CompilationUnitTree unit) {
        var uses = new com.sun.source.util.TreeScanner<Void, Void>() {
            boolean mapped;
            boolean other;

            @Override
            public Void visitIdentifier(IdentifierTree tree, Void unused) {
                String name = tree.getName().toString();
                if (name.equals(facts.resolve(name))) {
                    mapped |= MAPPING.contains(name);
                    other |= NON_MAPPING.contains(name);
                }
                return null;
            }
        };
        uses.scan(unit.getTypeDecls(), null);
        return uses.mapped && !uses.other;
    }

    void inspect(JavaFacts facts, CompilationUnitTree unit) {
        new TreePathScanner<Void, Void>() {
            @Override
            public Void visitImport(ImportTree tree, Void unused) {
                String name = tree.getQualifiedIdentifier().toString();
                if (facts.layer.equals("domain") && options.contains("domain.allowJpaMapping")
                        && !tree.isStatic() && (name.equals("jakarta.persistence.*") || name.equals("javax.persistence.*"))
                        && mappingOnly(facts, unit)) return null;
                checkDependency(facts, tree, name);
                return null;
            }

            @Override
            public Void visitClass(ClassTree tree, Void unused) {
                if (facts.enabled("DDD001") && tree.getKind() == Tree.Kind.RECORD) {
                    facts.emit(tree, "DDD001", "Java record declaration: " + tree.getSimpleName());
                }
                if (facts.enabled("entrypoints")) checkEntrypoint(facts, tree);
                return super.visitClass(tree, unused);
            }

            @Override
            public Void visitAnnotation(AnnotationTree tree, Void unused) {
                if (facts.enabled("DDD015") && facts.layer.equals("domain")) {
                    String type = facts.resolve(tree.getAnnotationType().toString());
                    if (framework(type, true) && !permittedFramework(type)) facts.emit(tree, "DDD015", "domain framework annotation: " + type);
                }
                return super.visitAnnotation(tree, unused);
            }

            @Override
            public Void visitMemberSelect(MemberSelectTree tree, Void unused) {
                // Check qualified types, not intermediate objects in fluent calls or package declarations.
                Tree parent = getCurrentPath().getParentPath().getLeaf();
                if (parent instanceof AnnotationTree && facts.layer.equals("domain")
                        && framework(tree.toString(), true)) return null;
                if (parent.getKind() != Tree.Kind.PACKAGE && isTypeReference(tree, parent)) {
                    checkDependency(facts, tree, tree.toString());
                    return null;
                }
                return super.visitMemberSelect(tree, unused);
            }
        }.scan(unit, null);
    }

    private static boolean isTypeReference(MemberSelectTree tree, Tree parent) {
        if (parent instanceof VariableTree variable) return variable.getType() == tree;
        if (parent instanceof MethodTree || parent instanceof ClassTree || parent instanceof ParameterizedTypeTree
                || parent instanceof AnnotationTree || parent instanceof ArrayTypeTree
                || parent instanceof AnnotatedTypeTree || parent instanceof WildcardTree) return true;
        if (parent instanceof NewClassTree creation) return creation.getIdentifier() == tree;
        if (parent instanceof TypeCastTree cast) return cast.getType() == tree;
        if (parent instanceof InstanceOfTree test) return test.getType() == tree;
        if (parent instanceof MemberSelectTree || parent instanceof MemberReferenceTree) {
            return Character.isUpperCase(tree.getIdentifier().charAt(0)) && isQualifiedName(tree);
        }
        return false;
    }

    private static boolean isQualifiedName(ExpressionTree node) {
        while (node instanceof MemberSelectTree select) node = select.getExpression();
        return node instanceof IdentifierTree;
    }

    private static boolean annotated(ModifiersTree modifiers, String name) {
        return modifiers.getAnnotations().stream().anyMatch(a -> JavaFacts.simple(a.getAnnotationType()).equals(name));
    }

    private static void checkEntrypoint(JavaFacts facts, ClassTree owner) {
        String name = owner.getSimpleName().toString();
        boolean controller = name.endsWith("Controller") || annotated(owner.getModifiers(), "RestController")
                || annotated(owner.getModifiers(), "Controller");
        boolean listener = name.endsWith("Listener") || annotated(owner.getModifiers(), "KafkaListener")
                || owner.getMembers().stream().anyMatch(m -> m instanceof MethodTree method
                && annotated(method.getModifiers(), "KafkaListener"));
        if (!controller && !listener) return;
        for (Tree member : owner.getMembers()) {
            if (member instanceof VariableTree field) checkStore(facts, field, controller, listener);
            if (member instanceof MethodTree method) {
                for (var arg : method.getParameters()) checkStore(facts, arg, controller, listener);
            }
        }
    }

    private static void checkStore(JavaFacts facts, VariableTree variable, boolean controller, boolean listener) {
        String type = JavaFacts.simple(variable.getType());
        String qualified = facts.resolve(type);
        boolean repository = type.endsWith("Repository");
        boolean persistent = Set.of("EntityManager", "JdbcTemplate", "NamedParameterJdbcTemplate", "SqlSession").contains(type)
                || type.endsWith("Mapper") && (qualified.contains(".persistence.") || qualified.contains(".mybatis."));
        if (controller && repository) facts.emit(variable, "DDD009", "direct controller repository: " + type);
        if (listener && (repository || persistent)) facts.emit(variable, "DDD010", "direct listener persistence: " + type);
    }
}
