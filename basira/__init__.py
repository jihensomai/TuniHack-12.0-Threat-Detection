"""Basira (بصيرة) — détection des instructions cachées dans les CV soumis au tri par IA."""
from .pipeline import ENGINE_VERSION, analyze, analyze_path, clean

__all__ = ["analyze", "analyze_path", "clean", "ENGINE_VERSION"]
__version__ = ENGINE_VERSION
