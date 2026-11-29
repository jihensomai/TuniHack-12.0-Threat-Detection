"""Connecteurs ATS. Interface commune : lire les CV d'une candidature, poser un tag + une note."""
from __future__ import annotations

import os
from typing import Protocol

from basira.schemas import Report

TAG_NAME = os.getenv("BASIRA_TAG", "⚠️ Basira")
VERDICT_FR = {"green": "🟢 aucun contenu caché suspect", "orange": "🟠 contenu caché à vérifier",
              "red": "🔴 instruction cachée adressée à une IA"}


class ATSConnector(Protocol):
    def get_cv_files(self, applicant_id: int) -> list[tuple[str, bytes]]: ...
    def add_tag(self, applicant_id: int, tag: str = TAG_NAME) -> None: ...
    def add_note(self, applicant_id: int, text: str) -> None: ...


def note_text(report: Report) -> str:
    """Note destinée au RH. L'humain décide : Basira signale, ne rejette jamais."""
    lines = [f"Basira {report.engine_version} — {report.filename} : {VERDICT_FR[report.verdict]}"]
    for f in report.findings:
        if f.severity != "green":
            lines.append(f"• p.{f.page} — {f.explanation}\n  Texte caché : « {f.hidden_text[:300]} »")
    lines.append("Le texte caché a été retiré de la version transmise à l'IA de tri. Décision : au recruteur.")
    return "\n".join(lines)


def report_to_ats(ats: ATSConnector, applicant_id: int, report: Report) -> None:
    if report.verdict == "green":
        return
    ats.add_tag(applicant_id)
    ats.add_note(applicant_id, note_text(report))


def get_connector(name: str | None = None) -> ATSConnector:
    name = (name or os.getenv("BASIRA_ATS", "odoo")).lower()
    if name == "odoo":
        from .odoo import OdooConnector

        return OdooConnector()
    if name == "mock":
        from .mock_ats import MockATSConnector

        return MockATSConnector()
    raise ValueError(f"ATS inconnu : {name}")
