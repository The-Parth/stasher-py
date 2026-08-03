"""
models.py
Data models and internal helper structures for Stasher.
Raw dictionary and JSON editing are forbidden; interaction occurs strictly via objects.
"""

import json
import random
import re
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any, Union, Callable
from dataclasses import dataclass, field

ID_CHARS = 'abcdefghijklmnopqrstuvwxyz0123456789'

def generate_stash_id(length: int = 8) -> str:
    """Generate a random 8-character stash ID."""
    return ''.join(random.choice(ID_CHARS) for _ in range(length))

def generate_item_id() -> str:
    """Generate a random 32-hex character item ID."""
    return '%032x' % random.getrandbits(128)

def current_iso_timestamp() -> str:
    """Return current ISO 8601 timestamp string in UTC."""
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')

def create_default_stash(name: str, id: str) -> "Stash":
    """Create a default empty Stash instance."""
    now = current_iso_timestamp()
    return Stash(
        id=id,
        name=name,
        created_at=now,
        updated_at=now,
        schema_version=3,
        sections=[],
        links=[]
    )

@dataclass
class StashLink:
    id: str
    url: str
    label: str = ""
    preview_text: str = ""
    created_at: str = field(default_factory=current_iso_timestamp)

    def to_json(self, indent: Optional[int] = 2) -> str:
        """Read-only JSON representation for inspection/debugging."""
        return json.dumps(self._to_dict(), indent=indent)

    def _to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "url": self.url,
            "label": self.label,
            "previewText": self.preview_text,
            "createdAt": self.created_at,
        }

    @classmethod
    def _from_dict(cls, data: Dict[str, Any]) -> "StashLink":
        return cls(
            id=data.get("id") or generate_item_id(),
            url=data.get("url", ""),
            label=data.get("label", ""),
            preview_text=data.get("previewText", data.get("preview_text", "")),
            created_at=data.get("createdAt", data.get("created_at", current_iso_timestamp())),
        )

@dataclass
class StashSection:
    id: str
    title: str
    description: str = ""
    links: List[StashLink] = field(default_factory=list)
    children: List["StashSection"] = field(default_factory=list)

    def to_json(self, indent: Optional[int] = 2) -> str:
        """Read-only JSON representation for inspection/debugging."""
        return json.dumps(self._to_dict(), indent=indent)

    def get_all_links(self) -> List[StashLink]:
        """Return a flat list of all links inside this section and its subsections."""
        flat: List[StashLink] = list(self.links)
        for child in self.children:
            flat.extend(child.get_all_links())
        return flat

    def get_all_sections(self) -> List["StashSection"]:
        """Return a flat list of all subsections inside this section."""
        flat: List["StashSection"] = list(self.children)
        for child in self.children:
            flat.extend(child.get_all_sections())
        return flat

    def _to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "links": [link._to_dict() for link in self.links],
            "children": [child._to_dict() for child in self.children],
        }

    @classmethod
    def _from_dict(cls, data: Dict[str, Any]) -> "StashSection":
        return cls(
            id=data.get("id") or generate_item_id(),
            title=data.get("title", ""),
            description=data.get("description", ""),
            links=[StashLink._from_dict(l) for l in data.get("links", [])],
            children=[StashSection._from_dict(c) for c in data.get("children", [])],
        )

@dataclass
class Stash:
    id: str
    name: str
    created_at: str = field(default_factory=current_iso_timestamp)
    updated_at: str = field(default_factory=current_iso_timestamp)
    schema_version: int = 3
    sections: List[StashSection] = field(default_factory=list)
    links: List[StashLink] = field(default_factory=list)

    def touch(self) -> None:
        """Update the updatedAt timestamp to current time."""
        self.updated_at = current_iso_timestamp()

    def to_json(self, indent: Optional[int] = 2) -> str:
        """Read-only JSON representation of the entire stash for inspection/debugging."""
        return json.dumps(self._to_dict(), indent=indent)

    @property
    def all_links(self) -> List[StashLink]:
        """Return a flat list of all links across the entire stash hierarchy."""
        flat: List[StashLink] = list(self.links)
        for sec in self.sections:
            flat.extend(sec.get_all_links())
        return flat

    @property
    def all_sections(self) -> List[StashSection]:
        """Return a flat list of all sections across the entire stash hierarchy."""
        flat: List[StashSection] = list(self.sections)
        for sec in self.sections:
            flat.extend(sec.get_all_sections())
        return flat

    def _to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "schemaVersion": self.schema_version,
            "sections": [s._to_dict() for s in self.sections],
            "links": [l._to_dict() for l in self.links],
        }

    @classmethod
    def _from_dict(cls, data: Dict[str, Any]) -> "Stash":
        return cls(
            id=data.get("id", ""),
            name=data.get("name", "Untitled Stash"),
            created_at=data.get("createdAt", data.get("created_at", current_iso_timestamp())),
            updated_at=data.get("updatedAt", data.get("updated_at", current_iso_timestamp())),
            schema_version=data.get("schemaVersion", 3),
            sections=[StashSection._from_dict(s) for s in data.get("sections", [])],
            links=[StashLink._from_dict(l) for l in data.get("links", [])],
        )
