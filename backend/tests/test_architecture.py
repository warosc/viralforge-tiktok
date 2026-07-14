"""Tests que protegen la arquitectura, no el comportamiento.

Son los más importantes del repositorio a medio plazo: una convención que no se
verifica es una sugerencia, y en el mes 3 —cuando alguien tenga prisa— Clean
Architecture se degrada a "carpetas con nombres bonitos" (arquitectura.md §12).
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path
from typing import ClassVar

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "viralforge"
ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"


def _imports_of(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return found


def _module_imports_of(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
        elif isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
    return found


class TestLayerBoundaries:
    """La regla de dependencia, verificada con el AST.

    `lint-imports` hace lo mismo y con más rigor, pero requiere que el paquete
    esté instalado; esto corre siempre y falla con un mensaje que señala el
    archivo exacto.
    """

    FORBIDDEN_IN_DOMAIN: ClassVar[set[str]] = {
        "fastapi",
        "sqlalchemy",
        "pydantic",
        "pydantic_settings",
        "alembic",
        "celery",
        "jwt",
        "bcrypt",
        "structlog",
        "httpx",
        "starlette",
    }

    FORBIDDEN_IN_APPLICATION: ClassVar[set[str]] = {
        "fastapi",
        "sqlalchemy",
        "alembic",
        "celery",
        "jwt",
        "bcrypt",
    }

    @pytest.mark.parametrize("path", sorted((SRC / "domain").rglob("*.py")), ids=lambda p: p.name)
    def test_domain_no_importa_frameworks(self, path: Path) -> None:
        leaked = _imports_of(path) & self.FORBIDDEN_IN_DOMAIN
        assert not leaked, (
            f"{path.relative_to(SRC)} importa {leaked}. El dominio solo usa la stdlib: "
            f"si necesita algo externo, va detrás de un puerto."
        )

    @pytest.mark.parametrize(
        "path", sorted((SRC / "application").rglob("*.py")), ids=lambda p: p.name
    )
    def test_application_no_importa_web_ni_orm(self, path: Path) -> None:
        leaked = _imports_of(path) & self.FORBIDDEN_IN_APPLICATION
        assert not leaked, f"{path.relative_to(SRC)} importa {leaked}."

    @pytest.mark.parametrize("path", sorted((SRC / "domain").rglob("*.py")), ids=lambda p: p.name)
    def test_domain_no_importa_otras_capas(self, path: Path) -> None:
        bad = {
            m
            for m in _module_imports_of(path)
            if m.startswith(
                (
                    "viralforge.application",
                    "viralforge.infrastructure",
                    "viralforge.interfaces",
                    "viralforge.config",
                )
            )
        }
        assert not bad, f"{path.relative_to(SRC)} depende hacia afuera: {bad}"

    @pytest.mark.parametrize(
        "path", sorted((SRC / "application").rglob("*.py")), ids=lambda p: p.name
    )
    def test_application_no_importa_infra_ni_interfaces(self, path: Path) -> None:
        bad = {
            m
            for m in _module_imports_of(path)
            if m.startswith(
                ("viralforge.infrastructure", "viralforge.interfaces", "viralforge.config")
            )
        }
        assert not bad, (
            f"{path.relative_to(SRC)} depende hacia afuera: {bad}. "
            f"Un caso de uso recibe puertos por constructor; no construye adaptadores."
        )


class TestConfigurationDiscipline:
    @pytest.mark.parametrize(
        "path",
        sorted(p for p in SRC.rglob("*.py") if "config" not in p.parts),
        ids=lambda p: p.name,
    )
    def test_solo_config_lee_el_entorno(self, path: Path) -> None:
        source = path.read_text(encoding="utf-8")
        assert "os.getenv" not in source and "os.environ" not in source, (
            f"{path.relative_to(SRC)} lee el entorno directamente. "
            f"Usa el objeto Settings inyectado (arquitectura.md §8)."
        )


class TestEnvExampleContract:
    """`.env.example` es el contrato de configuración.

    Un `.env.example` desactualizado es la causa #1 de "en mi máquina sí corre".
    """

    def test_existe(self) -> None:
        assert ENV_EXAMPLE.exists(), f"Falta {ENV_EXAMPLE}"

    def test_cubre_todos_los_campos_de_settings(self) -> None:
        from viralforge.config import Settings

        declared = {
            m.group(1)
            for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
            if (m := re.match(r"^([A-Z][A-Z0-9_]*)=", line.strip()))
        }

        expected: set[str] = set()
        for name, field in Settings.model_fields.items():
            annotation = field.annotation
            prefix = getattr(getattr(annotation, "model_config", {}), "get", lambda *_: None)(
                "env_prefix"
            )
            if prefix is None and hasattr(annotation, "model_config"):
                prefix = annotation.model_config.get("env_prefix", "")
            if hasattr(annotation, "model_fields"):
                for sub in annotation.model_fields:
                    expected.add(f"{prefix or ''}{sub}".upper())
            else:
                expected.add(name.upper())

        missing = expected - declared
        assert not missing, (
            f".env.example no documenta: {sorted(missing)}. "
            f"Añádelas o el siguiente que clone el repo no sabrá que existen."
        )


class TestImportLinter:
    """El contrato formal de capas, si `lint-imports` está disponible."""

    def test_contratos_de_import_linter(self) -> None:
        try:
            result = subprocess.run(
                [sys.executable, "-m", "importlinter.cli", "lint"],
                cwd=Path(__file__).resolve().parents[1],
                capture_output=True,
                text=True,
                timeout=120,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pytest.skip("import-linter no disponible")

        if result.returncode != 0 and "Could not find" in (result.stdout + result.stderr):
            pytest.skip("import-linter no configurado en este entorno")

        assert result.returncode == 0, f"Contrato de capas roto:\n{result.stdout}\n{result.stderr}"
