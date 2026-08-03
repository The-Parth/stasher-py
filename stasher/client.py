"""
client.py
Stateful object-based Stasher client, StashObject interface, and stateless fetch helpers.
Base URLs are never hardcoded; base_url must be provided explicitly or via STASHER_BASE_URL env.
"""

import os
import re
import json
from typing import Optional, Union, Dict, Any, List, Tuple
import requests

from .models import Stash, StashLink, StashSection, create_default_stash, generate_item_id
from .crypto import decrypt, encrypt_v3, update_payload_v3
from .decorators import require_admin, auto_sync
from .exceptions import (
    StasherError,
    AuthenticationError,
    StashNotFoundError,
    StashAlreadyExistsError,
    ConcurrencyError,
    ReadOnlyError,
    ItemNotFoundError,
    ValidationError,
)

def resolve_base_url(base_url: Optional[str]) -> str:
    """Resolve base URL from argument or environment variable STASHER_BASE_URL."""
    url = base_url or os.environ.get("STASHER_BASE_URL")
    if not url:
        raise ValidationError(
            "base_url must be specified as an argument or set via the STASHER_BASE_URL environment variable."
        )
    return url.rstrip("/")

# ─── Stateless Helpers ────────────────────────────────────────────────────────

def fetch_stash(base_url: str, stash_id: str, password: str) -> "StashObject":
    """Statelessly fetch and decrypt a stash from the server into a StashObject."""
    client = StasherClient(base_url=base_url)
    return client.get_stash(stash_id, password)

def fetch_section(
    base_url: str,
    stash_id: str,
    password: str,
    section_id: Optional[str] = None,
    path: Optional[List[str]] = None,
    title: Optional[str] = None
) -> StashSection:
    """Statelessly fetch a specific section from a remote stash by section_id, path, or title."""
    stash_obj = fetch_stash(base_url, stash_id, password)

    if section_id:
        return stash_obj.get_section(section_id)
    if path:
        return stash_obj.get_section_by_path(path)
    if title:
        matched = stash_obj.find_sections(title=title)
        if not matched:
            raise ItemNotFoundError(f"Section with title '{title}' not found.")
        return matched[0]

    raise ValidationError("One of section_id, path, or title must be provided to fetch_section.")

def fetch_links(
    base_url: str,
    stash_id: str,
    password: str,
    query: Optional[str] = None,
    label: Optional[str] = None,
    url_pattern: Optional[str] = None
) -> List[StashLink]:
    """Statelessly fetch and filter matching links from a remote stash."""
    stash_obj = fetch_stash(base_url, stash_id, password)
    return stash_obj.find_links(query=query, label=label, url_pattern=url_pattern)


# ─── StasherClient ────────────────────────────────────────────────────────────

class StasherClient:
    """API Client representing a connection to a Stasher server instance."""

    def __init__(self, base_url: Optional[str] = None):
        self.base_url = resolve_base_url(base_url)

    def get_stash(self, stash_id: str, password: str) -> "StashObject":
        """Fetch and decrypt an existing stash into a stateful StashObject."""
        url = f"{self.base_url}/api/stash/{stash_id}"
        resp = requests.get(url)

        if resp.status_code == 404:
            raise StashNotFoundError(f"Stash '{stash_id}' not found.")
        if not resp.ok:
            raise StasherError(f"Failed to fetch stash. Server returned status {resp.status_code}.")

        blob_version = resp.headers.get("X-Stash-Version")
        payload = resp.json()

        data_dict, role, master_key, edit_token = decrypt(payload, password)
        stash = Stash._from_dict(data_dict)

        return StashObject(
            client=self,
            stash_id=stash_id,
            password=password,
            stash=stash,
            role=role,
            master_key=master_key,
            edit_token=edit_token,
            blob_version=blob_version,
            raw_payload=payload
        )

    def create_stash(
        self,
        stash_id: str,
        name: str,
        admin_password: str,
        read_password: Optional[str] = None
    ) -> "StashObject":
        """Create a new stash on the server with zero-knowledge encryption."""
        stash = create_default_stash(name, stash_id)
        payload, edit_token = encrypt_v3(stash._to_dict(), stash_id, admin_password, read_password)

        url = f"{self.base_url}/api/stash"
        resp = requests.post(url, json={"id": stash_id, "payload": payload})

        if resp.status_code == 409:
            raise StashAlreadyExistsError(f"Stash ID '{stash_id}' already exists.")
        if not resp.ok:
            error_msg = resp.json().get("error", "Failed to create stash.")
            raise StasherError(error_msg)

        _, _, master_key, _ = decrypt(payload, admin_password)

        return StashObject(
            client=self,
            stash_id=stash_id,
            password=admin_password,
            stash=stash,
            role="admin",
            master_key=master_key,
            edit_token=edit_token,
            blob_version=None,
            raw_payload=payload
        )

    def clone_stash(
        self,
        source_stash_id: str,
        source_password: str,
        new_stash_id: str,
        new_name: str,
        new_admin_password: str,
        new_read_password: Optional[str] = None
    ) -> "StashObject":
        """Clone an existing stash into a new stash with fresh passwords."""
        source_obj = self.get_stash(source_stash_id, source_password)
        source_data = source_obj.stash._to_dict()

        cloned_stash = Stash._from_dict(source_data)
        cloned_stash.id = new_stash_id
        cloned_stash.name = new_name
        cloned_stash.touch()

        payload, edit_token = encrypt_v3(cloned_stash._to_dict(), new_stash_id, new_admin_password, new_read_password)
        url = f"{self.base_url}/api/stash"
        resp = requests.post(url, json={"id": new_stash_id, "payload": payload})

        if resp.status_code == 409:
            raise StashAlreadyExistsError(f"Stash ID '{new_stash_id}' already exists.")
        if not resp.ok:
            raise StasherError("Failed to create cloned stash.")

        _, _, master_key, _ = decrypt(payload, new_admin_password)

        return StashObject(
            client=self,
            stash_id=new_stash_id,
            password=new_admin_password,
            stash=cloned_stash,
            role="admin",
            master_key=master_key,
            edit_token=edit_token,
            blob_version=None,
            raw_payload=payload
        )


# ─── StashObject ──────────────────────────────────────────────────────────────

class StashObject:
    """
    Stateful representation of an unlocked Stash.
    Retains in-memory data, cryptographic keys, and active session permissions.
    """

    def __init__(
        self,
        client: StasherClient,
        stash_id: str,
        password: str,
        stash: Stash,
        role: str,
        master_key: Optional[bytes] = None,
        edit_token: Optional[str] = None,
        blob_version: Optional[str] = None,
        raw_payload: Optional[Dict[str, Any]] = None
    ):
        self.client = client
        self.stash_id = stash_id
        self.password = password
        self.stash = stash
        self.role = role # 'admin' or 'read'
        self.master_key = master_key
        self.edit_token = edit_token
        self.blob_version = blob_version
        self.raw_payload = raw_payload

    # ─── In-Memory Properties & Read-Only Inspection ─────────────────────────

    @property
    def all_links(self) -> List[StashLink]:
        """Flat list of all links across the entire stash hierarchy."""
        return self.stash.all_links

    @property
    def all_sections(self) -> List[StashSection]:
        """Flat list of all sections across the entire stash hierarchy."""
        return self.stash.all_sections

    def to_json(self, indent: Optional[int] = 2) -> str:
        """Read-only formatted JSON string representation of the decrypted stash."""
        return self.stash.to_json(indent=indent)

    # ─── In-Memory Querying (By Name, Label, Regex, Path) ────────────────────

    def find_links(
        self,
        label: Optional[str] = None,
        url_pattern: Optional[str] = None,
        query: Optional[str] = None
    ) -> List[StashLink]:
        """Find matching links anywhere in the stash by label, URL pattern, or text query."""
        results: List[StashLink] = []
        pattern = re.compile(url_pattern) if url_pattern else None
        q = query.lower().strip() if query else None

        for link in self.all_links:
            if label and link.label != label:
                continue
            if pattern and not pattern.search(link.url):
                continue
            if q and (q not in link.label.lower() and q not in link.url.lower() and q not in link.preview_text.lower()):
                continue
            results.append(link)

        return results

    def find_sections(
        self,
        title: Optional[str] = None,
        query: Optional[str] = None
    ) -> List[StashSection]:
        """Find matching sections anywhere in the stash by title or text query."""
        results: List[StashSection] = []
        q = query.lower().strip() if query else None

        for sec in self.all_sections:
            if title and sec.title != title:
                continue
            if q and (q not in sec.title.lower() and q not in sec.description.lower()):
                continue
            results.append(sec)

        return results

    def get_section_by_path(self, path: List[str]) -> StashSection:
        """Find a nested section by folder title path (e.g. ['Work', 'Projects', 'Backend'])."""
        if not path:
            raise ValidationError("Path list cannot be empty.")

        current_list = self.stash.sections
        target: Optional[StashSection] = None

        for title in path:
            target = next((s for s in current_list if s.title == title), None)
            if not target:
                raise ItemNotFoundError(f"Section title '{title}' in path {path} not found.")
            current_list = target.children

        if not target:
            raise ItemNotFoundError(f"Section path {path} not found.")
        return target

    def get_section(self, section_id: str) -> StashSection:
        """Find a section anywhere in the hierarchy by its unique section_id."""
        sec = self._find_section(self.stash.sections, section_id)
        if not sec:
            raise ItemNotFoundError(f"Section '{section_id}' not found.")
        return sec

    def get_link(self, link_id: str) -> StashLink:
        """Find a link anywhere in the hierarchy by its unique link_id."""
        item = self._search_item_in_sections(self.stash.sections, link_id)
        if not item or not isinstance(item, StashLink):
            # Check root links
            root_link = next((l for l in self.stash.links if l.id == link_id), None)
            if root_link:
                return root_link
            raise ItemNotFoundError(f"Link '{link_id}' not found.")
        return item

    # ─── Sync & Conflict Prevention ──────────────────────────────────────────

    def sync(self) -> None:
        """Fetch latest payload from server and update in-memory stash state."""
        url = f"{self.client.base_url}/api/stash/{self.stash_id}"
        resp = requests.get(url)

        if resp.status_code == 404:
            raise StashNotFoundError(f"Stash '{self.stash_id}' no longer exists on server.")
        if not resp.ok:
            raise StasherError(f"Failed to sync stash. Server status {resp.status_code}.")

        blob_version = resp.headers.get("X-Stash-Version")
        payload = resp.json()

        data_dict, role, master_key, edit_token = decrypt(payload, self.password)
        self.stash = Stash._from_dict(data_dict)
        self.role = role
        if role == "admin":
            self.master_key = master_key
            self.edit_token = edit_token
        self.blob_version = blob_version
        self.raw_payload = payload

    def sync_if_outdated(self) -> bool:
        """Check remote server version tag; syncs if remote version differs from local version."""
        url = f"{self.client.base_url}/api/stash/{self.stash_id}"
        try:
            resp = requests.get(url)
            if resp.ok:
                remote_version = resp.headers.get("X-Stash-Version")
                if remote_version and remote_version != self.blob_version:
                    self.sync()
                    return True
        except Exception:
            pass
        return False

    # ─── Persistence (Save & Delete) ─────────────────────────────────────────

    @require_admin
    def save(self, auto_retry: bool = True) -> str:
        """
        Encrypt local stash mutations and save to server.
        If auto_retry is True and a 409 Conflict occurs, automatically syncs latest server state,
        re-applies local items, re-encrypts, and retries.
        """
        max_attempts = 3 if auto_retry else 1
        for attempt in range(max_attempts):
            self.stash.touch()

            if self.master_key and self.raw_payload and self.raw_payload.get("schemaVersion") == 3:
                new_payload = update_payload_v3(self.stash._to_dict(), self.master_key, self.raw_payload)
            else:
                new_payload, self.edit_token = encrypt_v3(
                    self.stash._to_dict(),
                    self.stash_id,
                    self.password
                )

            url = f"{self.client.base_url}/api/stash/{self.stash_id}"
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.edit_token}"
            }
            if self.blob_version:
                headers["X-Stash-Version"] = self.blob_version

            resp = requests.put(url, json=new_payload, headers=headers)

            if resp.status_code == 401:
                raise AuthenticationError("Unauthorized. Invalid edit token.")

            if resp.status_code == 409:
                if attempt < max_attempts - 1:
                    local_stash_dict = self.stash._to_dict()
                    self.sync()
                    self._merge_stash_data(local_stash_dict)
                    continue
                else:
                    raise ConcurrencyError("Conflict: Stash modified concurrently on server after multiple retries.")

            if not resp.ok:
                error_msg = resp.json().get("error", "Failed to save stash.")
                raise StasherError(error_msg)

            res_json = resp.json()
            new_version = res_json.get("version", self.blob_version)
            self.blob_version = new_version
            self.raw_payload = new_payload
            return new_version or ""

        raise ConcurrencyError("Failed to save stash due to concurrency conflicts.")

    @require_admin
    def delete(self) -> bool:
        """Permanently delete the stash from the server."""
        url = f"{self.client.base_url}/api/stash/{self.stash_id}"
        headers = {
            "Authorization": f"Bearer {self.edit_token}"
        }
        if self.blob_version:
            headers["X-Stash-Version"] = self.blob_version

        resp = requests.delete(url, headers=headers)

        if resp.status_code == 401:
            raise AuthenticationError("Unauthorized.")
        if not resp.ok:
            raise StasherError("Failed to delete stash from server.")

        return True

    # ─── Strict ID-Based Mutations ───────────────────────────────────────────

    @require_admin
    def add_link(
        self,
        url: str,
        label: str = "",
        preview_text: str = "",
        section_id: Optional[str] = None
    ) -> StashLink:
        """Add a new link to root or a specific section."""
        link = StashLink(
            id=generate_item_id(),
            url=url,
            label=label,
            preview_text=preview_text
        )

        if not section_id:
            self.stash.links.append(link)
            return link

        target_sec = self._find_section(self.stash.sections, section_id)
        if not target_sec:
            raise ItemNotFoundError(f"Section '{section_id}' not found.")
        target_sec.links.append(link)
        return link

    @require_admin
    def add_section(
        self,
        title: str,
        description: str = "",
        parent_section_id: Optional[str] = None
    ) -> StashSection:
        """Add a new section to root or a parent section (max depth 3)."""
        section = StashSection(
            id=generate_item_id(),
            title=title,
            description=description[:200] if description else ""
        )

        if not parent_section_id:
            self.stash.sections.append(section)
            return section

        parent_sec, depth = self._find_section_with_depth(self.stash.sections, parent_section_id, current_depth=1)
        if not parent_sec:
            raise ItemNotFoundError(f"Parent section '{parent_section_id}' not found.")
        if depth >= 3:
            raise ValidationError("Maximum section nesting depth (3) reached.")

        parent_sec.children.append(section)
        return section

    @require_admin
    def update_link(
        self,
        link_id: str,
        url: Optional[str] = None,
        label: Optional[str] = None,
        preview_text: Optional[str] = None
    ) -> StashLink:
        """Strictly update an existing link by its unique link_id."""
        link = self.get_link(link_id)

        if url is not None:
            link.url = url
        if label is not None:
            link.label = label
        if preview_text is not None:
            link.preview_text = preview_text

        return link

    @require_admin
    def update_section(
        self,
        section_id: str,
        title: Optional[str] = None,
        description: Optional[str] = None
    ) -> StashSection:
        """Strictly update an existing section by its unique section_id."""
        section = self.get_section(section_id)

        if title is not None:
            section.title = title
        if description is not None:
            section.description = description[:200]

        return section

    @require_admin
    def delete_item(self, item_id: str) -> bool:
        """Strictly delete a link or section by its unique item_id."""
        initial_len = len(self.stash.links)
        self.stash.links = [l for l in self.stash.links if l.id != item_id]
        if len(self.stash.links) < initial_len:
            return True

        return self._delete_item_from_sections(self.stash.sections, item_id)

    @require_admin
    def move_item(
        self,
        item_id: str,
        target_section_id: Optional[str] = None,
        target_index: Optional[int] = None
    ) -> Union[StashLink, StashSection]:
        """Strictly move a link or section by item_id to a target section or root."""
        # Find item reference
        item: Optional[Union[StashLink, StashSection]] = None
        try:
            item = self.get_link(item_id)
        except ItemNotFoundError:
            try:
                item = self.get_section(item_id)
            except ItemNotFoundError:
                raise ItemNotFoundError(f"Item '{item_id}' not found.")

        # Delete from current position
        self.delete_item(item_id)

        # Re-insert into target location
        if isinstance(item, StashLink):
            target_list = self.stash.links if not target_section_id else self.get_section(target_section_id).links
        else:
            if target_section_id:
                parent_sec, depth = self._find_section_with_depth(self.stash.sections, target_section_id, current_depth=1)
                if not parent_sec:
                    raise ItemNotFoundError(f"Target section '{target_section_id}' not found.")
                if depth >= 3:
                    raise ValidationError("Maximum nesting depth (3) reached.")
                target_list = parent_sec.children
            else:
                target_list = self.stash.sections

        if target_index is not None and 0 <= target_index <= len(target_list):
            target_list.insert(target_index, item)
        else:
            target_list.append(item)

        return item

    @require_admin
    def reorder_items(
        self,
        item_ids: List[str],
        section_id: Optional[str] = None
    ) -> List[Union[StashLink, StashSection]]:
        """Reorder links or sections in root or a section according to an ordered list of IDs."""
        if not section_id:
            links_map = {l.id: l for l in self.stash.links}
            sec_map = {s.id: s for s in self.stash.sections}

            if all(i in links_map for i in item_ids):
                self.stash.links = [links_map[i] for i in item_ids if i in links_map]
                return self.stash.links
            elif all(i in sec_map for i in item_ids):
                self.stash.sections = [sec_map[i] for i in item_ids if i in sec_map]
                return self.stash.sections
            else:
                raise ValidationError("item_ids list contains invalid or mismatched IDs.")

        target_sec = self.get_section(section_id)
        links_map = {l.id: l for l in target_sec.links}
        child_map = {c.id: c for c in target_sec.children}

        if all(i in links_map for i in item_ids):
            target_sec.links = [links_map[i] for i in item_ids if i in links_map]
            return target_sec.links
        elif all(i in child_map for i in item_ids):
            target_sec.children = [child_map[i] for i in item_ids if i in child_map]
            return target_sec.children

        raise ValidationError("item_ids list contains invalid or mismatched IDs.")

    @require_admin
    def clear_stash(self) -> None:
        """Remove all links and sections from the stash."""
        self.stash.links.clear()
        self.stash.sections.clear()

    @require_admin
    def clear_section(self, section_id: str) -> None:
        """Remove all links and child sections from a specific section."""
        sec = self.get_section(section_id)
        sec.links.clear()
        sec.children.clear()

    # ─── Internal Helpers ──────────────────────────────────────────────────────

    def _merge_stash_data(self, local_dict: Dict[str, Any]) -> None:
        local_stash = Stash._from_dict(local_dict)
        existing_link_ids = {l.id for l in self.all_links}
        existing_sec_ids = {s.id for s in self.all_sections}

        for l in local_stash.all_links:
            if l.id not in existing_link_ids:
                self.stash.links.append(l)
        for s in local_stash.sections:
            if s.id not in existing_sec_ids:
                self.stash.sections.append(s)

    def _find_section(self, sections: List[StashSection], target_id: str) -> Optional[StashSection]:
        for sec in sections:
            if sec.id == target_id:
                return sec
            found = self._find_section(sec.children, target_id)
            if found:
                return found
        return None

    def _find_section_with_depth(self, sections: List[StashSection], target_id: str, current_depth: int) -> Tuple[Optional[StashSection], int]:
        for sec in sections:
            if sec.id == target_id:
                return sec, current_depth
            found, depth = self._find_section_with_depth(sec.children, target_id, current_depth + 1)
            if found:
                return found, depth
        return None, 0

    def _search_item_in_sections(self, sections: List[StashSection], target_id: str) -> Optional[Union[StashLink, StashSection]]:
        for sec in sections:
            if sec.id == target_id:
                return sec
            for link in sec.links:
                if link.id == target_id:
                    return link
            found = self._search_item_in_sections(sec.children, target_id)
            if found:
                return found
        return None

    def _delete_item_from_sections(self, sections: List[StashSection], target_id: str) -> bool:
        for i, sec in enumerate(sections):
            if sec.id == target_id:
                sections.pop(i)
                return True
            initial_links_len = len(sec.links)
            sec.links = [l for l in sec.links if l.id != target_id]
            if len(sec.links) < initial_links_len:
                return True
            if self._delete_item_from_sections(sec.children, target_id):
                return True
        return False
