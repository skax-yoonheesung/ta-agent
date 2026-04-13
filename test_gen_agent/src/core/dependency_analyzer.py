"""
Dependency Analyzer for Java classes.
Extracts dependency signatures that the LLM needs for accurate Mocking.
Implements Step 2 of the spec (dependency analysis portion).
"""

import logging
import os
from typing import Dict, List, Optional

import javalang
from javalang.tree import (
    ClassDeclaration,
    InterfaceDeclaration,
    MethodDeclaration,
    ReferenceType,
)

from src.models.schemas import AnalysisResult, DependencyInfo

logger = logging.getLogger(__name__)


class DependencyAnalyzer:
    """
    Resolves dependency signatures for the target class.
    Scans the project source tree to find interface/class definitions
    that the target class depends on, extracting their method signatures
    for inclusion in the LLM prompt context.
    """

    def analyze_dependencies(
        self,
        analysis_result: AnalysisResult,
        project_root: Optional[str] = None,
    ) -> List[DependencyInfo]:
        """
        Enrich dependency info with method signatures.

        Args:
            analysis_result: The AST analysis result containing basic dep info
            project_root: Root directory of the Java project for source scanning

        Returns:
            Enriched list of DependencyInfo with method signatures
        """
        enriched_deps = []

        for dep in analysis_result.dependencies:
            enriched = self._resolve_dependency(dep, project_root)
            enriched_deps.append(enriched)

        return enriched_deps

    def _resolve_dependency(
        self, dep: DependencyInfo, project_root: Optional[str]
    ) -> DependencyInfo:
        """
        Attempt to resolve a dependency's full interface/class definition.
        If the source file is found, extract method signatures.
        """
        if not project_root or not dep.class_name:
            return dep

        # Search for the dependency source file in the project
        source_file = self._find_source_file(dep.class_name, project_root)

        if source_file:
            methods = self._extract_method_signatures(source_file)
            return DependencyInfo(
                class_name=dep.class_name,
                interface_name=dep.interface_name,
                injection_type=dep.injection_type,
                methods=methods,
            )

        logger.debug(f"Could not resolve source for dependency: {dep.class_name}")
        return dep

    def _find_source_file(self, class_name: str, project_root: str) -> Optional[str]:
        """
        Search for a Java source file matching the given class name.
        Scans src/main/java recursively.
        """
        target_filename = f"{class_name}.java"
        search_dirs = [
            os.path.join(project_root, "src", "main", "java"),
            project_root,
        ]

        for search_dir in search_dirs:
            if not os.path.isdir(search_dir):
                continue
            for root, _dirs, files in os.walk(search_dir):
                if target_filename in files:
                    return os.path.join(root, target_filename)

        return None

    def _extract_method_signatures(self, source_path: str) -> List[str]:
        """
        Parse a Java source file and extract public method signatures.

        Returns:
            List of method signatures like "ReturnType methodName(ParamType param)"
        """
        try:
            with open(source_path, "r", encoding="utf-8") as f:
                source = f.read()
            tree = javalang.parse.parse(source)
        except Exception as e:
            logger.error(f"Failed to parse dependency {source_path}: {e}")
            return []

        signatures = []

        for _, node in tree.filter(MethodDeclaration):
            sig = self._format_signature(node)
            if sig:
                signatures.append(sig)

        # Also check for interface methods
        for _, node in tree.filter(InterfaceDeclaration):
            if node.body:
                for member in node.body:
                    if isinstance(member, MethodDeclaration):
                        sig = self._format_signature(member)
                        if sig:
                            signatures.append(sig)

        return signatures

    def _format_signature(self, method: MethodDeclaration) -> Optional[str]:
        """Format a method declaration into a readable signature string."""
        # Return type
        return_type = "void"
        if method.return_type:
            if isinstance(method.return_type, ReferenceType):
                return_type = method.return_type.name
            else:
                return_type = str(method.return_type)

        # Parameters
        params = []
        if method.parameters:
            for param in method.parameters:
                type_name = (
                    param.type.name
                    if isinstance(param.type, ReferenceType)
                    else str(param.type)
                )
                params.append(f"{type_name} {param.name}")

        param_str = ", ".join(params)
        return f"{return_type} {method.name}({param_str})"


# ── Singleton ────────────────────────────────────────────────────
dependency_analyzer = DependencyAnalyzer()
