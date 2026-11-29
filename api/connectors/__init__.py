"""Connecteurs ATS. Interface commune : lire les CV d'une candidature, poser un tag + une note."""
from __future__ import annotations

import html
import os
from typing import Protocol

from basira.schemas import Report

TAG_NAME = os.getenv("BASIRA_TAG", "⚠️ Revela")
VERDICT_FR = {"green": "🟢 aucun contenu caché suspect", "orange": "🟠 contenu caché à vérifier",
              "red": "🔴 instruction cachée adressée à une IA"}


class ATSConnector(Protocol):
    def get_cv_files(self, applicant_id: int) -> list[tuple[str, bytes]]: ...
    def add_tag(self, applicant_id: int, tag: str = TAG_NAME) -> None: ...
    def add_note(self, applicant_id: int, text: str) -> None: ...


def note_text(report: Report) -> str:
    """Note destinée au RH. L'humain décide : Revela signale, ne rejette jamais."""
    lines = [f"Revela {report.engine_version} — {report.filename} : {VERDICT_FR[report.verdict]}"]
    for f in report.findings:
        if f.severity != "green":
            lines.append(f"• p.{f.page} — {f.explanation}\n  Texte caché : « {f.hidden_text[:300]} »")
    lines.append("Le texte caché a été retiré de la version transmise à l'IA de tri. Décision : au recruteur.")
    return "\n".join(lines)


VERDICT_STYLE = {"orange": ("#fef3c7", "#92400e", "⚠️ Contenu caché à vérifier"),
                 "red": ("#fee2e2", "#b91c1c", "⛔ Instruction cachée adressée à une IA")}


def note_html(report: Report) -> str:
    """Même note, mise en forme pour un ATS qui affiche du HTML (Odoo)."""
    bg, fg, label = VERDICT_STYLE.get(report.verdict, ("#dcfce7", "#166534", "✅ Aucun contenu caché"))
    e = html.escape
    parts = [
        '<div style="border-left:4px solid #8B5CF6;background:#faf5ff;border-radius:8px;padding:10px 14px">',
        '<p style="margin:0 0 8px"><b style="color:#7C3AED;font-size:15px">🛡️ Revela</b>'
        f' <span style="color:#6b7280">· analyse automatique du CV « {e(report.filename)} »</span></p>',
        f'<p style="margin:0 0 10px"><span style="background:{bg};color:{fg};font-weight:bold;'
        f'padding:3px 10px;border-radius:12px">{label}</span></p>',
    ]
    for i, f in enumerate([f for f in report.findings if f.severity != "green"], start=1):
        where = f"page {f.page}" if f.page else "hors page"
        parts.append(f'<p style="margin:6px 0 2px"><b>{i}. Texte caché ({where})</b></p>'
                     f'<p style="margin:0 0 4px;padding:6px 10px;background:#fff;border:1px dashed #c4b5fd;'
                     f'border-radius:6px;font-family:monospace">« {e(f.hidden_text[:300])} »</p>'
                     f'<p style="margin:0 0 6px;color:#4b5563;font-size:12px">{e(f.explanation)}</p>')
    parts.append('<p style="margin:8px 0 0;color:#6b7280;font-size:12px">Le texte caché a été retiré de la version '
                 'transmise à l\'IA de tri. Revela ne rejette jamais : la décision revient au recruteur.</p></div>')
    return "".join(parts)


def report_to_ats(ats: ATSConnector, applicant_id: int, report: Report) -> None:
    if report.verdict == "green":
        return
    ats.add_tag(applicant_id)
    if hasattr(ats, "add_note_html"):
        ats.add_note_html(applicant_id, note_html(report))
    else:
        ats.add_note(applicant_id, note_text(report))
    if report.verdict == "red" and hasattr(ats, "flag_blocked"):
        ats.flag_blocked(applicant_id)


def get_connector(name: str | None = None) -> ATSConnector:
    name = (name or os.getenv("BASIRA_ATS", "odoo")).lower()
    if name == "odoo":
        from .odoo import OdooConnector

        return OdooConnector()
    if name == "mock":
        from .mock_ats import MockATSConnector

        return MockATSConnector()
    raise ValueError(f"ATS inconnu : {name}")
