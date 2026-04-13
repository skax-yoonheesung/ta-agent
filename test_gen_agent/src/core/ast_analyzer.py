"""
Java AST Analyzer using javalang.
Parses Java source files and filters business-critical methods
based on the rules defined in the spec (Step 1).
"""

import logging
from typing import List, Optional, Set

import javalang
from javalang.tree import (
    ClassDeclaration,
    ConstructorDeclaration,
    FieldDeclaration,
    FormalParameter,
    IfStatement,
    MethodDeclaration,
    MethodInvocation,
    ReferenceType,
    TryStatement,
    ThrowStatement,
    SwitchStatement,
    ForStatement,
    WhileStatement,
    BinaryOperation,
)

from src.models.schemas import AnalysisResult, DependencyInfo, MethodInfo

logger = logging.getLogger(__name__)

# Well-known simple CRUD repository method prefixes
CRUD_METHOD_PREFIXES = ("save", "find", "delete", "get", "update", "count", "exists")

# Known annotation types for dependency injection
INJECTION_ANNOTATIONS = {"Autowired", "Inject", "Resource"}

# Known external service patterns (suggest complex logic)
EXTERNAL_SERVICE_PATTERNS = {"Client", "Gateway", "Adapter", "Connector", "Api", "Rest"}


class ASTAnalyzer:
    """
    Analyzes Java source code using AST to identify business-critical
    methods that warrant unit test generation.
    """

    def analyze(self, source_code: str, file_path: str) -> AnalysisResult:
        """
        Parse a Java source file and extract testable methods.

        Args:
            source_code: Java source code string
            file_path: Path to the source file

        Returns:
            AnalysisResult with filtered target methods and dependency info
        """
        try:
            tree = javalang.parse.parse(source_code)
        except javalang.parser.JavaSyntaxError as e:
            logger.error(f"Failed to parse {file_path}: {e}")
            return AnalysisResult(file_path=file_path, source_code=source_code)

        # Extract package name
        package_name = tree.package.name if tree.package else ""

        # Find the primary class declaration
        class_decl = self._find_primary_class(tree)
        if not class_decl:
            logger.warning(f"No class declaration found in {file_path}")
            return AnalysisResult(
                file_path=file_path,
                package_name=package_name,
                source_code=source_code,
            )

        class_name = class_decl.name
        fqn = f"{package_name}.{class_name}" if package_name else class_name

        # Extract dependencies (injected fields)
        dependencies = self._extract_dependencies(class_decl)

        # Extract and filter methods
        all_methods = self._extract_methods(class_decl, source_code)
        target_methods = self._filter_target_methods(all_methods, dependencies)

        logger.info(
            f"Analyzed {fqn}: {len(all_methods)} methods found, "
            f"{len(target_methods)} target methods after filtering"
        )

        return AnalysisResult(
            file_path=file_path,
            package_name=package_name,
            class_name=class_name,
            fully_qualified_name=fqn,
            target_methods=target_methods,
            dependencies=dependencies,
            source_code=source_code,
        )

    def _find_primary_class(self, tree) -> Optional[ClassDeclaration]:
        """Find the primary (public) class declaration in the compilation unit."""
        for _, node in tree.filter(ClassDeclaration):
            return node
        return None

    def _extract_dependencies(self, class_decl: ClassDeclaration) -> List[DependencyInfo]:
        """
        Extract injected dependencies from the class.
        Looks for @Autowired, @Inject, @Resource annotations on fields
        and constructor parameters.
        """
        dependencies = []
        injected_fields: Set[str] = set()

        # Check field-level injection
        if class_decl.body:
            for member in class_decl.body:
                if isinstance(member, FieldDeclaration):
                    dep = self._check_field_injection(member)
                    if dep:
                        dependencies.append(dep)
                        injected_fields.add(dep.class_name)

            # Check constructor injection
            for member in class_decl.body:
                if isinstance(member, ConstructorDeclaration):
                    deps = self._check_constructor_injection(member, injected_fields)
                    dependencies.extend(deps)

        return dependencies

    def _check_field_injection(self, field: FieldDeclaration) -> Optional[DependencyInfo]:
        """Check if a field has injection annotations."""
        if not field.annotations:
            return None

        has_injection = any(
            ann.name in INJECTION_ANNOTATIONS for ann in field.annotations
        )
        if not has_injection:
            return None

        type_name = ""
        if field.type and isinstance(field.type, ReferenceType):
            type_name = field.type.name

        return DependencyInfo(
            class_name=type_name,
            injection_type="field",
        )

    def _check_constructor_injection(
        self, constructor: ConstructorDeclaration, already_found: Set[str]
    ) -> List[DependencyInfo]:
        """Extract dependencies from constructor parameters."""
        dependencies = []
        if not constructor.parameters:
            return dependencies

        for param in constructor.parameters:
            type_name = ""
            if isinstance(param.type, ReferenceType):
                type_name = param.type.name

            if type_name and type_name not in already_found:
                dependencies.append(
                    DependencyInfo(
                        class_name=type_name,
                        injection_type="constructor",
                    )
                )

        return dependencies

    def _extract_methods(
        self, class_decl: ClassDeclaration, source_code: str
    ) -> List[MethodInfo]:
        """Extract all method declarations from the class."""
        methods = []
        if not class_decl.body:
            return methods

        source_lines = source_code.split("\n")

        for member in class_decl.body:
            if not isinstance(member, MethodDeclaration):
                continue

            method_info = self._analyze_method(member, source_lines)
            methods.append(method_info)

        return methods

    def _analyze_method(
        self, method: MethodDeclaration, source_lines: List[str]
    ) -> MethodInfo:
        """Analyze a single method for complexity indicators."""
        # Extract parameters
        params = []
        if method.parameters:
            for param in method.parameters:
                type_name = param.type.name if isinstance(param.type, ReferenceType) else str(param.type)
                params.append(f"{type_name} {param.name}")

        # Extract modifiers
        modifiers = list(method.modifiers) if method.modifiers else []

        # Extract return type
        return_type = "void"
        if method.return_type:
            if isinstance(method.return_type, ReferenceType):
                return_type = method.return_type.name
            else:
                return_type = str(method.return_type)

        # Analyze method body for complexity
        has_branching = False
        has_external_calls = False
        has_complex_logic = False

        if method.body:
            has_branching = self._has_branching(method.body)
            has_external_calls = self._has_external_calls(method.body)
            has_complex_logic = self._has_complex_logic(method.body)

        # Extract approximate body source from line numbers
        body_source = self._extract_body_source(method, source_lines)

        return MethodInfo(
            name=method.name,
            return_type=return_type,
            parameters=params,
            modifiers=modifiers,
            body_source=body_source,
            has_branching=has_branching,
            has_external_calls=has_external_calls,
            has_complex_logic=has_complex_logic,
            line_number=method.position.line if method.position else None,
        )

    def _has_branching(self, body: list) -> bool:
        """Check if method body contains branching statements (if/switch/ternary)."""
        for statement in body:
            if isinstance(statement, (IfStatement, SwitchStatement)):
                return True
            # Recurse into try blocks
            if isinstance(statement, TryStatement):
                if statement.block:
                    if self._has_branching(statement.block):
                        return True
        return False

    def _has_external_calls(self, body: list) -> bool:
        """Check if method body invokes methods on external service-like objects."""
        for path, node in self._walk_tree(body):
            if isinstance(node, MethodInvocation):
                qualifier = node.qualifier or ""
                # Check if the qualifier matches external service patterns
                if any(
                    pattern.lower() in qualifier.lower()
                    for pattern in EXTERNAL_SERVICE_PATTERNS
                ):
                    return True
        return False

    def _has_complex_logic(self, body: list) -> bool:
        """
        Check for complex logic indicators:
        - Multiple arithmetic operations
        - Loop constructs
        - Exception throwing
        - try-catch blocks
        """
        complexity_score = 0

        for path, node in self._walk_tree(body):
            if isinstance(node, (ForStatement, WhileStatement)):
                complexity_score += 2
            elif isinstance(node, TryStatement):
                complexity_score += 1
            elif isinstance(node, ThrowStatement):
                complexity_score += 1
            elif isinstance(node, BinaryOperation):
                if node.operator in ("*", "/", "%", "+", "-"):
                    complexity_score += 1

        return complexity_score >= 2

    def _walk_tree(self, nodes):
        """Recursively walk AST nodes."""
        if not nodes:
            return
        if isinstance(nodes, list):
            for node in nodes:
                if hasattr(node, "children"):
                    yield [], node
                    for child_path, child_node in self._walk_tree(node.children):
                        yield [node] + child_path, child_node
        elif hasattr(nodes, "children"):
            yield [], nodes
            if nodes.children:
                for child in nodes.children:
                    yield from self._walk_tree(child)

    def _extract_body_source(
        self, method: MethodDeclaration, source_lines: List[str]
    ) -> str:
        """Extract the method body source code from the original file."""
        if not method.position:
            return ""

        start_line = method.position.line - 1  # Convert to 0-indexed
        # Find the closing brace by counting brace depth
        depth = 0
        found_start = False
        end_line = start_line

        for i in range(start_line, len(source_lines)):
            line = source_lines[i]
            for char in line:
                if char == "{":
                    depth += 1
                    found_start = True
                elif char == "}":
                    depth -= 1
                    if found_start and depth == 0:
                        end_line = i
                        return "\n".join(source_lines[start_line : end_line + 1])

        # Fallback: return from start_line to end_line + some offset
        return "\n".join(source_lines[start_line : min(start_line + 30, len(source_lines))])

    def _filter_target_methods(
        self, methods: List[MethodInfo], dependencies: List[DependencyInfo]
    ) -> List[MethodInfo]:
        """
        Filter methods based on the spec's rules:
        - EXCLUDE: getters, setters, empty constructors, simple CRUD
        - INCLUDE: methods with branching, external API calls, complex logic
        """
        target_methods = []

        for method in methods:
            # Skip private utility methods starting with common patterns
            if self._is_getter_setter(method):
                logger.debug(f"Skipping getter/setter: {method.name}")
                continue

            if self._is_simple_crud(method):
                logger.debug(f"Skipping simple CRUD: {method.name}")
                continue

            # Include if method has any complexity indicators
            if method.has_branching or method.has_external_calls or method.has_complex_logic:
                target_methods.append(method)
                logger.debug(f"Including target method: {method.name}")
            else:
                logger.debug(f"Skipping simple method: {method.name}")

        return target_methods

    def _is_getter_setter(self, method: MethodInfo) -> bool:
        """Check if a method is a simple getter or setter."""
        name = method.name
        if name.startswith("get") and len(method.parameters) == 0:
            return True
        if name.startswith("set") and len(method.parameters) == 1:
            return True
        if name.startswith("is") and len(method.parameters) == 0:
            return True
        return False

    def _is_simple_crud(self, method: MethodInfo) -> bool:
        """
        Check if a method is a simple CRUD operation
        (single repository call and return).
        """
        name = method.name.lower()
        # If the method body is very short and matches CRUD patterns
        if any(name.startswith(prefix) for prefix in CRUD_METHOD_PREFIXES):
            # If no branching and no complex logic, it's likely simple CRUD
            if not method.has_branching and not method.has_complex_logic:
                return True
        return False


# ── Singleton ────────────────────────────────────────────────────
ast_analyzer = ASTAnalyzer()
